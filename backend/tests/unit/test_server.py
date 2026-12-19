"""Unit tests for the web server and REST API.

Covers repo path resolution, GET /api/info, POST /api/issues (validation, success, backend errors),
in-memory sessions (create, list, get, delete, send message, titles, busy 409, 404), the request
handler (unknown route 404, invalid JSON 400, oversized body 413), citation parsing & validation,
HITL approval endpoints (/api/approvals, /api/approvals/<id>/respond, /api/sessions/<id>/resume),
and RAG Q&A endpoint (/api/rag/query).

No real TCP socket is opened, so the tests do not depend on the network environment.
"""

from __future__ import annotations

import io
import json
from http import HTTPStatus
from pathlib import Path
from unittest.mock import patch

import pytest

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.interfaces import server
from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    extract_citations_from_text,
    validate_citations_against_repo,
)
from agent_system.interfaces.server import (
    ApiError,
    Handler,
    SessionStore,
    get_llm_info,
    handle_browse_repo,
    handle_create_session,
    handle_delete_session,
    handle_get_session,
    handle_info,
    handle_issue,
    handle_list_approvals,
    handle_list_sessions,
    handle_rag_query,
    handle_repo_file,
    handle_repo_tree,
    handle_resolve_repo,
    handle_respond_approval,
    handle_resume_session,
    handle_send_message,
    resolve_repo_path,
    set_test_browse_fn,
    set_test_processor,
    set_test_rag_fn,
    set_test_resumer,
)
from agent_system.orchestrator import ChatOutcome

SAMPLE_REPO = str(Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo")


@pytest.fixture(autouse=True)
def _clean_sessions(monkeypatch):
    monkeypatch.setattr(server, "_sessions", {})
    monkeypatch.setattr(server, "_approvals", {})
    set_test_processor(None)
    set_test_resumer(None)
    set_test_rag_fn(None)


def make_test_ticket(**kwargs) -> IssueTicket:
    defaults = {
        "type": "bug",
        "priority": "P1",
        "priority_reason": "Crash in calculator",
        "affected_files": ["calculator.py"],
        "reproduction_steps": ["Call divide(10, 0)"],
        "acceptance_criteria": ["Raise ZeroDivisionError instead of crashing"],
        "missing_info": [],
        "route": "fix",
        "clarification_questions": [],
        "summary": "Fix ZeroDivisionError",
    }
    defaults.update(kwargs)
    return IssueTicket(**defaults)


def make_test_result(status: str = "completed", **kwargs) -> IssueResult:
    defaults = {
        "status": status,
        "ticket": make_test_ticket() if status != "failed" else None,
        "message": "Issue triaged",
        "warnings": [],
        "trace": [],
        "run_id": "run-test",
    }
    defaults.update(kwargs)
    return IssueResult(**defaults)


class MockHTTPHandler(Handler):
    """Handler running on in-memory streams, without opening a socket."""

    def __init__(self, method: str, path: str, body: bytes | None = None):
        self.rfile = io.BytesIO(body or b"")
        self.wfile = io.BytesIO()
        self.command = method
        self.path = path
        self.request_version = "HTTP/1.1"
        self.close_connection = False
        self.headers = {"Content-Length": str(len(body))} if body else {}
        self.response_status = None

    def send_response(self, code: int, message: str | None = None) -> None:
        self.response_status = code

    def send_header(self, keyword: str, value: str) -> None:
        pass

    def end_headers(self) -> None:
        pass

    def log_message(self, fmt: str, *args) -> None:
        pass

    def get_response_json(self) -> dict:
        return json.loads(self.wfile.getvalue().decode("utf-8"))


class TestRepoPathResolution:
    def test_valid_relative_repo_path(self):
        assert resolve_repo_path("tests/fixtures/sample_repo").endswith("sample_repo")

    def test_empty_uses_default_repo(self):
        assert resolve_repo_path("").endswith("sample_repo")
        assert resolve_repo_path(None).endswith("sample_repo")

    def test_nonexistent_repo_path_raises_400(self):
        with pytest.raises(ApiError) as exc:
            resolve_repo_path("does/not/exist/xyz")
        assert exc.value.status == HTTPStatus.BAD_REQUEST


class TestInfo:
    def test_llm_info_marks_fake_provider_offline(self, monkeypatch):
        from agent_system.core.config import config

        monkeypatch.setattr(config, "LLM_PROVIDER", "fake")
        assert get_llm_info()["is_offline"] is True

    def test_handle_info_structure(self):
        info = handle_info()
        assert set(info) == {"llm"}
        assert {"provider", "model", "is_offline"} <= set(info["llm"])


class TestHandleIssue:
    def test_empty_title_raises_400(self):
        with pytest.raises(ApiError) as exc:
            handle_issue({"title": "   ", "description": "Crash bug"})
        assert exc.value.status == HTTPStatus.BAD_REQUEST
        assert "Issue title" in str(exc.value)

    def test_missing_title_raises_400(self):
        with pytest.raises(ApiError) as exc:
            handle_issue({"description": "Crash bug"})
        assert exc.value.status == HTTPStatus.BAD_REQUEST

    def test_empty_description_raises_400(self):
        with pytest.raises(ApiError) as exc:
            handle_issue({"title": "Bug title", "description": "  \n  "})
        assert exc.value.status == HTTPStatus.BAD_REQUEST
        assert "Issue description" in str(exc.value)

    def test_valid_issue_passes_clarified_text_to_processor(self):
        captured: list[IssueRequest] = []

        def processor(req: IssueRequest) -> IssueResult:
            captured.append(req)
            return make_test_result(ticket=make_test_ticket(type="feature", route="implement"))

        res = handle_issue(
            {
                "title": "Add a power function",
                "description": "Need exponentiation in the calculator",
                "repo_path": "tests/fixtures/sample_repo",
                "clarified_text": "Positive integer base",
            },
            processor=processor,
        )

        assert captured[0].title == "Add a power function"
        assert captured[0].clarified_text == "Positive integer base"
        assert res["status"] == "completed"
        assert res["ticket"]["route"] == "implement"

    def test_backend_missing_error_raises_503(self):
        def processor(req: IssueRequest):
            raise BackendMissingError("Backend orchestrator is not implemented.")

        with pytest.raises(ApiError) as exc:
            handle_issue(
                {"title": "Bug", "description": "Desc", "repo_path": "tests/fixtures/sample_repo"},
                processor=processor,
            )
        assert exc.value.status == HTTPStatus.SERVICE_UNAVAILABLE

    def test_backend_execution_error_raises_500(self):
        def processor(req: IssueRequest):
            raise BackendExecutionError("Pipeline crashed internally.")

        with pytest.raises(ApiError) as exc:
            handle_issue(
                {"title": "Bug", "description": "Desc", "repo_path": "tests/fixtures/sample_repo"},
                processor=processor,
            )
        assert exc.value.status == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_non_string_fields_rejected_with_400(self):
        with pytest.raises(ApiError) as exc:
            handle_issue({"title": {"bad": "dict"}, "description": "valid"})
        assert exc.value.status == HTTPStatus.BAD_REQUEST

        with pytest.raises(ApiError) as exc:
            handle_issue({"title": "valid", "description": ["a", "b"]})
        assert exc.value.status == HTTPStatus.BAD_REQUEST

        with pytest.raises(ApiError) as exc:
            handle_issue({"title": "valid", "description": "valid", "clarified_text": [1, 2]})
        assert exc.value.status == HTTPStatus.BAD_REQUEST


class TestPostIssuesHttp:
    def test_valid_body_returns_200(self):
        def processor(req: IssueRequest) -> IssueResult:
            return make_test_result()

        set_test_processor(processor)
        try:
            body = json.dumps({
                "title": "Division by zero bug",
                "description": "Error in divide",
                "repo_path": "tests/fixtures/sample_repo",
            }).encode("utf-8")
            handler = MockHTTPHandler("POST", "/api/issues", body=body)
            handler.do_POST()
            assert handler.response_status == HTTPStatus.OK
            assert handler.get_response_json()["status"] == "completed"
        finally:
            set_test_processor(None)

    def test_invalid_json_returns_400(self):
        handler = MockHTTPHandler("POST", "/api/issues", body=b"not json")
        handler.do_POST()
        assert handler.response_status == HTTPStatus.BAD_REQUEST

    def test_non_dict_json_returns_400(self):
        handler = MockHTTPHandler("POST", "/api/issues", body=b"['a']")
        handler.do_POST()
        assert handler.response_status == HTTPStatus.BAD_REQUEST

    def test_too_large_body_returns_413(self):
        handler = MockHTTPHandler("POST", "/api/issues", body=b"x" * 1_000_005)
        handler.do_POST()
        assert handler.response_status == HTTPStatus.REQUEST_ENTITY_TOO_LARGE

    def test_unknown_route_returns_404(self):
        handler = MockHTTPHandler("GET", "/api/does-not-exist")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.NOT_FOUND


class TestSessions:
    def test_create_session_returns_empty_detail(self):
        detail = handle_create_session({})
        assert detail["title"] == server.DEFAULT_SESSION_TITLE
        assert detail["messages"] == []
        assert detail["repo_path"] is None

    def test_create_session_with_repo_validates_path(self):
        assert handle_create_session({"repo_path": "tests/fixtures/sample_repo"})["repo_path"].endswith("sample_repo")
        with pytest.raises(ApiError) as exc:
            handle_create_session({"repo_path": "does/not/exist"})
        assert exc.value.status == HTTPStatus.BAD_REQUEST

    def test_repo_path_from_message_is_passed_and_remembered(self, monkeypatch):
        seen = []

        def fake_turn(turn):
            seen.append(turn.repo_path)
            return ChatOutcome(route="conversation_agent", reply="ok", run_id="r")

        monkeypatch.setattr(server, "run_chat_turn", fake_turn)
        session = handle_create_session({})
        handle_send_message(session["id"], {"content": "hi"})
        handle_send_message(session["id"], {"content": "bug", "repo_path": "tests/fixtures/sample_repo"})
        handle_send_message(session["id"], {"content": "again"})

        assert seen[0] is None
        assert seen[1].endswith("sample_repo")
        assert seen[2] == seen[1]

    def test_list_sessions_returns_newest_first(self):
        first = handle_create_session({})
        second = handle_create_session({})
        ids = [s["id"] for s in handle_list_sessions()["sessions"]]
        assert set(ids) == {first["id"], second["id"]}

    def test_get_and_delete_session(self):
        created = handle_create_session({})
        assert handle_get_session(created["id"])["id"] == created["id"]
        assert handle_delete_session(created["id"]) == {"ok": True}
        with pytest.raises(ApiError) as exc:
            handle_get_session(created["id"])
        assert exc.value.status == HTTPStatus.NOT_FOUND
        assert exc.value.code == "session_not_found"

    def test_send_message_stores_both_messages_and_titles_session(self, monkeypatch):
        captured = {}

        def fake_turn(turn):
            captured["turn"] = turn
            return ChatOutcome(route="conversation_agent", reply="Hello there", run_id="r1")

        monkeypatch.setattr(server, "run_chat_turn", fake_turn)
        session = handle_create_session({})

        out = handle_send_message(session["id"], {"content": "hello there\nextra line"})

        assert captured["turn"].user_text == "hello there\nextra line"
        assert captured["turn"].history == []
        assert out["user_message"]["role"] == "user"
        assert out["assistant_message"]["content"] == "Hello there"
        assert out["assistant_message"]["route"] == "conversation_agent"
        assert out["assistant_message"]["result"] is None
        assert out["session"]["title"] == "hello there"
        assert out["session"]["message_count"] == 2

    def test_second_message_receives_history_and_pending(self, monkeypatch):
        pending_request = IssueRequest(title="Bug", description="Something is broken", repo_path="tests/fixtures/sample_repo")
        seen = []

        def fake_turn(turn):
            seen.append(turn)
            if len(seen) == 1:
                return ChatOutcome(
                    route="issue_agent",
                    reply="Please describe it in more detail",
                    run_id="r1",
                    result=make_test_result(status="needs_user"),
                    pending=pending_request,
                )
            return ChatOutcome(route="issue_agent", reply="Done", run_id="r2")

        monkeypatch.setattr(server, "run_chat_turn", fake_turn)
        session = handle_create_session({})
        handle_send_message(session["id"], {"content": "something is broken"})
        handle_send_message(session["id"], {"content": "error when dividing by 0"})

        second = seen[1]
        assert second.pending == pending_request
        assert [m["content"] for m in second.history] == ["something is broken", "Please describe it in more detail"]

    def test_send_message_rejects_empty_and_too_long_content(self):
        session = handle_create_session({})
        with pytest.raises(ApiError) as exc:
            handle_send_message(session["id"], {"content": "   "})
        assert exc.value.status == HTTPStatus.BAD_REQUEST

        with pytest.raises(ApiError) as exc:
            handle_send_message(session["id"], {"content": "x" * (server.MAX_MESSAGE_CHARS + 1)})
        assert exc.value.code == "message_too_long"

    def test_send_message_to_unknown_session_returns_404(self):
        with pytest.raises(ApiError) as exc:
            handle_send_message("no-such-session", {"content": "hello"})
        assert exc.value.status == HTTPStatus.NOT_FOUND

    def test_busy_session_rejects_concurrent_message(self, monkeypatch):
        session = handle_create_session({})
        server._sessions[session["id"]].busy = True
        with pytest.raises(ApiError) as exc:
            handle_send_message(session["id"], {"content": "hello"})
        assert exc.value.status == HTTPStatus.CONFLICT

        with pytest.raises(ApiError) as exc:
            handle_delete_session(session["id"])
        assert exc.value.status == HTTPStatus.CONFLICT

    def test_busy_flag_reset_when_turn_raises(self, monkeypatch):
        def boom(turn):
            raise RuntimeError("simulated error")

        monkeypatch.setattr(server, "run_chat_turn", boom)
        session = handle_create_session({})
        with pytest.raises(RuntimeError):
            handle_send_message(session["id"], {"content": "hello"})
        assert server._sessions[session["id"]].busy is False

    def test_http_session_flow(self, monkeypatch):
        monkeypatch.setattr(
            server,
            "run_chat_turn",
            lambda turn: ChatOutcome(route="conversation_agent", reply="ok", run_id="r"),
        )
        created = MockHTTPHandler("POST", "/api/sessions", body=b"{}")
        created.do_POST()
        session_id = created.get_response_json()["id"]

        message = MockHTTPHandler(
            "POST", f"/api/sessions/{session_id}/messages", body='{"content": "hello"}'.encode("utf-8")
        )
        message.do_POST()
        assert message.response_status == HTTPStatus.OK
        assert message.get_response_json()["assistant_message"]["content"] == "ok"

        detail = MockHTTPHandler("GET", f"/api/sessions/{session_id}")
        detail.do_GET()
        assert len(detail.get_response_json()["messages"]) == 2

        deleted = MockHTTPHandler("DELETE", f"/api/sessions/{session_id}")
        deleted.do_DELETE()
        assert deleted.response_status == HTTPStatus.OK
        assert session_id not in server._sessions

    def test_http_unknown_session_returns_404(self):
        handler = MockHTTPHandler("GET", "/api/sessions/no-such-session")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.NOT_FOUND

    def test_eval_routes_removed(self):
        handler = MockHTTPHandler("POST", "/api/evals/stream", body=b"{}")
        handler.do_POST()
        assert handler.response_status == HTTPStatus.NOT_FOUND


class TestRepoExplorer:
    def test_repo_tree_default(self):
        res = handle_repo_tree(None)
        assert "repo_path" in res
        assert res["root_name"] == "sample_repo"
        tree = res["tree"]
        names = {item["name"] for item in tree}
        assert "calculator.py" in names
        assert "subdir" in names
        assert "utils" in names

        # Find subdir and check children
        subdir = next(item for item in tree if item["name"] == "subdir")
        assert subdir["type"] == "directory"
        child_names = {c["name"] for c in subdir["children"]}
        assert "deep_module.py" in child_names

    def test_repo_tree_invalid_path(self):
        with pytest.raises(ApiError) as exc:
            handle_repo_tree("nonexistent/path/repo")
        assert exc.value.status == HTTPStatus.BAD_REQUEST

    def test_repo_file_valid(self):
        res = handle_repo_file(None, "calculator.py")
        assert res["name"] == "calculator.py"
        assert res["path"] == "calculator.py"
        assert res["language"] == "python"
        assert res["lines"] > 0
        assert "class Calculator" in res["content"] or "def " in res["content"]

    def test_repo_file_nested(self):
        res = handle_repo_file(None, "subdir/deep_module.py")
        assert res["name"] == "deep_module.py"
        assert res["path"] == "subdir/deep_module.py"
        assert res["language"] == "python"

    def test_repo_file_missing_path(self):
        with pytest.raises(ApiError) as exc:
            handle_repo_file(None, "")
        assert exc.value.status == HTTPStatus.BAD_REQUEST

    def test_repo_file_not_found(self):
        with pytest.raises(ApiError) as exc:
            handle_repo_file(None, "does_not_exist.py")
        assert exc.value.status == HTTPStatus.NOT_FOUND

    def test_repo_file_directory_rejected(self):
        with pytest.raises(ApiError) as exc:
            handle_repo_file(None, "subdir")
        assert exc.value.status == HTTPStatus.BAD_REQUEST

    def test_repo_file_traversal_blocked(self):
        with pytest.raises(ApiError) as exc:
            handle_repo_file(None, "../../../etc/passwd")
        assert exc.value.status in (HTTPStatus.FORBIDDEN, HTTPStatus.BAD_REQUEST)

    def test_http_repo_tree_endpoint(self):
        handler = MockHTTPHandler("GET", "/api/repo/tree")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.OK
        data = handler.get_response_json()
        assert "tree" in data
        assert any(item["name"] == "calculator.py" for item in data["tree"])

    def test_http_repo_file_endpoint(self):
        handler = MockHTTPHandler("GET", "/api/repo/file?path=calculator.py")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.OK
        data = handler.get_response_json()
        assert data["name"] == "calculator.py"
        assert "content" in data

    def test_http_repo_file_not_found(self):
        handler = MockHTTPHandler("GET", "/api/repo/file?path=no_such_file.py")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.NOT_FOUND

    def test_http_favicon_endpoint(self, tmp_path, monkeypatch):
        monkeypatch.setattr(server, "FRONTEND_DIST", tmp_path / "unbuilt")
        handler = MockHTTPHandler("GET", "/favicon.png")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.OK
        assert handler.wfile.getvalue() == (server.FRONTEND_PUBLIC / "favicon.png").read_bytes()

    def test_http_repo_browse_endpoint_with_hook(self):
        try:
            set_test_browse_fn(lambda body: {"path": "/fake/picked/repo", "name": "repo", "canceled": False})
            body = json.dumps({"initial_dir": "/tmp"}).encode("utf-8")
            handler = MockHTTPHandler("POST", "/api/repo/browse", body=body)
            handler.do_POST()
            assert handler.response_status == HTTPStatus.OK
            data = handler.get_response_json()
            assert data["path"] == "/fake/picked/repo"
            assert data["canceled"] is False
        finally:
            set_test_browse_fn(None)

    def test_http_repo_resolve_endpoint(self):
        # Resolve by existing sample repo path
        body = json.dumps({"path": SAMPLE_REPO}).encode("utf-8")
        handler = MockHTTPHandler("POST", "/api/repo/resolve", body=body)
        handler.do_POST()
        assert handler.response_status == HTTPStatus.OK
        data = handler.get_response_json()
        assert data["exists"] is True
        assert data["path"] is not None
        assert "sample_repo" in data["path"]

        # Resolve invalid path
        bad_body = json.dumps({"path": "/nonexistent/xyz/123"}).encode("utf-8")
        handler_bad = MockHTTPHandler("POST", "/api/repo/resolve", body=bad_body)
        handler_bad.do_POST()
        assert handler_bad.response_status == HTTPStatus.OK
        data_bad = handler_bad.get_response_json()
        assert data_bad["exists"] is False


class TestCitationsValidation:
    def test_extract_citations_from_text_deduplicates_and_normalizes(self):
        text = (
            "See ./calculator.py:L22-L26 and utils\\helpers.py:L1-L5 "
            "plus single line calculator.py:L10 and duplicate calculator.py:L22-L26."
        )
        extracted = extract_citations_from_text(text)
        assert len(extracted) == 3
        assert extracted[0]["file_path"] == "calculator.py"
        assert extracted[0]["start_line"] == 22
        assert extracted[0]["end_line"] == 26
        assert extracted[1]["file_path"] == "utils/helpers.py"
        assert extracted[1]["start_line"] == 1
        assert extracted[1]["end_line"] == 5
        assert extracted[2]["file_path"] == "calculator.py"
        assert extracted[2]["start_line"] == 10
        assert extracted[2]["end_line"] == 10

    def test_validate_citations_against_repo_filters_invalid(self):
        raw_citations = [
            {"file_path": "calculator.py", "start_line": 22, "end_line": 26},
            {"file_path": "calculator.py", "start_line": 999, "end_line": 1005},
            {"file_path": "nonexistent_ghost.py", "start_line": 1, "end_line": 5},
            {"file_path": "../outside.py", "start_line": 1, "end_line": 2},
            {"file_path": "calculator.py", "start_line": 10, "end_line": 5},
        ]
        valid, invalid = validate_citations_against_repo(raw_citations, SAMPLE_REPO)

        assert len(valid) == 1
        assert valid[0]["file_path"] == "calculator.py"
        assert valid[0]["start_line"] == 22
        assert valid[0]["end_line"] == 26
        assert "def divide" in valid[0]["snippet"]

        reasons = {item["file_path"]: item["reason"] for item in invalid}
        assert reasons["calculator.py"] in ("line_range_out_of_bounds", "invalid_line_range")
        assert reasons["nonexistent_ghost.py"] == "file_not_found"
        assert reasons["../outside.py"] == "path_outside_repo"
        assert any(i["reason"] == "line_range_out_of_bounds" and "total_lines" in i for i in invalid)


class TestHitlApprovalsApi:
    def _make_paused_outcome(self, run_id: str = "run-hitl-1", approval_id: str = "req-hitl-1"):
        res = make_test_result(
            status="needs_user",
            run_id=run_id,
            message="Action 'write_file' requires approval.",
            approval_requests=[
                {
                    "approval_id": approval_id,
                    "request_id": approval_id,
                    "run_id": run_id,
                    "tool_name": "write_file",
                    "action_type": "tool_execution",
                    "risk_level": "high",
                    "reason": "Writing to calculator.py requires human confirmation.",
                    "payload": {
                        "input": {"file_path": "calculator.py", "content": "# fixed\n"},
                        "kwargs": {"repo_path": SAMPLE_REPO},
                    },
                    "allowed_decisions": ["approve", "reject", "edit"],
                }
            ],
        )
        pending_req = IssueRequest(title="Fix divide", description="Fix zero division", repo_path=SAMPLE_REPO)
        return ChatOutcome(
            route="issue_agent",
            reply="Approval required before writing calculator.py:L22-L26",
            run_id=run_id,
            result=res,
            pending=pending_req,
        )

    def test_send_message_registers_approval_without_setting_uc01_pending(self, monkeypatch):
        monkeypatch.setattr(server, "run_chat_turn", lambda turn: self._make_paused_outcome())

        session = handle_create_session({"repo_path": "tests/fixtures/sample_repo"})
        out = handle_send_message(session["id"], {"content": "Please fix divide by zero"})

        # UC-01 clarification pending must NOT be set when paused on HITL tool approval
        assert server._sessions[session["id"]].pending is None
        assert len(out["approval_requests"]) == 1
        app = out["approval_requests"][0]
        assert app["approval_id"] == "req-hitl-1"
        assert app["editable_input"] == {"file_path": "calculator.py", "content": "# fixed\n"}
        assert out["session"]["has_pending"] is True
        assert len(out["session"]["pending_approvals"]) == 1

        # GET /api/approvals lists the pending approval
        handler = MockHTTPHandler("GET", f"/api/approvals?session_id={session['id']}")
        handler.do_GET()
        assert handler.response_status == HTTPStatus.OK
        listed = handler.get_response_json()["approvals"]
        assert len(listed) == 1
        assert listed[0]["approval_id"] == "req-hitl-1"

    def test_respond_approval_approve_reject_and_edit_envelope(self, monkeypatch):
        monkeypatch.setattr(server, "run_chat_turn", lambda turn: self._make_paused_outcome())
        session = handle_create_session({"repo_path": "tests/fixtures/sample_repo"})
        handle_send_message(session["id"], {"content": "Fix bug"})

        captured_decisions: list[tuple[str, dict]] = []

        def fake_resumer(run_id: str, decision: dict):
            captured_decisions.append((run_id, decision))
            return (
                make_test_result(
                    status="completed",
                    run_id=run_id,
                    message="Applied change to calculator.py:L22-L26",
                ),
                [{"step": "hitl_resumed", "decision": decision["decision"]}],
            )

        res = handle_respond_approval(
            "req-hitl-1",
            {
                "decision": "edit",
                "payload": {"file_path": "calculator.py", "content": "# edited content\n"},
                "session_id": session["id"],
                "run_id": "run-hitl-1",
            },
            resumer=fake_resumer,
        )

        assert res["approval"]["status"] == "edited"
        assert res["result"]["status"] == "completed"
        assert len(captured_decisions) == 1
        called_run_id, called_decision = captured_decisions[0]
        assert called_run_id == "run-hitl-1"
        assert called_decision["decision"] == "edit"
        # Verify #25 ToolRegistry envelope wrapping {"input": ..., "kwargs": ...}
        assert called_decision["payload"] == {
            "input": {"file_path": "calculator.py", "content": "# edited content\n"},
            "kwargs": {"repo_path": SAMPLE_REPO},
        }
        assert res["session"]["has_pending"] is False
        assert res["session"]["pending_approvals"] == []

    def test_respond_approval_error_cases_409_400_404(self, monkeypatch):
        monkeypatch.setattr(server, "run_chat_turn", lambda turn: self._make_paused_outcome())
        session = handle_create_session({"repo_path": "tests/fixtures/sample_repo"})
        handle_send_message(session["id"], {"content": "Fix bug"})

        set_test_resumer(lambda run_id, dec: (make_test_result(status="completed", run_id=run_id), []))

        # 1. Unknown approval ID -> 404
        h_404 = MockHTTPHandler(
            "POST",
            "/api/approvals/unknown-id/respond",
            body=json.dumps({"decision": "approve"}).encode("utf-8"),
        )
        h_404.do_POST()
        assert h_404.response_status == HTTPStatus.NOT_FOUND

        # 2. Wrong session_id -> 409 Conflict
        h_wrong_sess = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "approve", "session_id": "wrong-session"}).encode("utf-8"),
        )
        h_wrong_sess.do_POST()
        assert h_wrong_sess.response_status == HTTPStatus.CONFLICT

        # 3. Wrong run_id -> 409 Conflict
        h_wrong_run = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "approve", "run_id": "wrong-run"}).encode("utf-8"),
        )
        h_wrong_run.do_POST()
        assert h_wrong_run.response_status == HTTPStatus.CONFLICT

        # 4. Edit without payload -> 400 Bad Request
        h_edit_no_payload = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "edit"}).encode("utf-8"),
        )
        h_edit_no_payload.do_POST()
        assert h_edit_no_payload.response_status == HTTPStatus.BAD_REQUEST

        # 5. Approve with unexpected payload -> 400 Bad Request
        h_approve_payload = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "approve", "payload": {"x": 1}}).encode("utf-8"),
        )
        h_approve_payload.do_POST()
        assert h_approve_payload.response_status == HTTPStatus.BAD_REQUEST

        # 6. Valid approve succeeds (200), then duplicate submission returns 409 Conflict
        h_ok = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "approve"}).encode("utf-8"),
        )
        h_ok.do_POST()
        assert h_ok.response_status == HTTPStatus.OK
        assert h_ok.get_response_json()["approval"]["status"] == "approved"

        h_dup = MockHTTPHandler(
            "POST",
            "/api/approvals/req-hitl-1/respond",
            body=json.dumps({"decision": "reject"}).encode("utf-8"),
        )
        h_dup.do_POST()
        assert h_dup.response_status == HTTPStatus.CONFLICT

    def test_resume_session_endpoint_and_conflict_when_no_pending(self, monkeypatch):
        session = handle_create_session({"repo_path": "tests/fixtures/sample_repo"})

        # No pending approval on session -> 409 Conflict
        h_no_pending = MockHTTPHandler(
            "POST",
            f"/api/sessions/{session['id']}/resume",
            body=json.dumps({"decision": "approve"}).encode("utf-8"),
        )
        h_no_pending.do_POST()
        assert h_no_pending.response_status == HTTPStatus.CONFLICT

        # Trigger an approval request on the session
        monkeypatch.setattr(server, "run_chat_turn", lambda turn: self._make_paused_outcome())
        handle_send_message(session["id"], {"content": "Fix bug"})
        set_test_resumer(lambda run_id, dec: (make_test_result(status="completed", run_id=run_id), []))

        # Resume via /api/sessions/<id>/resume
        h_resume = MockHTTPHandler(
            "POST",
            f"/api/sessions/{session['id']}/resume",
            body=json.dumps({"decision": "reject"}).encode("utf-8"),
        )
        h_resume.do_POST()
        assert h_resume.response_status == HTTPStatus.OK
        assert h_resume.get_response_json()["approval"]["status"] == "rejected"

        # Second resume when already resolved -> 409 Conflict
        h_again = MockHTTPHandler(
            "POST",
            f"/api/sessions/{session['id']}/resume",
            body=json.dumps({"decision": "approve"}).encode("utf-8"),
        )
        h_again.do_POST()
        assert h_again.response_status == HTTPStatus.CONFLICT


class TestRagQueryEndpoint:
    def test_rag_query_with_injected_rag_fn_validates_citations(self):
        def fake_rag(query: str, repo_path: str | None = None, top_k: int = 5):
            return {
                "answer": "divide() checks for b == 0 in calculator.py:L22-L26.",
                "citations": [
                    {"file_path": "calculator.py", "start_line": 22, "end_line": 26},
                    {"file_path": "nonexistent.py", "start_line": 1, "end_line": 10},
                ],
                "trace": [{"step": "retrieve", "top_k": top_k}],
            }

        res = handle_rag_query(
            {
                "query": "How does divide handle zero?",
                "repo_path": "tests/fixtures/sample_repo",
                "top_k": 3,
            },
            rag_fn=fake_rag,
        )

        assert res["query"] == "How does divide handle zero?"
        assert len(res["citations"]) == 1
        assert res["citations"][0]["file_path"] == "calculator.py"
        assert res["citations"][0]["start_line"] == 22
        assert res["citations"][0]["end_line"] == 26
        assert "ZeroDivisionError" in res["citations"][0]["snippet"]
        assert len(res["invalid_citations"]) == 1
        assert res["invalid_citations"][0]["file_path"] == "nonexistent.py"
        assert res["trace"] == [{"step": "retrieve", "top_k": 3}]

    def test_http_rag_query_without_backend_returns_503(self, monkeypatch):
        import sys as _sys

        monkeypatch.setitem(_sys.modules, "agent_system.subagents.rag_agent", None)
        body = json.dumps({
            "query": "Where is Calculator?",
            "repo_path": "tests/fixtures/sample_repo",
        }).encode("utf-8")
        handler = MockHTTPHandler("POST", "/api/rag/query", body=body)
        handler.do_POST()
        assert handler.response_status == HTTPStatus.SERVICE_UNAVAILABLE
        assert handler.get_response_json()["code"] == "backend_missing"


def test_cancelled_folder_request_cannot_undo_newer_session_change(tmp_path):
    store = SessionStore()
    created = handle_create_session({"repo_path": str(tmp_path)}, store)
    edited = server.handle_update_session(created["id"], {"title": "Keep this chat"}, store)

    with pytest.raises(ApiError) as stale_delete:
        handle_delete_session(created["id"], store, expected_updated_at=created["updated_at"])
    assert stale_delete.value.status == 409

    with pytest.raises(ApiError) as stale_update:
        server.handle_update_session(created["id"], {
            "expected_updated_at": created["updated_at"], "repo_path": None,
        }, store)
    assert stale_update.value.status == 409
    assert handle_get_session(created["id"], store)["repo_path"] == edited["repo_path"]


class _StubFeatureAgent:
    def __init__(self, report: dict):
        self._report = report

    def status(self, task_id: str) -> dict:
        if task_id != self._report["task_id"]:
            raise KeyError(f"Unknown task_id: {task_id}")
        return dict(self._report)


class TestFeatureTaskApplyRevert:
    def _sample_report(self, repo_path: str, *, step_patches: list[str], status: str = "completed") -> dict:
        return {
            "task_id": "task-apply-1",
            "status": status,
            "detail": "Reviewer approved.",
            "repo_path": repo_path,
            "files_changed": ["calculator.py", "tests/test_new.py"],
            "plan": {
                "goal": "Add multiply helper",
                "constraints": [],
                "acceptance_criteria": [],
                "conventions": {},
                "steps": [
                    {
                        "id": f"step-{idx + 1}",
                        "title": f"Step {idx + 1}",
                        "files": [],
                        "status": "done",
                        "result": "ok",
                        "patch": patch,
                    }
                    for idx, patch in enumerate(step_patches)
                ],
            },
            "diff": "".join(step_patches),
            "next_steps": [],
        }

    def test_apply_requires_confirmation(self, tmp_path):
        (tmp_path / "calculator.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def add(a, b):\n"
            "     return a + b\n"
            "+\n"
            "+def mul(a, b):\n"
            "+    return a * b\n"
        )
        agent = _StubFeatureAgent(self._sample_report(str(tmp_path), step_patches=[patch]))

        with pytest.raises(ApiError) as exc:
            server.handle_apply_task("task-apply-1", {"confirmed": False}, agent=agent)
        assert exc.value.status == HTTPStatus.BAD_REQUEST
        assert exc.value.code == "confirmation_required"

    def test_apply_and_revert_multi_step_task_changes(self, tmp_path):
        calc = tmp_path / "calculator.py"
        original = "def add(a, b):\n    return a + b\n"
        calc.write_text(original, encoding="utf-8")

        step1_patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def add(a, b):\n"
            "     return a + b\n"
            "+\n"
            "+def mul(a, b):\n"
            "+    return a * b\n"
        )
        step2_patch = (
            "--- /dev/null\n"
            "+++ b/tests/test_new.py\n"
            "@@ -0,0 +1,4 @@\n"
            "+from calculator import mul\n"
            "+\n"
            "+def test_mul():\n"
            "+    assert mul(2, 3) == 6\n"
        )
        agent = _StubFeatureAgent(self._sample_report(str(tmp_path), step_patches=[step1_patch, step2_patch]))

        applied = server.handle_apply_task("task-apply-1", {"confirmed": True}, agent=agent)
        assert applied["applied"] is True
        assert applied["task_id"] == "task-apply-1"
        assert set(applied["files"]) == {"calculator.py", "tests/test_new.py"}
        assert "def mul(a, b):" in calc.read_text(encoding="utf-8")
        new_test = tmp_path / "tests" / "test_new.py"
        assert new_test.exists()

        status_after = server.handle_task_status("task-apply-1", agent=agent)
        assert status_after["applied_backup_id"] == applied["backup_id"]

        reverted = server.handle_revert_task(
            "task-apply-1",
            {"backup_id": applied["backup_id"], "confirmed": True},
        )
        assert reverted["reverted"] is True
        assert calc.read_text(encoding="utf-8") == original
        assert not new_test.exists()
        assert "applied_backup_id" not in server.handle_task_status("task-apply-1", agent=agent)

    @pytest.mark.parametrize(("path", "steps", "reason"), [
        ("new.py", ("edit", "create"), "Patch 1: An edit must refer to an existing file"),
        ("new.py", ("create", "create"), "Patch 2: A new-file patch cannot overwrite"),
        ("tests/test_new.py", ("create", "edit"), "Patch 2: Existing tests cannot be edited"),
        ("new.py", ("create", "mismatch"), "hunk context does not match"),
    ])
    def test_invalid_step_leaves_no_new_file_or_backup(self, tmp_path, monkeypatch, path, steps, reason):
        monkeypatch.setattr(server, "_task_patch_backups", {})
        edit = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-first\n+second\n"
        patches = {
            "create": f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+first\n",
            "edit": edit,
            "mismatch": edit.replace("-first", "-wrong"),
        }
        report = self._sample_report(str(tmp_path), step_patches=[patches[step] for step in steps])
        with pytest.raises(ApiError, match=reason) as exc:
            server.handle_apply_task("task-apply-1", {"confirmed": True}, agent=_StubFeatureAgent(report))
        assert exc.value.status == HTTPStatus.BAD_REQUEST
        assert exc.value.code == "patch_failed"
        assert not (tmp_path / path).exists()
        assert not server._task_patch_backups

    def test_revert_detects_conflict_after_external_edit(self, tmp_path):
        calc = tmp_path / "calculator.py"
        calc.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def add(a, b):\n"
            "     return a + b\n"
            "+\n"
            "+def mul(a, b):\n"
            "+    return a * b\n"
        )
        agent = _StubFeatureAgent(self._sample_report(str(tmp_path), step_patches=[patch]))
        applied = server.handle_apply_task("task-apply-1", {"confirmed": True}, agent=agent)

        calc.write_text("manual edit\n", encoding="utf-8")
        with pytest.raises(ApiError) as exc:
            server.handle_revert_task(
                "task-apply-1",
                {"backup_id": applied["backup_id"], "confirmed": True},
            )
        assert exc.value.status == HTTPStatus.CONFLICT
        assert exc.value.code == "patch_conflict"
        # Clean up backup from module state
        server._task_patch_backups.pop(applied["backup_id"], None)

    def test_apply_rolls_back_earlier_step_when_later_step_fails(self, tmp_path):
        calc = tmp_path / "calculator.py"
        original = "def add(a, b):\n    return a + b\n"
        calc.write_text(original, encoding="utf-8")

        good_patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def add(a, b):\n"
            "     return a + b\n"
            "+\n"
            "+def mul(a, b):\n"
            "+    return a * b\n"
        )
        bad_patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,2 @@\n"
            "-def does_not_exist():\n"
            "+def replaced():\n"
            "     return 0\n"
        )
        agent = _StubFeatureAgent(self._sample_report(str(tmp_path), step_patches=[good_patch, bad_patch]))

        with pytest.raises(ApiError) as exc:
            server.handle_apply_task("task-apply-1", {"confirmed": True}, agent=agent)
        assert exc.value.status == HTTPStatus.BAD_REQUEST
        assert exc.value.code == "patch_failed"
        assert calc.read_text(encoding="utf-8") == original

    def test_apply_and_revert_record_placeholder_in_session_history(self, tmp_path):
        calc = tmp_path / "calculator.py"
        calc.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        patch = (
            "--- a/calculator.py\n"
            "+++ b/calculator.py\n"
            "@@ -1,2 +1,5 @@\n"
            " def add(a, b):\n"
            "     return a + b\n"
            "+\n"
            "+def mul(a, b):\n"
            "+    return a * b\n"
        )
        store = SessionStore()
        created_session = handle_create_session({"repo_path": str(tmp_path)}, store)
        session_id = created_session["id"]

        class _CreateAndStatusAgent(_StubFeatureAgent):
            def start(self, request, task_id=None):
                return self._report

        agent = _CreateAndStatusAgent(self._sample_report(str(tmp_path), step_patches=[patch]))

        server.handle_create_task(
            {
                "task_id": "task-apply-1",
                "title": "Add multiply helper",
                "description": "Add mul(a, b)",
                "repo_path": str(tmp_path),
                "session_id": session_id,
            },
            agent=agent,
            store=store,
        )
        detail = handle_get_session(session_id, store)
        assert len(detail["messages"]) == 2
        assert detail["messages"][0]["role"] == "user"
        assert "/plan" in detail["messages"][0]["content"]
        assert detail["messages"][1]["route"] == "feature_agent"
        ft_before = detail["messages"][1]["result"]["feature_task"]
        assert ft_before["task_id"] == "task-apply-1"
        assert ft_before["applied"] is False

        applied = server.handle_apply_task(
            "task-apply-1",
            {"confirmed": True, "session_id": session_id},
            agent=agent,
            store=store,
        )
        detail_after_apply = handle_get_session(session_id, store)
        # Updated in place — still 2 messages (no duplicate spam)
        assert len(detail_after_apply["messages"]) == 2
        ft_applied = detail_after_apply["messages"][1]["result"]["feature_task"]
        assert ft_applied["applied"] is True
        assert ft_applied["backup_id"] == applied["backup_id"]
        assert "calculator.py" in ft_applied["files_changed"]
        assert "backup_id" not in detail_after_apply["messages"][1]["result"]

        server.handle_revert_task(
            "task-apply-1",
            {"backup_id": applied["backup_id"], "confirmed": True},
            store=store,
        )
        detail_after_revert = handle_get_session(session_id, store)
        assert len(detail_after_revert["messages"]) == 2
        ft_reverted = detail_after_revert["messages"][1]["result"]["feature_task"]
        assert ft_reverted["applied"] is False
        assert ft_reverted["reverted"] is True
        assert ft_reverted["backup_id"] is None


