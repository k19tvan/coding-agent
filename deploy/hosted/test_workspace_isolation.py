"""Two accounts, a real broker, and one local API process per assigned workspace.

Run after installing the backend dependencies:
    uv run --project backend --frozen python -B -m unittest discover -s deploy/hosted

Compose is mocked by the broker fixture. The test forwards each request to the
broker-selected process over loopback in place of nginx and the Docker network.
"""
from http.client import HTTPConnection
from importlib.util import find_spec
from io import BytesIO
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import unittest
from urllib.parse import urlencode
from zipfile import ZipFile

import test_account_http as broker


BACKEND = Path(__file__).resolve().parents[2] / "backend"
SERVE = """
from agent_system.interfaces.server import create_server
with create_server(port=0) as server:
    print(server.server_port, flush=True)
    server.serve_forever()
"""


@unittest.skipUnless(find_spec("python_multipart") and find_spec("langgraph"),
                     "run with the backend's locked Python environment")
class WorkspaceIsolationTests(unittest.TestCase):
    def setUp(self):
        self.gateway = broker.AccountHTTPTests()
        self.addCleanup(self.gateway.doCleanups)
        self.gateway.setUp()
        self.workers = {}

    def connect(self, user, cookie):
        desk = self.gateway.desk(user, cookie)
        root = self.gateway.root / desk
        (root / "demo").mkdir(parents=True)
        # Give each API separate storage and no inherited API credentials.
        env = {
            "PATH": os.defpath, "HOME": str(root), "PYTHONPATH": str(BACKEND / "src"),
            "LLM_PROVIDER": "fake", "RAG_EMBEDDER": "hash",
            "DEFAULT_REPO_PATH": str(root / "demo"),
            "AGENT_ALLOWED_REPO_ROOT": str(root / "demo"),
            "AGENT_WORKSPACE_NAME": desk,
            "AGENT_UPLOAD_ROOT": str(root / "uploads"),
            "OPENCUBEX_DB_PATH": str(root / "sessions.db"),
            "AGENT_CHECKPOINT_DB": str(root / "checkpoints.db"),
            "AGENT_AUDIT_LOG": str(root / "audit.jsonl"),
            "TRACE_DIR": str(root / "traces"),
            "AGENT_TRACE_DIR": str(root / "jobs"),
        }
        process = subprocess.Popen([sys.executable, "-B", "-c", SERVE], cwd=root, env=env,
                                   stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, timeout=10)
        self.addCleanup(process.kill)
        self.assertTrue(select.select([process.stdout], [], [], 45)[0], "API startup timed out")
        self.workers[desk] = int(process.stdout.readline())

    def api(self, credentials, path, body=None, *, method=None, status=200):
        user, cookie = credentials
        _, headers = self.gateway.request("/check", 204, cookie=cookie, account=user["id"])
        client = HTTPConnection("127.0.0.1", self.workers[headers["X-Desk"]], timeout=25)
        try:
            if isinstance(body, bytes):
                mime = "multipart/form-data; boundary=workspace-upload"
            else:
                mime = "application/json"
                if body is not None:
                    body = json.dumps(body).encode()
            verb = method or ("GET" if body is None else "POST")
            client.request(verb, "/api/" + path, body, {"Content-Type": mime, "X-Assigned-Desk": headers["X-Desk"]})
            with client.getresponse() as response:
                data = response.read()
                self.assertEqual(response.status, status, (verb, path))
                if response.headers.get_content_type() == "application/json":
                    return json.loads(data)
                return data
        finally:
            client.close()

    def upload(self, credentials, content):
        body = (
            b'--workspace-upload\r\nContent-Disposition: form-data; name="manifest"\r\n\r\n'
            b'{"name": "demo", "paths": ["main.py"]}\r\n'
            b'--workspace-upload\r\nContent-Disposition: form-data; name="files"; filename="file"\r\n'
            b'Content-Type: application/octet-stream\r\n\r\n' + content + b'\r\n--workspace-upload--\r\n'
        )
        return self.api(credentials, "repo/upload", body)["repo_path"]

    def test_manual_edit_is_scoped_to_the_account_and_project(self):
        first = self.gateway.authenticate(broker.DUY)
        second = self.gateway.authenticate(broker.AN)
        self.connect(*first)
        self.connect(*second)
        # Matching names and bytes must not make revisions interchangeable.
        paths = [self.upload(user, b"original") for user in (first, second)]
        sessions = [self.api(user, "sessions", {"repo_path": path})["id"]
                    for user, path in zip((first, second), paths)]
        files = ["repo/file?" + urlencode({"repo_path": path, "path": "main.py"}) for path in paths]
        revision = self.api(first, files[0])["edit_version"]
        body = {"path": "main.py", "confirmed": True, "version": revision, "content": "edited"}
        self.api(second, f"sessions/{sessions[0]}/save-file", body, status=404)
        self.api(second, f"sessions/{sessions[1]}/save-file", body, status=409)
        self.api(first, f"sessions/{sessions[0]}/save-file", body)
        self.assertEqual(self.api(first, files[0])["content"], "edited")
        self.assertEqual(self.api(second, files[1])["content"], "original")

    def test_account_bound_sessions_source_traces_and_approvals(self):
        first = self.gateway.authenticate(broker.DUY)
        second = self.gateway.authenticate(broker.AN)
        self.connect(*first)
        self.connect(*second)
        self.assertEqual(len(self.workers), 2)

        first_source, second_source = b"print('first')", b"print('second')"
        repo = self.upload(first, first_source)
        other_repo = self.upload(second, second_source)
        query = urlencode({"repo_path": repo})
        other_query = urlencode({"repo_path": other_repo})
        session = self.api(first, "sessions", {"repo_path": repo, "title": "First workspace"})
        sid = session["id"]
        job = self.api(first, "runs", {
            "session_id": sid, "kind": "fix", "body": {"title": "Review before applying"},
        })
        run = "runs/" + job["run_id"]
        self.assertIn(b"event: done", self.api(first, run + "/events"))
        self.assertTrue(self.api(first, run + "/trace")["trace"])
        approval = self.api(first, run)["result"]["approval"]["approval_id"]

        self.gateway.request("/check", 401, cookie=second[1], account=first[0]["id"])
        self.assertEqual(self.api(second, "sessions")["sessions"], [])
        self.assertEqual(self.api(second, "approvals")["approvals"], [])
        self.api(second, "sessions", {"repo_path": repo}, status=400)
        self.api(second, "sessions/" + sid, status=404)
        self.api(second, "sessions/" + sid, method="DELETE", status=404)
        for suffix in ("", "/trace", "/events"):
            self.api(second, run + suffix, status=404)
        self.api(second, f"approvals/{approval}/respond", {"decision": "reject"}, status=404)
        for route in ("repo/file?path=main.py&", "repo/tree?", "repo/download?"):
            self.api(second, route + query, status=400)
        self.api(first, "repo/file?path=main.py&" + other_query, status=400)

        # Restart only the broker and sign in again. Each cookie must resolve
        # to the original worker regardless of the order of subsequent requests.
        self.gateway.request("/auth/signout", 204, cookie=first[1], account=first[0]["id"], data={})
        self.gateway.stop()
        self.gateway.boot()
        self.gateway.request("/check", 401, cookie=first[1], account=first[0]["id"])
        login = {key: broker.DUY[key] for key in ("email", "password")}
        first = self.gateway.authenticate(login, path="/auth/signin")
        self.assertEqual(self.api(second, "sessions")["sessions"], [])
        self.assertEqual(self.api(first, "sessions/" + sid)["title"], "First workspace")
        pending = self.api(first, "approvals")["approvals"]
        self.assertEqual([(a["approval_id"], a["status"]) for a in pending], [(approval, "pending")])
        for account, params, source in ((first, query, first_source), (second, other_query, second_source)):
            self.assertEqual(self.api(account, "repo/file?path=main.py&" + params)["content"], source.decode())
            with ZipFile(BytesIO(self.api(account, "repo/download?" + params))) as archive:
                self.assertEqual(archive.read("main.py"), source)
