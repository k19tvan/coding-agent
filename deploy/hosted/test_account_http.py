"""Exercise the broker's real Unix socket, HTTP handlers and both SQLite stores."""
from http.client import HTTPConnection
from http.cookies import SimpleCookie
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

import workspaces as ws
from accounts import AccountStore


OWNER = "e" * 64
SID = "__Host-se373sid"
DUY = dict(name="Trần Duy", email="duy@example.org", password="demo password")
AN = dict(name="An", email="an@example.org", password="other password")


class AccountHTTPTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.socket = str(self.root / "ws.sock")
        docker = patch.object(ws, "compose")
        self.compose = docker.start()
        self.addCleanup(docker.stop)
        disk = patch.object(ws.shutil, "disk_usage", return_value=Mock(free=20_000_000_000))
        disk.start()
        self.addCleanup(disk.stop)
        self.boot()
        self.addCleanup(self.stop)

    def boot(self):
        self.server = ws.Server(self.socket, ws.Handler)
        self.server.pool = ws.WorkspacePool(self.root / "desks.sqlite", ws.digest(OWNER))
        self.server.accounts = AccountStore(self.root / "accounts.sqlite")
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.server.pool.db.close()
        self.server.accounts.db.close()
        Path(self.socket).unlink(missing_ok=True)

    def request(self, path, status=200, *, data=None, cookie="", account=None, headers=None):
        fields = {"Cookie": cookie}
        if account is not None:
            fields["X-Workspace-Account"] = account
        if data is not None:
            fields.update({"Content-Type": "application/json", "X-Account-Request": "1"})
        for key, value in (headers or {}).items():
            if value is None:
                fields.pop(key, None)
            else:
                fields[key] = value
        client = HTTPConnection("localhost")
        try:
            client.sock = socket.socket(socket.AF_UNIX)
            client.sock.settimeout(8)
            client.sock.connect(self.socket)
            if data is None:
                client.request("GET", path, headers=fields)
            else:
                try:
                    client.request("POST", path, body=json.dumps(data).encode(), headers=fields)
                except BrokenPipeError:
                    # Header validation can reject the request before the body is sent.
                    # Still require the complete HTTP response and check it below.
                    if status not in (403, 413, 415):
                        raise
            with client.getresponse() as response:
                body = response.read()
                self.assertEqual(response.status, status, path)
                self.assertIn("no-store", response.headers.get("Cache-Control", ""))
                if status >= 400:
                    self.assertIsNone(response.headers.get("X-Desk"))
                return (json.loads(body) if body else None), response.headers
        finally:
            client.close()

    def authenticate(self, data, *, path="/auth/signup", **kwargs):
        body, headers = self.request(path, data=data, **kwargs)
        self.assertEqual(set(body["user"]), {"id", "name", "email"})
        self.assertEqual(body["user"]["email"], data["email"])
        cookies = SimpleCookie()
        for field in headers.get_all("Set-Cookie", []):
            cookies.load(field)
        session = cookies[SID]
        self.assertTrue(session["secure"] and session["httponly"])
        self.assertEqual(session["path"], "/")
        self.assertFalse(session["domain"])
        self.assertEqual(session["samesite"].lower(), "strict")
        if data.get("importWorkspace"):
            self.assertEqual(cookies["__Host-se373"]["max-age"], "0")
        return body["user"], f"{SID}={session.value}"

    def desk(self, user, cookie):
        self.request("/start", 204, cookie=cookie, account=user["id"])
        _, headers = self.request("/check", 204, cookie=cookie, account=user["id"])
        self.assertTrue(headers.get("X-Desk"))
        return headers["X-Desk"]

    def test_starter_path_only_for_authenticated_account_at_start(self):
        first, a = self.authenticate(DUY)
        second, b = self.authenticate(AN)
        key = "X-Workspace-Starter"
        with patch.object(ws, "ROOT", self.root):
            self.assertNotIn(key, self.request("/start", 204, cookie=a, account=first["id"])[1])
            seed = self.root / "demo2-seed"
            seed.mkdir()
            (seed / "manifest.json").write_text("{}")
            self.assertNotIn(key, self.request("/start", 401, cookie=a, account=second["id"])[1])
            self.assertNotIn(key, self.request("/identity", 204, cookie=a, account=first["id"])[1])
            self.compose.assert_not_called()
            paths = []
            for user, cookie in [(first, a), (second, b), (first, a)]:
                _, headers = self.request("/start", 204, cookie=cookie, account=user["id"])
                self.assertNotIn("X-Workspace-Empty", headers)
                self.assertNotIn("X-Desk", headers)
                _, check = self.request("/check", 204, cookie=cookie, account=user["id"])
                self.assertNotIn(key, check)
                folder = ws.digest("sim2real-demo-2:" + check["X-Desk"])[:32]
                self.assertEqual(headers[key], f"/app/backend/data/uploads/{folder}/demo-2")
                paths.append(headers[key])
            self.assertNotEqual(paths[0], paths[1])
            self.assertEqual(paths[0], paths[2])
            self.assertEqual(self.compose.call_count, 2)

    def test_restart_second_browser_and_signout(self):
        me, _ = self.request("/auth/me")
        self.assertEqual(me, {"user": None, "canImport": False})
        user, browser = self.authenticate(DUY)
        desk = self.desk(user, browser)
        self.stop()
        self.boot()
        self.assertEqual(self.request("/auth/me", cookie=browser)[0]["user"], user)
        login = dict(email=DUY["email"], password=DUY["password"])
        other_user, other = self.authenticate(login, path="/auth/signin")
        self.assertEqual(user, other_user)
        self.assertNotEqual(browser, other)
        self.assertEqual(self.desk(other_user, other), desk)
        _, headers = self.request("/auth/signout", 204, data={}, cookie=browser, account=user["id"])
        self.assertIn("max-age=0", headers["Set-Cookie"].lower())
        self.assertIsNone(self.request("/auth/me", cookie=browser)[0]["user"])
        self.request("/check", 401, cookie=browser)
        self.request("/start", 401, cookie=browser, account=user["id"])
        self.assertEqual(self.request("/check", 204, cookie=other, account=user["id"])[1]["X-Desk"], desk)

    def test_different_accounts_and_stale_browser_tabs(self):
        first, one = self.authenticate(DUY)
        second, two = self.authenticate(AN)
        self.assertNotEqual(self.desk(first, one), self.desk(second, two))
        self.request("/start", 401, cookie=one)
        self.request("/check", 401, cookie=one)
        self.request("/identity", 401, cookie=one)
        self.request("/auth/signout", 401, data={}, cookie=two, account=first["id"])
        for path in ("/start", "/check"):
            self.request(path, 401, cookie=two, account=first["id"])
            self.request(path, 401, cookie=f"{SID}={'a' * 64}", account=first["id"])
            self.request(path, 401, account=second["id"])
        login = dict(email=AN["email"], password=DUY["password"])
        error, _ = self.request("/auth/signin", 401, data=login, cookie=one)
        self.assertEqual(error, {"code": "invalid_credentials"})
        self.request("/check", 204, cookie=one, account=first["id"])
        login["password"] = AN["password"]
        _, replaced = self.authenticate(login, path="/auth/signin", cookie=one)
        self.request("/check", 401, cookie=one)
        self.request("/check", 204, cookie=replaced, account=second["id"])

    def test_untrusted_registration_and_request_limits(self):
        for path in ("/auth/signup", "/auth/signin", "/auth/signout"):
            self.request(path, 403, data={}, headers={"X-Account-Request": None})
        self.request("/auth/signup", 415, data=DUY, headers={"Content-Type": "text/plain"})
        self.request("/auth/signup", 413, data=dict(DUY, name="x" * 8193))
        self.request("/auth/signup", 400, data=dict(DUY, visitor=ws.digest(OWNER)))
        self.request("/auth/signup", 400, data=dict(DUY, importWorkspace="true"))
        self.request("/auth/signup", 409, data=dict(DUY, importWorkspace=True))
        self.authenticate(DUY)
        self.compose.assert_not_called()

    def test_guest_workspace_requires_explicit_single_use_import(self):
        token = "b" * 64
        guest = f"__Host-se373={token}"
        original = self.server.pool.allocate(ws.digest(token), create=True)
        self.request("/check", 401, cookie=guest)
        self.assertTrue(self.request("/auth/me", cookie=guest)[0]["canImport"])
        user, cookie = self.authenticate(AN, cookie=guest)
        self.assertNotEqual(self.desk(user, cookie), original)
        self.request("/auth/signup", 409, cookie=f"{guest}; {cookie}", data=dict(DUY, importWorkspace=True))
        user, cookie = self.authenticate(dict(DUY, importWorkspace=True), cookie=guest)
        self.assertEqual(self.desk(user, cookie), original)
        self.assertFalse(self.request("/auth/me", cookie=guest)[0]["canImport"])
        third = dict(AN, email="third@example.org", importWorkspace=True)
        self.request("/auth/signup", 409, cookie=guest, data=third)

    def test_owner_restore_requires_proof_and_consent(self):
        proof = {"X-Restore": OWNER}
        wrong = {"X-Restore": "0" * 64}
        self.assertFalse(self.request("/auth/me", headers=wrong)[0]["canImport"])
        self.assertTrue(self.request("/auth/me", headers=proof)[0]["canImport"])
        user, cookie = self.authenticate(dict(DUY, importWorkspace=True), headers=proof)
        self.assertEqual(self.desk(user, cookie), ws.OWNER_CONTAINER)
        self.request("/auth/signup", 409, data=dict(AN, importWorkspace=True), headers=proof)
        self.compose.assert_not_called()

    def test_signup_login_and_shared_info_do_not_start_a_worker(self):
        user, cookie = self.authenticate(DUY)
        fields = {"cookie": cookie, "account": user["id"]}
        self.assertEqual(self.request("/start", 204, **fields)[1]["X-Workspace-Empty"], "1")
        self.assertEqual(self.request("/identity", 204, **fields)[1]["X-Desk"], ws.OWNER_CONTAINER)
        self.compose.assert_not_called()
        self.request("/check", 204, **fields)
        self.assertIsNone(self.request("/start", 204, **fields)[1].get("X-Workspace-Empty"))
        self.compose.assert_called_once()

    def test_logout_during_cold_start_does_not_authorize_request(self):
        user, cookie = self.authenticate(DUY)
        self.compose.side_effect = lambda *_: self.server.accounts.signout(cookie.split("=", 1)[1])
        self.request("/check", 401, cookie=cookie, account=user["id"])

    def test_start_failure_preserves_session_and_allows_retry(self):
        user, cookie = self.authenticate(DUY)
        self.compose.side_effect = RuntimeError("workspace unavailable")
        with patch("builtins.print"):
            self.request("/check", 503, cookie=cookie, account=user["id"])
        self.assertEqual(self.request("/auth/me", cookie=cookie)[0]["user"], user)
        self.compose.side_effect = None
        self.assertNotEqual(self.desk(user, cookie), ws.OWNER_CONTAINER)


if __name__ == "__main__":
    unittest.main()
