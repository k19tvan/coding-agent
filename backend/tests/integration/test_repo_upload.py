"""Exercise browser folder uploads, workspace selection and ZIP downloads over HTTP."""
import json
import threading
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile

import pytest

from agent_system.core.security.audit_logger import AuditLogger
from agent_system.interfaces import repo_upload
from agent_system.interfaces.server import Handler, SessionStore
from agent_system.subagents.issue_agent.tools.registry import default_registry
from tests.integration.test_khoi_http import post


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "demo").mkdir()
    monkeypatch.setenv("AGENT_ALLOWED_REPO_ROOT", str(tmp_path / "demo"))
    monkeypatch.setenv("AGENT_UPLOAD_ROOT", str(tmp_path / "uploads"))

    class TestHandler(Handler):
        store = SessionStore(db_path="")

    with ThreadingHTTPServer(("127.0.0.1", 0), TestHandler) as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def upload(base, paths, *contents):
    # FormData carries relative paths in the first field. All file names are identical.
    boundary = "----WebKitFormBoundaryRepoUpload"
    manifest = json.dumps({"name": "folder", "paths": paths}, ensure_ascii=False).encode()
    parts = [b'Content-Disposition: form-data; name="manifest"\r\n\r\n' + manifest]
    for content in contents:
        parts.append(
            b'Content-Disposition: form-data; name="files"; filename="file"\r\n'
            b"Content-Type: application/octet-stream\r\n\r\n" + content
        )
    separator = f"--{boundary}".encode()
    body = b"".join(separator + b"\r\n" + part + b"\r\n" for part in parts) + separator + b"--\r\n"
    request = Request(
        f"{base}/api/repo/upload", data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urlopen(request, timeout=10) as response:
        assert response.status == 200
        return json.load(response)


def download(base, repo_path):
    query = urlencode({"repo_path": repo_path}) if repo_path is not None else ""
    with urlopen(f"{base}/api/repo/download?{query}", timeout=10) as response:
        assert response.status == 200
        with ZipFile(BytesIO(response.read())) as archive:
            return {path: archive.read(path) for path in archive.namelist()}


def test_upload_open_in_explorer_create_session_and_download(app, tmp_path):
    path = "src/lời chào.py"
    source = "print('Xin chào')\n"
    files = {path: source.encode(), "README.md": b"# Project\r\n"}
    result = upload(app, list(files), *files.values())
    repo = result["repo_path"]
    assert Path(repo).is_relative_to(tmp_path / "uploads")
    assert result["name"] == "folder"
    assert result["file_count"] == 2
    assert result["skipped"] == 0
    assert post(app, "/api/sessions", {"repo_path": repo})["repo_path"] == repo

    query = urlencode({"repo_path": repo})
    with urlopen(f"{app}/api/repo/tree?{query}", timeout=10) as response:
        tree = json.load(response)["tree"]
        src = next(entry for entry in tree if entry["path"] == "src")
        assert [entry["path"] for entry in src["children"]] == [path]
    query = urlencode({"repo_path": repo, "path": path})
    with urlopen(f"{app}/api/repo/file?{query}", timeout=10) as response:
        assert json.load(response)["content"] == source
    assert download(app, repo) == files


@pytest.mark.parametrize("paths, part_count", [
    pytest.param(["ok.py", "../outside.py"], 2, id="traversal"),
    pytest.param(["ok.py", "ok.py"], 2, id="duplicate"),
    pytest.param(None, 2, id="absolute"),
    pytest.param(["ok.py", "missing.py"], 1, id="missing-part"),
    pytest.param(["ok.py"], 2, id="extra-part"),
    pytest.param("ok.py", 1, id="non-list"),
])
def test_invalid_manifest_leaves_no_partial_upload(app, tmp_path, paths, part_count):
    if paths is None:
        paths = ["ok.py", str(tmp_path / "outside.py")]
    with pytest.raises(HTTPError) as error:
        upload(app, paths, *([b"pass"] * part_count))
    assert error.value.code == 400
    assert not (tmp_path / "outside.py").exists()
    assert not list((tmp_path / "uploads").glob("*"))


def test_upload_and_download_both_filter_sensitive_and_binary_files(app):
    excluded = {".env": b"fixture", "cert.pem": b"fixture", "logo.png": b"image", "data.txt": b"a\x00b"}
    result = upload(app, ["main.py", *excluded], b"pass", *excluded.values())
    repo = Path(result["repo_path"])
    assert result["file_count"] == 1
    assert result["skipped"] == len(excluded)
    for path, content in excluded.items():
        assert not (repo / path).exists()
        (repo / path).write_bytes(content)
    (repo / "main.py").write_bytes(b"print(2)")
    assert download(app, repo) == {"main.py": b"print(2)"}


def test_only_completed_upload_roots_can_be_selected_or_downloaded(app, tmp_path):
    repo = Path(upload(app, ["src/main.py"], b"pass")["repo_path"])
    uploads = tmp_path / "uploads"
    unfinished = uploads / "unfinished"
    unfinished.mkdir()
    (unfinished / "main.py").write_bytes(b"pass")
    for path in (uploads, unfinished, repo / "src"):
        with pytest.raises(HTTPError) as error:
            post(app, "/api/sessions", {"repo_path": str(path)})
        assert error.value.code == 400
    for path in (None, tmp_path / "demo", uploads, unfinished, repo / "src"):
        with pytest.raises(HTTPError) as error:
            download(app, path)
        assert error.value.code in (400, 404)


def test_same_folder_name_does_not_overwrite_previous_upload(app):
    first = upload(app, ["main.py"], b"first")["repo_path"]
    second = upload(app, ["main.py"], b"second")["repo_path"]
    assert first != second
    assert download(app, first) == {"main.py": b"first"}
    assert download(app, second) == {"main.py": b"second"}


def test_download_reflects_only_confirmed_patch(app, tmp_path, monkeypatch):
    monkeypatch.setattr(default_registry, "audit_logger", AuditLogger(tmp_path / "audit_log.jsonl"))
    repo = upload(app, ["src/main.py"], b"x = 1\n")["repo_path"]
    session = post(app, "/api/sessions", {"repo_path": repo})
    route = f"/api/sessions/{session['id']}/apply-patch"
    diff = "--- a/src/main.py\n+++ b/src/main.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n"
    with pytest.raises(HTTPError) as error:
        post(app, route, {"diff": diff})
    assert error.value.code == 400
    assert json.load(error.value)["code"] == "confirmation_required"
    assert download(app, repo) == {"src/main.py": b"x = 1\n"}

    assert post(app, route, {"diff": diff, "confirmed": True})["applied"] is True
    assert download(app, repo) == {"src/main.py": b"x = 2\n"}


def test_uploaded_repo_overview_in_chat_and_rag(app, tmp_path, monkeypatch, request):
    from agent_system.core.config import config
    from agent_system.subagents.rag_agent.service import clear_rag_cache

    monkeypatch.setattr(config, "LLM_PROVIDER", "fake")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_CHECKPOINT_DB", str(tmp_path / "checkpoints.db"))
    monkeypatch.setenv("RAG_CACHE_DIR", str(tmp_path / "rag-cache"))
    monkeypatch.setenv("RAG_EMBEDDER", "hash")
    request.addfinalizer(clear_rag_cache)

    repo = upload(app, ["README.md", "docs/README.md"],
                  b"# Atlas\n\nMaps tidal currents.\n", b"# Documentation\nBuilds the docs.\n")["repo_path"]
    session_id = post(app, "/api/sessions", {"repo_path": repo})["id"]

    # Both endpoints must use the uploaded copy selected in the session.
    for question in ("project này làm gì ở trong này", "thư mục này làm gì"):
        chat = post(app, f"/api/sessions/{session_id}/messages", {"content": question})["assistant_message"]
        assert chat["route"] == "rag_agent"
        rag = post(app, "/api/rag/query", {"session_id": session_id, "query": question})
        assert rag["grounded"] and not rag["insufficient_evidence"]
        for answer, citations, trace in (
            (chat["content"], chat["citations"], chat["result"]["trace"]),
            (rag["answer"], rag["citations"], rag["trace"]),
        ):
            assert "Maps tidal currents." in answer
            assert [(c["file_path"], c["start_line"], c["end_line"]) for c in citations] == [
                ("README.md", 1, 3)
            ]
            assert sum(step["step"] == "rag_qa_start" for step in trace) == 1


def test_direct_bugfix_route_waits_for_sandbox_confirmation(app, tmp_path, monkeypatch):
    from agent_system.core.llm.client import FakeLLM
    from agent_system.interfaces import server
    from agent_system.orchestrator import run_chat_turn

    repo = upload(app, ["calc.py"], b"def add(a, b): return a - b\n")["repo_path"]
    session = post(app, "/api/sessions", {"repo_path": repo})
    route = f"/api/sessions/{session['id']}"

    def route_bugfix(turn):
        return run_chat_turn(
            turn, llm=FakeLLM(['{"route":"bugfix"}']), checkpoint_path=tmp_path / "checkpoints.db",
        )

    monkeypatch.setattr(server, "run_chat_turn", route_bugfix)
    message = post(app, route + "/messages", {"content": "Fix add() in calc.py"})["assistant_message"]
    assert message["route"] == "bugfix_agent"
    assert message["result"]["status"] == "needs_user"
    assert message["result"]["repo_path"] == repo
    steps = {entry["step"] for entry in message["result"]["trace"]}
    assert "bugfix_confirmation_required" in steps
    assert not steps.intersection({"bugfix_start", "tool_call", "specialist_start"})
    response = post(app, route + "/fix", {"title": "Fix add", "confirmed": "false"})
    assert response["approval_required"]
    assert download(app, repo)["calc.py"].endswith(b"return a - b\n")


@pytest.mark.parametrize("limit, maximum, status", [
    ("MAX_FILES", 1, 400),
    ("MAX_FILE_BYTES", 3, 400),
    ("MAX_TOTAL_BYTES", 6, 400),
    ("MAX_REQUEST_BYTES", 128, 413),
])
def test_upload_rejects_excess_files_or_bytes_atomically(app, monkeypatch, tmp_path, limit, maximum, status):
    monkeypatch.setattr(repo_upload, limit, maximum)
    with pytest.raises(HTTPError) as error:
        upload(app, ["a.py", "b.py"], b"a=1", b"b=2\n")
    assert error.value.code == status
    assert not list((tmp_path / "uploads").glob("*"))


def test_copy_quota_preserves_existing_repo(app, tmp_path, monkeypatch):
    monkeypatch.setattr(repo_upload, "MAX_COPIES", 1)
    repo = Path(upload(app, ["main.py"], b"first")["repo_path"])
    with pytest.raises(HTTPError) as error:
        upload(app, ["main.py"], b"second")
    assert error.value.code == 400
    assert list((tmp_path / "uploads").iterdir()) == [repo.parent]
    assert download(app, repo) == {"main.py": b"first"}


def test_download_filters_credentials_added_after_upload(app):
    repo = Path(upload(app, ["main.py"], b"pass")["repo_path"])
    (repo / "credentials.json").write_bytes(b"{}")
    (repo / "config.py").write_bytes(b'api_key = "synthetic-test-value"')
    assert download(app, repo) == {"main.py": b"pass"}


def test_download_skips_file_and_directory_symlinks(app, tmp_path):
    repo = Path(upload(app, ["main.py"], b"pass")["repo_path"])
    outside = tmp_path / "demo" / "other.py"
    outside.write_bytes(b"outside")
    try:
        (repo / "link.py").symlink_to(outside)
        (repo / "linked").symlink_to(outside.parent, target_is_directory=True)
    except PermissionError:
        pytest.skip("Creating symlinks requires extra privileges on this host")
    assert download(app, repo) == {"main.py": b"pass"}


def test_restricted_server_requires_explicit_upload_root(app, tmp_path, monkeypatch):
    repo = upload(app, ["main.py"], b"pass")["repo_path"]
    monkeypatch.delenv("AGENT_UPLOAD_ROOT")
    monkeypatch.setenv("HOME", str(tmp_path))
    with pytest.raises(HTTPError) as error:
        upload(app, ["other.py"], b"pass")
    assert error.value.code == 400
    with pytest.raises(HTTPError) as error:
        download(app, repo)
    assert error.value.code == 400
    with pytest.raises(HTTPError) as error:
        post(app, "/api/sessions", {"repo_path": repo})
    assert error.value.code == 400
