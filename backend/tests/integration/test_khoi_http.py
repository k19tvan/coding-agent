"""Real HTTP RAG, SSE replay, deployment path restrictions and dashboard contracts."""
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agent_system.interfaces.server import Handler, SessionStore
from http.server import ThreadingHTTPServer
from agent_system.subagents.rag_agent.service import clear_rag_cache


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("RAG_EMBEDDER", "hash")
    monkeypatch.delenv("AGENT_ALLOWED_REPO_ROOT", raising=False)
    store = SessionStore()
    class TestHandler(Handler):
        pass
    TestHandler.store = store
    server = ThreadingHTTPServer(("127.0.0.1", 0), TestHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    clear_rag_cache()
    yield f"http://127.0.0.1:{server.server_port}", store
    server.shutdown()
    server.server_close()
    clear_rag_cache()


def post(base, route, body):
    request = urllib.request.Request(base + route, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def test_real_rag_http_sse_and_session_reload(app, tmp_path):
    base, store = app
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "maths.py").write_text("def divide(a, b):\n    return a / b\n")
    session = store.create()
    job = post(base, "/api/runs", {"kind": "rag", "body": {"query": "divide", "repo_path": str(repo), "session_id": session.id}})
    with urllib.request.urlopen(f"{base}/api/runs/{job['run_id']}/events", timeout=20) as response:
        stream = response.read().decode()
    assert "event: trace" in stream and "event: done" in stream
    assert "rag_retrieval" in stream and "run_summary" in stream
    with urllib.request.urlopen(f"{base}/api/runs/{job['run_id']}") as response:
        result = json.load(response)
    assert result["status"] == "completed" and result["result"]["grounded"]
    assert result["result"]["citations"][0]["file_path"] == "maths.py"
    assert len(store.get(session.id).messages) == 2
    replay = urllib.request.Request(f"{base}/api/runs/{job['run_id']}/events", headers={"Last-Event-ID": "1"})
    with urllib.request.urlopen(replay, timeout=20) as response:
        assert "id: 1\n" not in response.read().decode()
    with pytest.raises(urllib.error.HTTPError) as error:
        post(base, "/api/rag/query", {"query": "divide"})
    assert error.value.code == 400


def test_deployed_server_rejects_repo_outside_workspace(app, tmp_path, monkeypatch):
    base, _ = app
    monkeypatch.setenv("AGENT_ALLOWED_REPO_ROOT", str(tmp_path / "allowed"))
    with pytest.raises(urllib.error.HTTPError) as error:
        post(base, "/api/rag/query", {"query": "divide", "repo_path": str(tmp_path)})
    assert error.value.code == 400


def test_background_fix_uses_existing_confirmation(app, tmp_path):
    base, store = app
    session = store.create()
    job = post(base, "/api/runs", {
        "kind": "fix",
        "session_id": session.id,
        "body": {"title": "Repair a calculation", "repo_path": str(tmp_path)},
    })
    with urllib.request.urlopen(f"{base}/api/runs/{job['run_id']}/events", timeout=20) as response:
        assert "event: done" in response.read().decode()
    with urllib.request.urlopen(f"{base}/api/runs/{job['run_id']}") as response:
        result = json.load(response)
    assert result["status"] == "completed"
    assert result["result"]["approval_required"] is True
    assert result["result"]["approval"]["session_id"] == session.id
