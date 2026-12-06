"""Parse the exact evidence that can be cited or sent to the reviewer."""

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
import re

from agent_system.core.security.policy import SecurityPolicy


class ReviewError(ValueError):
    """The reviewer could not establish a valid verdict."""


@dataclass
class FileChange:
    path: str
    new: bool
    # Consecutive post-image lines per hunk for AST inspection.
    hunks: list[dict[int, str]] = field(default_factory=list)
    added: dict[int, str] = field(default_factory=dict)
    anchors: set[int] = field(default_factory=set)
    evidence: list[tuple[str, int, str]] = field(default_factory=list)


_HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?$")
_METADATA = ("diff --git ", "index ", "new file mode ", "deleted file mode ", "old mode ",
             "new mode ", "similarity index ", "rename from ", "rename to ", "copy from ", "copy to ")


def _path(header: str, prefix: str, policy: SecurityPolicy) -> str | None:
    name = header[4:].partition("\t")[0]
    if name == "/dev/null":
        return None
    path = name.removeprefix(prefix)
    if (not path or path != str(PurePosixPath(path)) or path == "." or "\\" in path
            or PureWindowsPath(path).drive or path.startswith("/") or ".." in path.split("/")
            or ".git" in path.casefold().split("/") or any(ord(c) < 32 for c in path) or policy.check_path(path)):
        raise ReviewError("Unsafe or unsupported file path in diff")
    return path


def parse_diff(diff: str, root: Path) -> dict[str, FileChange]:
    if len(diff) > 100_000 or "\x00" in diff:
        raise ReviewError("Diff exceeds the review limit or contains binary data")
    if not diff.strip():
        return {}
    policy = SecurityPolicy(root)
    lines = diff.splitlines()
    changes: dict[str, FileChange] = {}
    i = 0
    pending_metadata = False
    while i < len(lines):
        if lines[i].startswith(_METADATA):
            if lines[i].startswith("diff --git ") and pending_metadata:
                raise ReviewError("File without a reviewable text hunk")
            pending_metadata = True
            i += 1
            continue
        if not lines[i].startswith("--- ") or i+1 >= len(lines) or not lines[i+1].startswith("+++ "):
            raise ReviewError("Expected unified diff file headers")
        old = _path(lines[i], "a/", policy)
        new = _path(lines[i+1], "b/", policy)
        path = new or old
        if path is None or path in changes:
            raise ReviewError("Invalid or duplicate file in diff")
        change = changes[path] = FileChange(path, new=old is None)
        pending_metadata = False
        i += 2
        while i < len(lines) and (match := _HEADER.fullmatch(lines[i])):
            old_line, old_count, new_line, new_count = (
                int(value) if value is not None else 1 for value in match.groups()
            )
            if (old_count and not old_line) or (new_count and not new_line):
                raise ReviewError("Invalid hunk coordinates")
            deletion_only = new_count == 0
            hunk: dict[int, str] = {}
            change.hunks.append(hunk)
            i += 1
            while old_count or new_count:
                if i >= len(lines) or not lines[i] or lines[i][0] not in " +-":
                    raise ReviewError("Incomplete unified diff hunk")
                kind, content = lines[i][0], lines[i][1:]
                coord = old_line if kind == "-" else new_line
                change.evidence.append((kind, coord, content))
                if kind != "-":
                    if any(new_line in earlier for earlier in change.hunks[:-1]):
                        raise ReviewError("Overlapping diff hunks")
                    hunk[new_line] = content
                    change.anchors.add(new_line)
                    if kind == "+":
                        change.added[new_line] = content
                    new_line += 1
                    new_count -= 1
                if kind != "+":
                    if deletion_only:
                        change.anchors.add(old_line)
                    old_line += 1
                    old_count -= 1
                if min(old_count, new_count) < 0:
                    raise ReviewError("Hunk size disagrees with its header")
                i += 1
                if i < len(lines) and lines[i] == "\\ No newline at end of file":
                    i += 1
        if not change.hunks:
            raise ReviewError("Expected at least one text hunk per file")
    if pending_metadata:
        raise ReviewError("File without a reviewable text hunk")
    return changes
