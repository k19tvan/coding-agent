"""Restart, replay and tamper checks using UC-10's real SQLite checkpointer."""
from pathlib import Path
import sqlite3
import subprocess

import pytest
from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.safe_refactor_agent import agent as module
from agent_system.subagents.safe_refactor_agent.agent import SafeRefactorAgent
from agent_system.subagents.safe_refactor_agent.contracts import RefactorRequest
from agent_system.subagents.safe_refactor_agent.transaction import safe_rmtree


def _pause(tmp_path, monkeypatch):
    monkeypatch.setenv("UC10_CHECKPOINT_DB", str(tmp_path / "sessions.sqlite"))
    repo = tmp_path / "repo"
    repo.mkdir()
    source = "def _old(value):\n    return value\n"
    (repo / "mod.py").write_text(source, encoding="utf-8")
    for args in [("init",), ("config","user.name","Test"), ("config","user.email","test@example.com"),
                 ("config","commit.gpgsign","false"), ("add","mod.py"), ("commit","-m","initial")]:
        subprocess.run(["git","-C",str(repo),*args], check=True, capture_output=True)
    llm = FakeLLM([{"summary":"Rename helper", "steps":[{
        "step_id":"rename", "title":"Rename private helper", "objective":"Rename helper",
        "operation_kind":"semantic_rename", "target_files":["mod.py"],
        "target_symbol":"_old", "new_symbol_name":"_new",
    }]}])
    paused = SafeRefactorAgent(llm_client=llm, audit_root=tmp_path).run(RefactorRequest(
        repo_path=str(repo), goal="Rename private helper", scope_paths=["mod.py"],
        target_symbol="_old", new_symbol_name="_new", keep_workspace=True,
    ))
    assert paused.status == "awaiting_approval", paused.reason
    assert module._ACTIVE_SESSIONS[paused.thread_id]["sqlite_conn"] is None
    module._ACTIVE_SESSIONS.clear()
    return repo, source, paused


def _payload(paused):
    return {"thread_id":paused.thread_id, "request_id":paused.pending_approval.request_id,
            "payload_fingerprint":paused.pending_approval.payload_fingerprint,
            "decision":"approve", "approver":"reviewer"}


def test_default_sqlite_resume_after_new_instance_and_replay_rejected(tmp_path, monkeypatch):
    repo, source, paused = _pause(tmp_path, monkeypatch)
    restarted = SafeRefactorAgent()
    final = restarted.resume(paused.thread_id, _payload(paused))
    assert final.status == "completed", final.reason
    assert "_new" in final.final_diff
    assert restarted.node_call_counts == {"init_and_baseline":0, "plan_steps":0}
    assert (repo / "mod.py").read_text(encoding="utf-8") == source
    with pytest.raises(KeyError):
        SafeRefactorAgent().resume(paused.thread_id, _payload(paused))
    safe_rmtree(Path(paused.owned_workspace_path))


def test_restart_rejects_forged_payload_fingerprint(tmp_path, monkeypatch):
    repo, source, paused = _pause(tmp_path, monkeypatch)
    workspace = Path(paused.owned_workspace_path)
    before = (workspace / "mod.py").read_bytes()
    payload = _payload(paused)
    payload["payload_fingerprint"] = "forged"
    final = SafeRefactorAgent().resume(paused.thread_id, payload)
    assert final.status == "rejected", final.reason
    assert (workspace / "mod.py").read_bytes() == before
    assert (repo / "mod.py").read_text(encoding="utf-8") == source
    safe_rmtree(workspace)


def test_new_run_cannot_overwrite_persisted_thread(tmp_path, monkeypatch):
    repo, source, paused = _pause(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="thread_id already exists"):
        SafeRefactorAgent().run(RefactorRequest(
            repo_path=str(repo), goal="New run", thread_id=paused.thread_id,
        ))
    payload = _payload(paused)
    payload["decision"] = "reject"
    assert SafeRefactorAgent().resume(paused.thread_id, payload).status == "rejected"
    assert (repo / "mod.py").read_text(encoding="utf-8") == source
    safe_rmtree(Path(paused.owned_workspace_path))


@pytest.mark.parametrize("tamper", ["missing", "changed"])
def test_restart_fails_closed_if_workspace_missing_or_changed(tmp_path, monkeypatch, tamper):
    repo, source, paused = _pause(tmp_path, monkeypatch)
    workspace = Path(paused.owned_workspace_path)
    if tamper == "missing":
        safe_rmtree(workspace)
    else:
        (workspace / "mod.py").write_text("tampered = True\n", encoding="utf-8")
    final = SafeRefactorAgent().resume(paused.thread_id, _payload(paused))
    assert final.status == "blocked", final.reason
    assert (repo / "mod.py").read_text(encoding="utf-8") == source
    # No open connection should prevent Windows from renaming the database.
    db = tmp_path / "sessions.sqlite"
    db.rename(tmp_path / "closed.sqlite")
    if workspace.exists():
        safe_rmtree(workspace)


def test_checkpoint_location_precedence_and_validation(tmp_path, monkeypatch):
    from agent_system.subagents.safe_refactor_agent.session_store import resolve_default_checkpoint_db_path, checkpoint_connection
    monkeypatch.setenv("UC10_CHECKPOINT_DB", str(tmp_path / "env.sqlite"))
    assert resolve_default_checkpoint_db_path().name == "env.sqlite"
    assert resolve_default_checkpoint_db_path(tmp_path / "explicit.sqlite").name == "explicit.sqlite"
    for invalid in ["../escape.sqlite", "bad\x00path"]:
        with pytest.raises(ValueError):
            resolve_default_checkpoint_db_path(invalid)
    monkeypatch.delenv("UC10_CHECKPOINT_DB")
    assert resolve_default_checkpoint_db_path().name == "uc10_sessions.sqlite"
    db = tmp_path / "lease.sqlite"
    with pytest.raises(RuntimeError):
        with checkpoint_connection(db) as conn:
            conn.execute("CREATE TABLE sample(id)")
            raise RuntimeError("fault")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_checkpoint_path_rejects_link_ancestor(tmp_path, monkeypatch):
    from agent_system.subagents.safe_refactor_agent import session_store
    # Exercise junction detection without requiring Windows symlink privileges.
    monkeypatch.setattr(session_store, "_is_reparse_or_link", lambda p: p.name == "link")
    with pytest.raises(ValueError, match="symlinks or junctions"):
        session_store.resolve_default_checkpoint_db_path(tmp_path / "link" / "db.sqlite")


def test_corrupt_checkpoint_read_closes_connection(tmp_path):
    db = tmp_path / "corrupt.sqlite"
    db.write_bytes(b"not a sqlite database")
    with pytest.raises(sqlite3.DatabaseError):
        SafeRefactorAgent().resume("missing-thread", {"decision":"approve","approver":"reviewer"}, checkpoint_db_path=db)
    db.rename(tmp_path / "closed-corrupt.sqlite")
