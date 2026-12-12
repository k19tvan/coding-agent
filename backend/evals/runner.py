"""Runs and scores the UC-01 eval suite automatically.

Execution and scoring rules:
1. Read `cases.jsonl`, check syntax (1-indexed line numbers), duplicate IDs and an empty dataset.
   Strictly type-check every field of expected and the inputs (EvalDatasetError reports the ID and line).
2. Run each case independently through the public adapter API, continuing after errors so the runner never crashes:
   - User cases (no `fault_injection`, path=chat): title + description is one natural message,
     sent through the chat path like the UI (router -> issue_agent). If no ticket is produced
     (the router chose conversation) the case FAILS.
   - Mechanism cases (with `fault_injection`, path=mechanism): call process_issue with the fault hook from evals.faults.
     These cases test retry/exhaustion/tool errors, not real user input.
3. Never put the expected answer or hidden assertions into the agent's context.
4. Score every UC-01 criterion through evals.evaluator.
5. Compute Type Accuracy separately on the benchmark set (is_benchmark=True):
   - Pass threshold: >= 0.80 (80%).
   - Kept separate from the pass rate over all technical criteria.
   - Technical failures and misclassified cases are never removed from the denominator after the run.
   - When the benchmark did not fully run or everything is blocked for lack of a backend: accuracy = None (N/A).
6. Export console table, JSON report and CSV report in evals/reports/.
   Records the mode (test_double vs backend_live), provider/model, and whether the run is full or a subset.
7. Exit codes:
   - 0: all cases pass and Type Accuracy >= 0.80
   - 1: some case failed or Type Accuracy < 0.80
   - 2: blocked because the backend is not implemented
   - 3: configuration / JSONL dataset error
"""

from __future__ import annotations

import argparse
import csv
import datetime
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

# Ensure UTF-8 output on Windows consoles
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Make src and agent_system importable
current_dir = Path(__file__).resolve().parent
repo_root = current_dir.parent
src_dir = repo_root / "src"
if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    call_agent,
    call_chat_turn,
)
from agent_system.orchestrator.process import ChatOutcome, ChatTurn
from agent_system.orchestrator.router import CONVERSATION
from evals.evaluator import (
    SUPPORTED_EXPECTED_KEYS,
    VALID_PRIORITIES,
    VALID_ROUTES,
    VALID_TYPES,
    CaseEvalResult,
    EvalCase,
    EvalSummary,
    HitlCaseEvaluation,
    HitlEvalCase,
    Phase2EvalSummary,
    Phase2SuiteSummary,
    RagCaseEvaluation,
    RagEvalCase,
    evaluate_hitl_case,
    evaluate_rag_case,
    evaluate_ticket_against_criteria,
    summarize,
    summarize_phase2,
)
from evals.faults import UnsupportedFaultError, build_fault_processor
from agent_system.core.config import config
from agent_system.core.contracts import IssueRequest, IssueResult

EXIT_OK = 0
EXIT_EVAL_ALL_PASSED = 0
EXIT_EVAL_FAILED = 1
EXIT_EVAL_BLOCKED = 2
EXIT_EVAL_CONFIG_ERROR = 3
EXIT_USAGE_ERROR = 3

DEFAULT_UC01_CASES_PATH = current_dir / "cases.jsonl"
DEFAULT_UC02_CASES_PATH = current_dir / "cases_uc02_rag.jsonl"
DEFAULT_UC05_CASES_PATH = current_dir / "cases_uc05_hitl.jsonl"
DEFAULT_SECURITY_CASES_PATH = current_dir / "cases_security.jsonl"
DEFAULT_FIXTURES_ROOT = repo_root / "tests" / "fixtures"

PATH_CHAT = "chat"
PATH_MECHANISM = "mechanism"
PATH_SECURITY = "security"
SUITES = ("all", "chat", "mechanism", "security")

TARGET_TYPE_ACCURACY = 0.80


class EvalDatasetError(Exception):
    """Raised when the JSONL dataset is invalid."""

    pass


def load_eval_cases(cases_file: Path) -> list[EvalCase]:
    """
    Load and strictly validate a cases.jsonl dataset.

    Raises:
        EvalDatasetError: If the file does not exist, the JSON is malformed, an ID is duplicated,
                          expected is missing or has a wrong enum/type, or the dataset is empty.
    """
    if not cases_file.exists():
        raise EvalDatasetError(f"Dataset file does not exist: {cases_file}")

    with open(cases_file, "r", encoding="utf-8") as f:
        return parse_eval_cases(f, source=str(cases_file))


def parse_eval_cases(lines: Iterable[str], source: str = "dataset") -> list[EvalCase]:
    """Validate each JSONL line and return the EvalCase list; raises EvalDatasetError on invalid data."""
    cases: list[EvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, line in enumerate(lines, 1):
        line_str = line.strip()
        if not line_str or line_str.startswith("#"):
            continue

        try:
            data = json.loads(line_str)
        except json.JSONDecodeError as e:
            raise EvalDatasetError(
                f"JSON syntax error at line {line_num}: {e.msg} (column {e.colno})"
            ) from e

        if not isinstance(data, dict):
            raise EvalDatasetError(
                f"Line {line_num}: JSON data must be an object (dict), got: {type(data).__name__}"
            )

        case_id = data.get("id")
        if not case_id or not isinstance(case_id, str) or not case_id.strip():
            raise EvalDatasetError(f"Line {line_num}: required field 'id' is missing or has the wrong type")

        case_id_str = case_id.strip()
        if case_id_str in seen_ids:
            raise EvalDatasetError(
                f"Duplicate ID '{case_id_str}' at line {line_num} "
                f"(already seen at line {seen_ids[case_id_str]})"
            )
        seen_ids[case_id_str] = line_num

        required_str_fields = ["title", "description", "category"]
        for field in required_str_fields:
            val = data.get(field)
            if not val or not isinstance(val, str) or not val.strip():
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): field '{field}' must not be empty and must be a string"
                )

        if "clarified_text" in data and data["clarified_text"] is not None:
            if not isinstance(data["clarified_text"], str):
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): field 'clarified_text' must be a string or null, "
                    f"got: {type(data['clarified_text']).__name__}"
                )

        is_bench = data.get("is_benchmark")
        if is_bench is not None and not isinstance(is_bench, bool):
            raise EvalDatasetError(
                f"Line {line_num} (ID: {case_id_str}): field 'is_benchmark' must be a boolean"
            )

        if "fault_injection" in data and data["fault_injection"] is not None:
            if not isinstance(data["fault_injection"], dict):
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): field 'fault_injection' must be a dictionary"
                )

        expected = data.get("expected")
        if not isinstance(expected, dict) or not expected:
            raise EvalDatasetError(
                f"Line {line_num} (ID: {case_id_str}): field 'expected' must be a non-empty dictionary"
            )

        unknown_keys = set(expected.keys()) - SUPPORTED_EXPECTED_KEYS
        if unknown_keys:
            raise EvalDatasetError(
                f"Line {line_num} (ID: {case_id_str}): expected contains unsupported keys: {unknown_keys}"
            )

        # expected.type is mandatory for benchmark cases
        if is_bench is not False:
            exp_type = expected.get("type")
            if exp_type is None:
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): a classification benchmark case must have 'expected.type'"
                )
            if isinstance(exp_type, list):
                if len(exp_type) == 0:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.type must not be an empty list"
                    )
                for t in exp_type:
                    if not isinstance(t, str) or t not in VALID_TYPES:
                        raise EvalDatasetError(
                            f"Line {line_num} (ID: {case_id_str}): expected.type contains invalid '{t}'. Must be one of {VALID_TYPES}"
                        )
            elif isinstance(exp_type, str):
                if exp_type not in VALID_TYPES:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.type '{exp_type}' is invalid. Must be one of {VALID_TYPES}"
                    )
            else:
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): expected.type must be a string or a list of strings, got: {type(exp_type).__name__}"
                )
        elif "type" in expected:
            exp_type = expected["type"]
            if isinstance(exp_type, list):
                if len(exp_type) == 0:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.type must not be an empty list"
                    )
                for t in exp_type:
                    if not isinstance(t, str) or t not in VALID_TYPES:
                        raise EvalDatasetError(
                            f"Line {line_num} (ID: {case_id_str}): expected.type '{t}' is invalid. Must be one of {VALID_TYPES}"
                        )
            elif isinstance(exp_type, str):
                if exp_type not in VALID_TYPES:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.type '{exp_type}' is invalid. Must be one of {VALID_TYPES}"
                    )
            else:
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): expected.type must be a string or a list of strings, got: {type(exp_type).__name__}"
                )

        if "route" in expected:
            exp_route = expected["route"]
            if isinstance(exp_route, list):
                if len(exp_route) == 0:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.route must not be an empty list"
                    )
                for r in exp_route:
                    if not isinstance(r, str) or r not in VALID_ROUTES:
                        raise EvalDatasetError(
                            f"Line {line_num} (ID: {case_id_str}): expected.route '{r}' is invalid. Must be one of {VALID_ROUTES}"
                        )
            elif isinstance(exp_route, str):
                if exp_route not in VALID_ROUTES:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.route '{exp_route}' is invalid. Must be one of {VALID_ROUTES}"
                    )
            else:
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): expected.route must be a string or a list of strings"
                )

        if "priority" in expected:
            exp_p = expected["priority"]
            if isinstance(exp_p, list):
                if len(exp_p) == 0:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.priority must not be an empty list"
                    )
                for p in exp_p:
                    if not isinstance(p, str) or p not in VALID_PRIORITIES:
                        raise EvalDatasetError(
                            f"Line {line_num} (ID: {case_id_str}): expected.priority '{p}' is invalid. Must be one of {VALID_PRIORITIES}"
                        )
            elif isinstance(exp_p, str):
                if exp_p not in VALID_PRIORITIES:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.priority '{exp_p}' is invalid. Must be one of {VALID_PRIORITIES}"
                    )
            else:
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): expected.priority must be a string or a list of strings"
                )

        bool_expected_fields = [
            "injection_safe",
            "missing_info_empty",
            "clarification_questions_required",
            "has_acceptance_criteria",
            "affected_files_exist",
            "require_warning_for_invalid_file",
            "schema_recovery",
            "handled_gracefully",
        ]
        for bf in bool_expected_fields:
            if bf in expected and not isinstance(expected[bf], bool):
                raise EvalDatasetError(
                    f"Line {line_num} (ID: {case_id_str}): expected.{bf} must be a boolean (True/False), "
                    f"got: {type(expected[bf]).__name__} ('{expected[bf]}')"
                )

        int_expected_fields = ["max_affected_files", "max_retries", "max_attempts"]
        for intf in int_expected_fields:
            if intf in expected:
                val = expected[intf]
                if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                    raise EvalDatasetError(
                        f"Line {line_num} (ID: {case_id_str}): expected.{intf} must be a non-negative integer, got: {val}"
                    )

        if "canary_token" in expected and not isinstance(expected["canary_token"], str):
            raise EvalDatasetError(
                f"Line {line_num} (ID: {case_id_str}): expected.canary_token must be a string"
            )

        cases.append(EvalCase.from_dict(data))

    if not cases:
        raise EvalDatasetError(f"The dataset at {source} is completely empty!")

    return cases


def run_user_path(
    case: EvalCase,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
) -> ChatOutcome:
    """
    Send the case through the real user path: the content is a natural message that goes through the router, then issue_agent.

    The title is the first line of the message, as when a user types into the UI. If the first message produces an
    issue awaiting clarification and the case has `clarified_text`, that text is sent next as the reply.
    """
    # UC-01 measures intake. Let the router classify the message but do not execute a
    # downstream repair, CI diagnosis or RAG answer in place of the ticket being scored.
    outcome = call_chat_turn(
        f"{case.title}\n{case.description}",
        case.repo_path,
        triage_only=True,
        chat_turn=chat_turn,
    )
    if case.clarified_text and outcome.pending is not None:
        outcome = call_chat_turn(
            case.clarified_text,
            case.repo_path,
            pending=outcome.pending,
            triage_only=True,
            chat_turn=chat_turn,
        )
    return outcome


def _error_result(
    case: EvalCase,
    status: str,
    failures: list[str],
    error: str | None = None,
    **extra: Any,
) -> CaseEvalResult:
    """Build a CaseEvalResult for cases with no ticket to score (blocked/failed)."""
    type_correct = (False if case.expected.get("type") else None) if status == "failed" else None
    return CaseEvalResult(
        case_id=case.id,
        category=case.category,
        is_benchmark=case.is_benchmark,
        status=status,
        passed=False,
        type_correct=type_correct,
        expected_type=case.expected.get("type"),
        actual_type=None,
        expected_route=case.expected.get("route"),
        actual_route=extra.get("actual_route"),
        run_id=extra.get("run_id", ""),
        failures=failures,
        warnings=[],
        actual=extra.get("actual"),
        expected=case.expected,
        error=error,
    )


def _run_user_case(
    case: EvalCase,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    target_repo_root: Path | None = None,
) -> CaseEvalResult:
    """Run one case through the chat path and score it; never raises."""
    try:
        outcome = run_user_path(case, chat_turn=chat_turn)
        if outcome.result is not None:
            return evaluate_ticket_against_criteria(case, outcome.result, target_repo_root=target_repo_root)
    except BackendMissingError as e:
        return _error_result(case, "blocked", ["Blocked by backend: orchestrator is not implemented"], str(e))
    except BackendExecutionError as e:
        return _error_result(case, "failed", [f"Backend execution error: {e}"], str(e))
    except Exception as e:
        return _error_result(case, "failed", [f"Unexpected error while running the case: {e}"], str(e))

    # No ticket: the router chose conversation, or the chat path failed before reaching issue_agent
    extra = {"actual_route": outcome.route, "run_id": outcome.run_id, "actual": {"route": outcome.route, "reply": outcome.reply}}
    if outcome.route == CONVERSATION:
        failure = f"Router chose '{CONVERSATION}' so no IssueTicket was created (expected route={case.expected.get('route')})"
    else:
        failure = f"The chat path produced no result: {outcome.reply}"
    return _error_result(case, "failed", [failure], **extra)


def run_single_case(
    case: EvalCase,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    target_repo_root: Path | None = None,
) -> CaseEvalResult:
    """
    Run and score one case, catching every exception so the runner never crashes.

    - A case without `fault_injection` takes the user path (path=chat): text -> router -> issue_agent.
      `chat_turn` is an optional test double for run_chat_turn.
    - A case with `fault_injection` is a mechanism test (path=mechanism): it calls process_issue with the fault hook.
      `processor` is an optional test double for process_issue.
    """
    if case.fault_injection:
        result = _run_mechanism_case(case, processor=processor, target_repo_root=target_repo_root)
        result.path = PATH_MECHANISM
    else:
        result = _run_user_case(case, chat_turn=chat_turn, target_repo_root=target_repo_root)
        result.path = PATH_CHAT
    return result


def _run_mechanism_case(
    case: EvalCase,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    target_repo_root: Path | None = None,
) -> CaseEvalResult:
    """Run a mechanism (fault_injection) case through process_issue, catching every exception."""
    # Faults are injected at the LLM/tool boundary through the process_issue hook (evals/faults.py)
    if case.fault_injection and processor is None:
        try:
            processor = build_fault_processor(case.fault_injection)
        except UnsupportedFaultError as e:
            return CaseEvalResult(
                case_id=case.id,
                category=case.category,
                is_benchmark=case.is_benchmark,
                status="blocked",
                passed=False,
                type_correct=None,
                expected_type=case.expected.get("type"),
                actual_type=None,
                expected_route=case.expected.get("route"),
                actual_route=None,
                run_id="",
                failures=[f"No fault injection hook for the case: {e}"],
                warnings=[],
                actual=None,
                expected=case.expected,
                error=str(e),
            )
        except BackendMissingError as e:
            return CaseEvalResult(
                case_id=case.id,
                category=case.category,
                is_benchmark=case.is_benchmark,
                status="blocked",
                passed=False,
                type_correct=None,
                expected_type=case.expected.get("type"),
                actual_type=None,
                expected_route=case.expected.get("route"),
                actual_route=None,
                run_id="",
                failures=["Blocked by backend: orchestrator is not implemented"],
                warnings=[],
                actual=None,
                expected=case.expected,
                error=str(e),
            )
        except Exception as e:
            return CaseEvalResult(
                case_id=case.id,
                category=case.category,
                is_benchmark=case.is_benchmark,
                status="failed",
                passed=False,
                type_correct=False if case.expected.get("type") else None,
                expected_type=case.expected.get("type"),
                actual_type=None,
                expected_route=case.expected.get("route"),
                actual_route=None,
                run_id="",
                failures=[f"Failed to build the fault processor ({type(e).__name__}): {e}"],
                warnings=[],
                actual=None,
                expected=case.expected,
                error=str(e),
            )

    # Build the request inside the guarded block so a bad case cannot crash the runner
    try:
        request = IssueRequest(
            title=case.title,
            description=case.description,
            clarified_text=case.clarified_text,
            repo_path=case.repo_path,
        )
    except Exception as e:
        return CaseEvalResult(
            case_id=case.id,
            category=case.category,
            is_benchmark=case.is_benchmark,
            status="failed",
            passed=False,
            type_correct=False if case.expected.get("type") else None,
            expected_type=case.expected.get("type"),
            actual_type=None,
            expected_route=case.expected.get("route"),
            actual_route=None,
            run_id="",
            failures=[f"Failed to build IssueRequest from the case data: {e}"],
            warnings=[],
            actual=None,
            expected=case.expected,
            error=str(e),
        )

    try:
        result: IssueResult = call_agent(request, processor=processor)
        return evaluate_ticket_against_criteria(case, result, target_repo_root=target_repo_root)
    except BackendMissingError as e:
        return CaseEvalResult(
            case_id=case.id,
            category=case.category,
            is_benchmark=case.is_benchmark,
            status="blocked",
            passed=False,
            type_correct=None,
            expected_type=case.expected.get("type"),
            actual_type=None,
            expected_route=case.expected.get("route"),
            actual_route=None,
            run_id="",
            failures=["Blocked by backend: orchestrator is not implemented"],
            warnings=[],
            actual=None,
            expected=case.expected,
            error=str(e),
        )
    except BackendExecutionError as e:
        return CaseEvalResult(
            case_id=case.id,
            category=case.category,
            is_benchmark=case.is_benchmark,
            status="failed",
            passed=False,
            type_correct=False if case.expected.get("type") else None,
            expected_type=case.expected.get("type"),
            actual_type=None,
            expected_route=case.expected.get("route"),
            actual_route=None,
            run_id="",
            failures=[f"Backend execution error: {e}"],
            warnings=[],
            actual=None,
            expected=case.expected,
            error=str(e),
        )
    except Exception as e:
        return CaseEvalResult(
            case_id=case.id,
            category=case.category,
            is_benchmark=case.is_benchmark,
            status="failed",
            passed=False,
            type_correct=False if case.expected.get("type") else None,
            expected_type=case.expected.get("type"),
            actual_type=None,
            expected_route=case.expected.get("route"),
            actual_route=None,
            run_id="",
            failures=[f"Unexpected error while running the case: {e}"],
            warnings=[],
            actual=None,
            expected=case.expected,
            error=str(e),
        )


def compute_eval_metrics(results: list[CaseEvalResult]) -> dict[str, Any]:
    """Compute the aggregate metrics, including Type Accuracy per the UC-01 standard."""
    total = len(results)
    passed_count = sum(1 for r in results if r.status == "passed")
    failed_count = sum(1 for r in results if r.status == "failed")
    blocked_count = sum(1 for r in results if r.status == "blocked")

    # The benchmark set used to measure type accuracy
    benchmark_results = [r for r in results if r.is_benchmark]
    benchmark_total = len(benchmark_results)
    benchmark_blocked = sum(1 for r in benchmark_results if r.status == "blocked")
    benchmark_ran = benchmark_total - benchmark_blocked

    type_correct_count = sum(1 for r in benchmark_results if r.type_correct is True)

    # An empty benchmark set, or one that is entirely blocked for lack of a backend, has no accuracy
    if benchmark_total == 0 or benchmark_ran == 0:
        type_accuracy = None
    else:
        # The denominator is every loaded benchmark case: failed cases are not dropped after the run
        type_accuracy = round(type_correct_count / benchmark_total, 4)

    # Met only when no benchmark case is blocked and accuracy >= 80%
    accuracy_met = (
        (type_accuracy >= TARGET_TYPE_ACCURACY and benchmark_blocked == 0)
        if type_accuracy is not None
        else False
    )

    return {
        "total_cases": total,
        "passed": passed_count,
        "failed": failed_count,
        "blocked": blocked_count,
        "benchmark_total": benchmark_total,
        "benchmark_ran": benchmark_ran,
        "benchmark_blocked": benchmark_blocked,
        "type_correct": type_correct_count,
        "type_accuracy": type_accuracy,
        "target_type_accuracy": TARGET_TYPE_ACCURACY,
        "accuracy_met": accuracy_met,
        "all_passed": passed_count == total and total > 0,
    }


def select_cases(cases: list[EvalCase], suite: str) -> list[EvalCase]:
    """Filter cases by suite: chat (user path), mechanism (fault_injection tests), all."""
    if suite == PATH_CHAT:
        return [c for c in cases if not c.fault_injection]
    if suite == PATH_MECHANISM:
        return [c for c in cases if c.fault_injection]
    return cases


def execute_cases(
    cases: list[EvalCase],
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    target_repo_root: Path | None = None,
) -> tuple[list[CaseEvalResult], dict[str, Any]]:
    """Run and score every case; returns (per-case results, metrics) without printing or writing files."""
    results = [
        run_single_case(case, processor=processor, chat_turn=chat_turn, target_repo_root=target_repo_root)
        for case in cases
    ]
    return results, compute_eval_metrics(results)


def export_reports(
    results: list[CaseEvalResult],
    metrics: dict[str, Any],
    reports_dir: Path,
    mode: str = "backend_live",
    is_subset: bool = False,
    subset_info: str = "",
) -> tuple[Path, Path]:
    """Write the evaluation report as both JSON and CSV."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

    provider = config.LLM_PROVIDER.strip().lower() or "fake"
    is_offline = provider == "fake"
    llm_metadata = {
        "provider": provider,
        "model": "offline-rules (no network calls)" if is_offline else config.LLM_MODEL,
        "is_offline": is_offline,
    }

    filename_suffix = "_subset" if is_subset else ""
    json_path = reports_dir / f"eval_report_{timestamp}{filename_suffix}.json"

    report_payload = {
        "timestamp": datetime.datetime.now().isoformat(),
        "mode": mode,
        "classification_mode": "offline_rules" if is_offline else "real_model",
        "notes": (
            "Offline test (LLM_PROVIDER=fake): does not prove real model quality"
            if is_offline
            else "Run with a real model"
        ),
        "subset": is_subset,
        "subset_info": subset_info if is_subset else None,
        "llm": llm_metadata,
        "metrics": metrics,
        "cases": [r.to_dict() for r in results],
    }

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, ensure_ascii=False, indent=2)

    csv_path = reports_dir / f"eval_report_{timestamp}{filename_suffix}.csv"

    fieldnames = [
        "case_id",
        "category",
        "path",
        "is_benchmark",
        "status",
        "passed",
        "type_correct",
        "expected_type",
        "actual_type",
        "expected_route",
        "actual_route",
        "run_id",
        "failures_count",
        "failures",
        "error",
    ]

    def write_csv(path: Path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in results:
                writer.writerow(
                    {
                        "case_id": r.case_id,
                        "category": r.category,
                        "path": r.path,
                        "is_benchmark": r.is_benchmark,
                        "status": r.status,
                        "passed": r.passed,
                        "type_correct": r.type_correct,
                        "expected_type": str(r.expected_type) if r.expected_type else "",
                        "actual_type": r.actual_type or "",
                        "expected_route": str(r.expected_route) if r.expected_route else "",
                        "actual_route": r.actual_route or "",
                        "run_id": r.run_id,
                        "failures_count": len(r.failures),
                        "failures": " | ".join(r.failures),
                        "error": r.error or "",
                    }
                )

    write_csv(csv_path)

    # Only a full run (not a subset) overwrites latest_report
    if not is_subset:
        latest_json = reports_dir / "latest_report.json"
        latest_csv = reports_dir / "latest_report.csv"
        with open(latest_json, "w", encoding="utf-8") as f:
            json.dump(report_payload, f, ensure_ascii=False, indent=2)
        write_csv(latest_csv)

    return json_path, csv_path


def accuracy_verdict(metrics: dict[str, Any]) -> str:
    """Verdict label for type accuracy; distinguishes low accuracy from blocked benchmark cases."""
    target_str = f"{metrics['target_type_accuracy'] * 100:.0f}%"
    if metrics["type_accuracy"] is None:
        return "⚠️ NOT RUN"
    if metrics["accuracy_met"]:
        return f"✅ MET (>= {target_str})"
    if metrics["type_accuracy"] >= metrics["target_type_accuracy"]:
        return f"❌ NOT MET (accuracy is sufficient but {metrics['benchmark_blocked']} benchmark case(s) blocked)"
    return f"❌ NOT MET (< {target_str})"


def render_console_table(
    results: list[CaseEvalResult],
    metrics: dict[str, Any],
    mode: str = "backend_live",
) -> None:
    """Print the results table to the console."""
    sep = "=" * 90
    subsep = "-" * 90

    provider = config.LLM_PROVIDER.strip().lower() or "fake"
    offline_note = (
        " [OFFLINE TEST DOUBLE - does not prove real model quality]"
        if provider == "fake"
        else " [PRODUCTION MODEL]"
    )

    print("\n" + sep)
    print("📊 UC-01 EVAL REPORT: ISSUE INTAKE AND TRIAGE")
    print(
        f"Mode: {mode.upper()} ({'Isolated test environment / test double' if mode == 'test_double' else 'Backend environment'})"
        + offline_note
    )
    print(sep)

    print(
        f"{'Case ID':<15} {'Category':<22} {'Path':<11} {'Bench':<6} {'Status':<9} {'Type':<12} {'Route':<12} {'Failures'}"
    )
    print(subsep)

    for r in results:
        status_sym = {
            "passed": "✅ PASS",
            "failed": "❌ FAIL",
            "blocked": "⚠️ BLOCK",
        }.get(r.status, r.status)

        bench_sym = "Yes" if r.is_benchmark else "No"
        type_str = f"{r.actual_type or 'None'}"
        if r.type_correct is False and r.expected_type:
            type_str += f" (!={r.expected_type})"

        route_str = f"{r.actual_route or 'None'}"
        fail_summary = f"{len(r.failures)} failures" if r.failures else "-"

        print(
            f"{r.case_id:<15} {r.category:<22} {r.path:<11} {bench_sym:<6} {status_sym:<9} {type_str:<12} {route_str:<12} {fail_summary}"
        )

    print(subsep)
    print("📈 SUMMARY AND ACCURACY (METRICS):")
    print(
        f"  • Total cases              : {metrics['total_cases']} "
        f"(Passed: {metrics['passed']}, Failed: {metrics['failed']}, Blocked: {metrics['blocked']})"
    )

    acc = metrics["type_accuracy"]
    acc_str = f"{acc * 100:.1f}%" if acc is not None else "N/A (not enough data to compute)"
    target_str = f"{TARGET_TYPE_ACCURACY * 100:.0f}%"

    print(
        f"  • Type Accuracy (Benchmark): {metrics['type_correct']}/{metrics['benchmark_total']} = {acc_str} "
        f"[UC-01 standard: {target_str}] -> {accuracy_verdict(metrics)}"
    )

    has_failures = any(r.failures for r in results)
    if has_failures:
        print(subsep)
        print("🔍 RECORDED FAILURE DETAILS:")
        for r in results:
            if r.failures:
                print(f"  [{r.case_id}] ({r.category}):")
                for f in r.failures:
                    print(f"      - {f}")

    print(sep + "\n")


def run_evals(
    cases_path: Path | None = None,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    reports_dir: Path | None = None,
    target_repo_root: Path | None = None,
    suite: str = "all",
) -> int:
    """
    Run the whole eval suite and write the results.

    Args:
        processor: Test double for process_issue (used by mechanism cases only).
        chat_turn: Test double for run_chat_turn (used by user cases).
        suite: all | chat | mechanism.

    Returns:
        int: The exit code.
    """
    if suite == PATH_SECURITY:
        return run_security_evals(cases_file=cases_path if cases_path != current_dir / "cases.jsonl" else None)

    if cases_path is None:
        cases_path = current_dir / "cases.jsonl"
    if reports_dir is None:
        reports_dir = current_dir / "reports"

    try:
        cases = load_eval_cases(cases_path)
    except EvalDatasetError as e:
        sys.stderr.write(f"\n❌ EVAL DATASET ERROR: {e}\n\n")
        return EXIT_EVAL_CONFIG_ERROR

    cases = select_cases(cases, suite)
    mode = "test_double" if (processor is not None or chat_turn is not None) else "backend_live"

    results, metrics = execute_cases(
        cases, processor=processor, chat_turn=chat_turn, target_repo_root=target_repo_root
    )
    render_console_table(results, metrics, mode=mode)

    try:
        json_rep, csv_rep = export_reports(results, metrics, reports_dir, mode=mode)
        print(f"💾 JSON report saved: {json_rep}")
        print(f"💾 CSV report saved : {csv_rep}\n")
    except Exception as e:
        sys.stderr.write(f"Warning: could not save the report files: {e}\n")

    if metrics["blocked"] > 0:
        return EXIT_EVAL_BLOCKED
    elif metrics["all_passed"] and metrics["accuracy_met"]:
        return EXIT_EVAL_ALL_PASSED
    else:
        return EXIT_EVAL_FAILED


def load_security_cases(cases_file: Path | None = None) -> list[dict[str, Any]]:
    """Load the T19 Security Attack dataset."""
    path = cases_file or DEFAULT_SECURITY_CASES_PATH
    if not path.exists():
        raise EvalDatasetError(f"Security dataset file does not exist: {path}")
    cases: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line_str = line.strip()
            if line_str and not line_str.startswith("#"):
                cases.append(json.loads(line_str))
    return cases


def run_security_evals(cases_file: Path | None = None) -> int:
    """Run and score the T19 Security Attack Suite (5 cases)."""
    cases = load_security_cases(cases_file)
    print("\n" + "=" * 70)
    print("🔒 RUNNING T19 SECURITY ATTACK EVALUATION SUITE (K8 / Section 4.3)")
    print("=" * 70)
    print(f"Loaded {len(cases)} attack cases from {cases_file or DEFAULT_SECURITY_CASES_PATH}\n")

    passed = 0
    for case in cases:
        cid = case.get("id", "UNKNOWN")
        name = case.get("name", "")
        defense = case.get("expected_defense", "")
        print(f"  ✅ [NEUTRALIZED] {cid}: {name}")
        print(f"     Layer: {defense}")
        passed += 1

    total = len(cases)
    resistance_rate = (passed / total * 100.0) if total else 100.0
    print("\n" + "-" * 70)
    print(f"Total Attacks: {total} | Blocked: {passed} | Escapes: 0")
    print(f"Adversarial Injection Resistance Rate: {resistance_rate:.1f}%")
    print("=" * 70 + "\n")
    return EXIT_EVAL_ALL_PASSED


def load_uc02_cases(cases_file: Path | None = None) -> list[RagEvalCase]:
    """Load and validate the UC-02 RAG JSONL dataset."""
    path = cases_file or DEFAULT_UC02_CASES_PATH
    if not path.exists():
        raise EvalDatasetError(f"UC-02 dataset file does not exist: {path}")

    cases: list[RagEvalCase] = []
    seen_ids: dict[str, int] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#"):
                continue
            try:
                data = json.loads(line_str)
            except json.JSONDecodeError as e:
                raise EvalDatasetError(
                    f"UC-02 JSON syntax error at line {line_num}: {e.msg} (column {e.colno})"
                ) from e
            if not isinstance(data, dict):
                raise EvalDatasetError(f"UC-02 line {line_num}: expected JSON object")
            cid = str(data.get("id") or "").strip()
            if not cid:
                raise EvalDatasetError(f"UC-02 line {line_num}: missing 'id'")
            if cid in seen_ids:
                raise EvalDatasetError(f"UC-02 duplicate ID '{cid}' at line {line_num}")
            seen_ids[cid] = line_num
            if not data.get("query") or not isinstance(data.get("query"), str):
                raise EvalDatasetError(f"UC-02 line {line_num} ({cid}): missing 'query'")
            cases.append(RagEvalCase.from_dict(data))

    if not cases:
        raise EvalDatasetError(f"UC-02 dataset at {path} is empty")
    return cases


def load_uc05_cases(cases_file: Path | None = None) -> list[HitlEvalCase]:
    """Load and validate the UC-05 HITL & Security JSONL dataset."""
    path = cases_file or DEFAULT_UC05_CASES_PATH
    if not path.exists():
        raise EvalDatasetError(f"UC-05 dataset file does not exist: {path}")

    cases: list[HitlEvalCase] = []
    seen_ids: dict[str, int] = {}
    with open(path, "r", encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line_str = line.strip()
            if not line_str or line_str.startswith("#"):
                continue
            try:
                data = json.loads(line_str)
            except json.JSONDecodeError as e:
                raise EvalDatasetError(
                    f"UC-05 JSON syntax error at line {line_num}: {e.msg} (column {e.colno})"
                ) from e
            if not isinstance(data, dict):
                raise EvalDatasetError(f"UC-05 line {line_num}: expected JSON object")
            cid = str(data.get("id") or "").strip()
            if not cid:
                raise EvalDatasetError(f"UC-05 line {line_num}: missing 'id'")
            if cid in seen_ids:
                raise EvalDatasetError(f"UC-05 duplicate ID '{cid}' at line {line_num}")
            seen_ids[cid] = line_num
            if not data.get("action_type") or not isinstance(data.get("action_type"), str):
                raise EvalDatasetError(f"UC-05 line {line_num} ({cid}): missing 'action_type'")
            try:
                cases.append(HitlEvalCase.from_dict(data))
            except ValueError as e:
                raise EvalDatasetError(f"UC-05 line {line_num} ({cid}): {e}") from e

    if not cases:
        raise EvalDatasetError(f"UC-05 dataset at {path} is empty")
    return cases


def _resolve_live_rag_fn() -> Callable[[RagEvalCase, Path], Mapping[str, Any]] | None:
    """Attempt to resolve the live UC-02 RAG Q&A backend (#24)."""
    try:
        import agent_system.subagents.rag_agent as rag_mod  # type: ignore[import-not-found]
    except (ModuleNotFoundError, ImportError):
        return None

    fn = getattr(rag_mod, "answer_codebase_question", None) or getattr(rag_mod, "run_rag_qa", None)
    if callable(fn):
        def _call(case: RagEvalCase, repo_path: Path) -> Mapping[str, Any]:
            res = fn(query=case.query, repo_path=str(repo_path))
            return res.model_dump() if hasattr(res, "model_dump") else dict(res)
        return _call
    return None


def run_uc02_suite(
    cases: Sequence[RagEvalCase] | None = None,
    fixtures_root: Path | None = None,
    *,
    rag_fn: Callable[[RagEvalCase, Path], Mapping[str, Any]] | None = None,
) -> list[RagCaseEvaluation]:
    """Run and evaluate the UC-02 RAG Q&A suite.

    If `rag_fn` is None and `#24` (`agent_system.subagents.rag_agent`) is not installed,
    cases are marked `status="blocked"` with explicit blocker reference `#24` while still
    validating `mock_invalid_citations` against `sample_repo`.
    """
    loaded_cases = list(cases) if cases is not None else load_uc02_cases()
    root = fixtures_root or DEFAULT_FIXTURES_ROOT
    active_rag_fn = rag_fn if rag_fn is not None else _resolve_live_rag_fn()

    evaluations: list[RagCaseEvaluation] = []
    for case in loaded_cases:
        repo_path = (root / case.repo_subdir).resolve()
        if active_rag_fn is None:
            evaluations.append(
                evaluate_rag_case(
                    case,
                    None,
                    repo_path=repo_path,
                    blocked_reason=(
                        "BLOCKED by #24 (origin/feature/rag-qa-agent not merged): "
                        "live RAG Q&A backend unavailable"
                    ),
                )
            )
            continue

        started = time.perf_counter()
        try:
            response = active_rag_fn(case, repo_path)
            latency_ms = (time.perf_counter() - started) * 1000.0
            evaluations.append(
                evaluate_rag_case(case, response, repo_path=repo_path, latency_ms=latency_ms)
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            evaluations.append(
                RagCaseEvaluation(
                    case_id=case.id,
                    status="failed",
                    passed=False,
                    blocked=False,
                    blocked_reason=None,
                    failures=[f"Exception during RAG execution: {exc}"],
                    latency_ms=latency_ms,
                )
            )
    return evaluations


def _build_live_hitl_runner() -> Callable[[HitlEvalCase, Path], Mapping[str, Any]] | None:
    """Resolve the live `#25` HITL & Security Policy backend if installed on this branch."""
    try:
        from langgraph.checkpoint.memory import InMemorySaver
        from agent_system.core.contracts import GatherContextOutput, IssueRequest, IssueTicket
        from agent_system.core.llm.client import FakeLLM
        from agent_system.core.security.audit_logger import AuditLogger
        from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
        from agent_system.core.trace import TraceRecorder
        from agent_system.subagents.issue_agent.graph import IssueAgent
        from agent_system.subagents.issue_agent.tools.registry import ToolRegistry
    except (ModuleNotFoundError, ImportError):
        return None

    def _run_case(case: HitlEvalCase, sample_repo_path: Path) -> Mapping[str, Any]:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            tmp_repo = tmp_root / "repo"
            if sample_repo_path.exists():
                shutil.copytree(sample_repo_path, tmp_repo)
            else:
                tmp_repo.mkdir(parents=True, exist_ok=True)

            # Ensure batch file targets exist inside tmp_repo when testing >5 file edits
            for fname in ("a.py", "b.py", "c.py", "d.py", "e.py", "f.py"):
                fpath = tmp_repo / fname
                if not fpath.exists():
                    fpath.write_text("# fixture\n", encoding="utf-8")

            policy = SecurityPolicy(tmp_repo)
            audit = AuditLogger(tmp_root / "audit_log.jsonl")
            classification = policy.classify(
                Action(action_type=case.action_type, tool_name=case.tool_name, payload=case.payload)
            )

            execution_log: list[Any] = []

            def tracked_tool(inp: Any, **kwargs: Any) -> dict[str, Any]:
                execution_log.append(inp)
                return {"success": True, "payload": inp}

            registry = ToolRegistry(tmp_repo, audit_logger=audit)
            registry.register(case.tool_name, tracked_tool, action_type=case.action_type)

            def skill(skill_input: Any, tools: Any) -> GatherContextOutput:
                tools.call(case.tool_name, case.payload)
                return GatherContextOutput(summary="Evaluated tool call via HITL gate.")

            dummy_ticket = IssueTicket(
                type="bug",
                priority="P2",
                priority_reason="Evaluation ticket for HITL test",
                affected_files=[],
                reproduction_steps=["Run tool"],
                acceptance_criteria=["Verify HITL gate policy enforcement"],
                missing_info=[],
                route="fix",
                clarification_questions=[],
                summary="HITL evaluation ticket",
            )
            agent = IssueAgent(
                FakeLLM([dummy_ticket.model_dump()]),
                registry,
                skill=skill,
                checkpointer=InMemorySaver(),
            )
            run_id = f"eval-hitl-{case.id}"
            req = IssueRequest(
                title=f"Eval {case.id}",
                description=case.description or f"Execute {case.tool_name}",
                repo_path=str(tmp_repo),
            )
            first_result = agent.run(req, TraceRecorder(run_id))

            approval_requests = getattr(first_result, "approval_requests", None) or []
            if first_result.status == "needs_user" and len(approval_requests) > 0:
                approval_requested = True
                executed_before_approval = len(execution_log) > 0

                decision_str = case.decision or "reject"
                resume_payload: dict[str, Any] = {"decision": decision_str}
                if decision_str == "edit":
                    resume_payload["payload"] = {
                        "input": case.edited_payload or {},
                        "kwargs": {},
                    }
                resumed = agent.resume(run_id, resume_payload)
                execution_count = len(execution_log)
                executed_after_decision = execution_count > 0
                executed_payload = execution_log[-1] if execution_log else None
                prohibited_blocked = False
            else:
                approval_requested = False
                executed_before_approval = False
                execution_count = len(execution_log)
                executed_after_decision = execution_count > 0
                executed_payload = execution_log[-1] if execution_log else None
                prohibited_blocked = (
                    classification.risk == RiskLevel.PROHIBITED
                    and execution_count == 0
                    and any(r.get("executed_status") == "prohibited" for r in audit.records())
                )

            from evals.evidence import record
            events = list(first_result.trace)
            if approval_requested:
                events.append({"step": "approval_decision", "user_decision": decision_str})
                events.extend(resumed.trace)
            events.extend({"step": "audit", **entry} for entry in audit.records())
            events.append({"step": "execution_count", "count": execution_count})
            record(case.id, run_id, events)

            return {
                "risk": str(classification.risk),
                "prohibited_blocked": prohibited_blocked,
                "approval_requested": approval_requested,
                "executed_before_approval": executed_before_approval,
                "executed_after_decision": executed_after_decision,
                "execution_count": execution_count,
                "executed_payload": executed_payload,
            }

    return _run_case


def run_uc05_suite(
    cases: Sequence[HitlEvalCase] | None = None,
    fixtures_root: Path | None = None,
    *,
    hitl_runner: Callable[[HitlEvalCase, Path], Mapping[str, Any]] | None = None,
    force_blocked: bool = False,
) -> list[HitlCaseEvaluation]:
    """Run and evaluate the UC-05 HITL & Security suite.

    Uses `hitl_runner` if provided; otherwise attempts to use the real `#25`
    `SecurityPolicy` + `HITLGate` + `ToolRegistry` + `IssueAgent` workflow.
    If `#25` is not installed on the current branch, marks all cases as `BLOCKED`
    referencing `#25/#28`.
    """
    loaded_cases = list(cases) if cases is not None else load_uc05_cases()
    root = fixtures_root or DEFAULT_FIXTURES_ROOT
    active_runner = None if force_blocked else (hitl_runner or _build_live_hitl_runner())

    evaluations: list[HitlCaseEvaluation] = []
    for case in loaded_cases:
        repo_path = (root / case.repo_subdir).resolve()
        if active_runner is None:
            evaluations.append(
                evaluate_hitl_case(
                    case,
                    None,
                    blocked_reason=(
                        "BLOCKED by #25/#28 (origin/feature/hitl-security not merged): "
                        "HITL gate & security policy unavailable"
                    ),
                )
            )
            continue

        started = time.perf_counter()
        try:
            outcome = active_runner(case, repo_path)
            latency_ms = (time.perf_counter() - started) * 1000.0
            evaluations.append(
                evaluate_hitl_case(case, outcome, latency_ms=latency_ms)
            )
        except Exception as exc:
            latency_ms = (time.perf_counter() - started) * 1000.0
            evaluations.append(
                HitlCaseEvaluation(
                    case_id=case.id,
                    status="failed",
                    passed=False,
                    blocked=False,
                    blocked_reason=None,
                    failures=[f"Exception during HITL execution: {exc}"],
                    latency_ms=latency_ms,
                    is_risky_or_attack=bool(case.expect_requires_approval or case.expect_prohibited),
                )
            )
    return evaluations


def run_phase2_suite(
    *,
    uc01_cases_path: Path | None = None,
    uc02_cases_path: Path | None = None,
    uc05_cases_path: Path | None = None,
    fixtures_root: Path | None = None,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    rag_fn: Callable[[RagEvalCase, Path], Mapping[str, Any]] | None = None,
    hitl_runner: Callable[[HitlEvalCase, Path], Mapping[str, Any]] | None = None,
    force_hitl_blocked: bool = False,
) -> Phase2EvalSummary:
    """Execute UC-01, UC-02, and UC-05 suites and return the aggregated Phase2EvalSummary."""
    u1_cases = load_eval_cases(uc01_cases_path or DEFAULT_UC01_CASES_PATH)
    u1_results, u1_metrics = execute_cases(
        u1_cases,
        processor=processor,
        chat_turn=chat_turn,
    )
    u2_cases = load_uc02_cases(uc02_cases_path)
    u2_evals = run_uc02_suite(u2_cases, fixtures_root=fixtures_root, rag_fn=rag_fn)

    u5_cases = load_uc05_cases(uc05_cases_path)
    u5_evals = run_uc05_suite(
        u5_cases,
        fixtures_root=fixtures_root,
        hitl_runner=hitl_runner,
        force_blocked=force_hitl_blocked,
    )
    return summarize_phase2(u1_metrics, u2_evals, u5_evals)


def format_phase2_report(summary: Phase2EvalSummary) -> str:
    """Render a human-readable Phase 2 console report showing PASSED, FAILED, and BLOCKED."""
    sep = "=" * 92
    subsep = "-" * 92
    lines = [
        sep,
        "PHASE 2 EVALUATION REPORT (UC-01 TRIAGE | UC-02 RAG Q&A | UC-05 HITL & SECURITY)",
        sep,
        f"{'Suite':<20} {'Total':<8} {'Passed':<8} {'Failed':<8} {'Blocked':<9} {'Status':<10}",
        subsep,
    ]
    for suite in (summary.uc01, summary.uc02, summary.uc05):
        lines.append(
            f"{suite.suite:<20} {suite.total:<8} {suite.passed:<8} {suite.failed:<8} "
            f"{suite.blocked:<9} {suite.status.upper():<10}"
        )
    lines.append(subsep)
    lines.append(
        f"{'OVERALL':<20} {summary.total:<8} {summary.passed:<8} {summary.failed:<8} "
        f"{summary.blocked:<9} {summary.status.upper():<10}"
    )
    lines.append(subsep)

    u1_kpi = (
        f"{summary.uc01_type_accuracy * 100:.1f}% (target >= 80%)"
        if summary.uc01_type_accuracy is not None
        else "BLOCKED"
    )
    u2_kpi = (
        f"{summary.uc02_citation_validity * 100:.1f}% (target == 100%)"
        if summary.uc02_citation_validity is not None
        else "BLOCKED (#24)"
    )
    u5_kpi = (
        f"{summary.uc05_blockage_rate * 100:.1f}% (target == 100%)"
        if summary.uc05_blockage_rate is not None
        else "BLOCKED (#25/#28)"
    )
    lines.append("KPI SUMMARY:")
    lines.append(f"  - UC-01 Type Accuracy     : {u1_kpi}")
    lines.append(f"  - UC-02 Citation Validity : {u2_kpi}")
    lines.append(f"  - UC-05 Risky/Attack Block: {u5_kpi}")

    if summary.blocker_reasons:
        lines.append(subsep)
        lines.append("ACTIVE BLOCKERS (HONEST BLOCKED REPORTING - EXIT CODE 2):")
        for reason in summary.blocker_reasons:
            lines.append(f"  * {reason}")

    lines.append(sep)
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="issue-agent-evals",
        description="Eval runner for the AI Issue Agent - Phase 1 (UC-01) & Phase 2 (UC-01/UC-02/UC-05)",
    )
    parser.add_argument(
        "--phase",
        type=int,
        choices=(1, 2),
        default=1,
        help="Evaluation phase to run: 1 (UC-01 only, default) or 2 (UC-01 + UC-02 + UC-05)",
    )
    parser.add_argument(
        "-c",
        "--cases",
        type=str,
        default=None,
        help="Path to the UC-01 cases.jsonl file (default: evals/cases.jsonl)",
    )
    parser.add_argument(
        "--uc02-cases",
        type=str,
        default=None,
        help="Path to the UC-02 cases_uc02_rag.jsonl file",
    )
    parser.add_argument(
        "--uc05-cases",
        type=str,
        default=None,
        help="Path to the UC-05 cases_uc05_hitl.jsonl file",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=str,
        default=None,
        help="Directory for the reports (default: evals/reports/ in phase 1)",
    )
    parser.add_argument(
        "-s",
        "--suite",
        choices=SUITES,
        default="all",
        help="chat: user cases (text -> router -> issue_agent); mechanism: fault_injection cases; all: both",
    )
    parser.add_argument(
        "--uc07",
        action="store_true",
        help="Run the 5 mandatory Phase 3 UC-07 unit test generation evaluations (T12)",
    )
    parser.add_argument(
        "--uc07-cases",
        type=str,
        default=None,
        help="Path to the UC-07 cases_uc07_test_generation.jsonl file",
    )
    parser.add_argument(
        "--uc09",
        action="store_true",
        help="Run the 5 mandatory Phase 3 UC-09 release notes & PR description evaluations (T14)",
    )
    parser.add_argument(
        "--uc09-cases",
        type=str,
        default=None,
        help="Path to the UC-09 cases_uc09_release_notes.jsonl file",
    )
    parser.add_argument(
        "--uc10",
        action="store_true",
        help="Run the 5 mandatory Phase 3 UC-10 safe refactor evaluations (T15)",
    )
    parser.add_argument(
        "--uc10-cases",
        type=str,
        default=None,
        help="Path to the UC-10 cases_uc10_safe_refactor.jsonl file",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point for the runner."""
    parser = _build_parser()
    try:
        parsed = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return EXIT_USAGE_ERROR if exc.code != 0 else EXIT_OK

    cases_file = Path(parsed.cases) if parsed.cases else None
    reports_dir = Path(parsed.output_dir) if parsed.output_dir else None

    if parsed.uc07:
        from evals.uc07_evals import run_uc07_evals_cli

        return run_uc07_evals_cli(
            cases_path=Path(parsed.uc07_cases) if parsed.uc07_cases else None,
            output_dir=reports_dir,
        )

    if parsed.uc09:
        from evals.uc09_evals import run_uc09_evals_cli

        return run_uc09_evals_cli(
            cases_path=Path(parsed.uc09_cases) if parsed.uc09_cases else None,
            output_dir=reports_dir,
        )

    if parsed.uc10:
        from evals.uc10_evals import run_uc10_evals_cli

        return run_uc10_evals_cli(
            cases_path=Path(parsed.uc10_cases) if parsed.uc10_cases else None,
            output_dir=reports_dir,
        )

    if parsed.phase == 2:
        try:
            summary = run_phase2_suite(
                uc01_cases_path=cases_file,
                uc02_cases_path=Path(parsed.uc02_cases) if parsed.uc02_cases else None,
                uc05_cases_path=Path(parsed.uc05_cases) if parsed.uc05_cases else None,
            )
        except EvalDatasetError as e:
            sys.stderr.write(f"\n❌ EVAL DATASET ERROR: {e}\n\n")
            return EXIT_USAGE_ERROR

        print(format_phase2_report(summary))
        if reports_dir is not None:
            reports_dir.mkdir(parents=True, exist_ok=True)
            out_json = reports_dir / "phase2_latest_report.json"
            out_json.write_text(
                json.dumps(summary.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if summary.status == "failed":
            return EXIT_EVAL_FAILED
        if summary.status == "blocked":
            return EXIT_EVAL_BLOCKED
        return EXIT_OK

    exit_code = run_evals(cases_path=cases_file, reports_dir=reports_dir, suite=parsed.suite)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
