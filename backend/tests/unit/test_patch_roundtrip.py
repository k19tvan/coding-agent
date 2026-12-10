import pytest

from agent_system.interfaces.server import (
    ApiError, SessionStore, handle_apply_patch, handle_create_session, handle_revert_patch,
)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_confirmed_patch_roundtrip_and_conflict_retry(tmp_path, ending):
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

    edited = patched + b"# independent change" + ending
    paths[1].write_bytes(edited)
    rollback = {"backup_id": patch["backup_id"]}
    with pytest.raises(ApiError) as conflict:
        handle_revert_patch(session_id, rollback, store)
    assert conflict.value.status == 409
    assert [p.read_bytes() for p in paths] == [patched, edited]

    paths[1].write_bytes(patched)
    assert handle_revert_patch(session_id, rollback, store)["reverted"]
    assert [p.read_bytes() for p in paths] == [b"x = 1" + ending] * 2
