"""Advisory helper recommending the lowest-coverage Python source modules from existing coverage data."""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_system.core.security.policy import SecurityPolicy, denied_path_reason

_IGNORED_SEGMENTS: frozenset[str] = frozenset({
    ".git",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "vendor",
    "third_party",
    "site-packages",
    "dist",
    "build",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "migrations",
    "generated",
    "htmlcov",
})
_TEST_DIRS: frozenset[str] = frozenset({"tests", "test", "__tests__"})
_DEFAULT_COVERAGE_FILES: tuple[str, ...] = ("coverage.json", ".coverage.json")


class CoverageModuleSuggestion(BaseModel):
    """A single measured in-repo source module recommended for unit test generation."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    target_file: str = Field(..., min_length=1)
    percent_covered: float = Field(..., ge=0.0, le=100.0)
    covered_statements: int = Field(..., ge=0)
    num_statements: int = Field(..., ge=1)
    missing_statements: int = Field(..., ge=0)


class CoverageSuggestionReport(BaseModel):
    """Result of inspecting pre-existing coverage data without executing tests."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    status: Literal["ok", "no_coverage_data"]
    source: str | None = None
    suggestions: list[CoverageModuleSuggestion] = Field(default_factory=list)
    unmeasured_module_count: int = Field(default=0, ge=0)
    message: str = ""


def _is_test_rel_path(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.lower().split("/") if p]
    if not parts:
        return True
    if any(seg in _TEST_DIRS for seg in parts[:-1]):
        return True
    name = parts[-1]
    return name == "conftest.py" or name.startswith("test_") or name.endswith("_test.py")


def _is_excluded_source_rel_path(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.split("/") if p]
    if not parts:
        return True
    lower_parts = [p.lower() for p in parts]
    if any(seg in _IGNORED_SEGMENTS or seg.endswith(".egg-info") for seg in lower_parts):
        return True
    name_lower = lower_parts[-1]
    if not name_lower.endswith(".py"):
        return True
    if name_lower.endswith(("_pb2.py", "_pb2_grpc.py")):
        return True
    if _is_test_rel_path(rel_posix):
        return True
    return False


def _normalize_repo_rel_py(
    raw_key: str,
    repo_root: Path,
    policy: SecurityPolicy,
) -> str | None:
    if not isinstance(raw_key, str) or not raw_key.strip() or "\x00" in raw_key:
        return None
    cleaned = raw_key.strip()
    is_abs = cleaned.startswith("/") or bool(PureWindowsPath(cleaned).drive) or Path(cleaned).is_absolute()
    try:
        candidate = Path(cleaned) if is_abs else (repo_root / cleaned)
        for p in (candidate, *candidate.parents):
            if p == repo_root:
                break
            if p.is_symlink() or (callable(getattr(p, "is_junction", None)) and p.is_junction()):
                return None
        resolved = candidate.resolve()
        rel_posix = resolved.relative_to(repo_root).as_posix()
    except (ValueError, OSError, RuntimeError):
        return None

    if not resolved.is_file():
        return None
    if denied_path_reason(rel_posix) is not None or policy.check_path(rel_posix) is not None:
        return None
    if _is_excluded_source_rel_path(rel_posix):
        return None
    return rel_posix


def _count_eligible_repo_py_files(repo_root: Path, policy: SecurityPolicy) -> set[str]:
    eligible: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(repo_root, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d.lower() not in _IGNORED_SEGMENTS
            and not d.lower().endswith(".egg-info")
            and d.lower() not in _TEST_DIRS
            and policy.check_path(Path(dirpath) / d) is None
        )
        for filename in sorted(filenames):
            if not filename.lower().endswith(".py"):
                continue
            full_path = Path(dirpath) / filename
            try:
                rel_posix = full_path.resolve().relative_to(repo_root).as_posix()
            except (ValueError, OSError):
                continue
            if denied_path_reason(rel_posix) is not None or policy.check_path(rel_posix) is not None:
                continue
            if not _is_excluded_source_rel_path(rel_posix):
                eligible.add(rel_posix)
    return eligible


def _load_coverage_payload(
    repo_root: Path,
    policy: SecurityPolicy,
    *,
    coverage_data: Mapping[str, Any] | None,
    coverage_json_path: str | Path | None,
) -> tuple[Mapping[str, Any] | None, str | None, str | None]:
    if coverage_data is not None:
        return coverage_data, "inline_coverage_data", None

    candidate_path: Path | None = None
    source_label: str | None = None
    if coverage_json_path is not None:
        raw_p = Path(coverage_json_path).expanduser()
        if not raw_p.is_absolute():
            if ".." in raw_p.parts:
                return None, None, "coverage_json_path must not contain '..' traversal segments."
            raw_p = repo_root / raw_p
        candidate_path = raw_p
        source_label = str(coverage_json_path)
    else:
        for rel_name in _DEFAULT_COVERAGE_FILES:
            cand = repo_root / rel_name
            if cand.exists() or cand.is_symlink():
                candidate_path = cand
                source_label = rel_name
                break

    if candidate_path is None:
        return None, None, None

    if candidate_path.is_symlink() or not candidate_path.is_file():
        return None, source_label, f"Coverage file '{source_label}' is missing or a symlink."

    try:
        resolved = candidate_path.resolve()
        if resolved.is_relative_to(repo_root):
            rel = resolved.relative_to(repo_root).as_posix()
            if denied_path_reason(rel) is not None or policy.check_path(rel) is not None:
                return None, source_label, f"Access to coverage file '{rel}' is denied."
        parsed = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, source_label, f"Could not read coverage JSON '{source_label}': {exc}"

    if not isinstance(parsed, Mapping):
        return None, source_label, f"Coverage JSON '{source_label}' must be a JSON object."
    return parsed, source_label, None


def suggest_low_coverage_modules(
    repo_path: str | Path,
    *,
    coverage_data: Mapping[str, Any] | None = None,
    coverage_json_path: str | Path | None = None,
    max_suggestions: int = 3,
) -> CoverageSuggestionReport:
    """Return up to `max_suggestions` lowest-coverage source Python modules from existing coverage data.

    Never executes pytest or mutates the repository. Distinguishes unmeasured modules
    (`no_coverage_data`) from measured `0.0%` modules (`num_statements > 0, covered_lines == 0`).
    """
    limit = max(1, min(int(max_suggestions), 10))
    root = Path(repo_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        return CoverageSuggestionReport(
            status="no_coverage_data",
            message=f"Repository path does not exist or is not a directory: '{repo_path}'.",
        )

    policy = SecurityPolicy(root)
    payload, source_label, load_error = _load_coverage_payload(
        root,
        policy,
        coverage_data=coverage_data,
        coverage_json_path=coverage_json_path,
    )
    if load_error is not None:
        return CoverageSuggestionReport(status="no_coverage_data", source=source_label, message=load_error)
    if payload is None:
        return CoverageSuggestionReport(
            status="no_coverage_data",
            message="No pre-computed coverage JSON data available; specify target_file explicitly.",
        )

    files_map = payload.get("files")
    if not isinstance(files_map, Mapping) or not files_map:
        return CoverageSuggestionReport(
            status="no_coverage_data",
            source=source_label,
            message="Coverage report contains no measured 'files' entries.",
        )

    suggestions_by_path: dict[str, CoverageModuleSuggestion] = {}
    for raw_key, entry in files_map.items():
        if not isinstance(entry, Mapping):
            continue
        rel_path = _normalize_repo_rel_py(str(raw_key), root, policy)
        if rel_path is None:
            continue
        summary = entry.get("summary")
        if not isinstance(summary, Mapping):
            continue
        try:
            num_statements = int(summary["num_statements"])
            covered_statements = int(summary["covered_lines"])
            percent_covered = float(summary["percent_covered"])
        except (KeyError, TypeError, ValueError):
            continue
        if num_statements <= 0:
            continue
        clamped_pct = max(0.0, min(100.0, round(percent_covered, 4)))
        clamped_cov = max(0, min(num_statements, covered_statements))
        missing = max(0, num_statements - clamped_cov)
        suggestions_by_path[rel_path] = CoverageModuleSuggestion(
            target_file=rel_path,
            percent_covered=clamped_pct,
            covered_statements=clamped_cov,
            num_statements=num_statements,
            missing_statements=missing,
        )

    eligible_repo_files = _count_eligible_repo_py_files(root, policy)
    unmeasured_count = len(eligible_repo_files - set(suggestions_by_path))

    if not suggestions_by_path:
        return CoverageSuggestionReport(
            status="no_coverage_data",
            source=source_label,
            unmeasured_module_count=unmeasured_count,
            message="No eligible in-repo source Python modules had measured statement coverage.",
        )

    ranked = sorted(
        suggestions_by_path.values(),
        key=lambda item: (item.percent_covered, -item.missing_statements, item.target_file),
    )[:limit]

    return CoverageSuggestionReport(
        status="ok",
        source=source_label,
        suggestions=ranked,
        unmeasured_module_count=unmeasured_count,
        message=f"Found {len(ranked)} low-coverage module suggestion(s) from '{source_label}'.",
    )
