"""Apply a unified diff atomically inside the workspace.

All hunks of all files are validated and computed in memory first; only then are files written, with
rollback if a write fails. A test-integrity guard blocks patches that weaken existing tests.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ApplyPatchInput, ApplyPatchOutput
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError

logger = logging.getLogger(__name__)

_TEST_FILE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")
_ASSERTION = re.compile(r"\bassert\w*\b|\bpytest\.raises\b|\bpytest\.warns\b|\bdef\s+test_\w+")


class PatchError(ValueError):
    """The patch cannot be applied."""


def is_test_file(path: str) -> bool:
    return bool(_TEST_FILE.search(path.replace("\\", "/")))


def _find_hunk(lines: list[str], expected: list[str], hint: int) -> int:
    """Index where `expected` matches `lines`, preferring the position nearest to `hint`."""
    if not expected:
        return min(max(hint, 0), len(lines))
    n = len(expected)
    candidates = [i for i in range(len(lines) - n + 1) if lines[i:i + n] == expected]
    if not candidates:
        raise PatchError("hunk context does not match the file")
    return min(candidates, key=lambda i: abs(i - hint))


def _strip_prefix(path: str) -> str:
    return path[2:] if path.startswith(("a/", "b/")) else path


def _apply_hunks(original: str, patched_file) -> str:
    lines = original.splitlines(keepends=True)
    offset = 0
    for hunk in patched_file:
        expected = [ln.value for ln in hunk if ln.line_type in (" ", "-")]
        replacement: list[str] = []
        previous = ""
        for ln in hunk:
            if ln.line_type in (" ", "+"):
                replacement.append(ln.value)
            elif ln.line_type == "\\" and previous in (" ", "+") and replacement:
                replacement[-1] = replacement[-1].rstrip("\r\n")
            previous = ln.line_type
        expected_norm = [e.rstrip("\r\n") for e in expected]
        norm_lines = [ln.rstrip("\r\n") for ln in lines]
        start = _find_hunk(norm_lines, expected_norm, hunk.source_start - 1 + offset)
        # Keep the file's own line ending for replaced/added lines.
        ending = "\r\n" if lines and lines[0].endswith("\r\n") else "\n"
        replacement = [r[:-1].rstrip("\r") + ending if r.endswith("\n") else r for r in replacement]
        lines[start:start + len(expected)] = replacement
        offset += len(replacement) - len(expected)
    return "".join(lines)


def check_test_integrity(patch: PatchSet) -> str | None:
    """Return a reason if the patch deletes/weakens existing tests, otherwise None."""
    for pf in patch:
        path = pf.path
        if not is_test_file(path) or pf.is_added_file:
            continue
        if pf.is_removed_file:
            return f"Test-integrity guard: deleting the existing test file '{path}' is not allowed."
        for hunk in pf:
            added = {ln.value.strip() for ln in hunk if ln.line_type == "+"}
            for ln in hunk:
                text = ln.value.strip()
                if ln.line_type == "-" and _ASSERTION.search(text) and text not in added:
                    return (
                        f"Test-integrity guard: patch removes or modifies existing test logic in '{path}' "
                        f"({text[:80]!r}). Fix the code, not the test."
                    )
    return None


def apply_patch(tool_input: ApplyPatchInput) -> ApplyPatchOutput:
    try:
        ws = Workspace(tool_input.repo_path)
        try:
            patch = PatchSet(tool_input.diff)
        except UnidiffParseError as exc:
            return ApplyPatchOutput(success=False, error=f"Invalid unified diff: {exc}")
        if len(patch) == 0:
            return ApplyPatchOutput(success=False, error="Invalid unified diff: no file changes found.")

        if not tool_input.issue_says_test_is_wrong and (reason := check_test_integrity(patch)):
            return ApplyPatchOutput(success=False, error=reason)

        # path -> new content (None = delete)
        planned: dict[Path, str | None] = {}
        for pf in patch:
            if not (pf.is_added_file or pf.is_removed_file) and _strip_prefix(pf.source_file) != _strip_prefix(pf.target_file):
                raise PatchError(f"Renames are not supported: {pf.source_file} -> {pf.target_file}")
            target = ws.resolve(pf.path)
            if pf.is_added_file:
                if target.exists():
                    raise PatchError(f"Cannot create '{pf.path}': file already exists")
                planned[target] = _apply_hunks("", pf)
            elif pf.is_removed_file:
                if not target.is_file():
                    raise PatchError(f"Cannot delete '{pf.path}': file does not exist")
                planned[target] = None
            else:
                if not target.is_file():
                    raise PatchError(f"Cannot patch '{pf.path}': file does not exist")
                try:
                    original = target.read_text(encoding="utf-8")
                except UnicodeDecodeError as exc:
                    raise PatchError(f"Cannot patch '{pf.path}': not a UTF-8 text file") from exc
                try:
                    planned[target] = _apply_hunks(original, pf)
                except PatchError as exc:
                    raise PatchError(f"{pf.path}: {exc}") from exc

        _commit(planned)
        return ApplyPatchOutput(
            success=True,
            files_changed=[pf.path for pf in patch],
            lines_added=patch.added,
            lines_removed=patch.removed,
        )
    except (PatchError, WorkspaceError) as exc:
        return ApplyPatchOutput(success=False, error=str(exc))


def _commit(planned: dict[Path, str | None]) -> None:
    """Write all planned contents; restore every touched file if any write fails."""
    backups: dict[Path, str | None] = {
        p: (p.read_text(encoding="utf-8") if p.exists() else None) for p in planned
    }
    try:
        for path, content in planned.items():
            if content is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8", newline="") as fh:
                    fh.write(content)
    except OSError as exc:
        for path, old in backups.items():
            if old is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(old, encoding="utf-8")
        raise PatchError(f"Write failed, changes rolled back: {exc}") from exc
