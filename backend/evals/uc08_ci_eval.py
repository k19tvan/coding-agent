"""Groundwork evaluation contract and harness for UC-08 CI Log Analysis (Phúc dependency)."""

from __future__ import annotations

from collections.abc import Iterable
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from agent_system.subagents.ci_agent.agent import diagnose_ci_log
from agent_system.subagents.ci_agent.contracts import FailureCategory
from agent_system.subagents.ci_agent.error_memory import CIErrorMemory

ROOT = Path(__file__).resolve().parent
DEFAULT_UC08_CASES_PATH = ROOT / "cases_uc08_ci.jsonl"


class UC08DatasetError(ValueError):
    """Raised when a UC-08 CI evaluation JSONL dataset is malformed or invalid."""


class UC08EvalCase(BaseModel):
    """Input/output contract for scoring `CIAgent.diagnose` / `diagnose_ci_log`."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2)
    log_path: str | None = None
    raw_log: str | None = None
    repo_path: str | None = None
    expected_category: FailureCategory
    expected_test_id: str | None = None
    expected_suspect_files: list[str] = Field(default_factory=list)
    synthetic: bool = False

    @model_validator(mode="after")
    def _require_log_source(self) -> UC08EvalCase:
        if not self.log_path and not (self.raw_log and self.raw_log.strip()):
            raise ValueError("Either 'log_path' or non-empty 'raw_log' must be provided")
        return self


def parse_uc08_cases(lines: Iterable[str], *, source: str = "dataset") -> list[UC08EvalCase]:
    """Parse and validate a UC-08 CI JSONL dataset."""
    cases: list[UC08EvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise UC08DatasetError(f"{source} (line {line_num}): invalid JSON ({exc.msg})") from exc
        if not isinstance(payload, dict):
            raise UC08DatasetError(f"{source} (line {line_num}): expected JSON object")
        try:
            case = UC08EvalCase.model_validate(payload)
        except ValidationError as exc:
            raise UC08DatasetError(f"{source} (line {line_num}): invalid schema: {exc}") from exc
        if case.id in seen_ids:
            raise UC08DatasetError(
                f"{source} (line {line_num}): duplicate case id '{case.id}' (first at line {seen_ids[case.id]})"
            )
        seen_ids[case.id] = line_num
        cases.append(case)

    if not cases:
        raise UC08DatasetError(f"{source}: UC-08 dataset is empty")
    return cases


def load_uc08_cases(path: Path = DEFAULT_UC08_CASES_PATH) -> list[UC08EvalCase]:
    if not path.is_file():
        raise UC08DatasetError(f"UC-08 dataset not found: {path}")
    return parse_uc08_cases(path.read_text(encoding="utf-8").splitlines(), source=str(path))


def evaluate_uc08_cases(
    cases: list[UC08EvalCase],
    *,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    """Score `diagnose_ci_log` using an isolated temporary `CIErrorMemory` per run."""
    if not cases:
        raise UC08DatasetError("Cannot evaluate an empty UC-08 case list")
    if not allow_synthetic and any(case.synthetic for case in cases):
        raise UC08DatasetError(
            "Synthetic UC-08 fixture cases cannot be scored as official UC-08 quality."
        )

    rows: list[dict[str, Any]] = []
    test_id_checks: list[bool] = []
    suspect_recalls: list[float] = []

    with TemporaryDirectory(prefix="uc08-eval-") as scratch:
        mem = CIErrorMemory(Path(scratch) / "ci_memory.json")
        for case in cases:
            started = time.perf_counter()
            if case.raw_log is not None:
                log_text = case.raw_log
            else:
                log_file = (ROOT.parent / str(case.log_path)).resolve()
                log_text = log_file.read_text(encoding="utf-8")

            repo = (ROOT.parent / case.repo_path).resolve() if case.repo_path else None
            diag = diagnose_ci_log(log_text, repo_path=repo, memory=mem)
            latency_ms = (time.perf_counter() - started) * 1000.0

            from .evidence import record
            record(case.id, uuid4().hex, [
                {"step": "diagnose_ci_log", "category": diag.category, "duration_ms": round(latency_ms, 2)},
                {"step": "compare_label", "passed": diag.category == case.expected_category},
            ])
            category_ok = diag.category == case.expected_category
            test_id_ok = True
            if case.expected_test_id is not None:
                test_id_ok = diag.test_id == case.expected_test_id
                test_id_checks.append(test_id_ok)

            suspect_ok = True
            if case.expected_suspect_files:
                expected_set = {p.replace("\\", "/") for p in case.expected_suspect_files}
                actual_set = {p.replace("\\", "/") for p in diag.suspect_files}
                recall = len(expected_set & actual_set) / len(expected_set)
                suspect_recalls.append(recall)
                suspect_ok = expected_set.issubset(actual_set)

            passed = category_ok and test_id_ok and suspect_ok
            rows.append(
                {
                    "id": case.id,
                    "status": "passed" if passed else "failed",
                    "expected_category": case.expected_category,
                    "actual_category": diag.category,
                    "expected_test_id": case.expected_test_id,
                    "actual_test_id": diag.test_id,
                    "suspect_files": diag.suspect_files,
                    "synthetic": case.synthetic,
                    "latency_ms": round(latency_ms, 2),
                }
            )

    cat_acc = sum(1 for r in rows if r["expected_category"] == r["actual_category"]) / len(rows)
    return {
        "suite": "uc08",
        "cases": rows,
        "category_accuracy": cat_acc,
        "test_id_accuracy": (sum(test_id_checks) / len(test_id_checks)) if test_id_checks else None,
        "suspect_files_recall": (sum(suspect_recalls) / len(suspect_recalls)) if suspect_recalls else None,
        "synthetic_only": all(c.synthetic for c in cases),
    }


def run_uc08_suite(cases_path: Path | None = None) -> dict[str, Any]:
    """Run UC-08 evals if `cases_uc08_ci.jsonl` exists, otherwise report honest not_implemented."""
    from .run import blocked_cases, measured_usage, suite_result

    target_path = Path(cases_path) if cases_path is not None else DEFAULT_UC08_CASES_PATH
    if not target_path.is_file():
        reason = (
            f"Official labeled CI failure dataset '{target_path.name}' is pending from Phúc."
        )
        return suite_result(
            "uc08",
            blocked_cases(["uc08-dataset"], reason),
            status="blocked",
            readiness="not_implemented",
            blocker_reason=reason,
        )

    cases = load_uc08_cases(target_path)
    scored = evaluate_uc08_cases(cases, allow_synthetic=False)
    return suite_result(
        "uc08",
        scored["cases"],
        readiness="ready",
        category_accuracy=scored["category_accuracy"],
        test_id_accuracy=scored["test_id_accuracy"],
        suspect_files_recall=scored["suspect_files_recall"],
        **measured_usage(scored["cases"]),
    )
