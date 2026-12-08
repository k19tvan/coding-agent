"""Decide whether a recorded diff was already (fully or partly) applied to a workspace.

An interrupted step may have written some or all of its files before the process died. Re-applying
the whole diff would duplicate edits, so a resume applies only what is still pending.
"""

from __future__ import annotations

from pathlib import Path

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.subagents.bugfix_agent.patches import safe_path
from agent_system.subagents.issue_agent.tools.apply_patch import PatchError, _apply_hunks, _find_hunk


class PatchConflict(ValueError):
    """The workspace matches neither the pre-image nor the post-image of the diff."""


def _lines(text: str) -> list[str]:
    return [line.rstrip("\r\n") for line in text.splitlines(keepends=True)]


def _hunk_state(lines: list[str], hunk) -> str:
    pre = [ln.value.rstrip("\r\n") for ln in hunk if ln.line_type in (" ", "-")]
    post = [ln.value.rstrip("\r\n") for ln in hunk if ln.line_type in (" ", "+")]
    in_pre = in_post = True
    try:
        _find_hunk(lines, pre, hunk.source_start - 1)
    except PatchError:
        in_pre = False
    try:
        _find_hunk(lines, post, hunk.target_start - 1)
    except PatchError:
        in_post = False
    if in_pre and in_post:
        # A pure addition leaves its pre-image intact, and a pure deletion leaves its post-image intact.
        if all(ln.line_type != "-" for ln in hunk):
            return "applied"
        if all(ln.line_type != "+" for ln in hunk):
            return "pending"
    if in_pre == in_post:
        return "conflict"
    return "pending" if in_pre else "applied"


def _file_state(patched_file, root: Path) -> str:
    target = safe_path(root, patched_file.path)
    if patched_file.is_added_file:
        expected = _apply_hunks("", patched_file)
        if not target.exists():
            return "pending"
        return "applied" if target.read_text(encoding="utf-8") == expected else "conflict"
    if not target.is_file():
        return "conflict"
    current = _lines(target.read_text(encoding="utf-8"))
    states = {_hunk_state(current, hunk) for hunk in patched_file}
    return states.pop() if len(states) == 1 else "conflict"


def pending_diff(diff: str, workspace: str | Path) -> str:
    """The part of `diff` still to apply: empty when everything is in place.

    Raises PatchConflict when a file is neither untouched nor fully patched.
    """
    root = Path(workspace).resolve()
    try:
        patch = PatchSet(diff)
    except (UnidiffParseError, ValueError, IndexError) as exc:
        raise PatchConflict("Recorded diff cannot be parsed") from exc
    if diff.strip() and not len(patch):
        raise PatchConflict("Recorded diff contains no file changes")
    pending: list[str] = []
    for patched_file in patch:
        state = _file_state(patched_file, root)
        if state == "conflict":
            raise PatchConflict(f"{patched_file.path} matches neither the original nor the patched content")
        if state == "pending":
            pending.append(str(patched_file))
    return "".join(pending)
