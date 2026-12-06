"""Unit tests for Hybrid Bridge RPC, SQLite SessionStore persistence, and bridge:// endpoints."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from agent_system.core.contracts import ListFilesInput, ListFilesOutput
from agent_system.interfaces.bridge import BridgeHub, active_bridge_session_id, bridge_hub
from agent_system.interfaces.server import (
    SessionStore,
    handle_bridge_poll,
    handle_bridge_result,
    handle_bridge_status,
    handle_bridge_token,
    handle_repo_tree,
    resolve_repo_path,
)
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry


def test_session_store_sqlite_persistence(tmp_path: Path) -> None:
    db_file = tmp_path / "sessions.db"
    store1 = SessionStore(db_path=str(db_file))
    sess = store1.create(repo_path="bridge://my-app")
    sess.title = "Persisted hybrid chat"
    sess.messages.append({"id": "m1", "role": "user", "content": "hello", "created_at": sess.created_at})
    store1.save(sess)

    store2 = SessionStore(db_path=str(db_file))
    loaded = store2.get(sess.id)
    assert loaded is not None
    assert loaded.title == "Persisted hybrid chat"
    assert loaded.repo_path == "bridge://my-app"
    assert len(loaded.messages) == 1


def test_bridge_hub_rpc_roundtrip() -> None:
    hub = BridgeHub(active_ttl_seconds=10.0)
    token = hub.get_or_create_token("s1")
    assert not hub.is_connected("s1")

    def worker() -> None:
        call = hub.poll("s1", token, client_type="browser", root_name="demo", timeout=2.0)
        assert call is not None
        assert call["method"] == "list_files"
        hub.submit_result("s1", token, call["call_id"], ok=True, result={"files": ["a.py"], "total_count": 1})

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(0.05)
    assert hub.is_connected("s1")
    res = hub.call("s1", "list_files", {"subdirectory": ""}, timeout=3.0)
    t.join(timeout=2.0)
    assert res["files"] == ["a.py"]


def test_resolve_bridge_repo_path_and_tree() -> None:
    assert resolve_repo_path("bridge://demo-repo") == "bridge://demo-repo"

    store = SessionStore()
    sess = store.create(repo_path="bridge://demo-repo")
    tok_res = handle_bridge_token(sess.id, store)
    token = tok_res["token"]

    def worker() -> None:
        polled = handle_bridge_poll(sess.id, token, client_type="browser", root_name="demo-repo", store=store)
        call = polled["call"]
        assert call is not None
        handle_bridge_result(
            sess.id,
            {
                "token": token,
                "call_id": call["call_id"],
                "ok": True,
                "result": {"root_name": "demo-repo", "tree": [{"name": "app.py", "path": "app.py", "type": "file", "size": 12}]},
            },
            store=store,
        )

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(0.05)
    status = handle_bridge_status(sess.id, store)
    assert status["connected"] is True
    assert status["client_type"] == "browser"

    tree = handle_repo_tree("bridge://demo-repo", session_id=sess.id)
    t.join(timeout=2.0)
    assert tree["root_name"] == "demo-repo"
    assert tree["tree"][0]["path"] == "app.py"
    bridge_hub.disconnect(sess.id)


def test_tool_registry_routes_through_bridge_when_active() -> None:
    token = bridge_hub.get_or_create_token("s-reg")

    def worker() -> None:
        call = bridge_hub.poll("s-reg", token, client_type="browser", root_name="demo", timeout=2.0)
        assert call is not None
        bridge_hub.submit_result(
            "s-reg",
            token,
            call["call_id"],
            ok=True,
            result={"files": ["calc.py"], "total_found": 1, "truncated": False},
        )

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(0.05)

    reg = ToolRegistry()
    reg.register(
        "list_files",
        lambda _inp: ListFilesOutput(success=True, files=[]),
        input_schema=ListFilesInput,
        output_schema=ListFilesOutput,
    )
    ctx_tok = active_bridge_session_id.set("s-reg")
    try:
        bound = reg.for_workspace("bridge://demo", run_id="r1")
        out = bound.call("list_files", ListFilesInput(repo_path="bridge://demo"))
    finally:
        active_bridge_session_id.reset(ctx_tok)
        bridge_hub.disconnect("s-reg")
        t.join(timeout=2.0)

    assert out.files == ["calc.py"]
    assert out.total_found == 1
