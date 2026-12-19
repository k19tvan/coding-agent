"""Context preparation, per-agent assignments and durable execution receipts."""

import json

import pytest

from agent_system.core.contracts import IssueResult
from agent_system.core.llm.client import FakeLLM, LLMMessage, LLMTimeoutError
from agent_system.core.trace import TraceRecorder
from agent_system.interfaces import server
from agent_system.orchestrator import graph
from agent_system.orchestrator.compaction import CompactionError, CompactionPolicy, SECTIONS
from agent_system.orchestrator.context import AGENT_CONTRACTS, build_task, format_issue_context, prepare_history
from agent_system.orchestrator.memory import RepoMemory
from agent_system.orchestrator.offline import OfflineAssistantLLM
from agent_system.orchestrator.process import ChatTurn, run_chat_turn
from agent_system.orchestrator.router import CONVERSATION
from agent_system.orchestrator.specialists import SPECIALIST_ROUTES, SpecialistOutcome


def test_execution_memory_is_compacted_with_history_but_current_message_is_not():
    summary = dict.fromkeys(SECTIONS, "None recorded") | {"Current state": "The previous repair failed."}
    llm = FakeLLM([summary])
    state = {
        "history": [
            {"role": "user", "content": "Previous task " * 100},
            {"role": "subagent_bugfix", "content": "Failure evidence " * 100},
        ],
        "user_text": "Retry using a different approach",
    }
    prepared = prepare_history(state, llm, CompactionPolicy(context_window=500), TraceRecorder("context"))
    assert prepared["history"] == []
    assert prepared["context_summary"] == summary
    payload = json.loads(llm.calls[0][-1].content)
    assert payload["history"][1]["role"] == "subagent_bugfix"
    assert state["user_text"] not in llm.calls[0][-1].content


def test_smaller_summary_that_still_exceeds_budget_is_rejected():
    llm = FakeLLM([dict.fromkeys(SECTIONS, "Long summary " * 10)])
    state = {"history": [{"role": "user", "content": "History " * 300}], "user_text": "New task"}
    with pytest.raises(CompactionError, match="exceed the context budget"):
        prepare_history(state, llm, CompactionPolicy(context_window=100), TraceRecorder("context"))


@pytest.mark.parametrize("agent", AGENT_CONTRACTS)
def test_assignments_select_context_and_preserve_roles_without_exposing_secrets(agent, tmp_path):
    state = {
        "user_text": "Fix parser behavior",
        "repo_path": str(tmp_path),
        "context_summary": dict.fromkeys(SECTIONS, "Earlier decisions"),
        "repo_conventions": {"naming": "snake_case"},
        "history": [{"role": "subagent_bugfix", "content": "Failed attempt; token=private-value"}] * 25,
    }
    task = build_task(state, agent, "task:1")
    assert len(task.history) == AGENT_CONTRACTS[agent].history_limit
    assert "Goal: Earlier decisions" in task.history[0]["content"]
    assert "[subagent_bugfix reference data]" in task.history[-1]["content"]
    assert "private-value" not in json.dumps(task.payload())
    assert bool(task.repository_memory) == AGENT_CONTRACTS[agent].repository_memory
    assert task.action and task.expected_outcome


@pytest.mark.parametrize("route", SPECIALIST_ROUTES)
def test_each_specialist_gets_assignment_and_logs_request_before_running(route, tmp_path, monkeypatch):
    receipts, seen = [], []
    RepoMemory(tmp_path).set("naming", "snake_case")
    monkeypatch.setattr(graph, "route_message", lambda *args: route)

    def specialist(agent, user_text, repo_path, llm, trace, *, history, task):
        assert len(receipts) == 1 and receipts[0]["role"] == "orchestrator"
        seen.append(task)
        assert task.repository_memory == {"naming": "snake_case"}
        llm.complete([LLMMessage("system", "agent"), LLMMessage("user", user_text)])
        return SpecialistOutcome("Need a target file", IssueResult(status="needs_user", message="Need a target file"))

    monkeypatch.setattr(graph, "run_specialist", specialist)
    llm = FakeLLM(["agent reply"])
    outcome = run_chat_turn(
        ChatTurn("Continue the task", [{"role": "user", "content": "Earlier goal"}], str(tmp_path),
                 execution_sink=receipts.append),
        llm=llm, checkpoint_path=tmp_path / "runs.db",
    )
    assert seen[0].user_message == "Continue the task"
    if route == "rag_agent":
        assert seen[0].history[0]["content"] == "Earlier goal"
    else:
        assert "Earlier goal" in llm.calls[0][1].content
    assert len(outcome.execution_messages) == 2 and receipts == outcome.execution_messages
    assert json.loads(receipts[0]["content"])["task_id"] == json.loads(receipts[1]["content"])["task_id"]
    assert json.loads(receipts[1]["content"])["status"] == "needs_user"


def test_subagent_exception_is_a_failed_receipt_not_a_success(tmp_path, monkeypatch):
    monkeypatch.setattr(graph, "route_message", lambda *args: CONVERSATION)
    outcome = run_chat_turn(ChatTurn("hello", [], None), llm=FakeLLM([LLMTimeoutError("Timed out")]),
                            checkpoint_path=tmp_path / "runs.db")
    assert outcome.result.status == "failed"
    assert len(outcome.execution_messages) == 2
    assert json.loads(outcome.execution_messages[1]["content"])["status"] == "failed"


def test_ui_persists_summary_and_execution_by_workspace_and_clear_removes_context(tmp_path):
    left, right = tmp_path / "left", tmp_path / "right"
    left.mkdir()
    right.mkdir()
    db = str(tmp_path / "sessions.db")
    store = server.SessionStore(db_path=db)
    session = store.create(repo_path=str(left))
    session.messages.append({"role": "user", "content": "Previous details " * 150, "repo_path": str(left)})
    summary = dict.fromkeys(SECTIONS, "None recorded") | {"Goal": "Ship the parser"}
    llm = FakeLLM([summary, {"route": "conversation"}, "Hello"])

    def chat(turn):
        return run_chat_turn(turn, llm=llm, compaction=CompactionPolicy(context_window=500),
                             checkpoint_path=tmp_path / "runs.db")

    server.handle_send_message(session.id, {"content": "hello"}, store=store, chat_fn=chat)
    reloaded = server.SessionStore(db_path=db)
    restored = reloaded.get(session.id)
    assert restored.orchestrator_history(str(left))[0]["role"] == "summary"
    assert restored.orchestrator_history(str(right)) == []
    assert [m["role"] for m in restored.execution_messages] == ["orchestrator", "subagent_conversation"]
    assert all(m["role"] in {"user", "assistant"} for m in restored.messages)
    seen = []

    class ObserveContext(OfflineAssistantLLM):
        def complete(self, messages, response_schema=None):
            seen.extend(m.content for m in messages)
            assert all(m.role in {"system", "user", "assistant"} for m in messages)
            return super().complete(messages, response_schema)

    server.handle_send_message(
        session.id, {"content": "hello"}, store=reloaded,
        chat_fn=lambda turn: run_chat_turn(turn, llm=ObserveContext(), checkpoint_path=tmp_path / "next.db"),
    )
    assert any("Ship the parser" in text for text in seen)
    assert any("subagent_conversation" in text for text in seen)
    server.handle_clear_session(session.id, store=reloaded)
    cleared = server.SessionStore(db_path=db).get(session.id)
    assert cleared.context_memory == {} and cleared.execution_messages == [] and cleared.messages == []


def test_ci_shortcut_also_records_request_and_result(tmp_path):
    outcome = run_chat_turn(ChatTurn("/ci", [], None), llm=OfflineAssistantLLM(),
                            checkpoint_path=tmp_path / "runs.db")
    assert len(outcome.execution_messages) == 2
    assert json.loads(outcome.execution_messages[1]["content"])["status"] == outcome.result.status


def test_interrupted_turn_receipts_are_recovered_without_replaying_consumed_memory(tmp_path):
    store = server.SessionStore(db_path=str(tmp_path / "sessions.db"))
    session = store.create(repo_path=str(tmp_path))
    task = build_task({"history": [], "user_text": "Fix parser", "repo_path": str(tmp_path)}, "bugfix_agent", "old:0")
    session.record_execution(task.message())
    store.save(session)
    recovered = server.SessionStore(db_path=str(tmp_path / "sessions.db")).get(session.id)
    assert recovered.orchestrator_history(str(tmp_path)) == [task.message()]
    recovered.context_memory[str(tmp_path)] = [{"role": "assistant", "content": "Summary includes old task"}]
    recovered.execution_cursors[str(tmp_path)] = 1
    assert recovered.orchestrator_history(str(tmp_path)) == recovered.context_memory[str(tmp_path)]
    assert recovered.orchestrator_history(None) == []


def test_missing_repository_is_needs_user_and_no_subagent_is_executed(tmp_path, monkeypatch):
    from agent_system.orchestrator import specialists
    monkeypatch.setattr(graph, "route_message", lambda *args: "feature_agent")
    monkeypatch.setitem(specialists._RUNNERS, "feature_agent", lambda *args: pytest.fail("Must not run without repo"))
    outcome = run_chat_turn(ChatTurn("Implement parser", [], None), llm=OfflineAssistantLLM(),
                            checkpoint_path=tmp_path / "runs.db")
    assert outcome.result.status == "needs_user"
    assert json.loads(outcome.execution_messages[1]["content"])["status"] == "needs_user"


def test_ui_restores_pending_issue_and_can_complete_clarification_after_restart(tmp_path):
    db = str(tmp_path / "sessions.db")
    store = server.SessionStore(db_path=db)
    session = store.create(repo_path=str(tmp_path))

    def chat(turn):
        return run_chat_turn(turn, llm=OfflineAssistantLLM(), checkpoint_path=tmp_path / "runs.db")

    server.handle_send_message(session.id, {"content": "Something is broken"}, store=store, chat_fn=chat)
    restored = server.SessionStore(db_path=db)
    assert restored.get(session.id).pending is not None
    response = server.handle_send_message(
        session.id, {"content": "The command crashes when saving a new issue"}, store=restored, chat_fn=chat,
    )
    assert response["assistant_message"]["result"]["status"] == "completed"
    assert restored.get(session.id).pending is None
    assert len(restored.get(session.id).execution_messages) == 4


def test_cli_server_initializes_session_persistence_before_serving(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENCUBEX_DB_PATH", raising=False)
    monkeypatch.setattr(server, "BACKEND_ROOT", tmp_path)
    monkeypatch.setattr(server, "_default_store", server.SessionStore())
    monkeypatch.setattr(server.Handler, "store", server._default_store)
    monkeypatch.setattr("sys.argv", ["issue-agent-server"])
    seen = []
    def inspect_store(**kwargs):
        assert server.Handler.store is server._default_store
        seen.append(server.Handler.store._db_path)
    monkeypatch.setattr(server, "run_server", inspect_store)
    server.main()
    assert seen == [tmp_path / "data" / "opencubex.db"]


def test_context_snapshot_shows_only_selected_repository_and_redacts_secrets(tmp_path):
    session = server.ChatSession("context", str(tmp_path), "now", "now")
    session.context_memory[str(tmp_path)] = [
        {"role": "user", "content": "Previous task; api_key=private-value"},
    ]
    task = build_task({"history": [], "user_text": "Fix parser", "repo_path": str(tmp_path)}, "bugfix_agent", "task:1")
    other = build_task({"history": [], "user_text": "Other task", "repo_path": None}, "conversation_agent", "task:2")
    session.record_execution(task.message())
    session.record_execution(other.message())
    session.busy = True
    snapshot = session.detail()["orchestrator_context"]
    assert snapshot["repo_path"] == str(tmp_path) and snapshot["is_processing"]
    assert snapshot["estimated_tokens"] > 0
    assert snapshot["compaction_budget"] == snapshot["context_window"] * 0.6
    assert snapshot["execution_messages"] == [task.message()]
    assert "private-value" not in json.dumps(snapshot)
    session.repo_path = None
    snapshot = session.detail()["orchestrator_context"]
    assert snapshot["execution_messages"] == [other.message()]
    assert "Previous task" not in json.dumps(snapshot)


def test_empty_session_context_has_an_explicit_empty_state():
    session = server.ChatSession("context", None, "now", "now")
    snapshot = session.detail()["orchestrator_context"]
    assert snapshot["messages"] == [] and snapshot["execution_messages"] == []
    assert snapshot["estimated_tokens"] == 0 and not snapshot["is_processing"]


@pytest.mark.parametrize("invalid", [
    {"Goal": "malformed draft"},
    dict.fromkeys(SECTIONS, []),
    dict.fromkeys(SECTIONS, " "),
    '{"Goal":"one","Goal":"two"}',
    "not JSON",
    dict.fromkeys(SECTIONS, "\ud800"),
])
def test_bad_compaction_uses_prior_evidence_without_replaying_the_draft(invalid):
    from agent_system.orchestrator.compaction import estimate_tokens, render_summary

    previous = dict.fromkeys(SECTIONS, "None recorded") | {"Constraints": "Read only"}
    state = {
        "history": [
            {"role": "summary", "content": json.dumps(previous)},
            {"role": "user", "content": "Kiểm tra lịch sử " * 120},
            {"role": "assistant", "content": "token=private-value Kết quả " * 100},
            {"role": "orchestrator", "content": "Unverified tool request"},
        ],
        "user_text": "Generate release notes from HEAD~1 to HEAD",
    }
    trace = TraceRecorder("format")
    llm = FakeLLM([invalid])
    policy = CompactionPolicy(context_window=400)
    prepared = prepare_history(state, llm, policy, trace)
    summary = prepared["context_summary"]
    assert tuple(summary) == SECTIONS and all(value.strip() for value in summary.values())
    assert summary["Constraints"] == "Read only"
    assert "Kiểm tra" in summary["Goal"]
    assert "Kết quả" in summary["Current state"]
    text = render_summary(summary)
    assert estimate_tokens(text) + estimate_tokens(state["user_text"]) <= policy.budget
    assert "private-value" not in text and "malformed draft" not in text and "Unverified tool" not in text
    assert state["user_text"] not in text and len(state["history"]) == 4
    assert prepared["compacted_count"] == 3 and prepared["history"] == []
    assert llm.call_count == 1
    assert [s["step"] for s in trace.steps][-2:] == ["context_compaction_fallback", "context_compacted"]


def test_bad_compaction_cannot_bypass_budget_or_swallow_provider_errors():
    state = {"history": [{"role": "user", "content": "context" * 200}], "user_text": "q" * 800}
    policy = CompactionPolicy(context_window=100)
    with pytest.raises(CompactionError, match="exceed the context budget"):
        prepare_history(state, FakeLLM([{}]), policy, TraceRecorder("budget"))
    with pytest.raises(LLMTimeoutError):
        prepare_history(state, FakeLLM([LLMTimeoutError("timeout")]), policy, TraceRecorder("timeout"))


@pytest.mark.parametrize("route", ["ci_agent", "release_notes_agent"])
def test_invalid_summary_does_not_block_ci_or_release_notes(monkeypatch, tmp_path, route):
    message = ("/ci FAILED examples/repro_calibration.py::test_valid_forward_step - assert 55.0 == 21"
               if route == "ci_agent" else "Viết release notes từ HEAD~1 đến HEAD")
    history = [{"role": "user", "content": "Previous task " * 200}]

    def specialist(agent, user_text, repo_path, llm, trace, *, history, task):
        assert task.user_message == message and agent == route
        return SpecialistOutcome("Release notes", IssueResult(status="completed", message="Release notes"))

    monkeypatch.setattr(graph, "run_specialist", specialist)
    outcome = run_chat_turn(
        ChatTurn(message, history, str(tmp_path)),
        llm=FakeLLM([{"Goal": []}, {"route": "release_notes"}]),
        compaction=CompactionPolicy(context_window=400),
    )
    assert outcome.route == route and outcome.result.status == "completed"
    assert any(s["step"] == "context_compaction_fallback" for s in outcome.trace)
    assert outcome.context_messages[0]["role"] == "summary"
    assert any(m["role"] == "user" and m["content"] == message for m in outcome.context_messages)


def test_format_issue_context_produces_clean_redacted_transcript():
    state = {
        "context_summary": dict.fromkeys(SECTIONS, "None recorded") | {"Goal": "Audit calculator.py"},
        "repo_conventions": {"test_command": "pytest -q"},
        "history": [
            {"role": "user", "content": "Find bugs in calculator.py (token=secret-value-123)"},
            {"role": "orchestrator", "content": '{"task_id": "t1"}'},
            {"role": "subagent_rag", "content": json.dumps({"agent": "rag_agent", "status": "completed", "reply": "Duplicate receipt reply"})},
            {"role": "assistant", "content": "Found a potential bug in calculate_total in calculator.py."},
            {"role": "user", "content": "Check user_service.py too"},
            {"role": "subagent_rag", "content": json.dumps({"agent": "rag_agent", "status": "completed", "reply": "Orphaned finding in create_user"})},
        ],
    }
    formatted = format_issue_context(state)
    assert "Goal: Audit calculator.py" in formatted
    assert "User: Find bugs in calculator.py" in formatted
    assert "Assistant: Found a potential bug in calculate_total in calculator.py." in formatted
    assert "Duplicate receipt reply" not in formatted
    assert "Orphaned finding in create_user" in formatted
    assert "secret-value-123" not in formatted
    assert '"test_command": "pytest -q"' in formatted
