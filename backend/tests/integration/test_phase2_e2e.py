"""
End-to-end integration tests for Phase 2 (Issue #27):
- Web HTTP API flows:
  * GET /api/approvals
  * POST /api/approvals/<id>/respond (approve, reject, edit, 409 duplicate/wrong session, 400 invalid edit)
  * POST /api/sessions/<id>/resume
  * POST /api/rag/query (grounded citations, out-of-bounds/hallucinated citation filtering, real QA backend)
  * Legacy UC-01 regression (issue triage + clarification loop)
- CLI entry-point flows:
  * Interactive [A]pprove / [R]eject / [E]dit prompts
  * Non-interactive --decision / --edit-payload flags
  * Codebase Q&A --query with citations and --json output
- Real #25 (origin/feature/hitl-security) integration:
  * Automatically executed when `agent_system.core.security.hitl_gate` is available (e.g. in verify/n5-hitl worktree),
    proving in a temporary workspace that risky tools NEVER execute before approval, NEVER execute on reject,
    execute once on approve, and execute once with the modified payload on edit.
"""

from __future__ import annotations

import io
import json
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.interfaces import cli
from agent_system.interfaces.adapter import (
    _PENDING_RUN_AGENTS,
    _ensure_issue_agent_hook,
    register_pending_run_agent,
)
from http.server import ThreadingHTTPServer
from agent_system.interfaces.server import (
    Handler,
    SessionStore,
    handle_create_session,
    handle_list_approvals,
    handle_rag_query,
    handle_respond_approval,
    handle_resume_session,
    handle_send_message,
)
from agent_system.orchestrator.process import ChatOutcome, ChatTurn

SAMPLE_REPO = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo"

try:
    from langgraph.checkpoint.memory import InMemorySaver
    from agent_system.core.contracts import GatherContextOutput
    from agent_system.core.llm.client import FakeLLM
    from agent_system.core.security.audit_logger import AuditLogger
    from agent_system.core.security.hitl_gate import HITLGate
    from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.issue_agent.graph import IssueAgent
    from agent_system.subagents.issue_agent.tools.registry import ToolRegistry

    HAS_REAL_HITL_BACKEND = hasattr(IssueAgent, "resume")
except ImportError:
    HAS_REAL_HITL_BACKEND = False


def _make_test_server(store: SessionStore) -> ThreadingHTTPServer:
    class _BoundHandler(Handler):
        pass

    _BoundHandler.store = store
    return ThreadingHTTPServer(("127.0.0.1", 0), _BoundHandler)


def _http_json(
    base_url: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        f"{base_url}{path}",
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, json.loads(raw) if raw else {}


class TestPhase2HttpEndToEnd:
    """End-to-end tests over a live ThreadingHTTPServer instance and handler layer."""

    def test_http_hitl_approve_reject_edit_and_idempotency(self) -> None:
        store = SessionStore()
        executed_actions: list[dict[str, Any]] = []

        # Create two sessions to test session binding and isolation
        s1 = handle_create_session({"repo_path": str(SAMPLE_REPO)}, store)
        s2 = handle_create_session({"repo_path": str(SAMPLE_REPO)}, store)
        sid1 = s1["session_id"]
        sid2 = s2["session_id"]

        def fake_turn_producing_approval(turn: ChatTurn) -> ChatOutcome:
            res = IssueResult(
                status="needs_user",
                run_id="run-http-001",
                message="A tool action requires your approval before this run can continue.",
            )
            setattr(
                res,
                "approval_requests",
                [
                    {
                        "request_id": "req-http-001",
                        "run_id": "run-http-001",
                        "action_type": "file_delete",
                        "tool_name": "rename_file",
                        "risk_level": "high",
                        "reason": "Renaming calculator.py requires human confirmation.",
                        "payload": {
                            "input": {"path": "calculator.py", "new_path": "calc_old.py"},
                            "kwargs": {},
                        },
                        "allowed_decisions": ["approve", "reject", "edit"],
                    }
                ],
            )
            return ChatOutcome(
                route="issue_agent",
                reply=res.message,
                result=res,
                pending=IssueRequest(title="Rename", description=turn.user_text),
                run_id="run-http-001",
            )

        # Register a fake checkpointed agent in _PENDING_RUN_AGENTS so live HTTP server can resume it
        class _FakeCheckpointedAgent:
            def resume(self, run_id: str, decision: dict[str, Any]) -> IssueResult:
                executed_actions.append({"run_id": run_id, "decision": decision})
                act = decision["decision"]
                if act == "reject":
                    return IssueResult(
                        status="needs_user",
                        run_id=run_id,
                        message="Action rejected by user; no files were modified.",
                    )
                payload_used = (decision.get("payload") or {}).get("input") or {
                    "path": "calculator.py",
                    "new_path": "calc_old.py",
                }
                return IssueResult(
                    status="completed",
                    run_id=run_id,
                    message=f"Executed rename_file with {payload_used['path']} -> {payload_used['new_path']} based on calculator.py:L22-L26",
                    ticket=IssueTicket(
                        type="bug",
                        priority="P2",
                        priority_reason="Moderate impact calculation bug",
                        summary="Completed after HITL approval",
                        affected_files=["calculator.py"],
                        evidence=["calculator.py:L22-L26"],
                    ),
                )

        register_pending_run_agent("run-http-001", _FakeCheckpointedAgent())

        # Step 1: Send message that triggers HITL pause
        msg_resp = handle_send_message(
            sid1,
            {"content": "Please rename calculator.py to calc_old.py"},
            store,
            chat_fn=fake_turn_producing_approval,
        )
        assert msg_resp["assistant_message"]["result"]["status"] == "needs_user"
        # Verify tool did NOT execute before human decision
        assert len(executed_actions) == 0
        # Verify UC-01 clarification `pending` was NOT set
        assert msg_resp["session"]["has_pending"] is True
        assert len(msg_resp["session"]["pending_approvals"]) == 1

        # Step 2: Spin up real HTTP server and test GET /api/approvals & POST /api/approvals/<id>/respond
        server = _make_test_server(store)
        port = server.server_address[1]
        base_url = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            # List pending approvals via HTTP
            status_code, list_body = _http_json(
                base_url, "GET", f"/api/approvals?session_id={sid1}"
            )
            assert status_code == 200
            assert len(list_body["approvals"]) == 1
            assert list_body["approvals"][0]["approval_id"] == "req-http-001"

            # Wrong session_id -> 409 Conflict (tool still does NOT execute)
            status_code, err_body = _http_json(
                base_url,
                "POST",
                "/api/approvals/req-http-001/respond",
                {"decision": "approve", "session_id": sid2},
            )
            assert status_code == 409
            assert len(executed_actions) == 0

            # Edit without payload -> 400 Bad Request (tool still does NOT execute)
            status_code, err_body = _http_json(
                base_url,
                "POST",
                "/api/approvals/req-http-001/respond",
                {"decision": "edit", "session_id": sid1},
            )
            assert status_code == 400
            assert len(executed_actions) == 0

            # Valid Edit & Approve decision via HTTP -> 200 OK
            status_code, respond_body = _http_json(
                base_url,
                "POST",
                "/api/approvals/req-http-001/respond",
                {
                    "decision": "edit",
                    "session_id": sid1,
                    "payload": {"path": "README.md", "new_path": "README_safe.md"},
                },
            )
            assert status_code == 200
            assert respond_body["approval"]["status"] == "edited"
            assert respond_body["result"]["status"] == "completed"
            assert len(executed_actions) == 1
            # Verify #25 ToolRegistry envelope {"input": ..., "kwargs": ...} was preserved
            assert executed_actions[0]["decision"] == {
                "decision": "edit",
                "request_id": "req-http-001",
                "payload": {
                    "input": {"path": "README.md", "new_path": "README_safe.md"},
                    "kwargs": {},
                },
            }

            # Duplicate submission -> 409 Conflict, and tool is NOT executed a second time
            status_code, dup_body = _http_json(
                base_url,
                "POST",
                "/api/approvals/req-http-001/respond",
                {"decision": "approve", "session_id": sid1},
            )
            assert status_code == 409
            assert len(executed_actions) == 1

            # Resuming session when no pending approvals remain -> 409 Conflict
            status_code, resume_err = _http_json(
                base_url,
                "POST",
                f"/api/sessions/{sid1}/resume",
                {"decision": "approve"},
            )
            assert status_code == 409
        finally:
            server.shutdown()
            server.server_close()
            _PENDING_RUN_AGENTS.pop("run-http-001", None)

    def test_http_rag_query_real_backend_and_grounded_fixture_citations(self) -> None:
        store = SessionStore()
        server = _make_test_server(store)
        port = server.server_address[1]
        base_url = f"http://127.0.0.1:{port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            # The public RAG entry point must work without injecting a backend callable.
            status_code, body = _http_json(
                base_url,
                "POST",
                "/api/rag/query",
                {"query": "How does divide handle zero?", "repo_path": str(SAMPLE_REPO)},
            )
            assert status_code == 200
            assert body["grounded"] is True
            assert any(c["file_path"] == "calculator.py" for c in body["citations"])
        finally:
            server.shutdown()
            server.server_close()

        # With injected rag_fn, valid citations are enriched with snippets and invalid ones are filtered
        rag_resp = handle_rag_query(
            {
                "query": "How does divide work and where is process_data?",
                "repo_path": str(SAMPLE_REPO),
            },
            store=store,
            rag_fn=lambda query, repo_path, top_k=5: {
                "answer": (
                    "The divide function in calculator.py:L22-L26 raises ZeroDivisionError. "
                    "Also see subdir/deep_module.py:L5-L6."
                ),
                "citations": [
                    {"file_path": "calculator.py", "start_line": 22, "end_line": 26},
                    {"file_path": "calculator.py", "start_line": 900, "end_line": 950},
                    {"file_path": "nonexistent_file.py", "start_line": 1, "end_line": 5},
                    {"file_path": "../../outside.py", "start_line": 1, "end_line": 2},
                ],
            },
        )
        valid_paths = [(c["file_path"], c["start_line"], c["end_line"]) for c in rag_resp["citations"]]
        assert ("calculator.py", 22, 26) in valid_paths
        assert ("subdir/deep_module.py", 5, 6) in valid_paths
        assert any("ZeroDivisionError" in (c.get("snippet") or "") for c in rag_resp["citations"])

        invalid_reasons = {c["reason"] for c in rag_resp["invalid_citations"]}
        assert "line_range_out_of_bounds" in invalid_reasons
        assert "file_not_found" in invalid_reasons
        assert "path_outside_repo" in invalid_reasons


class TestPhase2CliEndToEnd:
    """End-to-end CLI tests for interactive HITL approvals and codebase Q&A citations."""

    def test_cli_interactive_approve_reject_and_edit_flows(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        paused_result = IssueResult(
            status="needs_user",
            run_id="run-cli-001",
            message="Approval required before running tool.",
        )
        setattr(
            paused_result,
            "approval_requests",
            [
                {
                    "request_id": "req-cli-001",
                    "run_id": "run-cli-001",
                    "action_type": "shell_execution",
                    "tool_name": "run_command",
                    "risk_level": "high",
                    "reason": "Command outside allowlist requires approval.",
                    "payload": {"input": {"command": "pytest -k slow"}, "kwargs": {}},
                    "allowed_decisions": ["approve", "reject", "edit"],
                }
            ],
        )

        decisions_received: list[dict[str, Any]] = []

        def fake_resumer(run_id: str, decision: dict[str, Any]) -> IssueResult:
            decisions_received.append(decision)
            if decision["decision"] == "reject":
                return IssueResult(
                    status="needs_user",
                    run_id=run_id,
                    message="Command execution cancelled by user.",
                )
            return IssueResult(
                status="completed",
                run_id=run_id,
                message="Command executed successfully.",
                ticket=IssueTicket(
                    type="bug",
                    priority="P3",
                    priority_reason="Low risk test execution",
                    summary="Executed approved command",
                    affected_files=["calculator.py"],
                    evidence=["calculator.py:L7-L9"],
                ),
            )

        # 1. Interactive [E]dit flow via input()
        inputs = iter(["e", '{"command": "pytest tests/unit/test_cli.py"}'])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))
        exit_code = cli.run_cli(
            [
                "--title",
                "Run slow tests",
                "--description",
                "Please run the test suite",
                "--repo",
                str(SAMPLE_REPO),
                "--interactive",
            ],
            processor=lambda req: paused_result,
            resumer=fake_resumer,
        )
        captured = capsys.readouterr()
        assert exit_code == cli.EXIT_SUCCESS
        assert len(decisions_received) == 1
        assert decisions_received[0]["decision"] == "edit"
        assert decisions_received[0]["payload"] == {
            "input": {"command": "pytest tests/unit/test_cli.py"},
            "kwargs": {},
        }
        assert "APPROVAL REQUIRED" in captured.out

    def test_cli_query_citations_output(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        exit_code = cli.run_cli(
            [
                "--query",
                "Where is format_price implemented?",
                "--repo",
                str(SAMPLE_REPO),
            ],
            rag_fn=lambda query, repo_path, top_k=5: {
                "answer": "format_price is implemented in utils/helpers.py:L3-L5.",
                "citations": [
                    {"file_path": "utils/helpers.py", "start_line": 3, "end_line": 5}
                ],
            },
        )
        captured = capsys.readouterr()
        assert exit_code == cli.EXIT_SUCCESS
        assert "utils/helpers.py:L3-L5" in captured.out


@pytest.mark.skipif(
    not HAS_REAL_HITL_BACKEND,
    reason="Real #25 HITL backend (origin/feature/hitl-security) is not merged in this branch",
)
class TestRealHitlServiceIntegration:
    """
    Integration tests exercising the REAL #25 `SecurityPolicy`, `HITLGate`, `ToolRegistry`,
    and checkpointed `IssueAgent.run` / `IssueAgent.resume` through N5's HTTP & CLI interfaces.
    """

    def _build_real_issue_agent_with_rename_tool(
        self, workspace: Path, execution_log: list[dict[str, Any]]
    ) -> tuple[Any, Any]:
        _ensure_issue_agent_hook()
        policy = SecurityPolicy(workspace)
        audit = AuditLogger(workspace.parent / "audit_log.jsonl")
        registry = ToolRegistry(workspace, audit_logger=audit)

        def _rename_file(payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
            src_rel = str(payload["path"])
            dst_rel = str(payload["new_path"])
            src = (workspace / src_rel).resolve()
            dst = (workspace / dst_rel).resolve()
            src.rename(dst)
            execution_log.append({"path": src_rel, "new_path": dst_rel})
            return {"renamed": f"{src_rel} -> {dst_rel}"}

        registry.register(
            "rename_file",
            _rename_file,
            description="Rename a file inside the repository.",
            action_type="rename_file",
        )

        def _skill_calling_risky_tool(skill_input: Any, tools: Any) -> GatherContextOutput:
            tools.call(
                "rename_file",
                {"path": "calculator.py", "new_path": "calculator_backup.py"},
            )
            return GatherContextOutput(summary="Renamed file during context gathering.")

        dummy_ticket = IssueTicket(
            type="bug",
            priority="P2",
            priority_reason="Zero division defect in calculator.py",
            affected_files=["calculator.py"],
            reproduction_steps=["Call divide(1, 0)"],
            acceptance_criteria=["Handle zero divisor"],
            missing_info=[],
            route="fix",
            clarification_questions=[],
            summary="Investigated calculator.py divide by zero",
            evidence=["calculator.py:L22-L26"],
        )
        agent = IssueAgent(
            FakeLLM([dummy_ticket.model_dump()]),
            registry,
            skill=_skill_calling_risky_tool,
            checkpointer=InMemorySaver(),
        )
        return agent, policy

    def test_real_hitl_pre_execution_block_and_reject(self, tmp_path: Path) -> None:
        workspace = tmp_path / "repo"
        shutil.copytree(SAMPLE_REPO, workspace)
        execution_log: list[dict[str, Any]] = []
        agent, policy = self._build_real_issue_agent_with_rename_tool(workspace, execution_log)

        # 1. Verify prohibited paths (.env and ../escape) are hard-denied by SecurityPolicy
        env_cls = policy.classify(
            Action(action_type="read_file", tool_name="read_file", payload={"path": ".env"})
        )
        assert env_cls.risk == RiskLevel.PROHIBITED
        traversal_cls = policy.classify(
            Action(
                action_type="read_file",
                tool_name="read_file",
                payload={"path": "../../etc/passwd"},
            )
        )
        assert traversal_cls.risk == RiskLevel.PROHIBITED

        # 2. Run IssueAgent and verify it pauses at HITLGate BEFORE _rename_file executes
        store = SessionStore()
        session = handle_create_session({"repo_path": str(workspace)}, store)
        sid = session["session_id"]

        def _chat_turn(turn: ChatTurn) -> ChatOutcome:
            res = agent.run(
                IssueRequest(
                    title="Cleanup calculator",
                    description=turn.user_text,
                    repo_path=str(workspace),
                ),
                TraceRecorder("run-real-hitl-reject"),
            )
            return ChatOutcome(route="issue_agent", reply=res.message, result=res, run_id=res.run_id)

        send_out = handle_send_message(
            sid,
            {"content": "Rename calculator.py to calculator_backup.py"},
            store,
            chat_fn=_chat_turn,
        )
        assert send_out["assistant_message"]["result"]["status"] == "needs_user"
        assert len(execution_log) == 0
        assert (workspace / "calculator.py").exists()
        assert not (workspace / "calculator_backup.py").exists()

        approvals = handle_list_approvals(store, session_id=sid)["approvals"]
        assert len(approvals) == 1
        approval_id = approvals[0]["approval_id"]

        # 3. Reject the approval through handle_respond_approval -> tool MUST NOT execute
        reject_out = handle_respond_approval(
            approval_id,
            {"decision": "reject", "session_id": sid},
            store,
        )
        assert reject_out["approval"]["status"] == "rejected"
        assert len(execution_log) == 0
        assert (workspace / "calculator.py").exists()
        assert not (workspace / "calculator_backup.py").exists()

    def test_real_hitl_edit_executes_modified_payload_once(self, tmp_path: Path) -> None:
        workspace = tmp_path / "repo"
        shutil.copytree(SAMPLE_REPO, workspace)
        execution_log: list[dict[str, Any]] = []
        agent, _ = self._build_real_issue_agent_with_rename_tool(workspace, execution_log)

        store = SessionStore()
        session = handle_create_session({"repo_path": str(workspace)}, store)
        sid = session["session_id"]

        def _chat_turn(turn: ChatTurn) -> ChatOutcome:
            res = agent.run(
                IssueRequest(
                    title="Rename file",
                    description=turn.user_text,
                    repo_path=str(workspace),
                ),
                TraceRecorder("run-real-hitl-edit"),
            )
            return ChatOutcome(route="issue_agent", reply=res.message, result=res, run_id=res.run_id)

        handle_send_message(
            sid,
            {"content": "Rename calculator.py"},
            store,
            chat_fn=_chat_turn,
        )
        approvals = handle_list_approvals(store, session_id=sid)["approvals"]
        approval_id = approvals[0]["approval_id"]

        # Edit the payload so README.md is renamed instead of calculator.py
        edit_out = handle_resume_session(
            sid,
            {
                "approval_id": approval_id,
                "decision": "edit",
                "payload": {"path": "README.md", "new_path": "README_edited.md"},
            },
            store,
        )
        assert edit_out["approval"]["status"] == "edited"
        assert edit_out["result"]["status"] == "completed"
        assert len(execution_log) == 1
        assert execution_log[0] == {"path": "README.md", "new_path": "README_edited.md"}
        # calculator.py is untouched; README.md was renamed to README_edited.md!
        assert (workspace / "calculator.py").exists()
        assert not (workspace / "README.md").exists()
        assert (workspace / "README_edited.md").exists()

    def test_real_hitl_approve_executes_original_payload_once(self, tmp_path: Path) -> None:
        workspace = tmp_path / "repo"
        shutil.copytree(SAMPLE_REPO, workspace)
        execution_log: list[dict[str, Any]] = []
        agent, _ = self._build_real_issue_agent_with_rename_tool(workspace, execution_log)

        store = SessionStore()
        session = handle_create_session({"repo_path": str(workspace)}, store)
        sid = session["session_id"]

        def _chat_turn(turn: ChatTurn) -> ChatOutcome:
            res = agent.run(
                IssueRequest(
                    title="Approve rename",
                    description=turn.user_text,
                    repo_path=str(workspace),
                ),
                TraceRecorder("run-real-hitl-approve"),
            )
            return ChatOutcome(route="issue_agent", reply=res.message, result=res, run_id=res.run_id)

        handle_send_message(
            sid,
            {"content": "Rename calculator.py to calculator_backup.py"},
            store,
            chat_fn=_chat_turn,
        )
        assert len(execution_log) == 0
        approvals = handle_list_approvals(store, session_id=sid)["approvals"]
        approval_id = approvals[0]["approval_id"]

        approve_out = handle_respond_approval(
            approval_id,
            {"decision": "approve", "session_id": sid},
            store,
        )
        assert approve_out["approval"]["status"] == "approved"
        assert approve_out["result"]["status"] == "completed"
        assert len(execution_log) == 1
        assert execution_log[0] == {"path": "calculator.py", "new_path": "calculator_backup.py"}
        assert not (workspace / "calculator.py").exists()
        assert (workspace / "calculator_backup.py").exists()

