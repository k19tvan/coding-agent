"""Sandbox workspace: a per-run copy of the target repo.

Every write/exec tool resolves paths through `Workspace.resolve`, which rejects traversal,
symlink escapes and denylisted files, so no tool can touch anything outside the copy.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from agent_system.core.security.policy import SecurityPolicy, denied_path_reason

_IGNORED = shutil.ignore_patterns(
    ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
)


def _copy_ignored(directory: str, names: list[str]) -> set[str]:
    # A sandbox copy must not inherit host credentials before tools start.
    return set(_IGNORED(directory, names)) | {
        name for name in names if denied_path_reason(Path(directory) / name)
    }


class WorkspaceError(ValueError):
    """A path or operation is not allowed inside the workspace."""


class Workspace:
    def __init__(self, root: str | Path, *, owns_root: bool = False) -> None:
        self.root = Path(root).resolve()
        self._owns_root = owns_root
        self._policy = SecurityPolicy(self.root)

    @classmethod
    def create(cls, source: str | Path, base_dir: str | Path | None = None) -> Workspace:
        """Copy `source` (including .git, so git tools work) into a fresh temp directory."""
        source_path = Path(source).resolve()
        if not source_path.is_dir():
            raise WorkspaceError(f"Source repo does not exist: {source}")
        parent = tempfile.mkdtemp(prefix="agent-ws-", dir=base_dir)
        target = Path(parent) / source_path.name
        shutil.copytree(source_path, target, symlinks=True, ignore=_copy_ignored)
        return cls(target, owns_root=True)

    def resolve(self, relative: str | Path) -> Path:
        """Return the absolute path of `relative` inside the workspace, or raise WorkspaceError."""
        if reason := self._policy.check_path(relative):
            raise WorkspaceError(reason)
        return (self.root / relative).resolve()

    def cleanup(self) -> None:
        if self._owns_root:
            shutil.rmtree(self.root.parent, ignore_errors=True)

    def __enter__(self) -> Workspace:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()
