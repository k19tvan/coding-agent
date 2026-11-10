"""Verify the compaction contract and reuse of durable context."""

import json

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.orchestrator.checkpointer import open_checkpointer, thread_config
from agent_system.orchestrator.compaction import (
    SECTIONS,
    CompactionError,
    CompactionPolicy,
    compact_history,
    history_tokens,
)
from agent_system.orchestrator.graph import build_orchestrator
from agent_system.orchestrator.memory import RepoMemory
from agent_system.orchestrator.offline import OfflineAssistantLLM
from agent_system.orchestrator.process import ChatTurn, process_issue, run_chat_turn


HISTORY = [{"role": "user", "content": "Previous work " * 80}]
SUMMARY = dict(zip(SECTIONS, ["Ship the fix", "Use Python", "Reproduced the bug", "Fix pending", "Run tests"]))


def test_compaction_triggers_above_threshold_and_returns_ordered_sections():
    threshold = history_tokens(HISTORY)
    llm = FakeLLM([json.dumps(dict(reversed(list(SUMMARY.items()))))])
    policy = CompactionPolicy(context_window=threshold, threshold=1)
    assert compact_history(llm, HISTORY, {}, "", policy) is None
    assert llm.call_count == 0

    summary = compact_history(llm, HISTORY, {}, "new", policy)
    assert summary == SUMMARY
    assert tuple(summary) == SECTIONS
    assert llm.call_count == 1


@pytest.mark.parametrize("invalid", [
    {key: value for key, value in SUMMARY.items() if key != "Goal"},
    {**SUMMARY, "Extra": "unexpected"},
    {**SUMMARY, "Goal": []},
    {**SUMMARY, "Goal": " "},
])
def test_compaction_rejects_invalid_sections(invalid):
    llm = FakeLLM([json.dumps(invalid)])
    with pytest.raises(CompactionError, match="exactly five"):
        compact_history(llm, HISTORY, {}, "new", CompactionPolicy(context_window=200))


def test_compaction_rejects_duplicate_sections():
    llm = FakeLLM(['{"Goal": "duplicate", ' + json.dumps(SUMMARY)[1:]])
    with pytest.raises(CompactionError, match="must be unique"):
        compact_history(llm, HISTORY, {}, "new", CompactionPolicy(context_window=200))


def test_chat_uses_saved_summary_without_resummarizing_consumed_history(tmp_path):
    path = tmp_path / "checkpoints.db"
    policy = CompactionPolicy(context_window=250)
    llm = FakeLLM([json.dumps(SUMMARY), '{"route": "conversation"}', "First reply"])
    first = run_chat_turn(
        ChatTurn("hello", HISTORY, None), llm=llm, thread_id="chat", checkpoint_path=path, compaction=policy
    )
    assert first.reply == "First reply"
    with open_checkpointer(path) as saver:
        snapshot = build_orchestrator(saver).get_state(thread_config("chat"))
        assert snapshot.values["context_summary"] == SUMMARY
        assert snapshot.values["history"] == []

    class ObserveSummary(OfflineAssistantLLM):
        def complete(self, messages, response_schema=None):
            assert any("Goal: Ship the fix" in message.content for message in messages)
            return super().complete(messages, response_schema)

    next_history = HISTORY + [{"role": "assistant", "content": first.reply}]
    second = run_chat_turn(
        ChatTurn("hello", next_history, None), llm=ObserveSummary(),
        thread_id="chat", checkpoint_path=path, compaction=policy,
    )
    assert second.route == "conversation_agent"
    assert not any(step["step"] == "context_compacted" for step in second.trace)


def test_repository_memory_is_loaded_into_later_sessions(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    conventions = {"test_command": "pytest -q", "naming": "snake_case"}
    memory = RepoMemory(repo)
    assert memory.load() == {}
    memory.save(conventions)
    assert RepoMemory(repo).load() == conventions
    assert RepoMemory(tmp_path).load() == {}

    class ObserveConventions(OfflineAssistantLLM):
        def complete(self, messages, response_schema=None):
            assert '"test_command": "pytest -q"' in messages[-1].content
            return super().complete(messages, response_schema)

    result = process_issue(
        IssueRequest(title="Add export", description="Implement a JSON export command", repo_path=str(repo)),
        thread_id="new-session", checkpoint_path=tmp_path / "checkpoints.db", llm=ObserveConventions(),
    )
    assert result.status == "completed"
