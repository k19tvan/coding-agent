"""Append-only JSONL journal with locking, redaction and a verifiable hash chain.

There is deliberately no update/delete API. Filesystem permissions and external
retention are still required to protect against an administrator rewriting the
entire file (a local hash chain is not WORM storage).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from agent_system.core.redaction import REDACTED, redact_secrets

_LOCK = threading.RLock()
_SECRET_KEY = re.compile(r"(?i)(secret|token|password|passwd|credential|api[_-]?key|authorization|private[_-]?key)")
_PRIVATE_KEY = re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)", re.S)
_AUTHORIZATION = re.compile(
    r"(?i:\bbearer\s+[^\s'\"]+)"
    r"|(?i:\bauthorization\s*:\s*basic\s+[^\s'\"]+)"
    r"|\bBasic\s+(?=[^\s'\"]*[A-Z0-9+/=:])[A-Za-z0-9+/=:_-]{4,}"
)
_SECRET_ARGUMENT = re.compile(r'''(?i)--[\w-]*(?:token|secret|password|api-key|api_key)[\w-]*(?:=|\s+)(?:'[^']*'|"[^"]*"|[^\s]+)''')


class AuditLogError(RuntimeError):
    """Audit could not be persisted/verified; callers must not execute the action."""


def _is_reparse_or_symlink(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction_fn = getattr(path, "is_junction", None)
    if callable(is_junction_fn) and is_junction_fn():
        return True
    try:
        st = os.lstat(path)
        return bool(getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    except OSError:
        return False


def validate_audit_path(path: str | Path, *, allowed_root: str | Path | None = None) -> Path:
    """Validate that an audit log path has no traversal/symlinks/junctions and stays within allowed_root."""
    raw = str(path)
    if not raw.strip() or "\x00" in raw:
        raise AuditLogError("Audit log path is empty or contains null bytes")
    if ".." in raw.replace("\\", "/").split("/"):
        raise AuditLogError("Audit log path must not contain traversal segments ('..')")
    candidate = Path(raw).expanduser()
    resolved = candidate.resolve()
    for p in (candidate, *candidate.parents, resolved, *resolved.parents):
        if _is_reparse_or_symlink(p):
            raise AuditLogError("Audit log path must not contain symlinks or junctions")
    if allowed_root is not None:
        root_resolved = Path(allowed_root).expanduser().resolve()
        try:
            resolved.relative_to(root_resolved)
        except ValueError as exc:
            raise AuditLogError("Audit log path escapes the allowed audit root") from exc
    return resolved


def redact_payload(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): REDACTED if _SECRET_KEY.search(str(k)) else redact_payload(v)
                for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [redact_payload(v) for v in value]
    if isinstance(value, str):
        value = _PRIVATE_KEY.sub(REDACTED, value)
        value = _AUTHORIZATION.sub(REDACTED, value)
        value = _SECRET_ARGUMENT.sub(REDACTED, value)
        return redact_secrets(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise TypeError("Audit payloads must be JSON serializable")


def _json(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(record: dict[str, Any]) -> str:
    return hashlib.sha256(_json(record).encode("utf-8")).hexdigest()


@dataclass
class _VerifiedIndex:
    """Indices for one fully verified journal. Never hold action payloads."""

    digest: bytes
    tail: str
    event_ids: set[str]
    rejected_runs: set[str]


class AuditLogger:
    def __init__(self, path: str | Path | None = None) -> None:
        self._index: _VerifiedIndex | None = None
        self.path = Path(path if path is not None else (os.environ.get("AGENT_AUDIT_LOG") or "audit_log.jsonl")).absolute()

    @contextmanager
    def _locked_file(self) -> Iterator[Any]:
        with _LOCK:
            # Never follow a user-created symlink or Windows junction when writing the trusted log.
            if any(_is_reparse_or_symlink(p) for p in (self.path, *self.path.parents)):
                raise AuditLogError("Audit log path must not contain symlinks or junctions")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(self.path, os.O_RDWR | os.O_APPEND | os.O_CREAT
                             | getattr(os, "O_NOFOLLOW", 0), 0o600)
                with os.fdopen(fd, "a+", encoding="utf-8", newline="\n") as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                        raise AuditLogError("Audit log must be a regular file with one link")
                    if os.name == "posix":
                        import fcntl
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
                    else:
                        import msvcrt
                        stream.seek(0)
                        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
                    try:
                        yield stream
                    finally:
                        if os.name == "posix":
                            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                        else:
                            stream.seek(0)
                            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError as exc:
                raise AuditLogError("Cannot persist the audit log; execution is blocked") from exc

    @staticmethod
    def _read(stream: Any, *, fingerprint=None) -> list[dict[str, Any]]:
        stream.seek(0)
        records = []
        previous = "0" * 64
        ids: set[str] = set()
        try:
            for line in stream:
                if not line.endswith("\n"):
                    raise ValueError("Incomplete audit record")
                if fingerprint is not None:
                    fingerprint.update(line.encode("utf-8"))
                record = json.loads(line)
                checksum = record.pop("hash")
                if record["previous_hash"] != previous or _digest(record) != checksum:
                    raise ValueError("Audit hash mismatch")
                if record["event_id"] in ids:
                    raise ValueError("Duplicate audit event")
                ids.add(record["event_id"])
                record["hash"] = checksum
                records.append(record)
                previous = checksum
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise AuditLogError("Audit log integrity check failed; execution is blocked") from exc
        return records

    def _verified_index(self, stream: Any):
        # Always check every byte under the same lock as append. Size, mtime
        # and the last event alone cannot establish integrity of older entries.
        if self._index is not None:
            fingerprint = hashlib.sha256()
            stream.seek(0)
            while chunk := stream.buffer.read(128 * 1024):
                fingerprint.update(chunk)
            if fingerprint.digest() == self._index.digest:
                return self._index, fingerprint

        # Another process may have written events. Only reuse a fingerprint
        # computed over the exact lines validated by _read (newline="\n").
        fingerprint = hashlib.sha256()
        records = self._read(stream, fingerprint=fingerprint)
        self._index = _VerifiedIndex(
            digest=fingerprint.digest(),
            tail=records[-1]["hash"] if records else "0" * 64,
            event_ids={r["event_id"] for r in records},
            rejected_runs={r["run_id"] for r in records if r["user_decision"] in {"reject", "invalid"}},
        )
        return self._index, fingerprint

    def records(self) -> list[dict[str, Any]]:
        with self._locked_file() as stream:
            return self._read(stream)

    def has_rejection(self, run_id: str) -> bool:
        with self._locked_file() as stream:
            index, _ = self._verified_index(stream)
            return run_id in index.rejected_runs

    def get_rejected_records(self, run_id: str | None = None) -> list[dict[str, Any]]:
        with self._locked_file() as stream:
            index, _ = self._verified_index(stream)
            if not index.rejected_runs or (run_id is not None and run_id not in index.rejected_runs):
                return []
            return [
                r for r in self._read(stream)
                if (run_id is None or r.get("run_id") == run_id)
                and r.get("user_decision") in {"reject", "invalid"}
            ]

    def append(
        self, *, run_id: str, action_type: str, payload: dict[str, Any],
        user_decision: str, executed_status: str,
        user_modifications: dict[str, Any] | None = None,
        event_id: str | None = None,
        approver: str | None = None,
        thread_id: str | None = None,
        requester: str | None = None,
        scope: str | None = None,
    ) -> dict[str, Any]:
        if not run_id:
            raise ValueError("run_id is required for audit records")
        record = {
            "run_id": run_id, "action_type": action_type,
            "payload": redact_payload(payload), "user_decision": user_decision,
            "user_modifications": redact_payload(user_modifications),
            "executed_status": executed_status, "event_id": event_id or str(uuid4()),
            "approver": redact_payload(approver),
            "requester": redact_payload(requester),
            "scope": redact_payload(scope),
            "thread_id": thread_id,
        }
        with self._locked_file() as stream:
            index, fingerprint = self._verified_index(stream)
            if record["event_id"] in index.event_ids:
                existing = next(r for r in self._read(stream) if r["event_id"] == record["event_id"])
                if any(existing.get(k) != v for k, v in record.items()):
                    raise AuditLogError("An existing audit event cannot be modified")
                return existing  # an interrupt replay, not a second event
            record["timestamp"] = datetime.now(timezone.utc).isoformat()
            record["previous_hash"] = index.tail
            record["hash"] = _digest(record)
            line = _json(record) + "\n"
            stream.seek(0, os.SEEK_END)
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())
            # Publish the new fingerprint last, only after durable storage.
            fingerprint.update(line.encode("utf-8"))
            index.event_ids.add(record["event_id"])
            if user_decision in {"reject", "invalid"}:
                index.rejected_runs.add(run_id)
            index.tail = record["hash"]
            index.digest = fingerprint.digest()
        return record
