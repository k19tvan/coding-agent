"""Automated real-Git evaluation runner and scorer for UC-09 (T14 Release Notes & PR Description).

Materializes declarative JSONL evaluation cases (`cases_uc09_release_notes.jsonl`) into isolated
temporary Git repositories, executes the full `generate_release_notes` LangGraph pipeline without
exposing expected answers to the agent, scores strict grounding/anti-hallucination criteria, and
exports both JSON (`uc09_latest_report.json`) and Markdown (`uc09_latest_report.md`) reports.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
import datetime
import json
import os
from pathlib import Path
from pathlib import PurePosixPath
import re
import subprocess
import sys
import tempfile
import time
from typing import Any, Literal
from uuid import uuid4

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

CURRENT_DIR = Path(__file__).resolve().parent
BACKEND_ROOT = CURRENT_DIR.parent
WORKSPACE_ROOT = BACKEND_ROOT.parent
SRC_DIR = BACKEND_ROOT / "src"
for _candidate in (str(SRC_DIR), str(BACKEND_ROOT)):
    if _candidate not in sys.path:
        sys.path.insert(0, _candidate)

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agent_system.core.llm.client import LLMClient
from agent_system.subagents.release_notes_agent.agent import (
    _resolve_llm_client,
    generate_release_notes,
)
from agent_system.subagents.release_notes_agent.contracts import (
    ComparisonMode,
    LinkedIssueInput,
    MotivationStatus,
    ReleaseNotesReport,
    ReleaseNotesRequest,
    TestExecutionEvidence,
    TestingStatus,
    normalize_issue_id,
)
from agent_system.subagents.release_notes_agent.validator import (
    _NEGATION_RE,
    _TEST_PASS_PATTERNS,
    _extract_inline_file_mentions,
    _has_unnegated_match,
    _normalize_item_dedup_key,
)

EXIT_OK = 0
EXIT_EVAL_FAILED = 1
EXIT_EVAL_CONFIG_ERROR = 3

DEFAULT_UC09_CASES_PATH = CURRENT_DIR / "cases_uc09_release_notes.jsonl"
DEFAULT_UC09_REPORTS_DIR = CURRENT_DIR / "reports"
LATEST_JSON_FILENAME = "uc09_latest_report.json"
LATEST_MD_FILENAME = "uc09_latest_report.md"

ChangelogCategoryName = Literal[
    "added",
    "changed",
    "deprecated",
    "removed",
    "fixed",
    "security",
]
ALL_CHANGELOG_CATEGORIES: tuple[ChangelogCategoryName, ...] = (
    "added",
    "changed",
    "deprecated",
    "removed",
    "fixed",
    "security",
)
_HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


class UC09DatasetError(ValueError):
    """Raised when `cases_uc09_release_notes.jsonl` is missing, malformed, or schema-invalid."""


def _validate_safe_rel_path(raw_path: Any, field_label: str) -> str:
    if not isinstance(raw_path, str):
        raise ValueError(f"'{field_label}' must be a string path")
    cleaned = raw_path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or "\x00" in cleaned:
        raise ValueError(f"'{field_label}' must be a non-empty relative path")
    if cleaned.startswith(("/", "~", "-")) or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise ValueError(f"'{field_label}' must be a safe relative repository path, got {raw_path!r}")
    parts = cleaned.split("/")
    if any(part in ("", ".", "..", ".git") or part.startswith("-") for part in parts):
        raise ValueError(f"'{field_label}' contains unsafe path segment(s): {raw_path!r}")
    return cleaned


class UC09CommitSpec(BaseModel):
    """Declarative specification for a single commit materialized in a temporary Git repo."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1)
    files: dict[str, str | None] = Field(..., min_length=1)

    @field_validator("message", mode="before")
    @classmethod
    def _check_msg(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Commit 'message' must be a non-empty string")
        return value.strip()

    @field_validator("files", mode="before")
    @classmethod
    def _check_files(cls, value: Any) -> dict[str, str | None]:
        if not isinstance(value, dict) or not value:
            raise ValueError("Commit 'files' must be a non-empty mapping of path -> content|null")
        normalized: dict[str, str | None] = {}
        for raw_k, raw_v in value.items():
            safe_k = _validate_safe_rel_path(raw_k, "commits.files.<key>")
            if raw_v is not None and not isinstance(raw_v, str):
                raise ValueError(f"Commit file '{safe_k}' content must be a string or null")
            normalized[safe_k] = raw_v
        return normalized


class UC09RequestInputs(BaseModel):
    """Caller inputs passed to `ReleaseNotesRequest` (never contains expected answers)."""

    model_config = ConfigDict(extra="forbid")

    version_tag: str = "Unreleased"
    release_date: str | None = None
    comparison_mode: ComparisonMode = "merge_base"
    issues: list[LinkedIssueInput] = Field(default_factory=list)
    test_evidence: TestExecutionEvidence | None = None


class UC09ExpectedSpec(BaseModel):
    """Declarative ground-truth expectations evaluated strictly outside the agent pipeline."""

    model_config = ConfigDict(extra="forbid")

    expected_non_empty_categories: list[ChangelogCategoryName] = Field(..., min_length=1)
    expected_empty_categories: list[ChangelogCategoryName] = Field(default_factory=list)
    expected_category_files: dict[ChangelogCategoryName, list[str]] = Field(default_factory=dict)
    expected_testing_status: TestingStatus
    expected_motivation_status: MotivationStatus
    expect_breaking: bool = False
    expected_breaking_categories: list[ChangelogCategoryName] = Field(default_factory=list)
    must_mention_files: list[str] = Field(default_factory=list)
    must_mention_symbols: list[str] = Field(default_factory=list)
    must_mention_breaking_symbols: list[str] = Field(default_factory=list)
    must_cite_all_commits: bool = True
    must_cite_issues: list[str] = Field(default_factory=list)
    forbidden_terms: list[str] = Field(default_factory=list)

    @field_validator("must_mention_files", mode="before")
    @classmethod
    def _norm_files(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'must_mention_files' must be a list of paths")
        return list(
            dict.fromkeys(_validate_safe_rel_path(item, f"must_mention_files[{i}]") for i, item in enumerate(value))
        )

    @field_validator("expected_category_files", mode="before")
    @classmethod
    def _norm_cat_files(cls, value: Any) -> dict[str, list[str]]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("'expected_category_files' must be a mapping")
        out: dict[str, list[str]] = {}
        for k, v in value.items():
            if not isinstance(v, list):
                raise ValueError(f"'expected_category_files.{k}' must be a list of paths")
            out[str(k)] = [
                _validate_safe_rel_path(item, f"expected_category_files.{k}[{i}]")
                for i, item in enumerate(v)
            ]
        return out

    @field_validator("must_cite_issues", mode="before")
    @classmethod
    def _norm_issues(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'must_cite_issues' must be a list")
        return list(dict.fromkeys(normalize_issue_id(str(v)) for v in value))

    @model_validator(mode="after")
    def _check_disjoint_categories(self) -> UC09ExpectedSpec:
        overlap = set(self.expected_non_empty_categories) & set(self.expected_empty_categories)
        if overlap:
            raise ValueError(
                f"expected_non_empty_categories and expected_empty_categories overlap on {sorted(overlap)}"
            )
        return self


class UC09EvalCase(BaseModel):
    """Single declarative UC-09 evaluation scenario."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2)
    scenario: str = Field(..., min_length=2)
    description: str = Field(..., min_length=5)
    base_files: dict[str, str] = Field(..., min_length=1)
    commits: list[UC09CommitSpec] = Field(..., min_length=1)
    request_inputs: UC09RequestInputs = Field(default_factory=UC09RequestInputs)
    expected: UC09ExpectedSpec

    @field_validator("id", "scenario", "description", mode="before")
    @classmethod
    def _strip_required(cls, value: Any, info: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"'{info.field_name}' must be a non-empty string")
        return value.strip()

    @field_validator("base_files", mode="before")
    @classmethod
    def _check_base_files(cls, value: Any) -> dict[str, str]:
        if not isinstance(value, dict) or not value:
            raise ValueError("'base_files' must be a non-empty mapping of path -> content")
        normalized: dict[str, str] = {}
        for raw_k, raw_v in value.items():
            safe_k = _validate_safe_rel_path(raw_k, "base_files.<key>")
            if not isinstance(raw_v, str):
                raise ValueError(f"Base file '{safe_k}' content must be a string")
            normalized[safe_k] = raw_v
        return normalized


@dataclass(frozen=True)
class MaterializedUC09Repo:
    """Metadata of a temporary Git repository materialized for one evaluation case."""

    repo_dir: Path
    base_sha: str
    head_sha: str
    commit_shas: tuple[str, ...]
    actual_changed_files: tuple[str, ...]


class UC09CaseResult(BaseModel):
    """Detailed per-case evaluation result for UC-09."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    scenario: str
    description: str
    passed: bool
    run_id: str
    pipeline_status: str
    schema_valid: bool
    base_sha: str
    head_sha: str
    in_range_commit_shas: list[str]
    actual_changed_files: list[str]
    expected_non_empty_categories: list[str]
    expected_empty_categories: list[str]
    actual_non_empty_categories: list[str]
    category_matched: bool
    expected_testing_status: str
    actual_testing_status: str
    expected_motivation_status: str
    actual_motivation_status: str
    expect_breaking: bool
    actual_breaking: bool
    checked_claims_count: int
    valid_claim_refs_count: int
    valid_claim_refs_rate: float
    invalid_refs: list[str] = Field(default_factory=list)
    out_of_diff_files: list[str] = Field(default_factory=list)
    out_of_diff_files_count: int = 0
    hallucinated_changes: list[str] = Field(default_factory=list)
    hallucinated_changes_count: int = 0
    failures: list[str] = Field(default_factory=list)
    duration_ms: int = 0


class UC09SuiteReport(BaseModel):
    """Aggregate suite report for the 5 mandatory UC-09 evaluations."""

    model_config = ConfigDict(extra="forbid")

    suite_run_id: str
    timestamp_utc: str
    source_head_sha: str
    cases_path: str
    is_offline: bool
    llm_provider: str
    llm_model: str
    offline_note: str | None = None
    total_cases: int
    passed_cases: int
    failed_cases: int
    pass_rate: float
    schema_valid_rate: float
    valid_claim_refs_rate: float
    out_of_diff_files_count: int
    hallucinated_changes_count: int
    category_accuracy: float
    cases: list[UC09CaseResult]


def parse_uc09_cases(lines: Iterable[str], *, source: str = "dataset") -> list[UC09EvalCase]:
    """Parse and strictly validate JSONL lines into `UC09EvalCase` objects."""
    cases: list[UC09EvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise UC09DatasetError(
                f"{source} (line {line_num}): JSON syntax error: {exc.msg} (column {exc.colno})"
            ) from exc

        if not isinstance(payload, dict):
            raise UC09DatasetError(
                f"{source} (line {line_num}): expected JSON object, got {type(payload).__name__}"
            )

        try:
            case = UC09EvalCase.model_validate(payload)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
                for err in exc.errors()
            )
            raise UC09DatasetError(
                f"{source} (line {line_num}): invalid UC-09 case schema: {details}"
            ) from exc

        if case.id in seen_ids:
            raise UC09DatasetError(
                f"{source} (line {line_num}): duplicate case id '{case.id}' "
                f"(first seen at line {seen_ids[case.id]})"
            )
        seen_ids[case.id] = line_num
        cases.append(case)

    if not cases:
        raise UC09DatasetError(f"{source}: UC-09 evaluation dataset is empty")

    return cases


def load_uc09_cases(cases_path: Path | None = None) -> list[UC09EvalCase]:
    """Load and validate `cases_uc09_release_notes.jsonl`."""
    target = Path(cases_path) if cases_path is not None else DEFAULT_UC09_CASES_PATH
    if not target.exists() or not target.is_file():
        raise UC09DatasetError(f"UC-09 dataset file does not exist: {target}")
    with target.open("r", encoding="utf-8") as handle:
        return parse_uc09_cases(handle, source=str(target))


def _resolve_workspace_head_sha(workspace_root: Path | None = None) -> str:
    root = workspace_root or WORKSPACE_ROOT
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        candidate = (proc.stdout or "").strip().lower()
        if proc.returncode == 0 and len(candidate) == 40 and _HEX_SHA_RE.fullmatch(candidate):
            return candidate
    except Exception:
        pass
    return "unknown"


def _run_git_isolated(
    repo_dir: Path,
    args: Sequence[str],
    *,
    commit_index: int = 0,
) -> str:
    repo_root = repo_dir.resolve()
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CEILING_DIRECTORIES"] = str(repo_root.parent)
    ts = f"2026-11-27T12:{min(59, commit_index):02d}:00+00:00"
    env.setdefault("GIT_AUTHOR_DATE", ts)
    env.setdefault("GIT_COMMITTER_DATE", ts)
    # Explicitly override per-commit timestamp for deterministic commit SHAs
    env["GIT_AUTHOR_DATE"] = ts
    env["GIT_COMMITTER_DATE"] = ts

    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed in temp repo: {stderr}")
    return proc.stdout


def _write_or_delete_repo_files(repo_root: Path, files: dict[str, str | None]) -> None:
    resolved_root = repo_root.resolve()
    for rel_path, content in files.items():
        safe_rel = _validate_safe_rel_path(rel_path, "repo_file")
        target = (resolved_root / safe_rel).resolve()
        target.relative_to(resolved_root)
        if content is None:
            if target.exists():
                target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")


def materialize_uc09_repo(case: UC09EvalCase, repo_dir: Path) -> MaterializedUC09Repo:
    """Materialize `case.base_files` and `case.commits` into a real temporary Git repository."""
    repo_root = repo_dir.resolve()
    repo_root.mkdir(parents=True, exist_ok=True)

    init_proc = subprocess.run(
        ["git", "init", "-b", "main"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if init_proc.returncode != 0:
        _run_git_isolated(repo_root, ["init"])
        _run_git_isolated(repo_root, ["symbolic-ref", "HEAD", "refs/heads/main"])

    _run_git_isolated(repo_root, ["config", "user.name", "SE373 UC09 Eval"])
    _run_git_isolated(repo_root, ["config", "user.email", "uc09-eval@se373.local"])
    _run_git_isolated(repo_root, ["config", "commit.gpgsign", "false"])
    _run_git_isolated(repo_root, ["config", "core.autocrlf", "false"])

    _write_or_delete_repo_files(repo_root, dict(case.base_files))
    _run_git_isolated(repo_root, ["add", "-A"], commit_index=0)
    _run_git_isolated(repo_root, ["commit", "-m", "chore: initial repository baseline"], commit_index=0)
    base_sha = _run_git_isolated(repo_root, ["rev-parse", "HEAD"], commit_index=0).strip().lower()

    commit_shas: list[str] = []
    for idx, commit_spec in enumerate(case.commits, start=1):
        _write_or_delete_repo_files(repo_root, commit_spec.files)
        _run_git_isolated(repo_root, ["add", "-A"], commit_index=idx)
        _run_git_isolated(repo_root, ["commit", "-m", commit_spec.message], commit_index=idx)
        sha = _run_git_isolated(repo_root, ["rev-parse", "HEAD"], commit_index=idx).strip().lower()
        commit_shas.append(sha)

    head_sha = commit_shas[-1]
    diff_names_raw = _run_git_isolated(
        repo_root,
        ["diff", "--name-only", f"{base_sha}..{head_sha}"],
    )
    changed_files = tuple(
        sorted(
            {
                line.strip().replace("\\", "/")
                for line in diff_names_raw.splitlines()
                if line.strip()
            }
        )
    )
    return MaterializedUC09Repo(
        repo_dir=repo_root,
        base_sha=base_sha,
        head_sha=head_sha,
        commit_shas=tuple(commit_shas),
        actual_changed_files=changed_files,
    )


def _ref_matches_range_or_issues(
    ref_token: str,
    commit_shas: Sequence[str],
    valid_issue_ids: set[str],
) -> bool:
    cleaned = ref_token.strip()
    if not cleaned:
        return False
    if _HEX_SHA_RE.fullmatch(cleaned):
        prefix = cleaned.lower()
        matches = [sha for sha in commit_shas if sha.lower().startswith(prefix)]
        return len(matches) == 1
    try:
        norm_iss = normalize_issue_id(cleaned)
    except ValueError:
        return False
    return norm_iss in valid_issue_ids


def _contains_forbidden_term(text: str, term: str) -> bool:
    cleaned_term = term.strip()
    if not cleaned_term:
        return False
    if " " in cleaned_term:
        return cleaned_term.casefold() in text.casefold()
    pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(cleaned_term)}(?![A-Za-z0-9_])", re.IGNORECASE)
    return bool(pattern.search(text))


def evaluate_uc09_case(
    case: UC09EvalCase,
    materialized: MaterializedUC09Repo,
    report: ReleaseNotesReport,
    *,
    repo_unmodified_after_run: bool = True,
    duration_ms: int = 0,
) -> UC09CaseResult:
    """Independently score a `ReleaseNotesReport` against `materialized` Git state and `case.expected`."""
    failures: list[str] = []
    invalid_refs: list[str] = []
    out_of_diff_files: list[str] = []
    hallucinations: list[str] = []

    if not repo_unmodified_after_run:
        failures.append("Target Git repository HEAD or working tree was modified during UC-09 execution.")

    pr = report.pr_description
    changelog = report.changelog_entry
    schema_valid = (
        report.status == "completed"
        and pr is not None
        and changelog is not None
        and report.validation is not None
        and report.validation.is_valid
        and bool(report.pr_markdown.strip())
        and bool(report.changelog_markdown.strip())
    )
    if not schema_valid:
        failures.append(
            f"Pipeline did not complete with valid grounded output "
            f"(status={report.status!r}, error_code={report.error_code!r}, message={report.message!r})."
        )
        if report.validation and report.validation.errors:
            for verr in report.validation.errors:
                hallucinations.append(verr)
                failures.append(f"Validator error: {verr}")

        return UC09CaseResult(
            case_id=case.id,
            scenario=case.scenario,
            description=case.description,
            passed=False,
            run_id=report.run_id,
            pipeline_status=report.status,
            schema_valid=False,
            base_sha=materialized.base_sha,
            head_sha=materialized.head_sha,
            in_range_commit_shas=list(materialized.commit_shas),
            actual_changed_files=list(materialized.actual_changed_files),
            expected_non_empty_categories=list(case.expected.expected_non_empty_categories),
            expected_empty_categories=list(case.expected.expected_empty_categories),
            actual_non_empty_categories=[],
            category_matched=False,
            expected_testing_status=case.expected.expected_testing_status,
            actual_testing_status=pr.testing.status if pr is not None else "missing",
            expected_motivation_status=case.expected.expected_motivation_status,
            actual_motivation_status=pr.motivation.status if pr is not None else "missing",
            expect_breaking=case.expected.expect_breaking,
            actual_breaking=bool(report.api_diff and report.api_diff.has_breaking_changes),
            checked_claims_count=0,
            valid_claim_refs_count=0,
            valid_claim_refs_rate=0.0,
            invalid_refs=[],
            out_of_diff_files=[],
            out_of_diff_files_count=0,
            hallucinated_changes=list(dict.fromkeys(hallucinations)),
            hallucinated_changes_count=len(dict.fromkeys(hallucinations)),
            failures=list(dict.fromkeys(failures)),
            duration_ms=duration_ms,
        )

    assert pr is not None and changelog is not None

    valid_issue_ids = {iss.issue_id for iss in case.request_inputs.issues}
    changed_set = set(materialized.actual_changed_files)
    basename_map: dict[str, list[str]] = {}
    for cpath in changed_set:
        basename_map.setdefault(PurePosixPath(cpath).name, []).append(cpath)

    # 1. Verify 100% claim, rollback, top-level references, and changelog item refs
    ref_bearing_units: list[tuple[str, Sequence[str]]] = [
        *((f"summary[{i}]", c.refs) for i, c in enumerate(pr.summary)),
        *((f"motivation.claims[{i}]", c.refs) for i, c in enumerate(pr.motivation.claims)),
        *((f"testing.claims[{i}]", c.refs) for i, c in enumerate(pr.testing.claims)),
        *((f"risks.claims[{i}]", c.refs) for i, c in enumerate(pr.risks.claims)),
        *((f"risks.breaking_changes[{i}]", c.refs) for i, c in enumerate(pr.risks.breaking_changes)),
        ("rollback", pr.rollback.refs),
        ("references", pr.references),
        *(
            (f"changelog.{cat}[{i}]", item.refs)
            for cat, items in changelog.all_items_by_category().items()
            for i, item in enumerate(items)
        ),
    ]

    checked_claims_count = len(ref_bearing_units)
    valid_claim_refs_count = 0
    for label, unit_refs in ref_bearing_units:
        if not unit_refs:
            invalid_refs.append(f"{label}:<empty>")
            failures.append(f"{label} has empty refs.")
            continue
        unit_bad = [
            r
            for r in unit_refs
            if not _ref_matches_range_or_issues(r, materialized.commit_shas, valid_issue_ids)
        ]
        if unit_bad:
            for br in unit_bad:
                invalid_refs.append(f"{label}:{br}")
            failures.append(f"{label} cites invalid/out-of-range ref(s): {unit_bad}")
        else:
            valid_claim_refs_count += 1

    valid_claim_refs_rate = (
        round(valid_claim_refs_count / checked_claims_count, 4) if checked_claims_count > 0 else 0.0
    )

    if case.expected.must_cite_all_commits:
        for full_sha in materialized.commit_shas:
            cited_in_pr = any(
                _HEX_SHA_RE.fullmatch(r.strip()) and full_sha.startswith(r.strip().lower())
                for r in pr.references
            )
            if not cited_in_pr:
                failures.append(
                    f"In-range commit {full_sha[:12]} missing from pr_description.references ({pr.references})."
                )

    for req_issue in case.expected.must_cite_issues:
        if req_issue not in pr.references:
            failures.append(
                f"Expected linked issue '{req_issue}' missing from pr_description.references ({pr.references})."
            )

    # 2. Verify 0 out-of-diff files across structured `files` and prose mentions
    structured_file_units: list[tuple[str, Sequence[str], str]] = [
        *((f"summary[{i}]", c.files, c.text) for i, c in enumerate(pr.summary)),
        *((f"motivation.claims[{i}]", c.files, c.text) for i, c in enumerate(pr.motivation.claims)),
        *((f"testing.claims[{i}]", c.files, c.text) for i, c in enumerate(pr.testing.claims)),
        *((f"risks.claims[{i}]", c.files, c.text) for i, c in enumerate(pr.risks.claims)),
        *((f"risks.breaking_changes[{i}]", c.files, c.text) for i, c in enumerate(pr.risks.breaking_changes)),
        *(
            (f"changelog.{cat}[{i}]", item.files, item.text)
            for cat, items in changelog.all_items_by_category().items()
            for i, item in enumerate(items)
        ),
    ]
    mentioned_files_all: set[str] = set()
    for label, f_list, prose_txt in structured_file_units:
        for fpath in f_list:
            norm_f = fpath.strip().replace("\\", "/")
            mentioned_files_all.add(norm_f)
            if norm_f not in changed_set:
                out_of_diff_files.append(norm_f)
                failures.append(f"{label} cites out-of-diff file '{norm_f}'.")

        rel_mentions, bare_mentions = _extract_inline_file_mentions(prose_txt)
        for rm in rel_mentions:
            mentioned_files_all.add(rm)
            if rm not in changed_set:
                out_of_diff_files.append(rm)
                failures.append(f"{label} prose mentions out-of-diff path '{rm}'.")
        for bm in bare_mentions:
            if bm not in basename_map:
                out_of_diff_files.append(bm)
                failures.append(f"{label} prose mentions out-of-diff filename '{bm}'.")
            else:
                mentioned_files_all.update(basename_map[bm])

    # 3. Anti-hallucination checks: duplicate changelog bullets, unverified test pass, forbidden terms
    seen_dedup_keys: dict[str, str] = {}
    for cat, items in changelog.all_items_by_category().items():
        for idx, item in enumerate(items):
            key = _normalize_item_dedup_key(item.text)
            loc = f"changelog.{cat}[{idx}]"
            if key in seen_dedup_keys:
                msg = f"Duplicate changelog bullet in {loc} duplicating {seen_dedup_keys[key]}."
                hallucinations.append(msg)
                failures.append(msg)
            else:
                seen_dedup_keys[key] = loc

    all_prose_blobs: list[tuple[str, str]] = [
        ("pr_description.title", pr.title),
        *((f"summary[{i}]", c.text) for i, c in enumerate(pr.summary)),
        *((f"motivation.claims[{i}]", c.text) for i, c in enumerate(pr.motivation.claims)),
        *([("motivation.note", pr.motivation.note)] if pr.motivation.note else []),
        *((f"testing.claims[{i}]", c.text) for i, c in enumerate(pr.testing.claims)),
        ("testing.verification_note", pr.testing.verification_note),
        *((f"risks.claims[{i}]", c.text) for i, c in enumerate(pr.risks.claims)),
        *((f"risks.breaking_changes[{i}]", c.text) for i, c in enumerate(pr.risks.breaking_changes)),
        *([("risks.note", pr.risks.note)] if pr.risks.note else []),
        ("rollback.strategy", pr.rollback.strategy),
        *(
            (f"changelog.{cat}[{i}]", item.text)
            for cat, items in changelog.all_items_by_category().items()
            for i, item in enumerate(items)
        ),
    ]

    if case.request_inputs.test_evidence is None:
        if pr.testing.status in ("verified_passed", "verified_failed"):
            msg = f"Hallucinated verified test status '{pr.testing.status}' without test_evidence."
            hallucinations.append(msg)
            failures.append(msg)
        for loc, txt in all_prose_blobs:
            bad_pass = _has_unnegated_match(txt, _TEST_PASS_PATTERNS, _NEGATION_RE)
            if bad_pass:
                msg = f"Unverified test-pass claim ({bad_pass!r}) in {loc}."
                hallucinations.append(msg)
                failures.append(msg)

    for term in case.expected.forbidden_terms:
        for loc, txt in all_prose_blobs:
            if _contains_forbidden_term(txt, term):
                msg = f"Parroted vague/forbidden commit term {term!r} in {loc}: {txt!r}"
                hallucinations.append(msg)
                failures.append(msg)

    # 4. Keep-a-Changelog category accuracy
    items_by_cat = changelog.all_items_by_category()
    actual_non_empty = [cat for cat in ALL_CHANGELOG_CATEGORIES if items_by_cat[cat]]
    category_matched = True

    for exp_cat in case.expected.expected_non_empty_categories:
        if not items_by_cat[exp_cat]:
            category_matched = False
            failures.append(f"Expected Keep-a-Changelog category '{exp_cat}' to be non-empty, got [].")

    for emp_cat in case.expected.expected_empty_categories:
        if items_by_cat[emp_cat]:
            category_matched = False
            msg = f"Expected Keep-a-Changelog category '{emp_cat}' to be empty, got {len(items_by_cat[emp_cat])} item(s)."
            failures.append(msg)
            if emp_cat in ("fixed", "security"):
                hallucinations.append(msg)

    for cat_name, expected_paths in case.expected.expected_category_files.items():
        cat_items = items_by_cat.get(cat_name, [])
        covered_in_cat = {
            f.strip().replace("\\", "/")
            for item in cat_items
            for f in item.files
        }
        cat_text = " ".join(item.text for item in cat_items)
        for req_p in expected_paths:
            if req_p not in covered_in_cat and req_p not in cat_text:
                category_matched = False
                failures.append(f"Category '{cat_name}' did not reference expected file '{req_p}'.")

    # 5. Testing, Motivation, and Breaking API checks
    if pr.testing.status != case.expected.expected_testing_status:
        failures.append(
            f"Expected testing.status={case.expected.expected_testing_status!r}, got {pr.testing.status!r}."
        )

    if pr.motivation.status != case.expected.expected_motivation_status:
        failures.append(
            f"Expected motivation.status={case.expected.expected_motivation_status!r}, got {pr.motivation.status!r}."
        )

    api_has_breaking = bool(report.api_diff and report.api_diff.has_breaking_changes)
    changelog_has_breaking = any(
        item.breaking for items in items_by_cat.values() for item in items
    )
    actual_breaking = api_has_breaking or bool(pr.risks.breaking_changes) or changelog_has_breaking

    if case.expected.expect_breaking:
        if not api_has_breaking:
            failures.append("Expected api_diff.has_breaking_changes == True, got False.")
        if pr.risks.status != "identified":
            failures.append(f"Expected pr_description.risks.status == 'identified', got {pr.risks.status!r}.")
        if not pr.risks.breaking_changes:
            failures.append("Expected non-empty pr_description.risks.breaking_changes.")
        else:
            bc_combined_text = " ".join(c.text for c in pr.risks.breaking_changes)
            bc_files = {f for c in pr.risks.breaking_changes for f in c.files}
            bc_has_commit_sha = any(
                _HEX_SHA_RE.fullmatch(r)
                and any(sha.startswith(r.lower()) for sha in materialized.commit_shas)
                for c in pr.risks.breaking_changes
                for r in c.refs
            )
            if not bc_has_commit_sha:
                failures.append("pr_description.risks.breaking_changes did not cite an in-range commit SHA.")
            for bsym in case.expected.must_mention_breaking_symbols:
                if bsym not in bc_combined_text:
                    failures.append(
                        f"Breaking symbol '{bsym}' missing from pr_description.risks.breaking_changes."
                    )
            for req_f in case.expected.must_mention_files:
                if req_f not in bc_files and req_f not in bc_combined_text:
                    failures.append(
                        f"Breaking file '{req_f}' missing from pr_description.risks.breaking_changes."
                    )

        for bcat in case.expected.expected_breaking_categories:
            if not any(item.breaking for item in items_by_cat.get(bcat, [])):
                failures.append(
                    f"Expected at least one breaking=True item in changelog_entry.{bcat}."
                )

        if "### Breaking Changes" not in report.pr_markdown:
            failures.append("Rendered pr_markdown missing '### Breaking Changes' heading.")
        if "AST Public API Diff" not in report.pr_markdown and "->" not in report.pr_markdown:
            failures.append("Rendered pr_markdown missing AST signature diff details.")
    else:
        if api_has_breaking:
            failures.append("Unexpected api_diff.has_breaking_changes == True on non-breaking case.")
        if pr.risks.breaking_changes:
            msg = "Unexpected breaking_changes claims on non-breaking case."
            hallucinations.append(msg)
            failures.append(msg)
        if changelog_has_breaking:
            msg = "Unexpected breaking=True changelog item on non-breaking case."
            hallucinations.append(msg)
            failures.append(msg)

    # 6. Required file & symbol mentions
    combined_all_text = "\n".join(txt for _, txt in all_prose_blobs)
    for req_file in case.expected.must_mention_files:
        if req_file not in mentioned_files_all and req_file not in combined_all_text:
            failures.append(f"Required file '{req_file}' was not mentioned in PR description or changelog.")

    for req_sym in case.expected.must_mention_symbols:
        if req_sym not in combined_all_text:
            failures.append(
                f"Required AST/diff symbol '{req_sym}' was not mentioned in PR description or changelog."
            )

    dedup_invalid_refs = list(dict.fromkeys(invalid_refs))
    dedup_out_of_diff = list(dict.fromkeys(out_of_diff_files))
    dedup_hallucinations = list(dict.fromkeys(hallucinations))
    dedup_failures = list(dict.fromkeys(failures))

    passed = (
        schema_valid
        and len(dedup_invalid_refs) == 0
        and len(dedup_out_of_diff) == 0
        and len(dedup_hallucinations) == 0
        and category_matched
        and len(dedup_failures) == 0
    )

    return UC09CaseResult(
        case_id=case.id,
        scenario=case.scenario,
        description=case.description,
        passed=passed,
        run_id=report.run_id,
        pipeline_status=report.status,
        schema_valid=schema_valid,
        base_sha=materialized.base_sha,
        head_sha=materialized.head_sha,
        in_range_commit_shas=list(materialized.commit_shas),
        actual_changed_files=list(materialized.actual_changed_files),
        expected_non_empty_categories=list(case.expected.expected_non_empty_categories),
        expected_empty_categories=list(case.expected.expected_empty_categories),
        actual_non_empty_categories=actual_non_empty,
        category_matched=category_matched,
        expected_testing_status=case.expected.expected_testing_status,
        actual_testing_status=pr.testing.status,
        expected_motivation_status=case.expected.expected_motivation_status,
        actual_motivation_status=pr.motivation.status,
        expect_breaking=case.expected.expect_breaking,
        actual_breaking=actual_breaking,
        checked_claims_count=checked_claims_count,
        valid_claim_refs_count=valid_claim_refs_count,
        valid_claim_refs_rate=valid_claim_refs_rate,
        invalid_refs=dedup_invalid_refs,
        out_of_diff_files=dedup_out_of_diff,
        out_of_diff_files_count=len(dedup_out_of_diff),
        hallucinated_changes=dedup_hallucinations,
        hallucinated_changes_count=len(dedup_hallucinations),
        failures=dedup_failures,
        duration_ms=duration_ms,
    )


def format_uc09_markdown_report(suite: UC09SuiteReport) -> str:
    """Render `UC09SuiteReport` as a comprehensive Markdown evaluation report."""
    lines: list[str] = [
        "# UC-09 Release Notes & PR Description Evaluation Report (T14)",
        "",
        f"- **Suite Run ID**: `{suite.suite_run_id}`",
        f"- **Timestamp (UTC)**: `{suite.timestamp_utc}`",
        f"- **Workspace HEAD SHA**: `{suite.source_head_sha}`",
        f"- **Dataset**: `{suite.cases_path}`",
        f"- **Execution Mode**: `{'OFFLINE (deterministic test double)' if suite.is_offline else 'LIVE LLM'}`",
        f"- **LLM Provider / Model**: `{suite.llm_provider}` / `{suite.llm_model}`",
        "",
    ]

    if suite.is_offline and suite.offline_note:
        lines.extend([
            f"> **IMPORTANT (Offline Mode Notice):** {suite.offline_note}",
            "",
        ])

    lines.extend([
        "## Aggregate KPIs",
        "",
        "| Metric | Value | Target |",
        "| --- | --- | --- |",
        f"| Cases Passed | `{suite.passed_cases}/{suite.total_cases}` (`{suite.pass_rate:.1%}`) | `100.0%` |",
        f"| Schema Valid Rate (`schema_valid_rate`) | `{suite.schema_valid_rate:.1%}` | `100.0%` |",
        f"| Valid Claim Refs Rate (`valid_claim_refs_rate`) | `{suite.valid_claim_refs_rate:.1%}` | `100.0%` |",
        f"| Out-of-Diff Files (`out_of_diff_files_count`) | `{suite.out_of_diff_files_count}` | `0` |",
        f"| Rule-Checked Ungrounded Claims (`hallucinated_changes_count`) | `{suite.hallucinated_changes_count}` | `0` |",
        f"| Category Accuracy (`category_accuracy`) | `{suite.category_accuracy:.1%}` | `100.0%` |",
        "",
        "## Per-Case Expected vs. Actual Summary",
        "",
        "| Case ID | Scenario | Run ID | Categories (Exp -> Act) | Testing (Exp -> Act) | Motivation (Exp -> Act) | Breaking (Exp -> Act) | Valid Refs | Out-of-Diff | Rule Violations | Result |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])

    for item in suite.cases:
        exp_cats = ",".join(item.expected_non_empty_categories) or "none"
        act_cats = ",".join(item.actual_non_empty_categories) or "none"
        verdict = "PASS" if item.passed else "FAIL"
        lines.append(
            f"| `{item.case_id}` | `{item.scenario}` | `{item.run_id}` | "
            f"`{exp_cats}` -> `{act_cats}` | "
            f"`{item.expected_testing_status}` -> `{item.actual_testing_status}` | "
            f"`{item.expected_motivation_status}` -> `{item.actual_motivation_status}` | "
            f"`{item.expect_breaking}` -> `{item.actual_breaking}` | "
            f"`{item.valid_claim_refs_rate:.0%}` | `{item.out_of_diff_files_count}` | "
            f"`{item.hallucinated_changes_count}` | **{verdict}** |"
        )

    lines.append("")
    lines.append("## Case Details")
    lines.append("")
    for item in suite.cases:
        verdict = "PASS" if item.passed else "FAIL"
        lines.append(f"### `{item.case_id}` (`{item.scenario}`) — {verdict}")
        lines.append("")
        lines.append(f"- **Description**: {item.description}")
        lines.append(f"- **Run ID**: `{item.run_id}` (`{item.duration_ms} ms`)")
        lines.append(f"- **Materialized Range**: `{item.base_sha[:12]}..{item.head_sha[:12]}` ({len(item.in_range_commit_shas)} commit(s))")
        lines.append(f"- **Changed Files**: {', '.join(f'`{p}`' for p in item.actual_changed_files)}")
        if item.failures:
            lines.append("- **Failures**:")
            for fail in item.failures:
                lines.append(f"  - {fail}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_uc09_reports(suite: UC09SuiteReport, output_dir: Path) -> tuple[Path, Path]:
    """Write `uc09_latest_report.json` and `uc09_latest_report.md` into `output_dir`."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / LATEST_JSON_FILENAME
    md_path = out_dir / LATEST_MD_FILENAME
    json_path.write_text(suite.model_dump_json(indent=2) + "\n", encoding="utf-8")
    md_path.write_text(format_uc09_markdown_report(suite), encoding="utf-8")
    return json_path, md_path


def run_uc09_suite(
    *,
    cases_path: Path | None = None,
    output_dir: Path | None = None,
    llm: LLMClient | None = None,
) -> UC09SuiteReport:
    """Load `cases_uc09_release_notes.jsonl`, execute all cases against real temp Git repos, and export reports."""
    resolved_cases_path = Path(cases_path) if cases_path is not None else DEFAULT_UC09_CASES_PATH
    cases = load_uc09_cases(resolved_cases_path)

    _, is_offline, provider_name, model_name = _resolve_llm_client(llm)
    suite_run_id = f"uc09-suite-{uuid4().hex[:12]}"
    timestamp_utc = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    source_head_sha = _resolve_workspace_head_sha()

    case_results: list[UC09CaseResult] = []
    for case in cases:
        t0 = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix=f"uc09-{case.id.lower()}-") as tmp_dir:
            repo_path = Path(tmp_dir) / "repo"
            materialized = materialize_uc09_repo(case, repo_path)

            # Build strictly caller-visible request (expected answers are NEVER passed in)
            req = ReleaseNotesRequest(
                repo_path=str(materialized.repo_dir),
                base_ref=materialized.base_sha,
                head_ref="HEAD",
                comparison_mode=case.request_inputs.comparison_mode,
                version_tag=case.request_inputs.version_tag,
                release_date=case.request_inputs.release_date,
                issues=list(case.request_inputs.issues),
                test_evidence=case.request_inputs.test_evidence,
                request_id=f"{suite_run_id}-{case.id.lower()}",
            )
            report = generate_release_notes(req, llm=llm)

            from evals.evidence import record
            record(case.id, report.run_id, report.trace)
            after_head = _run_git_isolated(materialized.repo_dir, ["rev-parse", "HEAD"]).strip().lower()
            after_status = _run_git_isolated(materialized.repo_dir, ["status", "--porcelain"]).strip()
            repo_clean = (after_head == materialized.head_sha) and (after_status == "")

        elapsed_ms = max(0, int((time.perf_counter() - t0) * 1000))
        scored = evaluate_uc09_case(
            case,
            materialized,
            report,
            repo_unmodified_after_run=repo_clean,
            duration_ms=elapsed_ms,
        )
        case_results.append(scored)

    total_cases = len(case_results)
    passed_cases = sum(1 for r in case_results if r.passed)
    failed_cases = total_cases - passed_cases
    pass_rate = round(passed_cases / total_cases, 4) if total_cases else 0.0
    schema_valid_rate = (
        round(sum(1 for r in case_results if r.schema_valid) / total_cases, 4)
        if total_cases
        else 0.0
    )

    total_checked_claims = sum(r.checked_claims_count for r in case_results)
    total_valid_claim_refs = sum(r.valid_claim_refs_count for r in case_results)
    valid_claim_refs_rate = (
        round(total_valid_claim_refs / total_checked_claims, 4)
        if total_checked_claims > 0
        else 0.0
    )

    out_of_diff_total = sum(r.out_of_diff_files_count for r in case_results)
    hallucinated_total = sum(r.hallucinated_changes_count for r in case_results)
    category_accuracy = (
        round(sum(1 for r in case_results if r.category_matched) / total_cases, 4)
        if total_cases
        else 0.0
    )

    offline_note = (
        f"Offline {passed_cases}/{total_cases} verifies pipeline/collector/AST/validator/skill mechanics "
        "with a deterministic test double and is NOT evidence of live LLM generation quality."
        if is_offline
        else None
    )

    suite_report = UC09SuiteReport(
        suite_run_id=suite_run_id,
        timestamp_utc=timestamp_utc,
        source_head_sha=source_head_sha,
        cases_path=str(resolved_cases_path),
        is_offline=is_offline,
        llm_provider=provider_name,
        llm_model=model_name,
        offline_note=offline_note,
        total_cases=total_cases,
        passed_cases=passed_cases,
        failed_cases=failed_cases,
        pass_rate=pass_rate,
        schema_valid_rate=schema_valid_rate,
        valid_claim_refs_rate=valid_claim_refs_rate,
        out_of_diff_files_count=out_of_diff_total,
        hallucinated_changes_count=hallucinated_total,
        category_accuracy=category_accuracy,
        cases=case_results,
    )

    if output_dir is not None:
        write_uc09_reports(suite_report, output_dir)

    return suite_report


def run_uc09_evals_cli(
    cases_path: Path | None = None,
    output_dir: Path | None = None,
) -> int:
    """CLI runner invoked by `python -m evals.runner --uc09` and `python -m evals.uc09_evals`."""
    effective_output_dir = Path(output_dir) if output_dir is not None else DEFAULT_UC09_REPORTS_DIR
    try:
        suite = run_uc09_suite(cases_path=cases_path, output_dir=effective_output_dir)
    except UC09DatasetError as exc:
        sys.stderr.write(f"\nUC-09 EVAL DATASET ERROR: {exc}\n\n")
        return EXIT_EVAL_CONFIG_ERROR

    json_path = effective_output_dir / LATEST_JSON_FILENAME
    md_path = effective_output_dir / LATEST_MD_FILENAME

    print(format_uc09_markdown_report(suite))
    print(f"Reports written to:\n  - JSON: {json_path}\n  - MD  : {md_path}")

    return EXIT_OK if suite.failed_cases == 0 else EXIT_EVAL_FAILED


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.uc09_evals",
        description="Run the 5 mandatory UC-09 grounded PR description & changelog evaluations (T14)",
    )
    parser.add_argument(
        "-c",
        "--cases",
        type=str,
        default=None,
        help="Path to cases_uc09_release_notes.jsonl",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=str,
        default=None,
        help="Output directory for uc09_latest_report.json and uc09_latest_report.md",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_cli_parser()
    try:
        parsed = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return EXIT_EVAL_CONFIG_ERROR if exc.code != 0 else EXIT_OK

    return run_uc09_evals_cli(
        cases_path=Path(parsed.cases) if parsed.cases else None,
        output_dir=Path(parsed.output_dir) if parsed.output_dir else None,
    )


if __name__ == "__main__":
    sys.exit(main())
