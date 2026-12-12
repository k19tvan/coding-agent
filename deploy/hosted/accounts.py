"""Local account and session storage for the hosted workspace broker."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager


SESSION_TTL = 30 * 24 * 60 * 60
ATTEMPT_WINDOW = 15 * 60
MAX_ATTEMPTS = 8
_HEX_ID = re.compile(r"[0-9a-f]{64}")
_EMAIL = re.compile(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+")
_HASH_SLOTS = threading.BoundedSemaphore(2)
_DUMMY_SALT = secrets.token_bytes(16)


class AccountError(Exception):
    """A client-facing status and stable code, without submitted credentials."""

    def __init__(self, code, status=400):
        super().__init__(code)
        self.code = code
        self.status = status


def _text(value):
    if isinstance(value, str) and not re.search(r"[\ud800-\udfff]", value):
        return value
    return ""


def _email(value):
    email = _text(value).strip().casefold()
    if len(email) > 254 or not email.isprintable() or not _EMAIL.fullmatch(email):
        return ""
    return email


@contextmanager
def _hash_slot():
    # Each scrypt call needs about 128 MiB. Bound memory across request threads.
    if not _HASH_SLOTS.acquire(timeout=1):
        raise AccountError("rate_limited", 429)
    try:
        yield
    finally:
        _HASH_SLOTS.release()


def _derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1,
                          maxmem=192 * 1024 * 1024, dklen=32)


def _digest(value):
    return hashlib.sha256(value.encode()).digest()


class AccountStore:
    """Serialize SQLite access only. Password hashing runs outside the DB lock."""

    def __init__(self, path):
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
                visitor TEXT NOT NULL UNIQUE, salt BLOB NOT NULL, password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires_at);
            CREATE TABLE IF NOT EXISTS attempts (
                bucket BLOB PRIMARY KEY, count INTEGER NOT NULL, expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS attempt_expiry ON attempts(expires_at);
        """)

    def _issue(self, user):
        # Called in the same transaction as registration or successful sign-in.
        token = secrets.token_hex(32)
        now = int(time.time())
        self.db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        self.db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                        (_digest(token), user["id"], now + SESSION_TTL))
        return user, token

    def signup(self, name, email, password, *, legacy_visitor=None):
        """Register and sign in. Only the broker may supply a verified guest binding."""
        name = _text(name).strip()
        email = _email(email)
        if not 1 <= len(name) <= 80 or not name.isprintable():
            raise AccountError("invalid_name")
        if not email:
            raise AccountError("invalid_email")
        if not 8 <= len(_text(password)) <= 256:
            raise AccountError("invalid_password")
        if legacy_visitor is not None and not _HEX_ID.fullmatch(_text(legacy_visitor)):
            raise AccountError("workspace_claimed", 409)
        visitor = legacy_visitor if legacy_visitor is not None else secrets.token_hex(32)
        user = dict(id=secrets.token_hex(16), name=name, email=email, visitor=visitor)
        salt = secrets.token_bytes(16)
        with _hash_slot():
            password_hash = _derive(password, salt)
        with self._lock, self.db:
            # One writer transaction covers uniqueness checks and token issuance.
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM accounts WHERE email=?", (email,)).fetchone():
                raise AccountError("duplicate_email", 409)
            if self.db.execute("SELECT 1 FROM accounts WHERE visitor=?", (visitor,)).fetchone():
                raise AccountError("workspace_claimed", 409)
            self.db.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?, ?)",
                            (user["id"], name, email, visitor, salt, password_hash))
            return self._issue(user)

    def _reserve_attempt(self, bucket, email):
        # Count in-flight attempts too, so concurrent requests cannot skip the limit.
        now = int(time.time())
        with self._lock, self.db:
            self.db.execute("DELETE FROM attempts WHERE expires_at <= ?", (now,))
            updated = self.db.execute("""
                INSERT INTO attempts VALUES (?, 1, ?)
                ON CONFLICT(bucket) DO UPDATE SET count=count+1 WHERE count < ?
            """, (bucket, now + ATTEMPT_WINDOW, MAX_ATTEMPTS))
            if not updated.rowcount:
                raise AccountError("rate_limited", 429)
            return self.db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()

    def signin(self, email, password):
        """Issue a new session without revoking other devices."""
        email = _email(email)
        if not email or not 8 <= len(_text(password)) <= 256:
            raise AccountError("invalid_credentials", 401)
        bucket = _digest(email)
        with _hash_slot():
            row = self._reserve_attempt(bucket, email)
            candidate = _derive(password, row["salt"] if row else _DUMMY_SALT)
        expected = row["password_hash"] if row else bytes(32)
        if not hmac.compare_digest(candidate, expected) or row is None:
            raise AccountError("invalid_credentials", 401)
        user = {field: row[field] for field in ("id", "name", "email", "visitor")}
        with self._lock, self.db:
            self.db.execute("DELETE FROM attempts WHERE bucket=?", (bucket,))
            return self._issue(user)

    def resolve(self, raw_token):
        """Return public account fields and workspace binding for a live session."""
        if not _HEX_ID.fullmatch(_text(raw_token)):
            return None
        with self._lock:
            row = self.db.execute("""
                SELECT id, name, email, visitor FROM accounts JOIN sessions ON id=user_id
                WHERE token_hash=? AND expires_at>?
            """, (_digest(raw_token), int(time.time()))).fetchone()
            return dict(row) if row else None

    def signout(self, raw_token):
        """Revoke this device's session, including when called repeatedly."""
        if _HEX_ID.fullmatch(_text(raw_token)):
            with self._lock, self.db:
                self.db.execute("DELETE FROM sessions WHERE token_hash=?", (_digest(raw_token),))

    def claimed(self, visitor):
        """Check whether a guest binding now belongs exclusively to an account."""
        if not _HEX_ID.fullmatch(_text(visitor)):
            return False
        with self._lock:
            return bool(self.db.execute("SELECT 1 FROM accounts WHERE visitor=?",
                                        (visitor,)).fetchone())
