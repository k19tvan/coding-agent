"""Validate proposed patches without applying them or weakening the T03 guard."""

import ast
import difflib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from collections.abc import Collection, Sequence

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ContextSource
from agent_system.core.security.policy import SecurityPolicy

from agent_system.subagents.issue_agent.tools.apply_patch import _apply_hunks

from .contracts import LineReplacement, LocatedContext, NewTestFile, RangeEditSet, RangeReplacement, ReproductionPlan


class UnchangedReplacement(ValueError):
    """An observed and valid range already contains the requested text."""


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
                 validate_edits: bool = True, prior_files: Collection[str] = ()) -> DiffSummary:
    """Check one diff, counting files from earlier validated steps as present."""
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
    if reproduction and len(patch) != 1:
        raise ValueError("Reproduction requires exactly one new test module")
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
            if file.is_added_file and (name in prior_files or target.exists()):
                raise ValueError("A new-file patch cannot overwrite an existing file")
            if not file.is_added_file and name not in prior_files and not target.is_file():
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


def replacement_diff(edit: LineReplacement | RangeReplacement, sources: Sequence[ContextSource]) -> str:
    """Build a unified hunk anchored to a unique block in the observed excerpts."""
    if any(ord(c) < 32 or ord(c) == 127 for c in edit.path):
        raise ValueError("Control characters in repair paths are unsupported")
    if isinstance(edit, RangeReplacement):
        count = (edit.end_line or edit.start_line) - edit.start_line + 1
        if not 1 <= count <= 150:
            raise ValueError("Choose between 1 and 150 consecutive observed lines")
        for source in sources:
            if source.file_path != edit.path or source.line_number is None:
                continue
            offset = edit.start_line - source.line_number
            lines = source.content.splitlines()
            if 0 <= offset and offset + count <= len(lines):
                start = edit.start_line
                before = lines[offset:offset + count]
                break
        else:
            raise ValueError("Range must be contained within one displayed source excerpt")
    else:
        before = edit.before
        starts = set()
        for source in sources:
            if source.file_path != edit.path or not source.line_number:
                continue
            lines = source.content.splitlines()
            for i in range(len(lines) - len(before) + 1):
                if lines[i:i + len(before)] == before:
                    starts.add(source.line_number + i)
        if len(starts) != 1:
            raise ValueError("before must identify exactly one observed block; use its displayed start_line and end_line")
        start = starts.pop()
    if any("\n" in line or "\r" in line for line in [*before, *edit.after]):
        raise ValueError("Use exactly one source line per array element")
    # Providers sometimes echo an adjacent import as part of an insertion.
    # Only deduplicate simple module imports confirmed by our guarded AST scan.
    if len(before) == 1 and before[0] in edit.after and all(
        re.fullmatch(r"import [a-zA-Z_]\w*", line) for line in edit.after
    ):
        adjacent = {s.content for s in sources if s.file_path == edit.path
                    and s.relevance_note == "module import" and s.line_number in {start - 1, start + 1}}
        adjacent.discard(before[0])
        edit = edit.model_copy(update={"after": list(dict.fromkeys(
            line for line in edit.after if line not in adjacent
        ))})
    if before == edit.after:
        raise UnchangedReplacement("The replacement does not change the source")
    header = (f"--- a/{edit.path}\n+++ b/{edit.path}\n"
              f"@@ -{start},{len(before)} +{start if edit.after else start - 1},{len(edit.after)} @@\n")
    # Keep the complete observed range as the application anchor, but count
    # identical lines as context, especially on whole-function repair retries.
    body = []
    matcher = difflib.SequenceMatcher(None, before, edit.after, autojunk=False)
    for tag, left, right, new_left, new_right in matcher.get_opcodes():
        if tag == "equal":
            body.extend(" " + line + "\n" for line in before[left:right])
        else:
            body.extend("-" + line + "\n" for line in before[left:right])
            body.extend("+" + line + "\n" for line in edit.after[new_left:new_right])
    return header + "".join(body)


def multi_replacement_diff(batch: RangeEditSet, sources: Sequence[ContextSource]) -> str:
    """Build one section per file and adjust target coordinates for earlier hunks."""
    sections = {}
    for edit in sorted(batch.edits, key=lambda item: (item.path, item.start_line)):
        try:
            section = PatchSet(replacement_diff(edit, sources))[0]
        except UnchangedReplacement:
            continue
        if edit.path not in sections:
            sections[edit.path] = section
            continue
        previous = sections[edit.path]
        last = previous[-1]
        if edit.start_line < last.source_start + last.source_length:
            raise ValueError("Line ranges in one repair must not overlap")
        hunk = section[0]
        hunk.target_start += previous.added - previous.removed
        previous.append(hunk)
    if not sections:
        raise UnchangedReplacement("The replacements do not change the source")
    return "".join(str(section) for section in sections.values())


def python_source(code: str) -> str:
    """Accept bare Python or exactly one Markdown Python block."""
    fenced = re.fullmatch(r"\s*```(?:python|py)?[ \t]*\r?\n(.*?)\r?\n```\s*", code, re.DOTALL | re.IGNORECASE)
    return fenced[1] if fenced else code


def new_test_plan(test: NewTestFile, workspace: Path) -> ReproductionPlan:
    target = safe_path(workspace, test.path)
    if (target.exists() and target.is_file() and test.path.startswith("tests/")
            and target.name.startswith("test_") and target.suffix == ".py"):
        # Never overwrite an existing test, even if the model reuses its filename.
        for i in range(1, 101):
            candidate = f"tests/test_repro_{i}.py"
            if not safe_path(workspace, candidate).exists():
                test = test.model_copy(update={"path": candidate})
                break
        else:
            raise ValueError("No unused reproduction filename available")
    if any(ord(c) < 32 or ord(c) == 127 for c in test.path):
        raise ValueError("Control characters in test paths are unsupported")
    content = python_source(test.content).rstrip("\r\n") + "\n"
    diff = "".join(difflib.unified_diff([], content.splitlines(keepends=True),
                                        fromfile="/dev/null", tofile=f"b/{test.path}"))
    return ReproductionPlan(diff=diff, selector=[test.path], size_justification=test.size_justification)


def validate_test_module(tree: ast.Module) -> None:
    """Reject clearly uncollectable drafts before creating a file in the sandbox."""
    functions = []
    for node in tree.body:
        candidates = node.body if isinstance(node, ast.ClassDef) and node.name.startswith("Test") else [node]
        functions.extend(n for n in candidates if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                         and n.name.startswith("test_"))
    if not functions:
        raise ValueError("Include a pytest function named test_* in the new module")
    for fn in functions:
        parameters = {arg.arg for arg in [*fn.args.args, *fn.args.kwonlyargs]}
        for decorator in fn.decorator_list:
            if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "parametrize" and decorator.args):
                continue
            names = decorator.args[0]
            if not isinstance(names, ast.Constant) or not isinstance(names.value, str):
                continue
            if any(kw.arg == "indirect" for kw in decorator.keywords):
                continue
            for name in names.value.split(","):
                if name.strip() and name.strip() not in parameters:
                    raise ValueError(f"pytest parameter {name.strip()!r} missing from {fn.name} signature")


def validate_python_edits(diff: str, context: LocatedContext, *, reproduction: bool = False) -> None:
    """Preview T03 hunks in memory before a syntax error can break test collection."""
    for section in PatchSet(diff):
        path = section.path
        if not path.endswith(".py") or path in context.truncated_files:
            continue
        original = "" if section.is_added_file else context.indexed_files.get(path)
        if original is None:
            continue
        try:
            ast.parse(original)
        except SyntaxError:
            continue  # The original module already failed to parse.
        preview = _apply_hunks(original, section)
        try:
            tree = ast.parse(preview)
            if reproduction:
                validate_test_module(tree)
        except SyntaxError as exc:
            hint = ("Change only the header line and preserve its indented body."
                    if "expected an indented block" in exc.msg else
                    "Check indentation and preserve adjacent statements.")
            raise ValueError(f"Patch would cause {path}:L{exc.lineno}: {exc.msg}. {hint}") from exc


def validated_repair_diff(diff: str, context: LocatedContext) -> str:
    """Recover surrounding layout for an otherwise invalid one-line replacement."""
    try:
        validate_python_edits(diff, context)
        return diff
    except ValueError as exc:
        sections = PatchSet(diff)
        if "unexpected indent" in str(exc) or "unindent does not match" in str(exc):
            changed = False
            for section in sections:
                if (section.path not in context.indexed_files or section.path in context.truncated_files
                        or not str(exc).startswith(f"Patch would cause {section.path}:L")):
                    continue
                for hunk in section:
                    if hunk.added != 1 or hunk.removed != 1:
                        continue
                    old = next(line.value for line in hunk if line.is_removed)
                    new = next(line for line in hunk if line.is_added)
                    if not str(exc).startswith(f"Patch would cause {section.path}:L{new.target_line_no}:"):
                        continue
                    if (not old.strip() or not new.value.strip() or "\t" in old or "\t" in new.value
                            or old.rstrip().endswith(":") or new.value.rstrip().endswith(":")):
                        continue
                    indent = old[:len(old) - len(old.lstrip(" "))]
                    aligned = indent + new.value.lstrip(" ")
                    if new.value != aligned:
                        new.value = aligned
                        changed = True
            if changed:
                corrected = str(sections)
                validate_python_edits(corrected, context)
                return corrected
        if len(sections) != 1 or len(sections[0]) != 1 or sections[0].added != 1 or sections[0].removed != 1:
            raise
        hunk = sections[0][0]
        removed = next(line for line in hunk if line.is_removed)
        added = next(line for line in hunk if line.is_added)
        for source in context.option_sources:
            prefix = "Check option wiring. Possible replacement: "
            if (source.file_path != sections[0].path or source.line_number != removed.source_line_no
                    or source.content != removed.value.rstrip("\r\n") or not source.relevance_note.startswith(prefix)):
                continue
            candidate = source.relevance_note.removeprefix(prefix)
            # Recover indentation and closing delimiters from the guarded
            # candidate only. The model must still select the same expression.
            if candidate.strip().rstrip(",)]} ") != added.value.strip().rstrip(",)]} "):
                continue
            added.value = candidate + "\n"
            corrected = str(sections)
            validate_python_edits(corrected, context)
            return corrected
        raise
