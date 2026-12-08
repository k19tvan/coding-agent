"""Durable task files kept inside the task workspace: `task_state.json` and `progress.log`."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from agent_system.core.redaction import redact_secrets

TASK_DIR = Path(".agent_memory") / "tasks"
STATE_FILE = "task_state.json"
PROGRESS_FILE = "progress.log"
MAX_LOG_LINE = 500


class TaskStore:
    def __init__(self, workspace: str | Path, task_id: str) -> None:
        self.directory = Path(workspace).resolve() / TASK_DIR / task_id
        self.state_path = self.directory / STATE_FILE
        self.progress_path = self.directory / PROGRESS_FILE

    def write_state(self, state: dict[str, Any]) -> None:
        """Replace task_state.json atomically so a killed process never leaves partial JSON."""
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.directory, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(state, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.state_path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def read_state(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def log(self, message: str) -> None:
        line = " ".join(redact_secrets(message).split())[:MAX_LOG_LINE]
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.progress_path.open("a", encoding="utf-8") as stream:
            stream.write(f"{datetime.now(tz=timezone.utc).isoformat()} {line}\n")
            stream.flush()
            os.fsync(stream.fileno())

    def read_log(self) -> list[str]:
        try:
            return self.progress_path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
