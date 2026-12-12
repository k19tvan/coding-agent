"""Hybrid Bridge RPC hub for connecting a deployed backend to a user's browser or local bridge."""

from __future__ import annotations

import collections
import contextvars
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any


BRIDGE_URI_PREFIX = "bridge://"
_ACTIVE_TTL_SECONDS = 35.0
active_bridge_session_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "active_bridge_session_id",
    default=None,
)


def is_bridge_repo_path(raw: str | None) -> bool:
    """Return True when ``raw`` refers to a client-side Hybrid Bridge workspace."""
    return isinstance(raw, str) and raw.strip().startswith(BRIDGE_URI_PREFIX)


def bridge_root_name(raw: str | None) -> str:
    """Extract display folder name from a ``bridge://<name>`` URI."""
    if not raw:
        return "workspace"
    cleaned = raw.strip()
    if cleaned.startswith(BRIDGE_URI_PREFIX):
        return cleaned[len(BRIDGE_URI_PREFIX) :].strip("/") or "workspace"
    return cleaned


@dataclass
class _BridgeChannel:
    session_id: str
    token: str = field(default_factory=lambda: secrets.token_urlsafe(18))
    client_type: str | None = None
    root_name: str | None = None
    last_seen: float = 0.0
    pending_calls: collections.deque[dict[str, Any]] = field(default_factory=collections.deque)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    waiters: dict[str, threading.Event] = field(default_factory=dict)
    cond: threading.Condition = field(default_factory=threading.Condition)


class BridgeHub:
    """In-memory RPC broker between backend agent tools and client bridges."""

    def __init__(self, active_ttl_seconds: float = _ACTIVE_TTL_SECONDS) -> None:
        self._lock = threading.RLock()
        self._channels: dict[str, _BridgeChannel] = {}
        self._ttl = active_ttl_seconds

    def _get_or_create(self, session_id: str) -> _BridgeChannel:
        with self._lock:
            ch = self._channels.get(session_id)
            if ch is None:
                ch = _BridgeChannel(session_id=session_id)
                self._channels[session_id] = ch
            return ch

    def get_or_create_token(self, session_id: str) -> str:
        """Return (or create) the bridge pairing token for ``session_id``."""
        return self._get_or_create(session_id).token

    def is_connected(self, session_id: str) -> bool:
        """Return True when a browser or local bridge polled recently."""
        with self._lock:
            ch = self._channels.get(session_id)
            if ch is None or ch.last_seen <= 0:
                return False
            return (time.monotonic() - ch.last_seen) <= self._ttl

    def has_activity(self) -> bool:
        """Protect both recent bridge heartbeats and unfinished RPCs from eviction."""
        with self._lock:
            for channel in self._channels.values():
                with channel.cond:
                    if channel.waiters or self.is_connected(channel.session_id):
                        return True
        return False

    def status(self, session_id: str) -> dict[str, Any]:
        """Return bridge connection status for ``session_id``."""
        with self._lock:
            ch = self._channels.get(session_id)
            if ch is None:
                return {
                    "connected": False,
                    "client_type": None,
                    "root_name": None,
                    "last_seen_age_s": None,
                }
            age = (time.monotonic() - ch.last_seen) if ch.last_seen > 0 else None
            connected = age is not None and age <= self._ttl
            return {
                "connected": connected,
                "client_type": ch.client_type if connected else None,
                "root_name": ch.root_name if connected else None,
                "last_seen_age_s": round(age, 2) if age is not None else None,
            }

    def disconnect(self, session_id: str) -> None:
        """Mark a bridge channel disconnected and wake any pending waiters."""
        with self._lock:
            ch = self._channels.get(session_id)
            if ch is None:
                return
            ch.last_seen = 0.0
            ch.client_type = None
            with ch.cond:
                ch.pending_calls.clear()
                for call_id, ev in list(ch.waiters.items()):
                    ch.results[call_id] = {
                        "ok": False,
                        "result": None,
                        "error": "Bridge disconnected",
                    }
                    ev.set()
                ch.cond.notify_all()

    def poll(
        self,
        session_id: str,
        token: str,
        *,
        client_type: str = "browser",
        root_name: str | None = None,
        timeout: float = 20.0,
    ) -> dict[str, Any] | None:
        """Register bridge heartbeat and wait up to ``timeout`` seconds for an RPC call."""
        ch = self._get_or_create(session_id)
        if not secrets.compare_digest(ch.token, token):
            raise PermissionError("Invalid bridge token")

        with ch.cond:
            ch.last_seen = time.monotonic()
            ch.client_type = client_type or "browser"
            if root_name:
                ch.root_name = root_name

            deadline = time.monotonic() + max(0.1, min(timeout, 25.0))
            while not ch.pending_calls:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    ch.last_seen = time.monotonic()
                    return None
                ch.cond.wait(timeout=remaining)
                ch.last_seen = time.monotonic()

            return ch.pending_calls.popleft()

    def submit_result(
        self,
        session_id: str,
        token: str,
        call_id: str,
        *,
        ok: bool,
        result: Any = None,
        error: str | None = None,
    ) -> None:
        """Deliver an RPC response from the connected bridge to the waiting caller."""
        ch = self._get_or_create(session_id)
        if not secrets.compare_digest(ch.token, token):
            raise PermissionError("Invalid bridge token")

        with ch.cond:
            ch.last_seen = time.monotonic()
            ch.results[call_id] = {
                "ok": bool(ok),
                "result": result,
                "error": error,
            }
            ev = ch.waiters.get(call_id)
            if ev is not None:
                ev.set()

    def call(
        self,
        session_id: str,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float = 45.0,
    ) -> Any:
        """Send an RPC call to the connected bridge and wait for the result."""
        if not self.is_connected(session_id):
            raise RuntimeError(
                "Bridge chưa kết nối. Hãy mở lại Browser Folder hoặc chạy lệnh Local Bridge."
            )
        ch = self._get_or_create(session_id)
        call_id = uuid.uuid4().hex[:12]
        ev = threading.Event()
        payload = {"call_id": call_id, "method": method, "params": params or {}}

        with ch.cond:
            ch.waiters[call_id] = ev
            ch.pending_calls.append(payload)
            ch.cond.notify_all()

        finished = ev.wait(timeout=timeout)
        with ch.cond:
            ch.waiters.pop(call_id, None)
            resp = ch.results.pop(call_id, None)

        if not finished or resp is None:
            raise TimeoutError(f"Bridge RPC '{method}' timed out after {timeout:.0f}s")
        if not resp.get("ok"):
            raise RuntimeError(resp.get("error") or f"Bridge RPC '{method}' failed")
        return resp.get("result")


bridge_hub = BridgeHub()


def create_bridge_tool_fn(tool_name: str, session_id: str, output_schema: type[Any]) -> Any:
    """Return a ToolRegistry-compatible callable that forwards repo tools to ``bridge_hub``."""

    def _call(tool_input: Any) -> Any:
        params = tool_input.model_dump() if hasattr(tool_input, "model_dump") else dict(tool_input)
        raw = bridge_hub.call(session_id, tool_name, params, timeout=45.0)
        if not isinstance(raw, dict):
            raw = {}
        if tool_name == "list_files":
            files = raw.get("files") or []
            return output_schema.model_validate(
                {
                    "success": True,
                    "files": files,
                    "total_found": int(raw.get("total_found", raw.get("total_count", len(files)))),
                    "truncated": bool(raw.get("truncated", False)),
                }
            )
        if tool_name == "search_code":
            raw_matches = raw.get("matches") or []
            norm_matches = [
                {
                    "file_path": m.get("file_path", ""),
                    "line_number": int(m.get("line_number", 1)),
                    "line_content": m.get("line_content", m.get("line", "")),
                }
                for m in raw_matches
                if isinstance(m, dict)
            ]
            return output_schema.model_validate(
                {
                    "success": True,
                    "matches": norm_matches,
                    "total_matches": int(raw.get("total_matches", len(norm_matches))),
                    "truncated": bool(raw.get("truncated", False)),
                    "query": str(params.get("query") or raw.get("query") or ""),
                }
            )
        if tool_name == "read_file":
            content = str(raw.get("content") or "")
            total_lines = int(raw.get("total_lines", raw.get("line_count", len(content.splitlines()))))
            start_line = int(raw.get("start_line") or params.get("start_line") or 1)
            end_line = int(raw.get("end_line") or params.get("end_line") or total_lines)
            max_chars = int(params.get("max_chars") or 10_000)
            truncated = bool(raw.get("truncated", len(content) > max_chars))
            if len(content) > max_chars:
                content = content[:max_chars]
                truncated = True
            return output_schema.model_validate(
                {
                    "success": True,
                    "content": content,
                    "file_path": str(raw.get("file_path") or raw.get("path") or params.get("file_path") or ""),
                    "total_lines": total_lines,
                    "start_line": start_line,
                    "end_line": end_line,
                    "truncated": truncated,
                    "encoding": str(raw.get("encoding") or "utf-8"),
                }
            )
        return output_schema.model_validate({"success": True, **raw})

    return _call

