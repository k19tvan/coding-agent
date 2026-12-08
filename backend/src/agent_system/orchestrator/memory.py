"""JSON storage for repository conventions learned from evidence, with provenance.

``load`` and ``save`` still use the original flat ``{key: value}`` shape, while ``entries`` and ``set``
expose ``source_run_id`` and ``created_at`` for each convention. Files written in the original flat
format remain readable. Stored text is untrusted data: it is bounded here and fenced again wherever
it enters a prompt.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

MAX_ENTRIES = 50
MAX_KEY_CHARS = 64
MAX_VALUE_CHARS = 400
MAX_PROMPT_CHARS = 2_000
FORMAT_VERSION = 2


@dataclass(frozen=True)
class MemoryEntry:
    key: str
    value: str
    source_run_id: str = ""
    created_at: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class RepoMemory:
    def __init__(self, repo_path: str | Path) -> None:
        self.path = Path(repo_path).resolve() / ".agent_memory" / "repo_conventions.json"

    def load(self) -> dict[str, str]:
        """Load the repository's convention map, or an empty map if none was saved."""
        return {entry.key: entry.value for entry in self.entries()}

    def entries(self) -> list[MemoryEntry]:
        """Return every stored convention with its provenance, sorted by key."""
        return sorted(self._read().values(), key=lambda entry: entry.key)

    def save(self, conventions: Mapping[str, str]) -> None:
        """Replace the convention map atomically; entries whose value is unchanged keep their provenance."""
        values = self._validate(conventions)
        current = self._read()
        now = _now()
        replacement = {}
        for key, value in values.items():
            previous = current.get(key)
            if previous is not None and previous.value == value:
                replacement[key] = previous
            else:
                replacement[key] = MemoryEntry(key, value, "", now)
        self._write(replacement)

    def set(self, key: str, value: str, source_run_id: str = "") -> MemoryEntry:
        """Add or replace one convention; a new key beyond the entry limit is rejected."""
        key, value = self._check_pair(key, value)
        entries = self._read()
        if key not in entries and len(entries) >= MAX_ENTRIES:
            raise ValueError(f"Repository memory is limited to {MAX_ENTRIES} entries")
        entry = MemoryEntry(key, value, str(source_run_id)[:MAX_KEY_CHARS], _now())
        entries[key] = entry
        self._write(entries)
        return entry

    def learn(self, conventions: Mapping[str, str], source_run_id: str) -> list[MemoryEntry]:
        """Record several evidence-backed conventions from one run in a single atomic write."""
        entries = self._read()
        learned = []
        for key, value in conventions.items():
            key, value = self._check_pair(key, value)
            existing = entries.get(key)
            if existing is not None and existing.value == value:
                continue
            if existing is None and len(entries) >= MAX_ENTRIES:
                break
            entry = MemoryEntry(key, value, str(source_run_id)[:MAX_KEY_CHARS], _now())
            entries[key] = entry
            learned.append(entry)
        if learned:
            self._write(entries)
        return learned

    def delete(self, key: str) -> bool:
        """Remove one convention and report whether it existed."""
        entries = self._read()
        if key not in entries:
            return False
        del entries[key]
        self._write(entries)
        return True

    def clear(self) -> int:
        """Remove every convention and return how many were stored."""
        count = len(self._read())
        self.path.unlink(missing_ok=True)
        return count

    def prompt_conventions(self, limit: int = MAX_PROMPT_CHARS) -> dict[str, str]:
        """Return the newest conventions that fit the prompt budget, in key order."""
        return fit_to_budget(self.entries(), limit)

    def _read(self) -> dict[str, MemoryEntry]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise ValueError("Repository conventions must be a JSON object")
        raw = data["entries"] if data.get("version") == FORMAT_VERSION and "entries" in data else data
        if not isinstance(raw, dict):
            raise ValueError("Repository conventions must be a JSON object")
        entries = {}
        for key, item in raw.items():
            if isinstance(item, dict):
                value, run_id, created = item.get("value"), item.get("source_run_id", ""), item.get("created_at", "")
            else:
                value, run_id, created = item, "", ""
            if (
                not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip()
            ):
                raise ValueError("Repository conventions must contain non-empty string keys and values")
            entries[key] = MemoryEntry(key, value, str(run_id or ""), str(created or ""))
        return entries

    def _write(self, entries: Mapping[str, MemoryEntry]) -> None:
        payload = {
            "version": FORMAT_VERSION,
            "entries": {
                key: {name: text for name, text in entry.to_dict().items() if name != "key"}
                for key, entry in entries.items()
            },
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
                stream.write("\n")
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _check_pair(key: object, value: object) -> tuple[str, str]:
        if not isinstance(key, str) or not key.strip() or not isinstance(value, str) or not value.strip():
            raise ValueError("Repository conventions must contain non-empty string keys and values")
        key, value = key.strip(), value.strip()
        if len(key) > MAX_KEY_CHARS or len(value) > MAX_VALUE_CHARS:
            raise ValueError(
                f"Memory keys are limited to {MAX_KEY_CHARS} characters and values to {MAX_VALUE_CHARS}"
            )
        return key, value

    @classmethod
    def _validate(cls, conventions: Mapping[str, str]) -> dict[str, str]:
        if len(conventions) > MAX_ENTRIES:
            raise ValueError(f"Repository memory is limited to {MAX_ENTRIES} entries")
        return dict(cls._check_pair(key, value) for key, value in conventions.items())


def fit_to_budget(entries: Iterable[MemoryEntry], limit: int = MAX_PROMPT_CHARS) -> dict[str, str]:
    """Keep the newest entries that fit `limit` characters; an entry that does not fit is skipped, not cut."""
    chosen: dict[str, str] = {}
    used = 0
    for entry in sorted(entries, key=lambda item: item.created_at, reverse=True):
        cost = len(entry.key) + len(entry.value) + 8
        if used + cost > limit:
            continue
        chosen[entry.key] = entry.value
        used += cost
    return dict(sorted(chosen.items()))
