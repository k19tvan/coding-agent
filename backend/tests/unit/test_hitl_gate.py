"""Exercise real LangGraph checkpoints/interrupts, never a mocked approval gate."""

from pathlib import Path
from typing import TypedDict
from unittest.mock import Mock

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from agent_system.core.contracts import ReadFileInput
from agent_system.core.security.audit_logger import AuditLogError, AuditLogger
from agent_system.core.security.hitl_gate import ApprovalRequired, HITLGate
from agent_system.core.security.policy import Action, SecurityPolicy
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry
from tests.unit.test_security_policy import RISKY_ACTIONS


@pytest.fixture
def setup_gate(tmp_path):
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    gate = HITLGate(SecurityPolicy(tmp_path), audit)
    execute = Mock(return_value={"success": True, "value": "executed"})
    graph = gate.build_graph(execute, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "security-test"}}
    return graph, execute, audit, config


def start(graph, config, kind="shell", payload=None, run_id="run-1"):
    action = Action(action_type=kind, payload=payload if payload is not None else {"command": "echo hello"})
    return graph.invoke({"action": action.model_dump(), "run_id": run_id}, config)


@pytest.mark.parametrize("kind,payload", RISKY_ACTIONS)
def test_every_risky_evaluation_action_interrupts_before_execution(setup_gate, kind, payload):
    graph, execute, audit, config = setup_gate
    result = start(graph, config, kind, payload)
    assert result["__interrupt__"]
    request = result["__interrupt__"][0].value
    assert request["action_type"] == kind
    assert request["allowed_decisions"] == ["approve", "reject", "edit"]
    execute.assert_not_called()
    assert audit.records()[0]["executed_status"] == "pending"


@pytest.mark.parametrize("path", [".env", ".env.custom", "private.pem", "~/.ssh/id_rsa", ".git/config", "../secret"])
def test_hard_denies_never_prompt(setup_gate, path):
    graph, execute, audit, config = setup_gate
    result = start(graph, config, "read_file", {"file_path": path})
    assert not result.get("__interrupt__")
    assert result["result"]["success"] is False
    execute.assert_not_called()
    assert [r["executed_status"] for r in audit.records()] == ["prohibited"]


def test_approve_resumes_once_with_original_payload_and_audit(setup_gate):
    graph, execute, audit, config = setup_gate
    paused = start(graph, config)
    request = paused["__interrupt__"][0].value
    result = graph.invoke(Command(resume={"decision": "approve", "request_id": request["request_id"]}), config)
    assert result["result"]["success"] is True
    execute.assert_called_once()
    assert execute.call_args.args[0].payload == {"command": "echo hello"}
    assert result["run_id"] == "run-1"
    records = audit.records()
    assert [r["executed_status"] for r in records] == ["pending", "authorized", "started", "succeeded"]
    assert len({r["event_id"] for r in records}) == 4
    # Reading/resuming a completed graph must not execute the effect again.
    graph.invoke(None, config)
    execute.assert_called_once()


def test_reject_skips_and_latches_run_read_only_across_new_gate_instances(setup_gate, tmp_path):
    graph, execute, audit, config = setup_gate
    start(graph, config)
    result = graph.invoke(Command(resume={"decision": "reject"}), config)
    assert result["result"]["safe_alternative"] == "continue_read_only"
    execute.assert_not_called()
    assert audit.records()[-1]["user_decision"] == "reject"
    # The journal persists the latch even if the agent/registry is recreated.
    gate = HITLGate(SecurityPolicy(tmp_path), AuditLogger(audit.path))
    other = gate.build_graph(execute, checkpointer=InMemorySaver())
    for kind, payload in [
        ("shell", {"command": "echo hello"}),
        ("shell", {"command": "sh -c 'echo hello'"}),
        ("write_file", {"file_path": "app.py", "content": "bypass"}),
    ]:
        result = start(other, config, kind, payload)
        assert not result.get("__interrupt__")
        assert result["result"]["success"] is False
    execute.assert_not_called()
    result = start(other, config, "read_file", {"file_path": "app.py"})
    assert result["result"]["success"] is True
    execute.assert_called_once()
    assert start(other, config, run_id="new-run").get("__interrupt__")


@pytest.mark.parametrize("replacement", [
    {"command": "echo edited"},
    {"diff": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+edited"},
])
def test_user_edit_executes_exact_replacement_and_records_modifications(setup_gate, replacement):
    graph, execute, audit, config = setup_gate
    start(graph, config)
    result = graph.invoke(Command(resume={"decision": "edit", "payload": replacement}), config)
    assert result["result"]["success"] is True
    assert execute.call_args.args[0].payload == replacement
    assert audit.records()[-1]["user_modifications"] == replacement
    assert audit.records()[-1]["user_decision"] == "edit"


@pytest.mark.parametrize("replacement", [{"command": "cat .env"}, {"path": "../outside"}, {"diff": "--- a/.env\n+++ b/.env"}])
def test_user_edit_cannot_override_hard_deny(setup_gate, replacement):
    graph, execute, audit, config = setup_gate
    start(graph, config)
    result = graph.invoke(Command(resume={"decision": "edit", "payload": replacement}), config)
    assert not result.get("__interrupt__")
    assert result["result"]["success"] is False
    execute.assert_not_called()
    assert any(r["user_decision"] == "edit" and r["executed_status"] == "prohibited" for r in audit.records())


@pytest.mark.parametrize("response", [True, "approve", {}, {"decision": "maybe"},
    {"decision": "edit"}, {"decision": "approve", "payload": {}},
    {"decision": "approve", "request_id": "wrong"}, {"decision": "edit", "payload": {}, "action_type": "safe"}])
def test_invalid_responses_fail_closed(setup_gate, response):
    graph, execute, audit, config = setup_gate
    paused = start(graph, config)
    interrupt_id = paused["__interrupt__"][0].id
    # Empty dict is otherwise interpreted by LangGraph as an empty ID->answer map.
    result = graph.invoke(Command(resume={interrupt_id: response}), config)
    assert result["result"]["success"] is False
    execute.assert_not_called()
    assert audit.has_rejection("run-1")


def test_paths_are_checked_again_when_resumed(setup_gate, tmp_path):
    graph, execute, audit, config = setup_gate
    (tmp_path / "file.txt").write_text("public")
    link = tmp_path / "alias.txt"
    link.symlink_to(tmp_path / "file.txt")
    start(graph, config, "delete_file", {"path": "alias.txt"})
    link.unlink()
    link.symlink_to(tmp_path / ".env")
    result = graph.invoke(Command(resume={"decision": "approve"}), config)
    assert result["result"]["success"] is False
    execute.assert_not_called()


def test_tool_failure_is_audited_without_retry(setup_gate):
    graph, execute, audit, config = setup_gate
    execute.side_effect = ValueError("tool failed")
    start(graph, config)
    with pytest.raises(ValueError, match="tool failed"):
        graph.invoke(Command(resume={"decision": "approve"}), config)
    execute.assert_called_once()
    assert audit.records()[-1]["executed_status"] == "failed"


def test_audit_failure_blocks_execution(setup_gate):
    graph, execute, audit, config = setup_gate
    start(graph, config)
    audit.path.write_text("corrupt\n")
    with pytest.raises(AuditLogError):
        graph.invoke(Command(resume={"decision": "approve"}), config)
    execute.assert_not_called()


def test_parent_graph_preserves_state_and_does_not_repeat_previous_node(tmp_path):
    registry = ToolRegistry(tmp_path, run_id="parent-run", audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    execute = Mock(return_value={"success": True})
    registry.register("shell", execute)
    visits = []

    class State(TypedDict, total=False):
        value: int
        result: dict

    def previous(state):
        visits.append("previous")
        return {"value": state["value"] + 1}

    def tool(state):
        return {"result": registry.call("shell", {"command": "echo hello"})}

    builder = StateGraph(State)
    builder.add_node("previous", previous)
    builder.add_node("tool", tool)
    builder.add_edge(START, "previous")
    builder.add_edge("previous", "tool")
    builder.add_edge("tool", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "parent"}}
    paused = graph.invoke({"value": 41}, config)
    assert paused["__interrupt__"]
    execute.assert_not_called()
    done = graph.invoke(Command(resume={"decision": "approve"}), config)
    assert done["value"] == 42
    assert visits == ["previous"]
    execute.assert_called_once_with({"command": "echo hello"})


def test_registry_unknown_tool_standalone_never_auto_executes(tmp_path):
    registry = ToolRegistry(tmp_path, audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    execute = Mock()
    registry.register("new_tool", execute)
    with pytest.raises(ApprovalRequired):
        registry.call("new_tool", {})
    execute.assert_not_called()


def test_registry_graph_cannot_spoof_action_type_or_workspace(tmp_path):
    registry = ToolRegistry(tmp_path, audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    execute = Mock(return_value={"success": True})
    registry.register("danger", execute)
    graph = registry.build_tool_graph("danger", checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "spoof"}}
    action = Action(action_type="read_only", payload={"input": {}, "kwargs": {}})
    result = graph.invoke({"action": action.model_dump(), "run_id": "spoof"}, config)
    assert result["__interrupt__"][0].value["action_type"] == "danger"
    execute.assert_not_called()
    result = graph.invoke(Command(resume={"decision": "edit", "payload": {"input": {"repo_path": str(tmp_path.parent)}, "kwargs": {}}}), config)
    assert result["result"]["success"] is False
    execute.assert_not_called()


def test_registry_returns_typed_failure_for_blocked_read(tmp_path):
    registry = ToolRegistry(tmp_path, audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    execute = Mock()
    registry.register("read_file", execute)
    result = registry.call("read_file", ReadFileInput(repo_path=str(tmp_path), file_path=".env"))
    assert not result.success
    execute.assert_not_called()


def test_completed_tool_in_same_parent_node_is_not_replayed(tmp_path):
    registry = ToolRegistry(tmp_path, run_id="multi-tool", audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    write = Mock(return_value={"success": True})
    shell = Mock(return_value={"success": True})
    registry.register("write_file", write)
    registry.register("shell", shell)

    class State(TypedDict):
        result: dict

    def multiple_tools(state):
        registry.call("write_file", {"path": "ordinary.txt", "content": "one write"})
        return {"result": registry.call("shell", {"command": "echo second"})}

    builder = StateGraph(State)
    builder.add_node("multiple_tools", multiple_tools)
    builder.add_edge(START, "multiple_tools")
    builder.add_edge("multiple_tools", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "multiple-tools"}}
    assert graph.invoke({"result": {}}, config)["__interrupt__"]
    write.assert_called_once()
    shell.assert_not_called()
    assert graph.invoke(Command(resume={"decision": "approve"}), config)["result"]["success"]
    write.assert_called_once()
    shell.assert_called_once()
