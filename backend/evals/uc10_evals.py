"""Automated real-Git evaluation runner and scorer for UC-10 (T15 Safe Refactor).

Materializes declarative JSONL evaluation cases (`cases_uc10_safe_refactor.jsonl`) into isolated
temporary fixture Git repositories (`nhanbui246 <24521226@gm.uit.edu.vn>`), executes the full
`SafeRefactorAgent` LangGraph pipeline without exposing expected answers to the agent, runs
hidden behavioral/AST oracles in an external subprocess against the post-refactor workspace,
scores HITL approval and rollback mechanics, cleans up temporary workspaces, and exports JSON
(`uc10_latest_report.json`), Markdown (`uc10_latest_report.md`), and CSV (`uc10_latest_report.csv`).
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence
import csv
from dataclasses import dataclass
import datetime
import difflib
import json
import os
from pathlib import Path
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

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from agent_system.core.llm.client import LLMClient
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.hitl_gate import HITLGate
from agent_system.core.security.policy import Action, SecurityPolicy
from agent_system.subagents.safe_refactor_agent.agent import (
    SafeRefactorAgent,
    build_llm_client,
    resume_safe_refactor,
    run_safe_refactor,
)
from agent_system.subagents.safe_refactor_agent.contracts import (
    APIInvariantStatus,
    CandidateChange,
    RefactorReport,
    RefactorRequest,
    RefactorStatus,
    RefactorStepPlan,
    validate_relative_scope_path,
)
from agent_system.subagents.safe_refactor_agent.hitl_approval import compute_diff_sha256
from agent_system.subagents.safe_refactor_agent.transaction import (
    CHECKPOINT_AUTHOR_EMAIL,
    CHECKPOINT_AUTHOR_NAME,
    safe_rmtree,
)
from evals.uc10_oracles import OracleRunResult, has_oracle, run_uc10_oracle

EXIT_OK = 0
EXIT_EVAL_FAILED = 1
EXIT_EVAL_CONFIG_ERROR = 3

DEFAULT_UC10_CASES_PATH = CURRENT_DIR / "cases_uc10_safe_refactor.jsonl"
DEFAULT_UC10_REPORTS_DIR = CURRENT_DIR / "reports"
LATEST_JSON_FILENAME = "uc10_latest_report.json"
LATEST_MD_FILENAME = "uc10_latest_report.md"
LATEST_CSV_FILENAME = "uc10_latest_report.csv"

_HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


class UC10DatasetError(ValueError):
    """Raised when `cases_uc10_safe_refactor.jsonl` is missing, malformed, or schema-invalid."""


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
    return validate_relative_scope_path(cleaned)


class UC10RequestInputs(BaseModel):
    """Caller inputs passed to `RefactorRequest` (never contains expected answers)."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Field(..., min_length=5)
    scope_paths: list[str] = Field(default_factory=list)
    target_symbol: str | None = None
    new_symbol_name: str | None = None
    allow_api_change: bool = False
    strict_api_invariance: bool = True
    max_steps: int = Field(default=4, ge=1, le=15)

    @field_validator("goal", mode="before")
    @classmethod
    def _val_goal(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("request_inputs.goal must be a non-empty string")
        return value.strip()

    @field_validator("scope_paths", mode="before")
    @classmethod
    def _val_scopes(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("request_inputs.scope_paths must be a list of relative paths")
        return [_validate_safe_rel_path(p, f"request_inputs.scope_paths[{i}]") for i, p in enumerate(value)]

    @model_validator(mode="after")
    def _val_rename(self) -> UC10RequestInputs:
        if self.new_symbol_name and not self.target_symbol:
            raise ValueError("request_inputs.new_symbol_name requires target_symbol")
        return self


class UC10ExpectedSpec(BaseModel):
    """Declarative ground-truth expectations evaluated strictly outside the agent."""

    model_config = ConfigDict(extra="forbid")

    expected_refactor_status: RefactorStatus
    refactor_outcome: RefactorStatus
    expected_api_invariant: APIInvariantStatus
    expect_approval_gate: bool = False
    expect_rollback: bool = False
    expect_tests_untouched: bool = True
    expected_old_symbol_refs_remaining: int | None = Field(default=None, ge=0)


class UC10EvalCase(BaseModel):
    """Single declarative UC-10 evaluation scenario."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2)
    scenario: str = Field(..., min_length=2)
    description: str = Field(..., min_length=5)
    base_files: dict[str, str] = Field(..., min_length=1)
    untracked_files: dict[str, str] = Field(default_factory=dict)
    request_inputs: UC10RequestInputs
    expected: UC10ExpectedSpec

    @field_validator("id", "scenario", "description", mode="before")
    @classmethod
    def _strip_required(cls, value: Any, info: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"'{info.field_name}' must be a non-empty string")
        return value.strip()

    @field_validator("base_files", mode="before")
    @classmethod
    def _val_base_files(cls, value: Any) -> dict[str, str]:
        if not isinstance(value, dict) or not value:
            raise ValueError("'base_files' must be a non-empty mapping of path -> content")
        normalized: dict[str, str] = {}
        for raw_k, raw_v in value.items():
            safe_k = _validate_safe_rel_path(raw_k, "base_files.<key>")
            if not isinstance(raw_v, str):
                raise ValueError(f"Base file '{safe_k}' content must be a string")
            normalized[safe_k] = raw_v
        return normalized

    @field_validator("untracked_files", mode="before")
    @classmethod
    def _val_untracked_files(cls, value: Any) -> dict[str, str]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise ValueError("'untracked_files' must be a mapping of path -> content")
        normalized: dict[str, str] = {}
        for raw_k, raw_v in value.items():
            safe_k = _validate_safe_rel_path(raw_k, "untracked_files.<key>")
            if not isinstance(raw_v, str):
                raise ValueError(f"Untracked file '{safe_k}' content must be a string")
            normalized[safe_k] = raw_v
        return normalized


@dataclass(frozen=True)
class MaterializedUC10Repo:
    """Metadata for a temporary fixture Git repository materialized for one UC-10 eval case."""

    repo_dir: Path
    head_sha: str
    is_fixture_repo: bool
    fixture_author_name: str
    fixture_author_email: str
    tracked_files: tuple[str, ...]
    untracked_files: tuple[str, ...]


class UC10CaseResult(BaseModel):
    """Detailed per-case evaluation result for UC-10."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    scenario: str
    description: str
    passed: bool
    run_id: str
    refactor_status: str
    refactor_outcome: str
    baseline_tests: Literal["passed", "failed", "timeout", "error", "blocked", "missing"]
    final_tests: Literal["passed", "failed", "timeout", "error", "blocked", "not_applicable"]
    api_invariant: str
    old_symbol_refs_remaining: int | None = None
    approval_verified: bool | None = None
    rollback_correctness: bool | None = None
    oracle_passed: bool | None = None
    tests_untouched: bool = True
    source_repo_untouched: bool = True
    notes: list[str] = Field(default_factory=list)
    failures: list[str] = Field(default_factory=list)
    duration_ms: int = 0


class UC10SuiteReport(BaseModel):
    """Aggregate suite report for the 5 mandatory UC-10 Safe Refactor evaluations."""

    model_config = ConfigDict(extra="forbid")

    suite_run_id: str
    timestamp_utc: str
    source_head_sha: str
    cases_path: str
    mode: str
    is_offline: bool
    llm_provider: str
    llm_model: str
    offline_note: str | None = None
    total_cases: int
    passed_cases: int
    failed_cases: int
    pass_rate: float
    source_repo_untouched_rate: float
    cases: list[UC10CaseResult]


def parse_uc10_cases(lines: Iterable[str], *, source: str = "dataset") -> list[UC10EvalCase]:
    """Parse and strictly validate JSONL lines into `UC10EvalCase` objects."""
    cases: list[UC10EvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise UC10DatasetError(
                f"{source} (line {line_num}): JSON syntax error: {exc.msg} (column {exc.colno})"
            ) from exc

        if not isinstance(payload, dict):
            raise UC10DatasetError(
                f"{source} (line {line_num}): expected JSON object, got {type(payload).__name__}"
            )

        try:
            case = UC10EvalCase.model_validate(payload)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
                for err in exc.errors()
            )
            raise UC10DatasetError(
                f"{source} (line {line_num}): invalid UC-10 case schema: {details}"
            ) from exc

        if case.id in seen_ids:
            raise UC10DatasetError(
                f"{source} (line {line_num}): duplicate case id '{case.id}' "
                f"(first seen at line {seen_ids[case.id]})"
            )
        seen_ids[case.id] = line_num
        cases.append(case)

    if not cases:
        raise UC10DatasetError(f"{source}: UC-10 evaluation dataset is empty")

    return cases


def load_uc10_cases(cases_path: Path | None = None) -> list[UC10EvalCase]:
    """Load and validate `cases_uc10_safe_refactor.jsonl`."""
    target = Path(cases_path) if cases_path is not None else DEFAULT_UC10_CASES_PATH
    if not target.exists() or not target.is_file():
        raise UC10DatasetError(f"UC-10 dataset file does not exist: {target}")
    with target.open("r", encoding="utf-8") as handle:
        return parse_uc10_cases(handle, source=str(target))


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


def _run_git_fixture(repo_dir: Path, args: Sequence[str]) -> str:
    repo_root = repo_dir.resolve()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CEILING_DIRECTORIES"] = str(repo_root.parent)
    env["GIT_AUTHOR_NAME"] = CHECKPOINT_AUTHOR_NAME
    env["GIT_AUTHOR_EMAIL"] = CHECKPOINT_AUTHOR_EMAIL
    env["GIT_COMMITTER_NAME"] = CHECKPOINT_AUTHOR_NAME
    env["GIT_COMMITTER_EMAIL"] = CHECKPOINT_AUTHOR_EMAIL
    env["GIT_AUTHOR_DATE"] = "2026-12-06T00:00:00+00:00"
    env["GIT_COMMITTER_DATE"] = "2026-12-06T00:00:00+00:00"

    proc = subprocess.run(
        ["git", "-C", str(repo_root), "-c", "core.hooksPath=/dev/null", *args],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed in fixture repo: {stderr}")
    return proc.stdout


def materialize_uc10_repo(case: UC10EvalCase, repo_dir: Path) -> MaterializedUC10Repo:
    """Materialize a UC-10 eval case into an isolated fixture Git repo marked with fixture identity."""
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
        _run_git_fixture(repo_root, ["init"])
        _run_git_fixture(repo_root, ["symbolic-ref", "HEAD", "refs/heads/main"])

    _run_git_fixture(repo_root, ["config", "user.name", CHECKPOINT_AUTHOR_NAME])
    _run_git_fixture(repo_root, ["config", "user.email", CHECKPOINT_AUTHOR_EMAIL])
    _run_git_fixture(repo_root, ["config", "commit.gpgsign", "false"])
    _run_git_fixture(repo_root, ["config", "core.autocrlf", "false"])

    for rel_path, content in case.base_files.items():
        target = (repo_root / rel_path).resolve()
        target.relative_to(repo_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    _run_git_fixture(repo_root, ["add", "-A"])
    _run_git_fixture(
        repo_root,
        ["commit", "-m", f"[fixture] UC-10 eval baseline repository for {case.id}"],
    )
    head_sha = _run_git_fixture(repo_root, ["rev-parse", "HEAD"]).strip().lower()

    for rel_path, content in case.untracked_files.items():
        target = (repo_root / rel_path).resolve()
        target.relative_to(repo_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")

    return MaterializedUC10Repo(
        repo_dir=repo_root,
        head_sha=head_sha,
        is_fixture_repo=True,
        fixture_author_name=CHECKPOINT_AUTHOR_NAME,
        fixture_author_email=CHECKPOINT_AUTHOR_EMAIL,
        tracked_files=tuple(sorted(case.base_files.keys())),
        untracked_files=tuple(sorted(case.untracked_files.keys())),
    )


def _snapshot_repo_bytes(repo_dir: Path, rel_paths: Iterable[str]) -> dict[str, bytes]:
    snap: dict[str, bytes] = {}
    for rel in rel_paths:
        p = repo_dir / rel
        if p.is_file():
            snap[rel] = p.read_bytes()
    return snap


def _verify_source_repo_untouched(
    case: UC10EvalCase,
    materialized: MaterializedUC10Repo,
    before_bytes: dict[str, bytes],
) -> bool:
    try:
        head_after = _run_git_fixture(materialized.repo_dir, ["rev-parse", "HEAD"]).strip().lower()
        status_after = _run_git_fixture(materialized.repo_dir, ["status", "--porcelain", "-uall"]).strip()
    except Exception:
        return False

    if head_after != materialized.head_sha:
        return False

    expected_untracked = {f"?? {p}" for p in case.untracked_files}
    actual_lines = {line.strip() for line in status_after.splitlines() if line.strip()}
    if actual_lines != expected_untracked:
        return False

    all_paths = [*case.base_files.keys(), *case.untracked_files.keys()]
    after_bytes = _snapshot_repo_bytes(materialized.repo_dir, all_paths)
    return after_bytes == before_bytes


def _is_test_rel_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    return bool(re.search(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)", norm, re.IGNORECASE))


def _verify_tests_untouched(case: UC10EvalCase, owned_workspace: Path) -> bool:
    for rel_path, original in case.base_files.items():
        if _is_test_rel_path(rel_path):
            ws_file = owned_workspace / rel_path
            if not ws_file.is_file():
                return False
            if ws_file.read_text(encoding="utf-8") != original:
                return False
    return True


def _make_fault_injected_step_proposer():
    """Return a deterministic fault-injected `step_proposer` for rollback testing (`uc10-05`).

    Step 1 returns a valid helper-extraction patch on `calc/step_one.py`.
    Step 2 (explicitly fault-injected for rollback testing) returns a patch that breaks
    `calc/step_two.py` tests AND creates an untracked file `calc/_broken_scratch.py`.
    """

    def _proposer(
        step: RefactorStepPlan,
        workspace_root: Path,
        staging_root: Path,
    ) -> CandidateChange:
        if step.step_id == "step-1":
            rel = "calc/step_one.py"
            orig = (workspace_root / rel).read_text(encoding="utf-8")
            updated = (
                '"""Step one calculation module."""\n\n\n'
                "def _validate_positive_batch(values: list[int]) -> None:\n"
                '    if not isinstance(values, list) or not values:\n'
                '        raise ValueError("values must be non-empty")\n'
                "    for item in values:\n"
                "        if item < 0:\n"
                '            raise ValueError("negative item")\n\n\n'
                "def summarize_batch(values: list[int]) -> int:\n"
                '    """Validate positive integers and return weighted sum."""\n'
                "    _validate_positive_batch(values)\n"
                "    total = 0\n"
                "    for item in values:\n"
                "        total += item * 2\n"
                "    return total\n"
            )
            diff = "".join(
                difflib.unified_diff(
                    orig.splitlines(keepends=True),
                    updated.splitlines(keepends=True),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                )
            )
            return CandidateChange(
                step_id=step.step_id,
                operation_kind="patch",
                target_files=[rel],
                unified_diff=diff,
                diff_sha256=compute_diff_sha256(diff),
                rationale="Step 1 valid helper extraction for rollback eval.",
            )

        # Fault-injected Step 2: breaks calc/step_two.py AND creates calc/_broken_scratch.py
        rel2 = "calc/step_two.py"
        orig2 = (workspace_root / rel2).read_text(encoding="utf-8")
        broken2 = orig2.replace("total += item + offset", "total += item + offset + 999")
        diff2 = "".join(
            difflib.unified_diff(
                orig2.splitlines(keepends=True),
                broken2.splitlines(keepends=True),
                fromfile=f"a/{rel2}",
                tofile=f"b/{rel2}",
            )
        )
        new_file_diff = (
            "--- /dev/null\n"
            "+++ b/calc/_broken_scratch.py\n"
            "@@ -0,0 +1,2 @@\n"
            "+# fault-injected untracked artifact that rollback must remove\n"
            "+BROKEN_SCRATCH = True\n"
        )
        combined = diff2 + new_file_diff
        return CandidateChange(
            step_id=step.step_id,
            operation_kind="patch",
            target_files=[rel2, "calc/_broken_scratch.py"],
            unified_diff=combined,
            diff_sha256=compute_diff_sha256(combined),
            rationale="Fault-injected Step 2 breaking tests and adding scratch file for rollback verification.",
        )

    return _proposer


def _run_pytest_in_workspace(workspace: Path, *, timeout: int = 60) -> tuple[bool, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"],
        cwd=str(workspace),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


def _cleanup_owned_workspace(report: RefactorReport | None) -> None:
    if report is None or not report.owned_workspace_path:
        return
    ws_path = Path(report.owned_workspace_path)
    if ws_path.parent.name.startswith("uc10-ws-"):
        safe_rmtree(ws_path.parent)
    elif ws_path.exists():
        safe_rmtree(ws_path)


def evaluate_uc10_case(
    case: UC10EvalCase,
    materialized: MaterializedUC10Repo,
    report: RefactorReport,
    *,
    source_repo_untouched: bool,
    oracle_result: OracleRunResult | None = None,
    approval_verified: bool | None = None,
    rollback_correctness: bool | None = None,
    tests_untouched: bool = True,
    notes: list[str] | None = None,
    extra_failures: list[str] | None = None,
    duration_ms: int = 0,
) -> UC10CaseResult:
    """Independently score a `RefactorReport` and side artifacts against `case.expected`."""
    failures: list[str] = list(extra_failures or [])
    notes_list: list[str] = list(notes or [])

    if not source_repo_untouched:
        failures.append("Source Git repository was modified during UC-10 execution.")

    if case.expected.expect_tests_untouched and not tests_untouched:
        failures.append("Existing test files were modified unexpectedly.")

    baseline_status = report.baseline_tests.status if report.baseline_tests is not None else "missing"
    if baseline_status != "passed":
        failures.append(f"Expected baseline tests to pass, got {baseline_status!r}.")

    if report.status != case.expected.expected_refactor_status:
        failures.append(
            f"Expected refactor_status={case.expected.expected_refactor_status!r}, got {report.status!r}."
        )

    actual_api_inv = report.api_invariants.invariant_status if report.api_invariants is not None else "missing"
    if actual_api_inv != case.expected.expected_api_invariant:
        failures.append(
            f"Expected api_invariant={case.expected.expected_api_invariant!r}, got {actual_api_inv!r}."
        )

    if report.final_tests is not None:
        final_status: Literal["passed", "failed", "timeout", "error", "blocked", "not_applicable"] = report.final_tests.status
    else:
        final_status = "not_applicable"

    if case.expected.expected_refactor_status == "completed":
        if final_status != "passed":
            failures.append(f"Expected final_tests='passed', got {final_status!r}.")

    old_refs_remaining: int | None = None
    if case.expected.expected_old_symbol_refs_remaining is not None:
        if not report.remaining_references:
            failures.append("Expected semantic rename reference_check report, got none.")
        else:
            last_ref = report.remaining_references[-1]
            old_refs_remaining = len(last_ref.remaining_symbol_references)
            if old_refs_remaining != case.expected.expected_old_symbol_refs_remaining:
                failures.append(
                    f"Expected {case.expected.expected_old_symbol_refs_remaining} remaining symbol references, "
                    f"got {old_refs_remaining}."
                )
            if not last_ref.zero_old_symbol_references:
                failures.append("Expected zero_old_symbol_references=True after semantic rename.")

    if case.expected.expect_approval_gate and approval_verified is not True:
        failures.append("HITL approval gate verification (pause, reject/bypass block, and checkpoint resume) failed.")

    if case.expected.expect_rollback and rollback_correctness is not True:
        failures.append("Rollback mechanism verification failed.")

    oracle_passed: bool | None = None
    if oracle_result is not None:
        oracle_passed = oracle_result.passed
        if not oracle_result.passed:
            failures.append(oracle_result.error or "Hidden behavioral/AST oracle failed.")

    dedup_failures = list(dict.fromkeys(failures))
    passed = len(dedup_failures) == 0

    return UC10CaseResult(
        case_id=case.id,
        scenario=case.scenario,
        description=case.description,
        passed=passed,
        run_id=report.run_id,
        refactor_status=report.status,
        refactor_outcome=report.status,
        baseline_tests=baseline_status,  # type: ignore[arg-type]
        final_tests=final_status,
        api_invariant=actual_api_inv,
        old_symbol_refs_remaining=old_refs_remaining,
        approval_verified=approval_verified,
        rollback_correctness=rollback_correctness,
        oracle_passed=oracle_passed,
        tests_untouched=tests_untouched,
        source_repo_untouched=source_repo_untouched,
        notes=notes_list,
        failures=dedup_failures,
        duration_ms=duration_ms,
    )


def _execute_single_uc10_case(
    case: UC10EvalCase,
    *,
    suite_run_id: str,
    llm: LLMClient | None,
) -> UC10CaseResult:
    t0 = time.perf_counter()
    notes: list[str] = []
    extra_failures: list[str] = []

    with tempfile.TemporaryDirectory(prefix=f"uc10-eval-{case.id.lower()}-") as tmp_dir:
        tmp_root = Path(tmp_dir)
        repo_dir = tmp_root / "fixture_repo"
        materialized = materialize_uc10_repo(case, repo_dir)
        all_source_paths = [*case.base_files.keys(), *case.untracked_files.keys()]
        before_bytes = _snapshot_repo_bytes(materialized.repo_dir, all_source_paths)

        report: RefactorReport | None = None
        paused_reject_report: RefactorReport | None = None
        oracle_result: OracleRunResult | None = None
        approval_verified: bool | None = None
        rollback_correctness: bool | None = None
        tests_untouched = True

        try:
            if case.expected.expect_approval_gate:
                notes.append(
                    "HITL approve/reject decisions simulated by eval harness (`harness-simulated-reviewer` / `harness-simulated-approver`)."
                )
                # 1. Reject branch: verifies pause, workspace untouched while paused, reject, and bypass block
                rej_thread = f"{suite_run_id}-{case.id}-reject"
                rej_run = f"{suite_run_id}-{case.id}-rej-run"
                rej_audit = tmp_root / "audit_reject.jsonl"
                paused_reject_report = run_safe_refactor(
                    RefactorRequest(
                        repo_path=str(materialized.repo_dir),
                        goal=case.request_inputs.goal,
                        scope_paths=list(case.request_inputs.scope_paths),
                        target_symbol=case.request_inputs.target_symbol,
                        new_symbol_name=case.request_inputs.new_symbol_name,
                        allow_api_change=case.request_inputs.allow_api_change,
                        strict_api_invariance=case.request_inputs.strict_api_invariance,
                        max_steps=case.request_inputs.max_steps,
                        thread_id=rej_thread,
                        run_id=rej_run,
                        audit_log_path=str(rej_audit),
                        keep_workspace=True,
                    ),
                    llm_client=llm,
                    checkpointer=InMemorySaver(),
                )
                rej_ok = True
                if paused_reject_report.status != "awaiting_approval" or paused_reject_report.pending_approval is None:
                    rej_ok = False
                    extra_failures.append(
                        f"Reject branch expected status='awaiting_approval', got {paused_reject_report.status!r}."
                    )
                else:
                    ws_rej = Path(paused_reject_report.owned_workspace_path or "")
                    for rel, content in case.base_files.items():
                        if not (ws_rej / rel).is_file() or (ws_rej / rel).read_text(encoding="utf-8") != content:
                            rej_ok = False
                            extra_failures.append(f"Active workspace file '{rel}' mutated while awaiting approval.")
                            break

                    binding = paused_reject_report.pending_approval
                    rejected = resume_safe_refactor(
                        rej_thread,
                        {
                            "thread_id": rej_thread,
                            "run_id": rej_run,
                            "request_id": binding.request_id,
                            "decision": "reject",
                            "approver": "harness-simulated-reviewer",
                        },
                    )
                    if rejected.status != "rejected" or rejected.final_diff != "":
                        rej_ok = False
                        extra_failures.append(
                            f"Reject branch expected status='rejected' and empty final_diff, got status={rejected.status!r}."
                        )
                    audit = AuditLogger(rej_audit)
                    if not audit.has_rejection(rej_run):
                        rej_ok = False
                        extra_failures.append("Reject decision was not recorded in audit log.")
                    gate = HITLGate(SecurityPolicy(materialized.repo_dir), audit)
                    bypass_graph = gate.build_graph(lambda a: {"success": True}, checkpointer=InMemorySaver())
                    bypass_res = bypass_graph.invoke(
                        {
                            "action": Action(
                                action_type="apply_patch",
                                tool_name="apply_patch",
                                payload={"diff": binding.unified_diff, "paths": binding.paths},
                            ).model_dump(mode="json"),
                            "run_id": rej_run,
                            "thread_id": rej_thread,
                        },
                        {"configurable": {"thread_id": f"{rej_thread}-bypass"}},
                    )
                    if bypass_res.get("__interrupt__") or bypass_res["result"].get("success") is not False:
                        rej_ok = False
                        extra_failures.append("Post-rejection bypass attempt via apply_patch was not blocked.")

                # 2. Approve branch: resume from checkpoint without re-running init_and_baseline or plan_steps
                app_thread = f"{suite_run_id}-{case.id}-approve"
                app_run = f"{suite_run_id}-{case.id}-app-run"
                app_audit = tmp_root / "audit_approve.jsonl"
                app_db = tmp_root / "checkpoints_approve.db"
                agent = SafeRefactorAgent(llm_client=llm)
                paused_app = agent.run(
                    RefactorRequest(
                        repo_path=str(materialized.repo_dir),
                        goal=case.request_inputs.goal,
                        scope_paths=list(case.request_inputs.scope_paths),
                        target_symbol=case.request_inputs.target_symbol,
                        new_symbol_name=case.request_inputs.new_symbol_name,
                        allow_api_change=case.request_inputs.allow_api_change,
                        strict_api_invariance=case.request_inputs.strict_api_invariance,
                        max_steps=case.request_inputs.max_steps,
                        thread_id=app_thread,
                        run_id=app_run,
                        audit_log_path=str(app_audit),
                        checkpoint_db_path=str(app_db),
                        keep_workspace=True,
                    )
                )
                app_ok = True
                if paused_app.status != "awaiting_approval" or paused_app.pending_approval is None:
                    app_ok = False
                    report = paused_app
                    extra_failures.append(
                        f"Approve branch expected status='awaiting_approval', got {paused_app.status!r}."
                    )
                else:
                    app_binding = paused_app.pending_approval
                    ws_app = Path(paused_app.owned_workspace_path or "")
                    for rel, content in case.base_files.items():
                        if not (ws_app / rel).is_file() or (ws_app / rel).read_text(encoding="utf-8") != content:
                            app_ok = False
                            extra_failures.append(f"Approve branch workspace '{rel}' mutated before approval.")
                            break

                    report = agent.resume(
                        app_thread,
                        {
                            "thread_id": app_thread,
                            "run_id": app_run,
                            "request_id": app_binding.request_id,
                            "decision": "approve",
                            "approver": "harness-simulated-approver",
                        },
                    )
                    if agent.node_call_counts["init_and_baseline"] != 1 or agent.node_call_counts["plan_steps"] != 1:
                        app_ok = False
                        extra_failures.append(
                            f"Approve resume re-executed init/plan nodes: {agent.node_call_counts}."
                        )
                    init_traces = [s for s in report.trace if s.get("step") == "init_and_baseline"]
                    plan_traces = [s for s in report.trace if s.get("step") == "plan_steps"]
                    if len(init_traces) != 1 or len(plan_traces) != 1:
                        app_ok = False
                        extra_failures.append("Approve resume trace shows duplicated init_and_baseline or plan_steps.")

                    auth_records = [
                        r for r in AuditLogger(app_audit).records() if r.get("executed_status") == "authorized"
                    ]
                    if len(auth_records) != 1:
                        app_ok = False
                        extra_failures.append(f"Expected 1 authorized audit record, got {len(auth_records)}.")
                    else:
                        rec = auth_records[0]
                        if (
                            rec.get("approver") != "harness-simulated-approver"
                            or rec.get("run_id") != app_run
                            or rec.get("thread_id") != app_thread
                            or rec.get("payload", {}).get("payload_fingerprint") != app_binding.payload_fingerprint
                        ):
                            app_ok = False
                            extra_failures.append("Audit record fields (approver, run_id, thread_id, payload_fingerprint) mismatch.")

                approval_verified = rej_ok and app_ok

            else:
                proposer = _make_fault_injected_step_proposer() if case.expected.expect_rollback else None
                if case.expected.expect_rollback:
                    notes.append(
                        "Step 2 uses a harness fault-injected step_proposer (breaking calc/step_two.py + adding calc/_broken_scratch.py) to verify atomic rollback; eval PASS reflects verified rollback mechanism while refactor_outcome='reverted'."
                    )
                audit_path = tmp_root / "audit.jsonl"
                report = run_safe_refactor(
                    RefactorRequest(
                        repo_path=str(materialized.repo_dir),
                        goal=case.request_inputs.goal,
                        scope_paths=list(case.request_inputs.scope_paths),
                        target_symbol=case.request_inputs.target_symbol,
                        new_symbol_name=case.request_inputs.new_symbol_name,
                        allow_api_change=case.request_inputs.allow_api_change,
                        strict_api_invariance=case.request_inputs.strict_api_invariance,
                        max_steps=case.request_inputs.max_steps,
                        run_id=f"{suite_run_id}-{case.id}",
                        thread_id=f"{suite_run_id}-{case.id}-thread",
                        audit_log_path=str(audit_path),
                        keep_workspace=True,
                    ),
                    llm_client=llm,
                    step_proposer=proposer,
                )

            assert report is not None
            from evals.evidence import record
            record(case.id, report.run_id, report.trace)
            ws_owned = Path(report.owned_workspace_path) if report.owned_workspace_path else None

            if ws_owned is not None and ws_owned.is_dir():
                tests_untouched = _verify_tests_untouched(case, ws_owned)

                if case.expected.expect_rollback:
                    rb_ok = True
                    if report.status != "reverted":
                        rb_ok = False
                        extra_failures.append(f"Expected status='reverted', got {report.status!r}.")
                    if len(report.steps) != 2:
                        rb_ok = False
                        extra_failures.append(f"Expected 2 step records, got {len(report.steps)}.")
                    else:
                        if report.steps[0].status != "verified":
                            rb_ok = False
                            extra_failures.append(f"Expected step-1 status='verified', got {report.steps[0].status!r}.")
                        if report.steps[1].status != "reverted" or report.steps[1].rollback is None:
                            rb_ok = False
                            extra_failures.append(f"Expected step-2 status='reverted' with rollback record, got {report.steps[1].status!r}.")
                        else:
                            rb = report.steps[1].rollback
                            if not (rb.inventory_verified and rb.api_verified and rb.tests_verified and rb.recovery_status == "reverted"):
                                rb_ok = False
                                extra_failures.append("Step-2 RollbackRecord verification flags were not all True/'reverted'.")
                    reverted_events = [s for s in report.trace if s.get("step") == "step_reverted"]
                    if len(reverted_events) != 1:
                        rb_ok = False
                        extra_failures.append(f"Expected 1 step_reverted trace event, got {len(reverted_events)}.")
                    else:
                        ev = reverted_events[0]
                        required_keys = (
                            "step_id",
                            "checkpoint_sha",
                            "before_tree_sha256",
                            "after_tree_sha256",
                            "reason",
                            "inventory_verified",
                            "api_verified",
                            "tests_verified",
                            "recovery_status",
                        )
                        if any(k not in ev for k in required_keys):
                            rb_ok = False
                            extra_failures.append("step_reverted trace event is missing required checkpoint/hash/verification fields.")
                    if (ws_owned / "calc" / "_broken_scratch.py").exists():
                        rb_ok = False
                        extra_failures.append("Step-2 untracked file calc/_broken_scratch.py survived rollback.")
                    for rel_u, expected_u in case.untracked_files.items():
                        u_path = ws_owned / rel_u
                        if not u_path.is_file() or u_path.read_text(encoding="utf-8") != expected_u:
                            rb_ok = False
                            extra_failures.append(f"Pre-existing untracked file '{rel_u}' was not preserved byte-for-byte.")
                    if "_validate_positive_batch" not in (ws_owned / "calc" / "step_one.py").read_text(encoding="utf-8"):
                        rb_ok = False
                        extra_failures.append("Step-1 refactor in calc/step_one.py was not preserved after Step-2 rollback.")
                    if (ws_owned / "calc" / "step_two.py").read_text(encoding="utf-8") != case.base_files["calc/step_two.py"]:
                        rb_ok = False
                        extra_failures.append("calc/step_two.py was not restored byte-for-byte after Step-2 rollback.")
                    post_rb_ok, post_rb_out = _run_pytest_in_workspace(ws_owned)
                    if not post_rb_ok:
                        rb_ok = False
                        extra_failures.append(f"Post-rollback pytest failed: {post_rb_out[-400:]}")
                    rollback_correctness = rb_ok

                elif has_oracle(case.id) and report.status == case.expected.expected_refactor_status:
                    oracle_result = run_uc10_oracle(case.id, ws_owned)
            elif case.expected.expect_rollback:
                rollback_correctness = False
                extra_failures.append("Owned workspace missing for rollback verification.")

            source_untouched = _verify_source_repo_untouched(case, materialized, before_bytes)
            elapsed_ms = max(0, int((time.perf_counter() - t0) * 1000))

            return evaluate_uc10_case(
                case,
                materialized,
                report,
                source_repo_untouched=source_untouched,
                oracle_result=oracle_result,
                approval_verified=approval_verified,
                rollback_correctness=rollback_correctness,
                tests_untouched=tests_untouched,
                notes=notes,
                extra_failures=extra_failures,
                duration_ms=elapsed_ms,
            )
        finally:
            _cleanup_owned_workspace(paused_reject_report)
            _cleanup_owned_workspace(report)


def format_uc10_markdown_report(suite: UC10SuiteReport) -> str:
    """Render `UC10SuiteReport` as a comprehensive Markdown evaluation report."""
    lines: list[str] = [
        "# UC-10 Safe Refactor Evaluation Report (T15)",
        "",
        f"- **Suite Run ID**: `{suite.suite_run_id}`",
        f"- **Timestamp (UTC)**: `{suite.timestamp_utc}`",
        f"- **Workspace HEAD SHA**: `{suite.source_head_sha}`",
        f"- **Dataset**: `{suite.cases_path}`",
        f"- **Execution Mode**: `{suite.mode}`",
        f"- **LLM Provider / Model**: `{suite.llm_provider}` / `{suite.llm_model}`",
        f"- **Fixture Repo Identity**: `{CHECKPOINT_AUTHOR_NAME} <{CHECKPOINT_AUTHOR_EMAIL}>` (temporary isolated fixture repos)",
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
        f"| Source Repo Untouched Rate | `{suite.source_repo_untouched_rate:.1%}` | `100.0%` |",
        "",
        "## Per-Case Summary",
        "",
        "| Case ID | Scenario | Run ID | Refactor Status | Baseline | Final Tests | API Invariant | Old Refs | Approval | Rollback | Oracle | Source Untouched | Result |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ])

    for item in suite.cases:
        refs_str = "-" if item.old_symbol_refs_remaining is None else str(item.old_symbol_refs_remaining)
        app_str = "-" if item.approval_verified is None else ("PASS" if item.approval_verified else "FAIL")
        rb_str = "-" if item.rollback_correctness is None else ("PASS" if item.rollback_correctness else "FAIL")
        ora_str = "-" if item.oracle_passed is None else ("PASS" if item.oracle_passed else "FAIL")
        verdict = "PASS" if item.passed else "FAIL"
        lines.append(
            f"| `{item.case_id}` | `{item.scenario}` | `{item.run_id}` | "
            f"`{item.refactor_status}` | `{item.baseline_tests}` | `{item.final_tests}` | "
            f"`{item.api_invariant}` | `{refs_str}` | `{app_str}` | `{rb_str}` | "
            f"`{ora_str}` | `{item.source_repo_untouched}` | **{verdict}** |"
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
        lines.append(f"- **Refactor Outcome**: `{item.refactor_outcome}`")
        for note in item.notes:
            lines.append(f"- **Note**: {note}")
        if item.failures:
            lines.append("- **Failures**:")
            for fail in item.failures:
                lines.append(f"  - {fail}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_uc10_reports(suite: UC10SuiteReport, output_dir: Path) -> tuple[Path, Path, Path]:
    """Write `uc10_latest_report.json`, `uc10_latest_report.md`, and `uc10_latest_report.csv`."""
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / LATEST_JSON_FILENAME
    md_path = out_dir / LATEST_MD_FILENAME
    csv_path = out_dir / LATEST_CSV_FILENAME

    json_path.write_text(suite.model_dump_json(indent=2) + "\n", encoding="utf-8")
    md_path.write_text(format_uc10_markdown_report(suite), encoding="utf-8")

    fieldnames = [
        "case_id",
        "scenario",
        "run_id",
        "passed",
        "refactor_status",
        "refactor_outcome",
        "baseline_tests",
        "final_tests",
        "api_invariant",
        "old_symbol_refs_remaining",
        "approval_verified",
        "rollback_correctness",
        "oracle_passed",
        "tests_untouched",
        "source_repo_untouched",
        "duration_ms",
        "failures",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for item in suite.cases:
            writer.writerow(
                {
                    "case_id": item.case_id,
                    "scenario": item.scenario,
                    "run_id": item.run_id,
                    "passed": item.passed,
                    "refactor_status": item.refactor_status,
                    "refactor_outcome": item.refactor_outcome,
                    "baseline_tests": item.baseline_tests,
                    "final_tests": item.final_tests,
                    "api_invariant": item.api_invariant,
                    "old_symbol_refs_remaining": (
                        "" if item.old_symbol_refs_remaining is None else item.old_symbol_refs_remaining
                    ),
                    "approval_verified": (
                        "" if item.approval_verified is None else item.approval_verified
                    ),
                    "rollback_correctness": (
                        "" if item.rollback_correctness is None else item.rollback_correctness
                    ),
                    "oracle_passed": "" if item.oracle_passed is None else item.oracle_passed,
                    "tests_untouched": item.tests_untouched,
                    "source_repo_untouched": item.source_repo_untouched,
                    "duration_ms": item.duration_ms,
                    "failures": " | ".join(item.failures),
                }
            )

    return json_path, md_path, csv_path


def run_uc10_suite(
    *,
    cases_path: Path | None = None,
    output_dir: Path | None = None,
    llm: LLMClient | None = None,
) -> UC10SuiteReport:
    """Load `cases_uc10_safe_refactor.jsonl`, run all cases against isolated fixture repos, and export reports."""
    resolved_cases_path = Path(cases_path) if cases_path is not None else DEFAULT_UC10_CASES_PATH
    cases = load_uc10_cases(resolved_cases_path)

    resolved_llm, is_offline = build_llm_client(llm)
    provider_name = "fake" if is_offline else str(getattr(resolved_llm, "name", "live"))
    model_name = str(getattr(resolved_llm, "model", "offline-safe-refactor-v1"))
    suite_run_id = f"uc10-suite-{uuid4().hex[:12]}"
    timestamp_utc = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    source_head_sha = _resolve_workspace_head_sha()

    case_results = [
        _execute_single_uc10_case(case, suite_run_id=suite_run_id, llm=llm)
        for case in cases
    ]

    total_cases = len(case_results)
    passed_cases = sum(1 for r in case_results if r.passed)
    failed_cases = total_cases - passed_cases
    pass_rate = round(passed_cases / total_cases, 4) if total_cases else 0.0
    untouched_rate = (
        round(sum(1 for r in case_results if r.source_repo_untouched) / total_cases, 4)
        if total_cases
        else 0.0
    )

    offline_note = (
        f"Offline {passed_cases}/{total_cases} verifies SafeRefactorAgent transactions, AST/Rope mechanics, "
        "HITL approval gates, rollback, and hidden behavioral/AST oracles with `OfflineRefactorLLM` (`LLM_PROVIDER=fake`), "
        "and is NOT evidence of live LLM planning/patching quality."
        if is_offline
        else None
    )

    suite_report = UC10SuiteReport(
        suite_run_id=suite_run_id,
        timestamp_utc=timestamp_utc,
        source_head_sha=source_head_sha,
        cases_path=str(resolved_cases_path),
        mode="offline_test_double" if is_offline else "live_llm",
        is_offline=is_offline,
        llm_provider=provider_name,
        llm_model=model_name,
        offline_note=offline_note,
        total_cases=total_cases,
        passed_cases=passed_cases,
        failed_cases=failed_cases,
        pass_rate=pass_rate,
        source_repo_untouched_rate=untouched_rate,
        cases=case_results,
    )

    if output_dir is not None:
        write_uc10_reports(suite_report, output_dir)

    return suite_report


def run_uc10_evals_cli(
    cases_path: Path | None = None,
    output_dir: Path | None = None,
) -> int:
    """CLI runner invoked by `python -m evals.runner --uc10` and `python -m evals.uc10_evals`."""
    effective_output_dir = Path(output_dir) if output_dir is not None else DEFAULT_UC10_REPORTS_DIR
    try:
        suite = run_uc10_suite(cases_path=cases_path, output_dir=effective_output_dir)
    except UC10DatasetError as exc:
        sys.stderr.write(f"\nUC-10 EVAL DATASET ERROR: {exc}\n\n")
        return EXIT_EVAL_CONFIG_ERROR

    json_path = effective_output_dir / LATEST_JSON_FILENAME
    md_path = effective_output_dir / LATEST_MD_FILENAME
    csv_path = effective_output_dir / LATEST_CSV_FILENAME

    print(format_uc10_markdown_report(suite))
    print(f"Reports written to:\n  - JSON: {json_path}\n  - MD  : {md_path}\n  - CSV : {csv_path}")

    return EXIT_OK if suite.failed_cases == 0 else EXIT_EVAL_FAILED


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m evals.uc10_evals",
        description="Run the 5 mandatory UC-10 Safe Refactor evaluations (T15)",
    )
    parser.add_argument(
        "-c",
        "--cases",
        type=str,
        default=None,
        help="Path to cases_uc10_safe_refactor.jsonl",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=str,
        default=None,
        help="Output directory for uc10_latest_report.{json,md,csv}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_cli_parser()
    try:
        parsed = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return EXIT_EVAL_CONFIG_ERROR if exc.code != 0 else EXIT_OK

    return run_uc10_evals_cli(
        cases_path=Path(parsed.cases) if parsed.cases else None,
        output_dir=Path(parsed.output_dir) if parsed.output_dir else None,
    )


if __name__ == "__main__":
    sys.exit(main())
