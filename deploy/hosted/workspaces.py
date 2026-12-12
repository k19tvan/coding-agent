"""Isolated Docker workspaces. Only nginx connects through the local Unix socket."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socketserver
import sqlite3
import subprocess
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Isolated Python (-I) excludes the directory of the script. Import only
# from the operator-owned runtime path, never a workspace or checkout.
sys.path.insert(0, str(ROOT))
from accounts import AccountError, AccountStore, SESSION_TTL

COOKIE = "__Host-se373"
SESSION_COOKIE = "__Host-se373sid"
OWNER_CONTAINER = "se373-nhom20-app-1"
SLOTS = range(1, 7)
MAX_VISITORS = 64
SPARES = 2
IDLE = 1800
DOCKER = ["docker", "-H", f"unix:///run/user/{os.getuid()}/docker.sock"]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def name_for(key):
    if not re.fullmatch("[0-9a-f]{64}", key):
        raise ValueError("Invalid workspace")
    return "se373-guest-" + key[:24]


def compose(key, slot, *cmd):
    if slot not in SLOTS:
        raise ValueError("Invalid network")
    name = name_for(key)
    args = [*DOCKER, "compose", "--project-directory", str(ROOT), "-p", name, "-f", str(ROOT / "guest.yaml"), *cmd]
    subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   timeout=70, check=True, env=dict(os.environ, GUEST_NAME=name,
                   GUEST_NET="se373-nhom20_desk" + str(slot)))


class WorkspacePool:
    """Only an unclaimed workspace can be assigned to a new account.

    The project ID permanently identifies its volumes. Losing a compute slot
    never clears a workspace binding, even after the service restarts.
    """
    def __init__(self, path, owner):
        self.owner = owner
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.changed = threading.Condition()
        self.busy = set()
        self.ready = set()
        self.refill = threading.Event()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("CREATE TABLE IF NOT EXISTS guests(id TEXT PRIMARY KEY, slot INTEGER UNIQUE, seen INTEGER)")
            if "visitor" not in {row[1] for row in self.db.execute("PRAGMA table_info(guests)")}:
                self.db.execute("ALTER TABLE guests ADD COLUMN visitor TEXT")
                self.db.execute("UPDATE guests SET visitor=id")
            self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS by_visitor ON guests(visitor)")

    def refresh(self):
        # Reconcile only projects that did not change while docker ps ran.
        with self.changed:
            snapshot = {key for key, in self.db.execute("SELECT id FROM guests WHERE slot IS NOT NULL")} - self.busy
            previously_ready = self.ready.copy()
        names = subprocess.check_output(
            [*DOCKER, "ps", "--filter", "health=healthy", "--filter", "name=se373-guest-",
             "--format", "{{.Names}}"], text=True, timeout=8).splitlines()
        with self.changed:
            for key in snapshot - self.busy:
                if name_for(key) in names:
                    self.ready.add(key)
                elif key in previously_ready:
                    self.ready.discard(key)

    def _free_slot(self):
        used = {s for s, in self.db.execute("SELECT slot FROM guests")}
        return next((s for s in SLOTS if s not in used), None)

    def _new(self, slot):
        if (self.db.execute("SELECT count(*) FROM guests").fetchone()[0] >= MAX_VISITORS
                or shutil.disk_usage(ROOT).free < 8_000_000_000):
            return None
        key = secrets.token_hex(32)
        with self.db:
            self.db.execute("INSERT INTO guests(id, slot, seen) VALUES(?,?,0)", (key, slot))
        return key

    def _start(self, key, slot):
        # Never hold the database lock during Docker startup.
        try:
            compose(key, slot, "up", "-d", "--pull", "never", "--no-build", "--wait", "--wait-timeout", "45")
            with self.changed:
                self.ready.add(key)
        finally:
            with self.changed:
                self.busy.remove(key)
                self.changed.notify_all()

    def warm_one(self):
        with self.changed:
            spare = self.db.execute("SELECT id, slot FROM guests WHERE visitor IS NULL").fetchall()
            for key, slot in spare:
                if key not in self.ready and key not in self.busy:
                    break
            else:
                if len(spare) >= SPARES:
                    return False
                slot = self._free_slot()
                if slot is None or (key := self._new(slot)) is None:
                    return False
            self.busy.add(key)
        self._start(key, slot)
        return True

    def maintain(self):
        while True:
            self.refill.clear()
            try:
                self.refresh()
                while self.warm_one():
                    pass
            except Exception as exc:
                print("Workspace warm-up:", type(exc).__name__, flush=True)
            self.refill.wait(30)

    def _release(self, key, slot, unused):
        try:
            # A returning browser can reclaim an unused spare. Previously
            # assigned storage is detached and kept under its original ID.
            cmd = ["down", "--timeout", "8"]
            if unused:
                cmd.append("--volumes")
            compose(key, slot, *cmd)
            with self.changed, self.db:
                if unused:
                    self.db.execute("DELETE FROM guests WHERE id=? AND visitor IS NULL", (key,))
                else:
                    self.db.execute("UPDATE guests SET slot=NULL WHERE id=?", (key,))
        finally:
            with self.changed:
                self.ready.discard(key)
                self.busy.remove(key)
                self.changed.notify_all()

    def allocate(self, visitor, create=False):
        if hmac.compare_digest(visitor, self.owner):
            return OWNER_CONTAINER
        deadline = time.monotonic() + 50
        while time.monotonic() < deadline:
            with self.changed:
                now = int(time.time())
                row = self.db.execute("SELECT id, slot, seen FROM guests WHERE visitor=?", (visitor,)).fetchone()
                if row:
                    key, slot, seen = row
                    if key in self.busy:
                        self.changed.wait(1)
                        continue
                    if slot and key in self.ready:
                        if now - seen >= 15:
                            with self.db:
                                self.db.execute("UPDATE guests SET seen=? WHERE id=?", (now, key))
                        return name_for(key)
                elif not create:
                    return None
                else:
                    spare = self.db.execute("SELECT id, slot FROM guests WHERE visitor IS NULL").fetchall()
                    for key, slot in spare:
                        if key in self.ready and key not in self.busy:
                            with self.db:
                                update = self.db.execute(
                                    "UPDATE guests SET visitor=?,seen=? WHERE id=? AND visitor IS NULL",
                                    (visitor, now, key))
                                if update.rowcount != 1:
                                    raise RuntimeError("Workspace already assigned")
                            self.refill.set()
                            return name_for(key)
                    # If startup is underway, wait for a ready workspace.
                    if spare:
                        self.refill.set()
                        self.changed.wait(1)
                        continue
                    if self.db.execute("SELECT count(*) FROM guests").fetchone()[0] >= MAX_VISITORS:
                        raise RuntimeError("Workspace capacity reached")
                    slot = None

                slot = slot or self._free_slot()
                if slot is not None:
                    if row:
                        with self.db:
                            self.db.execute("UPDATE guests SET slot=?, seen=? WHERE id=?", (slot, now, key))
                    else:
                        key = self._new(slot)
                        if not key:
                            raise RuntimeError("Workspace capacity reached")
                    self.busy.add(key)
                    release = False
                else:
                    candidates = self.db.execute(
                        "SELECT id,slot,visitor IS NULL FROM guests WHERE slot IS NOT NULL "
                        "AND (visitor IS NULL OR seen <= ?) ORDER BY seen", (now - IDLE,))
                    for key, slot, unused in candidates:
                        if key not in self.busy:
                            break
                    else:
                        if self.busy:
                            self.changed.wait(1)
                            continue
                        raise RuntimeError("All workspaces busy")
                    self.busy.add(key)
                    release = True
            if release:
                self._release(key, slot, unused)
            else:
                self._start(key, slot)
        raise TimeoutError("Workspace is still starting")

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Never log request paths, credentials or cookies.
        pass

    def reply(self, status, payload=None, *, target=None, token=None, imported=False):
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        if body:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "private, no-store")
        if target:
            self.send_header("X-Desk", target)
        flags = "Path=/; Secure; HttpOnly; SameSite=Strict"
        if token is not None:
            age = SESSION_TTL if token else 0
            self.send_header("Set-Cookie", f"{SESSION_COOKIE}={token}; {flags}; Max-Age={age}")
        if imported:
            self.send_header("Set-Cookie", f"{COOKIE}=; {flags}; Max-Age=0")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def cookie(self, key):
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return cookies[key].value if key in cookies else ""

    @staticmethod
    def public(user):
        return {k: user[k] for k in ("id", "name", "email")} if user else None

    def legacy(self):
        # The old browser secret can only attach a pre-existing, unclaimed
        # workspace during registration. It can never authorize application APIs.
        pool = self.server.pool
        restore = self.headers.get("X-Restore")
        raw = restore or self.cookie(COOKIE)
        if not re.fullmatch("[0-9a-f]{64}", raw):
            return None
        visitor = digest(raw)
        if not hmac.compare_digest(visitor, pool.owner):
            if restore:
                return None
            with pool.changed:
                if not pool.db.execute("SELECT 1 FROM guests WHERE visitor=?", (visitor,)).fetchone():
                    return None
        return None if self.server.accounts.claimed(visitor) else visitor

    def do_GET(self):
        if self.path not in ("/auth/me", "/start", "/check"):
            return self.reply(404)
        try:
            user = self.server.accounts.resolve(self.cookie(SESSION_COOKIE))
            if self.path == "/auth/me":
                return self.reply(200, {"user": self.public(user), "canImport": not user and bool(self.legacy())})
            boot = self.path == "/start"
            expected = self.headers.get("X-Workspace-Account")
            if not user or ((boot or expected is not None) and expected != user["id"]):
                return self.reply(401)
            name = self.server.pool.allocate(user["visitor"], create=boot)
            if not name:
                return self.reply(403)
            self.reply(204, target=None if boot else name)
        except Exception as exc:
            print("Workspace lookup:", type(exc).__name__, flush=True)
            self.reply(503, {"code": "unavailable"})

    def read_json(self):
        if self.headers.get("X-Account-Request") != "1":
            raise AccountError("forbidden", 403)
        if self.headers.get_content_type() != "application/json":
            raise AccountError("invalid_content_type", 415)
        size = self.headers.get("Content-Length", "")
        if not re.fullmatch("[0-9]{1,12}", size):
            raise AccountError("invalid_body")
        if int(size) > 8192:
            raise AccountError("too_large", 413)
        try:
            data = json.loads(self.rfile.read(int(size)).decode("utf-8"))
        except (ValueError, RecursionError):
            raise AccountError("invalid_body") from None
        if not isinstance(data, dict):
            raise AccountError("invalid_body")
        return data

    def do_POST(self):
        fields = {
            "/auth/signup": {"email", "password", "name", "importWorkspace"},
            "/auth/signin": {"email", "password"},
            "/auth/signout": set(),
        }
        if self.path not in fields:
            return self.reply(404)
        try:
            data = self.read_json()
            if data.keys() - fields[self.path]:
                raise AccountError("invalid_body")
            accounts = self.server.accounts
            previous = self.cookie(SESSION_COOKIE)
            if self.path == "/auth/signout":
                accounts.signout(previous)
                return self.reply(204, token="")
            visitor = None
            if self.path == "/auth/signup":
                if not isinstance(data.get("importWorkspace", False), bool):
                    raise AccountError("invalid_body")
                if data.get("importWorkspace"):
                    visitor = self.legacy()
                    if not visitor or accounts.resolve(previous):
                        raise AccountError("workspace_claimed", 409)
                user, token = accounts.signup(data.get("name"), data.get("email"), data.get("password"),
                                              legacy_visitor=visitor)
            else:
                user, token = accounts.signin(data.get("email"), data.get("password"))
            if previous:
                accounts.signout(previous)
            self.reply(200, {"user": self.public(user)}, token=token, imported=visitor is not None)
        except AccountError as exc:
            self.reply(exc.status, {"code": exc.code})
        except Exception as exc:
            print("Account request:", type(exc).__name__, flush=True)
            self.reply(503, {"code": "unavailable"})


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 64


def main():
    os.chdir(ROOT)
    os.umask(0o077)
    socket_path = ROOT / "control/ws.sock"
    owner = (ROOT / "private/owner.sha256").read_text().strip()
    if not re.fullmatch("[a-f0-9]{64}", owner):
        raise RuntimeError("Missing owner digest")
    pool = WorkspacePool(ROOT / "private/desks.sqlite", owner)
    socket_path.unlink(missing_ok=True)
    with Server(str(socket_path), Handler) as server:
        server.pool = pool
        server.accounts = AccountStore(ROOT / "private/accounts.sqlite")
        # The rootless gateway's mapped UID needs access inside its read-only
        # mount. Keep the parent deployment directory private to the operator.
        os.chmod(socket_path, 0o666)
        threading.Thread(target=pool.maintain, daemon=True).start()
        server.serve_forever()


if __name__ == "__main__":
    main()
