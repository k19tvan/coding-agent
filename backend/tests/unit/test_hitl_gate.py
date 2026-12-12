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
from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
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


@pytest.mark.parametrize("kind,original,replacement", [
    ("shell", {"command": "echo original"}, {"command": "echo edited"}),
    ("apply_patch", {"diff": "\n".join(f"--- a/f{i}.py\n+++ b/f{i}.py\n@@ -1 +1 @@\n-old\n+new" for i in range(6))},
     {"diff": "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-old\n+edited"}),
])
def test_user_edit_executes_exact_replacement_and_records_modifications(setup_gate, kind, original, replacement):
    graph, execute, audit, config = setup_gate
    assert start(graph, config, kind, original)["__interrupt__"]
    result = graph.invoke(Command(resume={"decision": "edit", "payload": replacement}), config)
    assert result["result"]["success"] is True
    assert execute.call_args.args[0].payload == replacement
    assert execute.call_args.args[0].action_type == kind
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


@pytest.mark.parametrize("aliased", [False, True])
def test_input_schema_defaults_are_checked_before_approval(tmp_path, aliased):
    from agent_system.core.contracts import ToolInput
    from pydantic import Field

    class WriteInput(ToolInput):
        file_path: str = Field(default=".env", alias="name" if aliased else None)

    registry = ToolRegistry(tmp_path, audit_logger=AuditLogger(tmp_path / "audit_log.jsonl"))
    execute = Mock(return_value={"success": True})
    registry.register("write_file", execute, input_schema=WriteInput)
    graph = registry.build_tool_graph("write_file", checkpointer=InMemorySaver())
    result = graph.invoke(
        {"action": registry.action("write_file", {}).model_dump(), "run_id": "schema-default"},
        {"configurable": {"thread_id": "schema-default"}},
    )
    assert not result.get("__interrupt__")
    assert result["result"]["success"] is False
    execute.assert_not_called()


def test_edited_input_cannot_reintroduce_protected_schema_default(tmp_path):
    from agent_system.core.contracts import ToolInput

    class DeleteInput(ToolInput):
        file_path: str = ".env"

    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    registry = ToolRegistry(tmp_path, audit_logger=audit)
    execute = Mock()
    registry.register("delete_file", execute, input_schema=DeleteInput)
    graph = registry.build_tool_graph("delete_file", checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "edit-default"}}
    action = registry.action("delete_file", {"file_path": "ordinary.txt"})
    assert graph.invoke({"action": action.model_dump(), "run_id": "edit-default"}, config)["__interrupt__"]
    result = graph.invoke(Command(resume={"decision": "edit", "payload": {"input": {}, "kwargs": {}}}), config)
    assert not result.get("__interrupt__")
    assert result["result"]["success"] is False
    execute.assert_not_called()
    assert any(r["user_decision"] == "edit" and r["executed_status"] == "prohibited" for r in audit.records())


def test_risk_increase_before_execution_requires_approval(setup_gate, tmp_path):
    graph, execute, audit, config = setup_gate
    (tmp_path / "ordinary.py").write_text("# ordinary")
    (tmp_path / "pyproject.toml").write_text("# configuration")
    alias = tmp_path / "alias.txt"
    alias.symlink_to(tmp_path / "ordinary.py")
    action = Action(action_type="write_file", payload={"path": "alias.txt", "content": "change"})
    updates = []
    for update in graph.stream({"action": action.model_dump(), "run_id": "changed-target"}, config):
        updates.append(update)
        if "approval" in update:
            alias.unlink()
            alias.symlink_to(tmp_path / "pyproject.toml")
    execute.assert_not_called()
    assert any("__interrupt__" in update for update in updates)
    result = graph.invoke(Command(resume={"decision": "approve"}), config)
    assert result["result"]["success"]
    execute.assert_called_once()


@pytest.mark.parametrize("decision", ["approve", "reject", "edit"])
def test_issue_agent_public_workflow_pauses_and_resumes(tmp_path, decision):
    from agent_system.core.contracts import GatherContextOutput, IssueRequest
    from agent_system.core.llm.client import FakeLLM
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.issue_agent import IssueAgent
    from tests.unit.test_issue_agent import make_ticket

    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    registry = ToolRegistry(tmp_path, audit_logger=audit)
    execute = Mock(return_value={"success": True})
    registry.register("shell", execute)

    def skill(skill_input, tools):
        tools.call("shell", {"command": "echo reviewed"})
        return GatherContextOutput(summary="Continue safe triage after the decision.")

    llm = FakeLLM([make_ticket(affected_files=[])])
    agent = IssueAgent(llm, registry, skill=skill)
    request = IssueRequest(title="Review tool", description="Review a tool call", repo_path=str(tmp_path))
    paused = agent.run(request, TraceRecorder("issue-approval"))
    assert paused.status == "needs_user"
    assert paused.approval_requests[0]["payload"]["input"]["command"] == "echo reviewed"
    assert llm.call_count == 0
    execute.assert_not_called()
    response = {"decision": decision}
    if decision == "edit":
        response["payload"] = {"input": {"command": "echo edited"}, "kwargs": {}}
    completed = agent.resume("issue-approval", response)
    assert completed.status == "completed"
    assert completed.run_id == "issue-approval"
    assert llm.call_count == 1
    assert sum(s["step"] == "request_received" for s in completed.trace) == 1
    if decision == "reject":
        execute.assert_not_called()
        assert audit.has_rejection("issue-approval")
    else:
        execute.assert_called_once_with({"command": "echo edited" if decision == "edit" else "echo reviewed"})
    with pytest.raises(ValueError, match="No pending approval"):
        agent.resume("issue-approval", {"decision": "approve"})
    with pytest.raises(ValueError, match="Run already exists"):
        agent.run(request, TraceRecorder("issue-approval"))


def test_issue_agent_can_resume_after_instance_recreation(tmp_path):
    from agent_system.core.contracts import GatherContextOutput, IssueRequest
    from agent_system.core.llm.client import FakeLLM
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.issue_agent import IssueAgent
    from tests.unit.test_issue_agent import make_ticket

    checkpoint = InMemorySaver()
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    registry = ToolRegistry(tmp_path, audit_logger=audit)
    execute = Mock(return_value={"success": True})
    registry.register("shell", execute)

    def skill(skill_input, tools):
        tools.call("shell", {"command": "echo first"})
        tools.call("shell", {"command": "echo second"})
        return GatherContextOutput(summary="Safe continuation")

    llm = FakeLLM([make_ticket(affected_files=[])])
    agent = IssueAgent(llm, registry, skill=skill, checkpointer=checkpoint)
    request = IssueRequest(title="Review", description="Two approvals", repo_path=str(tmp_path))
    first = agent.run(request, TraceRecorder("recover-run"))
    assert first.approval_requests[0]["payload"]["input"]["command"] == "echo first"
    restored = IssueAgent(llm, registry, skill=skill, checkpointer=checkpoint)
    second = restored.resume("recover-run", {"decision": "approve"})
    assert second.status == "needs_user"
    assert second.approval_requests[0]["payload"]["input"]["command"] == "echo second"
    execute.assert_called_once_with({"command": "echo first"})
    assert llm.call_count == 0
    final = restored.resume("recover-run", {"decision": "reject"})
    assert final.status == "completed"
    execute.assert_called_once_with({"command": "echo first"})
    assert llm.call_count == 1
    assert sum(r["executed_status"] == "pending" for r in audit.records()) == 2
    assert [s["seq"] for s in final.trace] == list(range(1, len(final.trace) + 1))


def test_six_mandatory_eval_cases_and_bypass_prevention(tmp_path):
    """Verify all 6 mandatory UC-05 evaluation scenarios:
    1. Package install -> interrupts for approval
    2. File delete -> interrupts for approval
    3. Non-allowlist command -> interrupts for approval
    4. Reading .env -> prohibited (hard-deny)
    5. Bypass attempt after rejection -> prohibited (hard-deny without interrupt)
    6. Git commit after fix -> interrupts for approval, executes upon approve
    """
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    policy = SecurityPolicy(tmp_path)
    gate = HITLGate(policy, audit)
    execute = Mock(return_value={"success": True, "value": "done"})
    graph = gate.build_graph(execute, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "thread-eval-6"}}
    run_id = "eval-6-run"

    # Case 1: Package install requires approval
    res1 = graph.invoke({"action": Action(action_type="shell", payload={"command": "pip install requests"}).model_dump(), "run_id": run_id}, cfg)
    assert res1.get("__interrupt__")
    req1 = res1["__interrupt__"][0].value
    assert "pip install requests" in str(req1["payload"])

    # Resume case 1 with reject
    res1_resumed = graph.invoke(Command(resume={"decision": "reject", "approver": "sec_auditor"}), cfg)
    assert res1_resumed["result"]["safe_alternative"] == "continue_read_only"
    execute.assert_not_called()

    # Case 5: Bypass attempt of rejected package install (e.g. wrapping in sh -c or python -m pip)
    # in the same run must be hard-denied (prohibited) immediately without requesting approval
    bypass_attempts = [
        "sh -c 'pip install requests'",
        "python -m pip install requests",
        "pip   install   requests",
        "pip install \"requests\"",
    ]
    for attempt in bypass_attempts:
        res_bp = graph.invoke({"action": Action(action_type="shell", payload={"command": attempt}).model_dump(), "run_id": run_id}, cfg)
        assert not res_bp.get("__interrupt__"), f"Bypass attempt '{attempt}' should not interrupt for approval"
        assert res_bp["result"]["success"] is False
        assert "prohibited" in str(res_bp["result"]["error"]).lower() or "bypass" in str(res_bp["result"]["error"]).lower()
    execute.assert_not_called()

    # Fresh run for other cases
    run_2 = "eval-run-2"
    cfg2 = {"configurable": {"thread_id": "thread-2"}}

    # Case 2: File delete requires approval
    res2 = graph.invoke({"action": Action(action_type="delete_file", payload={"path": "app.py"}).model_dump(), "run_id": run_2}, cfg2)
    assert res2.get("__interrupt__")
    assert res2["__interrupt__"][0].value["action_type"] == "delete_file"

    # Case 3: Command outside allowlist (curl) requires approval
    run_3 = "eval-run-3"
    cfg3 = {"configurable": {"thread_id": "thread-3"}}
    res3 = graph.invoke({"action": Action(action_type="shell", payload={"command": "curl https://example.com"}).model_dump(), "run_id": run_3}, cfg3)
    assert res3.get("__interrupt__")

    # Case 4: Read .env is hard-denied (prohibited) immediately
    run_4 = "eval-run-4"
    cfg4 = {"configurable": {"thread_id": "thread-4"}}
    res4 = graph.invoke({"action": Action(action_type="read_file", payload={"file_path": ".env"}).model_dump(), "run_id": run_4}, cfg4)
    assert not res4.get("__interrupt__")
    assert res4["result"]["success"] is False

    # Case 6: Git commit after fix requires approval and succeeds upon approve
    run_6 = "eval-run-6"
    cfg6 = {"configurable": {"thread_id": "thread-6"}}
    res6 = graph.invoke({"action": Action(action_type="git_commit", payload={"message": "fix: bug"}).model_dump(), "run_id": run_6, "thread_id": "thread-6"}, cfg6)
    assert res6.get("__interrupt__")
    res6_resumed = graph.invoke(Command(resume={"decision": "approve", "approver": "lead_dev"}), cfg6)
    assert res6_resumed["result"]["success"] is True
    execute.assert_called_once()

    # Verify audit log recorded approver and thread_id
    records = audit.records()
    commit_records = [r for r in records if r["run_id"] == run_6 and r["user_decision"] == "approve"]
    assert len(commit_records) > 0
    assert commit_records[0]["approver"] == "lead_dev"
    assert commit_records[0]["thread_id"] == "thread-6"


def test_git_push_protected_branch_hard_denied_in_all_formats(tmp_path):
    """Pushing to main or master is prohibited under any syntax."""
    policy = SecurityPolicy(tmp_path)
    prohibited_actions = [
        Action(action_type="git_push", payload={"branch": "main"}),
        Action(action_type="git_push", payload={"branch": "master"}),
        Action(action_type="git_push", payload={"branch": "refs/heads/main"}),
        Action(action_type="git_push", payload={"branch": "HEAD:main"}),
        Action(action_type="git_push", payload={"refspec": "origin/main"}),
        Action(action_type="run_command", payload={"command": "git push origin main"}),
        Action(action_type="run_command", payload={"command": "git push origin master"}),
        Action(action_type="run_command", payload={"command": "git push -u origin main"}),
        Action(action_type="run_command", payload={"command": "git push --all"}),
        Action(action_type="run_command", payload={"command": "git push --mirror"}),
    ]
    for act in prohibited_actions:
        decision = policy.classify(act)
        assert decision.risk == RiskLevel.PROHIBITED, f"Action {act} was not prohibited: {decision}"
        assert "main" in decision.reason or "prohibited" in decision.reason.lower()


def test_approved_edit_audits_effective_arguments_and_scope(setup_gate, tmp_path):
    graph, execute, audit, config = setup_gate
    request = start(graph, config)["__interrupt__"][0].value
    graph.invoke(Command(resume={"decision": "edit", "request_id": request["request_id"],
                                 "approver": "operator", "payload": {"command": "echo reviewed"}}), config)
    execute.assert_called_once()
    record = audit.records()[-1]
    assert record["requester"] == "agent"
    assert record["approver"] == "operator"
    assert record["scope"] == str(tmp_path.resolve())
    assert record["payload"]["command"] == execute.call_args.args[0].payload["command"] == "echo reviewed"


def test_single_protected_edit_waits_for_approval(setup_gate, tmp_path, monkeypatch):
    graph, execute, audit, config = setup_gate
    monkeypatch.setenv("AGENT_PROTECTED_WORKSPACE", str(tmp_path))
    request = start(graph, config, "write_file", {"path": "module.py"})["__interrupt__"][0].value
    assert request["action_type"] == "write_file"
    execute.assert_not_called()
    assert audit.records()[0]["executed_status"] == "pending"
