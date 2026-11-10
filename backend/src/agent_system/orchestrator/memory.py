"""JSON storage for explicitly learned repository conventions."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from tempfile import NamedTemporaryFile


class RepoMemory:
    def __init__(self, repo_path: str | Path) -> None:
        self.path = Path(repo_path).resolve() / ".agent_memory" / "repo_conventions.json"

    def load(self) -> dict[str, str]:
        """Load the repository's convention map, or an empty map if none was saved."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise ValueError("Repository conventions must be a JSON object")
        return self._validate(data)

    def save(self, conventions: Mapping[str, str]) -> None:
        """Replace the convention map atomically so readers always see valid JSON."""
        data = self._validate(conventions)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _validate(conventions: Mapping[str, str]) -> dict[str, str]:
        if any(
            not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip()
            for key, value in conventions.items()
        ):
            raise ValueError("Repository conventions must contain non-empty string keys and values")
        return dict(conventions)
