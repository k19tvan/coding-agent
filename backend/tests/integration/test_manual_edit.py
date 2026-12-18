"""Check the editor through the same session and repository API used by the browser."""
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

from agent_system.interfaces import manual_edit
from tests.integration.test_khoi_http import app, post  # noqa: F401


@pytest.fixture
def workspace(app, tmp_path, monkeypatch):
    base, store = app
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setenv("AGENT_ALLOWED_REPO_ROOT", str(root))
    monkeypatch.setenv("AGENT_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    session = store.create(str(root))
    return base, root, session


def read(workspace, name="main.py"):
    base, root, session = workspace
    query = urlencode(dict(repo_path=root, path=name, session_id=session.id))
    with urlopen(f"{base}/api/repo/file?{query}", timeout=10) as response:
        return json.load(response)


def save(workspace, **body):
    base, _, session = workspace
    return post(base, f"/api/sessions/{session.id}/save-file", body)


@pytest.mark.parametrize("original,updated,expected", [
    (b"x = 1\n", "x = 2", b"x = 2"),
    (b"\xef\xbb\xbfhello\r\n", "café\n", "\ufeffcafé\r\n".encode()),
    (b"a", "", b""),
    (b"", "   \n", b"   \n"),
])
def test_manual_save(workspace, original, updated, expected):
    _, root, session = workspace
    target = root / "main.py"
    target.write_bytes(original)
    mode = target.stat().st_mode
    version = read(workspace)["edit_version"]
    result = save(workspace, path="main.py", content=updated, confirmed=True, version=version)
    assert target.read_bytes() == expected
    assert result["edit_version"] == read(workspace)["edit_version"] != version
    assert target.stat().st_mode == mode
    assert not session.messages


def test_concurrent_changes_and_explicit_reload(workspace):
    _, root, _ = workspace
    target = root / "main.py"
    target.write_text("one")
    body = dict(path="main.py", confirmed=True, content="mine", version=read(workspace)["edit_version"])
    target.write_text("theirs")
    with pytest.raises(HTTPError) as err:
        save(workspace, **body)
    assert err.value.code == 409 and target.read_text() == "theirs"
    body["version"] = read(workspace)["edit_version"]
    save(workspace, **body)
    assert target.read_text() == "mine"


def test_no_override_unconfirmed_or_cross_file_save(workspace):
    _, root, session = workspace
    for name in ("main.py", "other.py"):
        (root / name).write_text("same")
    body = dict(path="main.py", confirmed=True, content="changed", version=read(workspace)["edit_version"])
    for delta in (dict(confirmed=False), dict(confirmed="true"), dict(repo_path=str(root.parent)),
                  dict(path="other.py"), dict(content=123), dict(content="a\x00b"),
                  dict(content="x" * (manual_edit.MAX_BYTES + 1)),
                  dict(content="api_key = '" + "synthetic" * 3 + "'")):
        with pytest.raises(HTTPError) as err:
            save(workspace, **(body | delta))
        assert err.value.code in {400, 409}
    session.busy = True
    with pytest.raises(HTTPError) as err:
        save(workspace, **body)
    assert err.value.code == 409
    assert all(p.read_text() == "same" for p in root.iterdir())


@pytest.mark.parametrize("path", ["../x", "/tmp/x", "D:/x", "dir/../main.py", ".git/config", ".env", "new.py"])
def test_blocked_destinations(workspace, path):
    _, root, _ = workspace
    (root / "main.py").write_text("untouched")
    with pytest.raises(HTTPError) as err:
        save(workspace, path=path, confirmed=True, content="changed", version=read(workspace)["edit_version"])
    assert err.value.code in {400, 409}
    assert [p.name for p in root.iterdir()] == ["main.py"]


def test_symlink_swap_after_open(workspace):
    _, root, _ = workspace
    target = root / "main.py"
    target.write_text("same")
    version = read(workspace)["edit_version"]
    outside = root.parent / "outside.py"
    target.rename(outside)
    target.symlink_to(outside)
    with pytest.raises(HTTPError):
        save(workspace, path="main.py", confirmed=True, content="no", version=version)
    assert outside.read_text() == "same" and target.is_symlink()


@pytest.mark.parametrize("raw", [b"a\x00b", b"\xff", b"a\nb\r\n", b"x" * (manual_edit.MAX_BYTES + 1)])
def test_readonly_text(workspace, raw):
    (workspace[1] / "main.py").write_bytes(raw)
    assert read(workspace)["edit_version"] is None


def test_save_rejects_untrusted_request(workspace):
    base, root, session = workspace
    (root / "main.py").write_text("untouched")
    patch = dict(confirmed=True, path="main.py", content="edit", version=read(workspace)["edit_version"])
    req = Request(f"{base}/api/sessions/{session.id}/save-file", data=json.dumps(patch).encode(),
                  headers={"Content-Type": "application/json", "Sec-Fetch-Site": "cross-site"})
    with pytest.raises(HTTPError) as err:
        urlopen(req, timeout=10)
    assert err.value.code == 403 and (root / "main.py").read_text() == "untouched"


def test_upload_visible_in_other_chat_and_export(workspace, monkeypatch):
    from tests.integration.test_repo_upload import download, upload

    base, root, session = workspace
    monkeypatch.setenv("AGENT_UPLOAD_ROOT", str(root.parent / "uploads"))
    name = "src/main.py"
    repo = upload(base, [name], b"pass")["repo_path"]
    first, second = [post(base, "/api/sessions", {"repo_path": repo})["id"] for _ in range(2)]

    def opened(sid):
        query = urlencode(dict(repo_path=repo, path=name, session_id=sid))
        with urlopen(f"{base}/api/repo/file?{query}", timeout=10) as response:
            return json.load(response)

    version = opened(first)["edit_version"]
    body = dict(path=name, confirmed=True, version=version, content="print(12345)")
    (root / "src").mkdir()
    (root / name).write_bytes(b"pass")
    with pytest.raises(HTTPError) as err:
        post(base, f"/api/sessions/{session.id}/save-file", body)
    assert err.value.code == 409
    assert (root / name).read_bytes() == b"pass"
    post(base, f"/api/sessions/{first}/save-file", body)
    assert opened(second)["content"] == body["content"]
    assert download(base, repo) == {name: body["content"].encode()}
    audit = (root.parent / "audit.jsonl").read_text()
    assert "web_manual_edit" in audit and body["content"] not in audit
    monkeypatch.setattr(manual_edit.repo_upload, "MAX_TOTAL_BYTES", len(body["content"]))
    with pytest.raises(HTTPError) as err:
        post(base, f"/api/sessions/{second}/save-file",
             dict(body, version=opened(second)["edit_version"], content="too big for archive"))
    assert err.value.code == 400 and download(base, repo)[name] == body["content"].encode()


def test_staging_failure_keeps_original(workspace, monkeypatch):
    _, root, _ = workspace
    target = root / "main.py"
    target.write_bytes(b"original")
    version = read(workspace)["edit_version"]

    def failed_replace(*args, **kwargs):
        raise OSError("disk unavailable")

    monkeypatch.setattr(os, "replace", failed_replace)
    with pytest.raises(HTTPError) as err:
        save(workspace, path="main.py", confirmed=True, content="edit", version=version)
    assert err.value.code == 400 and target.read_bytes() == b"original"
    assert list(root.iterdir()) == [target]


def test_hardlink_and_readonly(workspace):
    _, root, _ = workspace
    target = root / "main.py"
    target.write_bytes(b"original")
    link = root / "alias.py"
    link.hardlink_to(target)
    assert read(workspace)["edit_version"] is None
    link.unlink()
    target.chmod(0o444)
    assert read(workspace)["edit_version"] is None


def test_unconfigured_server_requires_project(workspace, monkeypatch):
    _, root, _ = workspace
    (root / "main.py").write_bytes(b"original")
    monkeypatch.delenv("AGENT_ALLOWED_REPO_ROOT")
    monkeypatch.delenv("DEFAULT_REPO_PATH", raising=False)
    assert read(workspace)["edit_version"] is None
    (root / ".git").mkdir()
    assert read(workspace)["edit_version"]
