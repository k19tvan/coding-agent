import pytest

from agent_system.interfaces.server import (
    ApiError, SessionStore, handle_apply_patch, handle_create_session, handle_revert_patch,
)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_confirmed_patch_roundtrip_and_conflict_retry(tmp_path, ending, monkeypatch):
    monkeypatch.setenv("AGENT_PROTECTED_WORKSPACE", str(tmp_path))
    store = SessionStore()
    session_id = handle_create_session({"repo_path": str(tmp_path)}, store)["id"]
    paths = [tmp_path / "first.py", tmp_path / "second.py"]
    for path in paths:
        path.write_bytes(b"x = 1" + ending)
    diff = "".join(
        f"--- a/{p.name}\n+++ b/{p.name}\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
        for p in paths
    )
    patch = handle_apply_patch(session_id, {"diff": diff, "confirmed": True}, store)
    patched = b"x = 2" + ending
    assert [p.read_bytes() for p in paths] == [patched, patched]

    with pytest.raises(ApiError) as denied:
        handle_revert_patch(session_id, {"backup_id": patch["backup_id"]}, store)
    assert denied.value.status == 400
    assert [p.read_bytes() for p in paths] == [patched, patched]

    edited = patched + b"# independent change" + ending
    paths[1].write_bytes(edited)
    rollback = {"confirmed": True, "backup_id": patch["backup_id"]}
    with pytest.raises(ApiError) as conflict:
        handle_revert_patch(session_id, rollback, store)
    assert conflict.value.status == 409
    assert [p.read_bytes() for p in paths] == [patched, edited]

    paths[1].write_bytes(patched)
    assert handle_revert_patch(session_id, rollback, store)["reverted"]
    assert [p.read_bytes() for p in paths] == [b"x = 1" + ending] * 2


def test_restart_preserves_rollback_and_keep_decision(tmp_path):
    from agent_system.interfaces.server import handle_update_session

    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "item.py"
    source.write_bytes(b"x = 1\r\n")
    db_path = str(tmp_path / "sessions.sqlite")
    store = SessionStore(db_path=db_path)
    session_id = handle_create_session({"repo_path": str(repo)}, store)["id"]
    diff = "--- a/item.py\n+++ b/item.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    patch = handle_apply_patch(session_id, {"diff": diff, "confirmed": True}, store)
    bid = patch["backup_id"]
    handle_update_session(session_id, {"dismiss_rollback": bid}, store)
    reopened = SessionStore(db_path=db_path)
    receipt = reopened.get(session_id).detail(store=reopened)
    assert receipt["messages"][-1]["result"]["rollback_dismissed"] is True
    assert "patch_backups" not in receipt
    assert handle_revert_patch(session_id, {"confirmed": True, "backup_id": bid}, reopened)["reverted"]
    assert source.read_bytes() == b"x = 1\r\n"
    with pytest.raises(ApiError) as consumed:
        handle_revert_patch(session_id, {"confirmed": True, "backup_id": bid}, SessionStore(db_path=db_path))
    assert consumed.value.status == 404
