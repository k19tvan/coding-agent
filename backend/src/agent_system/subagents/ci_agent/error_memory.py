"""CI Error Memory: Fingerprinting and retrieval of recurring CI/test failures (UC-08 / T13)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class CIErrorMemory:
    """Stores historical test failure signatures and their verified diagnostic outcomes."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_path = storage_path
        self._memory: dict[str, list[dict[str, Any]]] = {}
        if storage_path and storage_path.exists():
            self._load()

    @staticmethod
    def compute_signature(
        exception_type: str,
        last_frame_location: str,
        test_id: str | None = None,
    ) -> str:
        """Create a deterministic signature identifying an error occurrence."""
        normalized = f"{exception_type.strip().lower()}::{last_frame_location.strip().lower()}::{str(test_id or '').strip().lower()}"
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]

    def record_failure(
        self,
        signature: str,
        category: str,
        fix_suggestion: str,
        evidence_summary: str = "",
        test_id: str | None = None,
    ) -> dict[str, Any]:
        """Record a failure diagnosis under its deterministic signature."""
        entry = {
            "signature": signature,
            "category": category,
            "fix_suggestion": fix_suggestion,
            "evidence_summary": evidence_summary,
            "test_id": test_id,
        }
        if signature not in self._memory:
            self._memory[signature] = []
        self._memory[signature].append(entry)
        if self.storage_path:
            self._save()
        return entry

    def lookup(self, signature: str) -> list[dict[str, Any]]:
        """Retrieve past failure records sharing this error signature."""
        return list(self._memory.get(signature, []))

    def clear(self) -> None:
        """Clear all stored failure memory."""
        self._memory.clear()
        if self.storage_path and self.storage_path.exists():
            self.storage_path.unlink()

    def _load(self) -> None:
        if not self.storage_path or not self.storage_path.exists():
            return
        try:
            with open(self.storage_path, "r", encoding="utf-8") as f:
                self._memory = json.load(f)
        except Exception:
            self._memory = {}

    def _save(self) -> None:
        if not self.storage_path:
            return
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(self._memory, f, ensure_ascii=False, indent=2)


def get_ci_error_memory(repo_path: str | Path | None = None) -> CIErrorMemory:
    """Return a persistent CIErrorMemory scoped to the repo (or backend data fallback)."""
    if repo_path and not str(repo_path).strip().startswith("bridge://"):
        candidate = Path(repo_path).expanduser().resolve()
        if candidate.is_dir():
            return CIErrorMemory(storage_path=candidate / ".agent_memory" / "ci_error_memory.json")
    fallback = Path(__file__).resolve().parents[4] / "data" / "ci_error_memory.json"
    return CIErrorMemory(storage_path=fallback)
