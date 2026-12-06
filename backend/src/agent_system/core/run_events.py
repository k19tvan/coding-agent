"""Durable trace journal and request-scoped run IDs for SSE replay."""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path


_journal_lock = threading.RLock()
events_changed = threading.Condition()


def redact_trace(value):
    """Redact values before JSON encoding; preserve numerical token counters."""
    if isinstance(value, dict):
        return {str(k): "[REDACTED]" if isinstance(v, str) and re.search(r"(?i)(api[_-]?key|password|credential|authorization)", str(k)) else redact_trace(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_trace(v) for v in value]
    if isinstance(value, str):
        from .security.audit_logger import redact_payload
        return redact_payload(value)
    return value


def trace_root() -> Path:
    return Path(os.getenv("AGENT_TRACE_DIR", ".agent_traces")).resolve()


def run_path(run_id: str) -> Path:
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", run_id):
        raise ValueError("Invalid run_id")
    return trace_root() / f"{run_id}.jsonl"


def read_events(run_id: str) -> list[dict]:
    with _journal_lock:
        try:
            data = run_path(run_id).read_bytes()
            # A separate CLI process may still be appending the last event.
            return [json.loads(line) for line in data.split(b"\n")[:-1] if line.strip()]
        except FileNotFoundError:
            return []


def publish(run_id: str, entry: dict) -> None:
    # Lock also serializes HTTP readers against incomplete JSONL writes.
    with _journal_lock:
        path = run_path(run_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        clean = redact_trace(entry)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(clean, ensure_ascii=False) + "\n")
    with events_changed:
        events_changed.notify_all()
