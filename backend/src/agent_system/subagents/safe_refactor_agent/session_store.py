"""Local SQLite checkpoint location and connection ownership for UC-10 sessions."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import tempfile

from .transaction import _is_reparse_or_link


def resolve_default_checkpoint_db_path(explicit_path: str | Path | None = None) -> Path:
    raw = explicit_path if explicit_path is not None else os.environ.get("UC10_CHECKPOINT_DB")
    if raw is None:
        raw = Path(tempfile.gettempdir()) / "se373-uc10-checkpoints" / "uc10_sessions.sqlite"
    if not str(raw).strip() or "\x00" in str(raw):
        raise ValueError("Checkpoint database path must be nonempty without null bytes.")
    candidate = Path(raw).expanduser()
    if ".." in candidate.parts:
        raise ValueError("Checkpoint database path traversal is prohibited.")
    candidate = candidate.absolute()
    for part in (candidate, *candidate.parents):
        if _is_reparse_or_link(part):
            raise ValueError("Checkpoint database path cannot traverse symlinks or junctions.")
    if candidate.exists() and not candidate.is_file():
        raise ValueError("Checkpoint database path must name a file.")
    return candidate.resolve()


def connect_checkpoint_db(db_path: str | Path) -> sqlite3.Connection:
    path = resolve_default_checkpoint_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path = resolve_default_checkpoint_db_path(path)
    return sqlite3.connect(path, timeout=30.0, check_same_thread=False)


@contextmanager
def checkpoint_connection(db_path: str | Path):
    """Own a connection for a bounded operation, including exceptional exits."""
    connection = connect_checkpoint_db(db_path)
    try:
        yield connection
    finally:
        connection.close()
