"""Validate proposed patches without applying them or weakening the T03 guard."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from collections.abc import Sequence

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ContextSource
from agent_system.core.security.policy import SecurityPolicy

from .contracts import LineReplacement


@dataclass(frozen=True)
class DiffSummary:
    files: list[str]
    lines: int


def safe_path(workspace: Path, name: str) -> Path:
    relative = PurePosixPath(name)
    if (
        not name or "\\" in name or ":" in name or "\x00" in name
        or relative.is_absolute() or ".." in relative.parts
        or any(part in {".git", ".hg", ".svn"} for part in relative.parts)
        or name != relative.as_posix()
    ):
        raise ValueError("Expected a normalized relative workspace path")
    if reason := SecurityPolicy(workspace).check_path(name):
        raise ValueError(reason)
    candidate = workspace / name
    candidate.resolve().relative_to(workspace.resolve())
    for entry in (candidate, *candidate.parents):
        if entry == workspace:
            break
        if entry.is_symlink():
            raise ValueError("Symlink paths are not accepted for bug-fix changes")
    return candidate


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    return (
        "tests" in p.parts or "test" in p.parts or p.name == "conftest.py"
        or p.name.startswith("test_") or p.name.endswith("_test.py")
    )


def inspect_diff(diff: str, workspace: Path, *, reproduction: bool = False,
                 validate_edits: bool = True) -> DiffSummary:
    if not diff.strip() or len(diff) > 200_000:
        raise ValueError("Expected a nonempty, bounded unified diff")
    try:
        patch = PatchSet(diff)
    except (UnidiffParseError, ValueError, IndexError) as exc:
        raise ValueError("Malformed unified diff") from exc
    if not patch:
        raise ValueError("No file changes in unified diff")
    paths: list[str] = []
    lines = 0
    for file in patch:
        if file.is_binary_file or not len(file) or file.added + file.removed == 0:
            raise ValueError("Only textual unified diff hunks are supported")
        name = file.path
        target = safe_path(workspace, name)
        # A rename/deletion can require separate HITL semantics; defer to T03 integration.
        if file.is_removed_file or file.is_rename:
            raise ValueError("Bug-fix patches cannot delete or rename files")
        if name in paths:
            raise ValueError("Duplicate file sections in diff")
        paths.append(name)
        lines += file.added + file.removed
        if validate_edits:
            if file.is_added_file and target.exists():
                raise ValueError("A new-file patch cannot overwrite an existing file")
            if not file.is_added_file and not target.is_file():
                raise ValueError("An edit must refer to an existing file")
            if is_test_path(name) and not file.is_added_file:
                raise ValueError("Existing tests cannot be edited by T07; add a new reproduction test")
            if reproduction and (
                not file.is_added_file or not name.startswith("tests/")
                or not target.name.startswith("test_") or target.suffix != ".py"
            ):
                raise ValueError("Reproduction patches may only add new tests/test_*.py files")
    return DiffSummary(sorted(paths), lines)


def validate_selector(selector: list[str], workspace: Path) -> None:
    for nodeid in selector:
        if nodeid.startswith("-"):
            raise ValueError("Test selectors cannot contain pytest options")
        file_name = nodeid.split("::", 1)[0]
        path = safe_path(workspace, file_name)
        if not path.is_file() or path.suffix != ".py":
            raise ValueError("Test selectors must refer to existing Python files")


def replacement_diff(edit: LineReplacement, sources: Sequence[ContextSource]) -> str:
    """Build a unified hunk anchored to a unique block in the observed excerpts."""
    if any(ord(c) < 32 or ord(c) == 127 for c in edit.path):
        raise ValueError("Control characters in repair paths are unsupported")
    if any("\n" in line or "\r" in line for line in [*edit.before, *edit.after]):
        raise ValueError("Use exactly one source line per array element")
    if edit.before == edit.after:
        raise ValueError("The replacement does not change the source")
    starts = set()
    for source in sources:
        if source.file_path != edit.path or not source.line_number:
            continue
        lines = source.content.splitlines()
        for i in range(len(lines) - len(edit.before) + 1):
            if lines[i:i + len(edit.before)] == edit.before:
                starts.add(source.line_number + i)
    if len(starts) != 1:
        raise ValueError("before must identify exactly one observed block; copy the indentation and include adjacent lines")
    start = starts.pop()
    header = (f"--- a/{edit.path}\n+++ b/{edit.path}\n"
              f"@@ -{start},{len(edit.before)} +{start if edit.after else start - 1},{len(edit.after)} @@\n")
    return header + "".join("-" + line + "\n" for line in edit.before) + "".join(
        "+" + line + "\n" for line in edit.after
    )
