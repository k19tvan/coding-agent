"""Test execution wrappers and refactor test-integrity verification for UC-10."""

from __future__ import annotations

import io
import re
import tokenize
from pathlib import Path
from typing import Any, Literal

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.subagents.issue_agent.tools.execution import ExecutionService
from agent_system.subagents.safe_refactor_agent.contracts import TestRunRecord

_TEST_FILE_CI = re.compile(
    r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)",
    re.IGNORECASE,
)
_CONFIG_FILES_CI = frozenset({
    "pytest.ini",
    "setup.cfg",
    "tox.ini",
    "pyproject.toml",
    ".coveragerc",
})
_ASSERTION = re.compile(r"\bassert\w*\b|\bpytest\.raises\b|\bpytest\.warns\b|\bdef\s+test_\w+")
_WEAKEN_MARKERS = (
    (re.compile(r"@\s*pytest\.mark\.(?:skip|skipif|xfail)\b"), "skip/xfail marker"),
    (re.compile(r"\bpytest\.(?:skip|xfail)\s*\("), "runtime pytest.skip/xfail call"),
    (re.compile(r"\bunittest\.skip\w*\b"), "unittest.skip marker"),
    (re.compile(r"\bif\s+False\s*:"), "'if False:' dead branch"),
)
_BARE_RETURN = re.compile(r"(?:^|[:;])\s*return\b")
_BLOCKED_BASELINE_MARKERS = (
    "No module named",
    "ModuleNotFoundError",
    "ImportError",
    "ERROR collecting",
    "INTERNALERROR",
    "usage: pytest",
)


def _normalize_diff_path(path: str) -> str:
    norm = path.replace("\\", "/").strip()
    if norm.startswith(("a/", "b/")):
        norm = norm[2:]
    return norm


def is_refactor_test_file(path: str) -> bool:
    """Case-insensitive test file detection (including conftest.py)."""
    return bool(_TEST_FILE_CI.search(_normalize_diff_path(path)))


def is_test_config_file(path: str) -> bool:
    """Case-insensitive pytest/coverage config file detection."""
    return Path(_normalize_diff_path(path)).name.casefold() in _CONFIG_FILES_CI


def _format_failure(item: Any) -> str:
    if isinstance(item, dict):
        kind = item.get("kind", "failure")
        name = item.get("name", "<unknown>")
        msg = item.get("message", "")
    else:
        kind = getattr(item, "kind", "failure")
        name = getattr(item, "name", "<unknown>")
        msg = getattr(item, "message", "")
    return f"{kind}: {name} - {msg}" if msg else f"{kind}: {name}"


def _run_pytest_phase(
    registry: Any,
    workspace_root: str | Path,
    *,
    phase: Literal["baseline", "step_selector", "step_full", "rollback_verify", "final_full"],
    selector: str | None = None,
    timeout: int = 120,
) -> TestRunRecord:
    output = ExecutionService(workspace_root, registry).run_tests(
        selector, timeout=timeout, require_network_namespace=False,
    )

    combined = f"{output.error or ''}\n{output.output_tail or ''}"
    exit_code = getattr(output, "exit_code", None)
    no_tests = (
        (exit_code == 5 or (getattr(output, "no_tests_collected", False) and exit_code in (None, 5)))
        and output.failed == 0 and output.errors == 0 and output.passed == 0
        and output.status not in {"timeout", "blocked"}
        and not any(marker.casefold() in combined.casefold() for marker in (*_BLOCKED_BASELINE_MARKERS, "SyntaxError", "IndentationError", "collection error"))
    )
    if no_tests:
        return TestRunRecord(
            phase=phase, selector=selector, status="no_tests", success=False,
            no_tests_collected=True, exit_code=5, duration_seconds=output.duration,
            error=output.error, output_tail=output.output_tail,
        )
    status: Literal["passed", "failed", "timeout", "error", "blocked"] = output.status
    if output.status == "error":
        if "No module named pytest" in combined:
            status = "blocked"
        elif phase == "baseline" and any(marker in combined for marker in _BLOCKED_BASELINE_MARKERS):
            status = "blocked"

    return TestRunRecord(
        phase=phase,
        selector=selector,
        status=status,
        success=(status == "passed"),
        exit_code=exit_code,
        passed=output.passed,
        failed=output.failed,
        errors=output.errors,
        duration_seconds=output.duration,
        failures=[_format_failure(item) for item in output.failures],
        error=output.error,
        output_tail=output.output_tail,
    )


def run_baseline_verification(
    registry: Any,
    workspace_root: str | Path,
    *,
    timeout: int = 120,
) -> TestRunRecord:
    """Run full pytest suite at baseline and classify pass/fail/timeout/error/blocked."""
    return _run_pytest_phase(registry, workspace_root, phase="baseline", timeout=timeout)


def run_step_verification(
    registry: Any,
    workspace_root: str | Path,
    *,
    selector: str | None = None,
    timeout: int = 120,
) -> list[TestRunRecord]:
    """Run targeted selector tests (if given), then full suite if selector passes."""
    records: list[TestRunRecord] = []
    cleaned_selector = selector.strip() if isinstance(selector, str) and selector.strip() else None
    if cleaned_selector:
        sel_record = _run_pytest_phase(
            registry,
            workspace_root,
            phase="step_selector",
            selector=cleaned_selector,
            timeout=timeout,
        )
        records.append(sel_record)
        if not sel_record.success and sel_record.status != "no_tests":
            return records

    full_record = _run_pytest_phase(
        registry,
        workspace_root,
        phase="step_full",
        selector=None,
        timeout=timeout,
    )
    records.append(full_record)
    return records


def run_final_verification(
    registry: Any,
    workspace_root: str | Path,
    *,
    timeout: int = 120,
) -> TestRunRecord:
    """Run full pytest suite as final verification after all steps complete."""
    return _run_pytest_phase(registry, workspace_root, phase="final_full", timeout=timeout)


def _substitute_identifier_tokens(line: str, old_sym: str, new_sym: str) -> str:
    """Replace exact Python NAME tokens matching *old_sym* with *new_sym* in *line*."""
    tokens: list[tokenize.TokenInfo] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(line).readline):
            tokens.append(tok)
    except (tokenize.TokenError, IndentationError):
        pass

    pieces: list[str] = []
    pos = 0
    for tok in tokens:
        if (
            tok.type == tokenize.NAME
            and tok.string == old_sym
            and tok.start[0] == 1
            and tok.end[0] == 1
        ):
            pieces.append(line[pos:tok.start[1]])
            pieces.append(new_sym)
            pos = tok.end[1]
    pieces.append(line[pos:])
    return "".join(pieces)


def _hunk_is_pure_symbol_rename(hunk: Any, old_sym: str, new_sym: str) -> bool:
    """Return True iff every change block in *hunk* is a 1:1 token-exact rename old_sym -> new_sym."""
    if not (old_sym.isidentifier() and new_sym.isidentifier() and old_sym != new_sym):
        return False

    blocks: list[tuple[list[str], list[str]]] = []
    rem_buf: list[str] = []
    add_buf: list[str] = []

    def _flush() -> None:
        if rem_buf or add_buf:
            blocks.append((list(rem_buf), list(add_buf)))
            rem_buf.clear()
            add_buf.clear()

    for ln in hunk:
        if ln.line_type == "-":
            if add_buf:
                _flush()
            rem_buf.append(ln.value.rstrip("\r\n"))
        elif ln.line_type == "+":
            add_buf.append(ln.value.rstrip("\r\n"))
        elif ln.line_type == "\\":
            continue
        else:
            _flush()
    _flush()

    if not blocks:
        return False

    changed_any = False
    for rem_lines, add_lines in blocks:
        if len(rem_lines) != len(add_lines):
            return False
        for old_line, new_line in zip(rem_lines, add_lines):
            substituted = _substitute_identifier_tokens(old_line, old_sym, new_sym)
            if substituted != new_line:
                return False
            if old_line != new_line:
                changed_any = True
    return changed_any


def _check_added_weakening(hunk: Any, path: str, *, is_added_file: bool) -> str | None:
    removed_stripped = {ln.value.strip() for ln in hunk if ln.line_type == "-"}
    context_and_removed = [ln.value for ln in hunk if ln.line_type in (" ", "-")]
    in_test_fn = "def test_" in (getattr(hunk, "section_header", "") or "") or any(
        "def test_" in line for line in context_and_removed
    )

    for ln in hunk:
        if ln.line_type != "+":
            continue
        raw = ln.value
        stripped = raw.strip()
        if stripped in removed_stripped:
            continue
        for pattern, label in _WEAKEN_MARKERS:
            if pattern.search(raw):
                return (
                    f"Test-integrity guard: adding {label} in '{path}' is not allowed "
                    f"({stripped[:80]!r})."
                )
        if not stripped.startswith("#") and _BARE_RETURN.search(raw) and (is_added_file or in_test_fn or removed_stripped):
            return (
                f"Test-integrity guard: adding early return in '{path}' is not allowed "
                f"({stripped[:80]!r})."
            )
    return None


def check_refactor_test_integrity(
    unified_diff: str,
    *,
    allow_rename: tuple[str, str] | None = None,
    allowed_approved_test_paths: frozenset[str] = frozenset(),
) -> str | None:
    """Validate a refactor diff against test-integrity and test-config protections.

    Returns an explanatory blocking reason string if forbidden, or None if allowed.
    """
    if not unified_diff.strip():
        return None
    try:
        patch = PatchSet(unified_diff)
    except UnidiffParseError as exc:
        return f"Invalid unified diff: {exc}"

    allowed_ci = {
        _normalize_diff_path(p).lstrip("./").casefold()
        for p in allowed_approved_test_paths
    }

    for pf in patch:
        norm_path = _normalize_diff_path(pf.path)
        norm_ci = norm_path.lstrip("./").casefold()
        basename_ci = Path(norm_path).name.casefold()

        if is_test_config_file(norm_path):
            if norm_ci not in allowed_ci:
                return (
                    f"Test-integrity guard: modifying pytest/coverage config '{norm_path}' "
                    "is not allowed without explicit approval."
                )
            continue

        if not is_refactor_test_file(norm_path):
            continue

        if basename_ci == "conftest.py" and pf.is_added_file:
            return f"Test-integrity guard: adding '{norm_path}' is not allowed."

        if norm_ci in allowed_ci:
            continue

        if pf.is_removed_file:
            return f"Test-integrity guard: deleting the existing test file '{norm_path}' is not allowed."

        for hunk in pf:
            if reason := _check_added_weakening(hunk, norm_path, is_added_file=pf.is_added_file):
                return reason

            if pf.is_added_file:
                continue

            if allow_rename is not None and _hunk_is_pure_symbol_rename(
                hunk, allow_rename[0], allow_rename[1]
            ):
                continue

            added = {ln.value.strip() for ln in hunk if ln.line_type == "+"}
            in_test_def = bool(
                re.search(r"\bdef\s+test_\w+", getattr(hunk, "section_header", "") or "")
            )
            for ln in hunk:
                raw_line = ln.value
                text = raw_line.strip()
                if ln.line_type in (" ", "-") and re.match(r"^\s*(?:async\s+)?def\s+test_\w+", raw_line):
                    in_test_def = True
                elif ln.line_type in (" ", "-") and re.match(r"^(?:async\s+)?def\s+(?!test_)\w+|^class\s+\w+", raw_line):
                    in_test_def = False

                is_comment_or_empty = (not text) or text.startswith("#")
                if ln.line_type == "-" and text not in added:
                    if _ASSERTION.search(text) or (in_test_def and not is_comment_or_empty):
                        return (
                            f"Test-integrity guard: patch removes or modifies existing test logic in "
                            f"'{norm_path}' ({text[:80]!r})."
                        )

    return None
