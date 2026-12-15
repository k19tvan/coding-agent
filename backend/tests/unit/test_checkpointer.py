"""Verify SQLite checkpoints across graph instances and process restarts."""

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from unittest.mock import Mock

import pytest

from agent_system.core.contracts import GatherContextOutput, IssueRequest
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.interfaces.adapter import InvalidInputError, call_resume_run
from agent_system.interfaces.cli import run_cli
from agent_system.orchestrator import graph as orchestrator_graph
from agent_system.orchestrator.checkpointer import open_checkpointer, thread_config
from agent_system.orchestrator.graph import build_orchestrator
from agent_system.orchestrator.offline import OfflineAssistantLLM
from agent_system.orchestrator.process import ChatTurn, process_issue, run_chat_turn
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry


def test_chat_checkpoints_every_node_and_isolates_threads(tmp_path):
    path = tmp_path / "checkpoints.db"
    outcome = run_chat_turn(
        ChatTurn("hello", [], None), thread_id="chat-a", checkpoint_path=path, llm=OfflineAssistantLLM()
    )
    assert outcome.route == "conversation_agent"
    with open_checkpointer(path) as saver:
        graph = build_orchestrator(saver)
        snapshots = list(graph.get_state_history(thread_config("chat-a")))
        assert [snapshot.next for snapshot in snapshots] == [
            (), ("record_execution",), ("conversation_agent",), ("dispatch_subagent",),
            ("decide_route",), ("prepare_context",), ("__start__",)
        ]
        assert not graph.get_state(thread_config("chat-b")).values

    reopened = run_chat_turn(thread_id="chat-a", checkpoint_path=path)
    assert reopened == outcome


def test_restart_resumes_inside_triage_without_repeating_completed_nodes(tmp_path):
    path = tmp_path / "checkpoints.db"
    backend = Path(__file__).resolve().parents[2]
    env = {**os.environ, "PYTHONPATH": str(backend / "src")}
    begin = dedent("""
        import os
        import sys
        from agent_system.core.contracts import IssueRequest
        from agent_system.orchestrator.offline import OfflineAssistantLLM
        from agent_system.orchestrator.process import process_issue

        class StopAtGenerate(OfflineAssistantLLM):
            def complete(self, *args, **kwargs):
                os._exit(73)

        process_issue(
            IssueRequest(title="Add export", description="Implement a JSON export command", repo_path=sys.argv[2]),
            thread_id="issue-23", checkpoint_path=sys.argv[1], llm=StopAtGenerate(),
        )
    """)
    interrupted = subprocess.run(
        [sys.executable, "-c", begin, str(path), str(tmp_path)],
        env=env, capture_output=True, text=True, timeout=30,
    )
    assert interrupted.returncode == 73, interrupted.stderr

    with open_checkpointer(path) as saver:
        snapshot = build_orchestrator(saver).get_state(thread_config("issue-23"))
        assert snapshot.next == ("issue_agent",)
        child = next(entry for entry in saver.list(None) if entry.config["configurable"]["checkpoint_ns"])
        assert "branch:to:generate" in child.checkpoint["channel_values"]

    resume = dedent("""
        import sys
        from agent_system.orchestrator.offline import OfflineAssistantLLM
        from agent_system.orchestrator.process import process_issue
        from agent_system.subagents.issue_agent import IssueAgent

        def already_done(*args, **kwargs):
            raise AssertionError("A completed node ran again")

        IssueAgent._gather_context = already_done
        result = process_issue(thread_id="issue-23", checkpoint_path=sys.argv[1], llm=OfflineAssistantLLM())
        assert result.status == "completed", result.message
        steps = [entry["step"] for entry in result.trace]
        assert steps.count("request_received") == steps.count("skill_start") == steps.count("llm_request") == 1
    """)
    resumed = subprocess.run(
        [sys.executable, "-c", resume, str(path)], env=env, capture_output=True, text=True, timeout=30
    )
    assert resumed.returncode == 0, resumed.stderr


def test_issue_clarification_resumes_saved_interrupt(tmp_path):
    path = tmp_path / "checkpoints.db"
    first = run_chat_turn(
        ChatTurn("Something is broken", [], str(tmp_path)),
        thread_id="clarification", checkpoint_path=path, llm=OfflineAssistantLLM(),
    )
    assert first.pending is not None
    with open_checkpointer(path) as saver:
        snapshot = build_orchestrator(saver).get_state(thread_config("clarification"))
        assert snapshot.next == ("clarify_issue",)
        assert snapshot.interrupts[0].value["kind"] == "issue_clarification"
    assert run_chat_turn(thread_id="clarification", checkpoint_path=path) == first

    resumed = run_chat_turn(
        ChatTurn("The command crashes when saving a new issue", [], str(tmp_path)),
        thread_id="clarification", checkpoint_path=path, llm=OfflineAssistantLLM(),
    )
    assert resumed.run_id == first.run_id
    assert resumed.pending is None
    assert resumed.result.status == "completed"
    with open_checkpointer(path) as saver:
        saved = build_orchestrator(saver).get_state(thread_config("clarification"))
        assert not saved.next
        assert saved.values["request"].clarified_text == "The command crashes when saving a new issue"


def test_cli_resumes_saved_issue(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    args = ["-t", "Add export", "-d", "Implement a JSON export command", "-r", str(tmp_path), "--json"]
    assert run_cli([*args, "--thread-id", "cli-issue"]) == 0
    first = capsys.readouterr().out

    assert run_cli(["--resume", "cli-issue", "--json"]) == 0
    assert capsys.readouterr().out == first


def test_tool_approval_resumes_from_orchestrator_sqlite_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    registry = ToolRegistry(audit_logger=AuditLogger(tmp_path / "audit.jsonl"))
    execute = Mock(return_value={"success": True})
    registry.register("shell", execute)

    def gather_with_approval(skill_input, traced_registry):
        traced_registry.call("shell", {"command": "echo demo"})
        return GatherContextOutput(summary="Repository checked")

    create_agent = orchestrator_graph.create_issue_agent

    def create_test_agent(llm, _registry, **kwargs):
        return create_agent(llm, registry, skill=gather_with_approval, **kwargs)

    monkeypatch.setattr(orchestrator_graph, "create_issue_agent", create_test_agent)
    paused = process_issue(
        IssueRequest(title="Add export", description="Implement a JSON export command", repo_path=str(tmp_path)),
        thread_id="approval-thread", llm=OfflineAssistantLLM(),
    )
    assert paused.status == "needs_user"
    assert len(paused.approval_requests) == 1
    execute.assert_not_called()
    assert process_issue(thread_id="approval-thread") == paused

    with pytest.raises(InvalidInputError, match="does not match"):
        call_resume_run(
            paused.run_id, {"decision": "approve", "request_id": "wrong"}, thread_id="approval-thread",
        )
    execute.assert_not_called()
    result, _ = call_resume_run(
        paused.run_id,
        {"decision": "approve", "request_id": paused.approval_requests[0]["request_id"]},
        thread_id="approval-thread",
    )
    assert result["status"] == "completed"
    assert process_issue(thread_id="approval-thread").status == "completed"
    execute.assert_called_once_with({"command": "echo demo"})
