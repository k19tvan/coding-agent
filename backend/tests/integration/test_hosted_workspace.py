"""Hosted worker routing and idle checks over a local, isolated HTTP server."""
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

import pytest

from agent_system.interfaces import bridge, jobs, server


DESK = "se373-guest-test-one"
IDLE = "/_internal/idle"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_WORKSPACE_NAME", DESK)
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "jobs"))
    monkeypatch.setattr(server, "bridge_hub", bridge.BridgeHub())
    monkeypatch.setattr(jobs, "_running", set())

    class HostedHandler(server.Handler):
        store = server.SessionStore(db_path=str(tmp_path / "sessions.db"))

    with ThreadingHTTPServer(("127.0.0.1", 0), HostedHandler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


def request(app, path=IDLE, *, method="GET", desks=(), body=b""):
    conn = HTTPConnection("127.0.0.1", app.server_port, timeout=5)
    try:
        conn.putrequest(method, path)
        conn.putheader("Content-Length", str(len(body)))
        for assigned in desks:
            conn.putheader("X-Assigned-Desk", assigned)
        conn.endheaders(body)
        with conn.getresponse() as response:
            return response.status, response.read()
    finally:
        conn.close()


def wait_idle(app):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status, body = request(app)
        assert body == b""
        if status == 204:
            return
        assert status == 409
        time.sleep(0.02)
    pytest.fail("Worker remained busy")


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/sessions"), ("PATCH", "/api/sessions/one"), ("DELETE", "/api/sessions/one"),
    ("PUT", "/api/memory"), ("POST", "/api/repo/upload"), ("GET", "/api/runs/one/events"),
    ("POST", "/api/approvals/one/respond"), ("GET", "/api/repo/download?repo_path=private"),
])
def test_pre_dispatch_guard_applies_to_all_api_routes(app, method, path):
    for desks in [(), ("other",), (DESK, DESK), ("other", DESK), (DESK, "other")]:
        assert request(app, path, method=method, desks=desks, body=b"not JSON") == (403, b"")


def test_exact_desk_and_local_health_only(app, monkeypatch):
    assert request(app, "/api/sessions", desks=(DESK,))[0] == 200
    assert request(app, "/api/info")[0] == 200
    assert request(app, "/api/info", desks=("other",)) == (403, b"")
    assert request(app, "/api/info?query=1") == (403, b"")
    assert request(app, method="POST") == (403, b"")
    assert request(app, desks=(DESK,)) == (403, b"")
    wait_idle(app)
    monkeypatch.setenv("AGENT_WORKSPACE_NAME", "")
    assert request(app, "/api/sessions", desks=("",)) == (403, b"")
    assert request(app) == (403, b"")
    monkeypatch.delenv("AGENT_WORKSPACE_NAME")
    assert request(app, "/api/sessions")[0] == 200
    assert request(app)[0] == 404


def test_network_client_cannot_call_internal_probe(app, monkeypatch):
    def handle_remote(handler):
        handler.client_address = ("192.0.2.4", 9000)
        server.Handler.handle(handler)

    monkeypatch.setattr(app.RequestHandlerClass, "handle", handle_remote)
    assert request(app) == (403, b"")
    assert request(app, desks=(DESK,)) == (403, b"")
    assert request(app, "/api/info") == (403, b"")
    assert request(app, "/api/info", desks=(DESK,))[0] == 200


def test_failure_does_not_log_or_return_sensitive_fields(app, monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    def fail(*args):
        raise RuntimeError("private-message-value")

    monkeypatch.setattr(server, "handle_list_sessions", fail)
    status, body = request(app, "/api/sessions?token=private-query", desks=(DESK,))
    assert status == 500 and b"private" not in body
    monkeypatch.setattr(jobs, "has_active_jobs", fail)
    assert request(app) == (409, b"")
    assert "private" not in caplog.text
    assert DESK not in caplog.text


def test_background_job_blocks_eviction_until_result_is_durable(app):
    release = threading.Event()
    job_id = jobs.submit_job(lambda: release.wait(5))
    try:
        assert request(app) == (409, b"")
    finally:
        release.set()
    wait_idle(app)
    assert jobs.get_job(job_id)["status"] == "completed"


def test_external_job_owner_lock_blocks_eviction(app):
    fcntl = pytest.importorskip("fcntl")
    marker = jobs.run_path("operator").with_suffix(".owner")
    marker.parent.mkdir(parents=True, exist_ok=True)
    with marker.open("w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        assert request(app) == (409, b"")
    wait_idle(app)


def test_feature_task_and_recent_bridge_poll_protect_workspace(app):
    def check():
        assert request(app) == (409, b"")
        return {}

    server._run_feature_action("task-one", check)
    wait_idle(app)
    hub = server.bridge_hub
    hub.poll("id", hub.get_or_create_token("id"), timeout=0.01)
    assert request(app) == (409, b"")
    hub.disconnect("id")
    wait_idle(app)


def test_approval_blocks_idle_and_resume_survives_reopen(app, tmp_path):
    store = app.RequestHandlerClass.store
    session = store.create(str(tmp_path))
    store.register_approval({"approval_id": "one", "tool_name": "apply_patch"},
                            session_id=session.id, run_id="approval-run")
    store.save(session)
    assert request(app) == (409, b"")
    server.handle_resume_session(
        session.id, {"decision": "reject"}, store,
        resumer=lambda run_id, decision: ({"status": "completed", "message": "Decision saved"}, []),
    )
    wait_idle(app)
    restored = server.SessionStore(db_path=str(tmp_path / "sessions.db")).get(session.id)
    assert restored.pending_approvals == []
    assert restored.messages[-1]["content"] == "Decision saved"


@pytest.mark.parametrize("stream", [True, False])
def test_active_request_or_worker_after_client_disconnect_is_busy(app, monkeypatch, stream):
    started, release, disconnected = threading.Event(), threading.Event(), threading.Event()

    def work(*args):
        started.set()
        return {"done": release.wait(5)}

    def close_stream(handler, thread, events):
        handler._empty_response(204)
        disconnected.set()

    monkeypatch.setattr(server, "handle_send_message", work)
    monkeypatch.setattr(app.RequestHandlerClass, "_forward_session_events", close_stream)
    path = "/api/sessions/id/messages" + ("/stream" if stream else "")
    with ThreadPoolExecutor(max_workers=1) as pool:
        sending = pool.submit(request, app, path, method="POST", desks=(DESK,), body=b"{}")
        try:
            assert started.wait(3)
            if stream:
                assert disconnected.wait(3)
                assert sending.result(timeout=2) == (204, b"")
            assert request(app) == (409, b"")
        finally:
            release.set()
        assert sending.result(timeout=3)[0] in (200, 204)
    wait_idle(app)


def test_custom_title_survives_worker_recreation(tmp_path):
    path = str(tmp_path / "sessions.db")
    first = server.SessionStore(db_path=path)
    session = server.handle_create_session({"title": "Private chat"}, store=first)
    restored = server.SessionStore(db_path=path)
    assert server.handle_get_session(session["id"], store=restored)["title"] == "Private chat"
