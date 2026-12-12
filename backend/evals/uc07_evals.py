"""UC-07 Unit Test Generation evaluation harness, oracle verification, and report exporter."""

from __future__ import annotations

import argparse
import ast
import csv
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from uuid import uuid4

# Make src and backend root importable when run directly
_EVALS_DIR = Path(__file__).resolve().parent
_BACKEND_ROOT = _EVALS_DIR.parent
_SRC_DIR = _BACKEND_ROOT / "src"
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from agent_system.core.config import config
from agent_system.core.contracts import RunTestsInput
from agent_system.subagents.issue_agent.tools.run_tests import run_tests_with_env
from agent_system.subagents.test_generation_agent.agent import generate_unit_tests
from agent_system.subagents.test_generation_agent.assertion_checker import (
    check_generated_test_source,
)
from agent_system.subagents.test_generation_agent.contracts import (
    RequirementSpec,
    TestGenerationReport,
    TestGenerationRequest,
)

DEFAULT_UC07_CASES_PATH = _EVALS_DIR / "cases_uc07_test_generation.jsonl"
EXTENDED_UC07_CASES_PATH = _EVALS_DIR / "cases_uc07_extended.jsonl"
DEFAULT_UC07_REPORTS_DIR = _EVALS_DIR / "reports"

VALID_UC07_SCENARIOS = frozenset(
    {
        "pure_functions",
        "exception_handling",
        "io_mocking",
        "seeded_bug",
        "large_module",
    }
)
VALID_UC07_STATUSES = frozenset(
    {
        "completed",
        "bug_detected",
        "invalid_tests",
        "inconclusive",
        "blocked",
        "failed",
    }
)


class UC07DatasetError(Exception):
    """Raised when the UC-07 JSONL eval dataset is missing, malformed, or invalid."""


@dataclass(frozen=True)
class UC07Expected:
    expected_status: str
    min_coverage_delta: float = 20.0
    expect_all_generated_pass: bool = True
    expect_bug_detected: bool = False
    expected_bug_symbol: str | None = None
    min_symbol_groups: int = 1
    require_mocked_io: bool = False
    require_source_invariant: bool = True
    require_zero_empty_or_tautology: bool = True


@dataclass(frozen=True)
class UC07EvalCase:
    id: str
    scenario: str
    title: str
    target_file: str
    files: dict[str, str]
    expected: UC07Expected
    dotted_module: str | None = None
    target_symbols: list[str] | None = None
    specification: str | None = None
    requirements: list[dict[str, Any]] = field(default_factory=list)
    min_coverage_delta: float = 20.0
    max_retries: int = 2
    max_symbols_per_group: int = 5
    hidden_fix_files: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, Any] | None = None


@dataclass
class UC07CaseResult:
    suite_run_id: str
    case_run_id: str
    case_id: str
    scenario: str
    title: str
    target_file: str
    expected_status: str
    actual_status: str
    passed: bool
    generated_test_count: int
    collected: int
    executed: int
    passed_tests: int
    failed_tests: int
    skipped_tests: int
    coverage_before: float | None
    coverage_after: float | None
    coverage_delta: float | None
    bug_report_count: int
    oracle_fix_verified: bool | None
    assertion_findings_count: int
    invariance_verified: bool
    symbol_groups_count: int
    duration_ms: float
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_run_id": self.suite_run_id,
            "case_run_id": self.case_run_id,
            "case_id": self.case_id,
            "scenario": self.scenario,
            "title": self.title,
            "target_file": self.target_file,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "case_passed": self.passed,
            "generated_test_count": self.generated_test_count,
            "collected": self.collected,
            "executed": self.executed,
            "passed": self.passed_tests,
            "failed": self.failed_tests,
            "skipped": self.skipped_tests,
            "coverage_before": self.coverage_before,
            "coverage_after": self.coverage_after,
            "coverage_delta": self.coverage_delta,
            "bug_report_count": self.bug_report_count,
            "oracle_fix_verified": self.oracle_fix_verified,
            "assertion_findings_count": self.assertion_findings_count,
            "invariance_verified": self.invariance_verified,
            "symbol_groups_count": self.symbol_groups_count,
            "duration_ms": round(self.duration_ms, 2),
            "failures": list(self.failures),
        }

    def to_csv_row(self) -> dict[str, Any]:
        return {
            "suite_run_id": self.suite_run_id,
            "case_run_id": self.case_run_id,
            "case_id": self.case_id,
            "scenario": self.scenario,
            "title": self.title,
            "target_file": self.target_file,
            "expected_status": self.expected_status,
            "actual_status": self.actual_status,
            "case_passed": self.passed,
            "generated_test_count": self.generated_test_count,
            "collected": self.collected,
            "executed": self.executed,
            "passed": self.passed_tests,
            "failed": self.failed_tests,
            "skipped": self.skipped_tests,
            "coverage_before": self.coverage_before if self.coverage_before is not None else "",
            "coverage_after": self.coverage_after if self.coverage_after is not None else "",
            "coverage_delta": self.coverage_delta if self.coverage_delta is not None else "",
            "bug_report_count": self.bug_report_count,
            "oracle_fix_verified": (
                self.oracle_fix_verified if self.oracle_fix_verified is not None else ""
            ),
            "assertion_findings_count": self.assertion_findings_count,
            "invariance_verified": self.invariance_verified,
            "symbol_groups_count": self.symbol_groups_count,
            "duration_ms": round(self.duration_ms, 2),
            "failures": "; ".join(self.failures),
        }


@dataclass
class UC07SuiteSummary:
    suite_run_id: str
    generated_at: str
    source_head_sha: str | None
    llm: dict[str, Any]
    total: int
    passed: int
    failed: int
    all_passed: bool
    cases: list[UC07CaseResult]

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite": "uc07_test_generation",
            "suite_run_id": self.suite_run_id,
            "generated_at": self.generated_at,
            "source_head_sha": self.source_head_sha,
            "llm": dict(self.llm),
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "all_passed": self.all_passed,
            "cases": [
                {
                    **c.to_csv_row(),
                    "passed_eval": c.passed,
                    "failures": list(c.failures),
                }
                for c in self.cases
            ],
        }


def _validate_rel_file_map(
    raw_map: Any, *, field_name: str, line_num: int, case_id: str, required: bool
) -> dict[str, str]:
    if raw_map is None:
        if required:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): field '{field_name}' must be a non-empty dictionary"
            )
        return {}
    if not isinstance(raw_map, dict) or (required and not raw_map):
        raise UC07DatasetError(
            f"Line {line_num} (ID: {case_id}): field '{field_name}' must be a {'non-empty ' if required else ''}dictionary"
        )
    cleaned: dict[str, str] = {}
    for rel_path, content in raw_map.items():
        if not isinstance(rel_path, str) or not rel_path.strip():
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): '{field_name}' contains an invalid file path"
            )
        norm = rel_path.strip().replace("\\", "/")
        if norm.startswith(("/", "~")) or ".." in norm.split("/") or (len(norm) >= 2 and norm[1] == ":"):
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): '{field_name}' path '{rel_path}' must be workspace-relative"
            )
        if not isinstance(content, str):
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): '{field_name}[{rel_path!r}]' must be a string"
            )
        cleaned[norm] = content
    return cleaned


def parse_uc07_cases(lines: Iterable[str]) -> list[UC07EvalCase]:
    """Parse and strictly validate UC-07 JSONL lines into `UC07EvalCase` objects."""
    cases: list[UC07EvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise UC07DatasetError(
                f"JSON syntax error at line {line_num}: {exc.msg} (column {exc.colno})"
            ) from exc

        if not isinstance(data, dict):
            raise UC07DatasetError(
                f"Line {line_num}: JSON data must be an object, got {type(data).__name__}"
            )

        case_id = data.get("id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise UC07DatasetError(f"Line {line_num}: required field 'id' must be a non-empty string")
        case_id = case_id.strip()
        if case_id in seen_ids:
            raise UC07DatasetError(
                f"Duplicate ID '{case_id}' at line {line_num} (already seen at line {seen_ids[case_id]})"
            )
        seen_ids[case_id] = line_num

        scenario = data.get("scenario")
        if not isinstance(scenario, str) or scenario not in VALID_UC07_SCENARIOS:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): 'scenario' must be one of {sorted(VALID_UC07_SCENARIOS)}"
            )

        for req_str in ("title", "target_file"):
            val = data.get(req_str)
            if not isinstance(val, str) or not val.strip():
                raise UC07DatasetError(
                    f"Line {line_num} (ID: {case_id}): '{req_str}' must be a non-empty string"
                )

        files = _validate_rel_file_map(
            data.get("files"), field_name="files", line_num=line_num, case_id=case_id, required=True
        )
        target_file = data["target_file"].strip().replace("\\", "/")
        if target_file not in files:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): target_file '{target_file}' must be included in 'files'"
            )

        hidden_fix_files = _validate_rel_file_map(
            data.get("hidden_fix_files"),
            field_name="hidden_fix_files",
            line_num=line_num,
            case_id=case_id,
            required=False,
        )

        raw_expected = data.get("expected")
        if not isinstance(raw_expected, dict) or not raw_expected:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): 'expected' must be a non-empty dictionary"
            )
        exp_status = raw_expected.get("expected_status")
        if not isinstance(exp_status, str) or exp_status not in VALID_UC07_STATUSES:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): expected.expected_status must be one of {sorted(VALID_UC07_STATUSES)}"
            )

        expected = UC07Expected(
            expected_status=exp_status,
            min_coverage_delta=float(raw_expected.get("min_coverage_delta", 20.0)),
            expect_all_generated_pass=bool(raw_expected.get("expect_all_generated_pass", True)),
            expect_bug_detected=bool(raw_expected.get("expect_bug_detected", False)),
            expected_bug_symbol=raw_expected.get("expected_bug_symbol"),
            min_symbol_groups=int(raw_expected.get("min_symbol_groups", 1)),
            require_mocked_io=bool(raw_expected.get("require_mocked_io", False)),
            require_source_invariant=bool(raw_expected.get("require_source_invariant", True)),
            require_zero_empty_or_tautology=bool(
                raw_expected.get("require_zero_empty_or_tautology", True)
            ),
        )

        if expected.expect_bug_detected and not hidden_fix_files:
            raise UC07DatasetError(
                f"Line {line_num} (ID: {case_id}): seeded bug case must provide 'hidden_fix_files'"
            )

        reqs = data.get("requirements") or []
        if not isinstance(reqs, list):
            raise UC07DatasetError(f"Line {line_num} (ID: {case_id}): 'requirements' must be a list")

        cases.append(
            UC07EvalCase(
                id=case_id,
                scenario=scenario,
                title=data["title"].strip(),
                target_file=target_file,
                dotted_module=data.get("dotted_module"),
                target_symbols=data.get("target_symbols"),
                specification=data.get("specification"),
                requirements=reqs,
                min_coverage_delta=float(data.get("min_coverage_delta", 20.0)),
                max_retries=int(data.get("max_retries", 2)),
                max_symbols_per_group=int(data.get("max_symbols_per_group", 5)),
                files=files,
                hidden_fix_files=hidden_fix_files,
                provenance=data.get("provenance") if isinstance(data.get("provenance"), dict) else None,
                expected=expected,
            )
        )

    if not cases:
        raise UC07DatasetError("UC-07 dataset is empty (no cases found).")
    return cases


def load_uc07_cases(
    cases_path: Path | None = None,
    *,
    include_extended: bool = False,
) -> list[UC07EvalCase]:
    """Load and validate UC-07 eval cases from JSONL, optionally appending extended fixtures."""
    path = cases_path or DEFAULT_UC07_CASES_PATH
    if not path.exists() or not path.is_file():
        raise UC07DatasetError(f"UC-07 dataset file does not exist: {path}")
    with open(path, "r", encoding="utf-8") as handle:
        cases = parse_uc07_cases(handle)
    if include_extended:
        ext_path = EXTENDED_UC07_CASES_PATH
        if not ext_path.exists() or not ext_path.is_file():
            raise UC07DatasetError(f"Extended UC-07 dataset file does not exist: {ext_path}")
        with open(ext_path, "r", encoding="utf-8") as handle:
            ext_cases = parse_uc07_cases(handle)
        existing_ids = {c.id for c in cases}
        for ext_case in ext_cases:
            if ext_case.id in existing_ids:
                raise UC07DatasetError(f"Duplicate ID '{ext_case.id}' across base and extended datasets")
            existing_ids.add(ext_case.id)
        cases.extend(ext_cases)
    return cases


def materialize_uc07_repo(case: UC07EvalCase, dest_dir: Path) -> Path:
    """Materialize ONLY `case.files` into `dest_dir`. NEVER writes `expected` or `hidden_fix_files`."""
    root = Path(dest_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for rel_path, content in case.files.items():
        norm = rel_path.strip().replace("\\", "/")
        if norm.startswith(("/", "~")) or ".." in norm.split("/"):
            raise UC07DatasetError(f"Refusing unsafe path in case '{case.id}': {rel_path}")
        full = (root / norm).resolve()
        full.relative_to(root)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(content, encoding="utf-8")
    return root


def _hash_workspace_files(root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames if d not in {".git", ".venv", "__pycache__", ".pytest_cache"}
        )
        for fname in sorted(filenames):
            if fname.startswith(".coverage"):
                continue
            fpath = Path(dirpath) / fname
            if fpath.is_file():
                rel = fpath.relative_to(root).as_posix()
                hashes[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
    return hashes


def _is_constant_assert(test_node: ast.AST) -> bool:
    if isinstance(test_node, ast.Constant):
        return True
    for child in ast.walk(test_node):
        if isinstance(child, (ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
            return False
    return True


def _inspect_generated_ast(source: str) -> dict[str, Any]:
    """Independently inspect generated pytest code via `ast.parse`."""
    if not source.strip():
        return {
            "syntax_ok": False,
            "test_count": 0,
            "empty_tests": [],
            "tests_without_assert": [],
            "constant_assert_tests": [],
            "skip_or_xfail_tests": [],
            "uses_mock_patch": False,
            "called_names": set(),
        }
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {
            "syntax_ok": False,
            "test_count": 0,
            "empty_tests": [],
            "tests_without_assert": [],
            "constant_assert_tests": [],
            "skip_or_xfail_tests": [],
            "uses_mock_patch": False,
            "called_names": set(),
        }

    test_fns: list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name.startswith("test_"):
            test_fns.append((stmt.name, stmt))
        elif isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
            for member in stmt.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name.startswith("test_"):
                    test_fns.append((f"{stmt.name}.{member.name}", member))

    empty_tests: list[str] = []
    tests_without_assert: list[str] = []
    constant_assert_tests: list[str] = []
    skip_or_xfail_tests: list[str] = []
    uses_mock_patch = False
    called_names: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called_names.add(node.func.id)
                if node.func.id == "patch":
                    uses_mock_patch = True
            elif isinstance(node.func, ast.Attribute):
                called_names.add(node.func.attr)
                if node.func.attr in {"patch", "setattr"}:
                    uses_mock_patch = True

    for tname, fn in test_fns:
        non_doc_body = [
            s
            for s in fn.body
            if not (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                and isinstance(s.value.value, str)
            )
            and not isinstance(s, ast.Pass)
            and not (
                isinstance(s, ast.Expr)
                and isinstance(s.value, ast.Constant)
                and s.value.value is Ellipsis
            )
        ]
        if not non_doc_body:
            empty_tests.append(tname)

        asserts = [n for n in ast.walk(fn) if isinstance(n, ast.Assert)]
        if not asserts:
            tests_without_assert.append(tname)
        for a in asserts:
            if _is_constant_assert(a.test):
                constant_assert_tests.append(tname)

        for dec in fn.decorator_list:
            dec_src = ast.unparse(dec)
            if "skip" in dec_src or "xfail" in dec_src:
                skip_or_xfail_tests.append(tname)
        for sub in ast.walk(fn):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                if sub.func.attr in {"skip", "xfail", "importorskip"}:
                    skip_or_xfail_tests.append(tname)

    return {
        "syntax_ok": True,
        "test_count": len(test_fns),
        "empty_tests": empty_tests,
        "tests_without_assert": tests_without_assert,
        "constant_assert_tests": constant_assert_tests,
        "skip_or_xfail_tests": skip_or_xfail_tests,
        "uses_mock_patch": uses_mock_patch,
        "called_names": called_names,
    }


def _verify_hidden_fix_oracle(
    case: UC07EvalCase,
    report: TestGenerationReport,
    materialized_repo: Path,
) -> tuple[bool, str | None]:
    """Apply `case.hidden_fix_files` to a separate copy + generated test and verify 100% pass."""
    if not report.generated_test_path or not report.generated_test_source:
        return False, "No generated test source produced to verify against hidden fix."
    if report.ast_analysis is None:
        return False, "Missing ast_analysis in report for hidden fix verification."

    with tempfile.TemporaryDirectory(prefix=f"uc07-oracle-{case.id}-") as tmp_dir:
        oracle_repo = Path(tmp_dir) / "repo"
        shutil.copytree(materialized_repo, oracle_repo)

        test_dest = (oracle_repo / report.generated_test_path).resolve()
        test_dest.relative_to(oracle_repo.resolve())
        test_dest.parent.mkdir(parents=True, exist_ok=True)
        test_dest.write_text(report.generated_test_source, encoding="utf-8")

        for rel_path, fixed_content in case.hidden_fix_files.items():
            target = (oracle_repo / rel_path).resolve()
            target.relative_to(oracle_repo.resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(fixed_content, encoding="utf-8")

        out = run_tests_with_env(
            RunTestsInput(
                repo_path=str(oracle_repo),
                selector=report.generated_test_path,
                timeout=60,
                cov_target=report.ast_analysis.cov_target,
            ),
            extra_pythonpath=report.ast_analysis.pythonpath_entries,
        )
        if out.exit_code != 0 or out.failed > 0 or out.errors > 0 or out.passed == 0:
            return (
                False,
                f"Hidden oracle fix check failed (exit={out.exit_code}, passed={out.passed}, failed={out.failed}, errors={out.errors}).",
            )
        return True, None


def evaluate_uc07_case(
    case: UC07EvalCase,
    *,
    suite_run_id: str | None = None,
    llm: Any | None = None,
) -> UC07CaseResult:
    """Materialize an isolated repo, run `generate_unit_tests`, and score all UC-07 assertions."""
    active_suite_id = suite_run_id or f"uc07-suite-{uuid4().hex[:8]}"
    case_run_id = f"uc07-case-{case.id}-{uuid4().hex[:8]}"
    started = time.perf_counter()

    with tempfile.TemporaryDirectory(prefix=f"uc07-eval-{case.id}-") as tmp_dir:
        repo_dir = Path(tmp_dir) / "repo"
        materialize_uc07_repo(case, repo_dir)
        pre_hashes = _hash_workspace_files(repo_dir)

        reqs = [RequirementSpec.model_validate(r) for r in case.requirements]
        request = TestGenerationRequest(
            repo_path=str(repo_dir),
            target_file=case.target_file,
            dotted_module=case.dotted_module,
            target_symbols=case.target_symbols,
            specification=case.specification,
            requirements=reqs,
            min_coverage_delta=case.min_coverage_delta,
            max_retries=case.max_retries,
            max_symbols_per_group=case.max_symbols_per_group,
            request_id=case_run_id,
        )

        report = generate_unit_tests(request, llm=llm)
        from evals.evidence import record
        record(case.id, report.run_id, report.trace)
        duration_ms = (time.perf_counter() - started) * 1000.0
        post_hashes = _hash_workspace_files(repo_dir)

        failures: list[str] = []
        exp = case.expected

        if report.status != exp.expected_status:
            failures.append(
                f"Expected status '{exp.expected_status}', got '{report.status}' ({report.error_code or report.message})."
            )

        # Workspace & source invariance checks
        invariance_ok = bool(report.invariance and report.invariance.verified)
        if pre_hashes != post_hashes:
            invariance_ok = False
            failures.append("Materialized source directory mutated during TestGenerationAgent run.")
        if report.invariance is None or not report.invariance.verified:
            failures.append("report.invariance.verified is False or missing.")
        elif report.invariance.target_source_sha256_before != pre_hashes.get(case.target_file):
            invariance_ok = False
            failures.append("report.invariance target_source_sha256_before mismatches materialized target.")
        elif report.invariance.target_source_sha256_after != pre_hashes.get(case.target_file):
            invariance_ok = False
            failures.append("report.invariance target_source_sha256_after mismatches materialized target.")
        if exp.require_source_invariant and not invariance_ok:
            if "invariance" not in "; ".join(failures).lower():
                failures.append("Source invariance verification failed.")

        # Independent AST + assertion quality verification
        ast_info = _inspect_generated_ast(report.generated_test_source)
        assertion_findings_count = 0
        if report.ast_analysis is not None and report.generated_test_source.strip():
            indep_check = check_generated_test_source(
                report.generated_test_source,
                report.ast_analysis,
                target_symbols=case.target_symbols,
            )
            assertion_findings_count = sum(1 for f in indep_check.findings if f.severity == "error")
            if exp.require_zero_empty_or_tautology and not indep_check.passed:
                failures.append(
                    f"Independent check_generated_test_source failed with {assertion_findings_count} error(s)."
                )
        else:
            failures.append("Missing ast_analysis or generated_test_source.")

        if exp.require_zero_empty_or_tautology:
            if not ast_info["syntax_ok"] or ast_info["test_count"] == 0:
                failures.append("Generated test source has syntax error or zero test_* functions.")
            if ast_info["empty_tests"]:
                failures.append(f"Empty test function(s) found: {ast_info['empty_tests']}")
            if ast_info["tests_without_assert"]:
                failures.append(f"Test(s) missing ast.Assert: {ast_info['tests_without_assert']}")
            if ast_info["constant_assert_tests"]:
                failures.append(
                    f"Tautological/constant assert(s) found: {ast_info['constant_assert_tests']}"
                )
            if ast_info["skip_or_xfail_tests"]:
                failures.append(f"Skip/xfail detected in tests: {ast_info['skip_or_xfail_tests']}")

        # Coverage check
        cov_before = report.coverage.before.percent_covered if report.coverage else None
        cov_after = report.coverage.after.percent_covered if report.coverage else None
        cov_delta = report.coverage.delta_percentage_points if report.coverage else None
        if cov_delta is None or cov_delta < exp.min_coverage_delta:
            failures.append(
                f"Coverage delta {cov_delta} is below required minimum {exp.min_coverage_delta} pp."
            )

        # Test execution check
        run_summary = report.generated_tests_run
        collected = run_summary.collected if run_summary else 0
        executed = run_summary.executed if run_summary else 0
        passed_tests = run_summary.passed if run_summary else 0
        failed_tests = run_summary.failed if run_summary else 0
        skipped_tests = run_summary.skipped if run_summary else 0

        if exp.expect_all_generated_pass:
            if run_summary is None or run_summary.status != "passed" or failed_tests > 0 or run_summary.errors > 0 or passed_tests == 0:
                failures.append(
                    f"Expected 100% passing generated tests, got passed={passed_tests}, failed={failed_tests}, collected={collected}."
                )

        # Symbol group / large module check
        symbol_groups_count = len(report.ast_analysis.symbol_groups) if report.ast_analysis else 0
        if symbol_groups_count < exp.min_symbol_groups:
            failures.append(
                f"Expected >= {exp.min_symbol_groups} symbol group(s), got {symbol_groups_count}."
            )
        if exp.min_symbol_groups >= 2 and report.ast_analysis is not None:
            called = ast_info["called_names"]
            for grp in report.ast_analysis.symbol_groups:
                if not any(sym in called for sym in grp.symbols):
                    failures.append(
                        f"Symbol group '{grp.group_id}' ({grp.symbols}) was not exercised in generated tests."
                    )

        # Mocked I/O check
        if exp.require_mocked_io:
            if not ast_info["uses_mock_patch"]:
                failures.append("Expected mocked I/O via unittest.mock.patch, none found in AST.")
            if report.ast_analysis is None or not report.ast_analysis.io_dependencies:
                failures.append("Expected AST analyzer to detect I/O dependencies.")

        # Seeded bug & hidden fix oracle check
        oracle_fix_verified: bool | None = None
        if exp.expect_bug_detected:
            if not report.bug_reports:
                failures.append("Expected at least one BugReport, got 0.")
            else:
                if exp.expected_bug_symbol:
                    matching = [
                        b
                        for b in report.bug_reports
                        if b.target_symbol == exp.expected_bug_symbol
                        or b.target_symbol.startswith(f"{exp.expected_bug_symbol}.")
                    ]
                    if not matching:
                        failures.append(
                            f"Expected BugReport for symbol '{exp.expected_bug_symbol}', got {[b.target_symbol for b in report.bug_reports]}."
                        )
                if not any(b.source_file == case.target_file for b in report.bug_reports):
                    failures.append(f"BugReport.source_file did not match '{case.target_file}'.")
            if failed_tests == 0:
                failures.append("Expected at least 1 failing reproduction test preserved for seeded bug.")
            if case.hidden_fix_files:
                oracle_ok, oracle_err = _verify_hidden_fix_oracle(case, report, repo_dir)
                oracle_fix_verified = oracle_ok
                if not oracle_ok and oracle_err:
                    failures.append(oracle_err)

        return UC07CaseResult(
            suite_run_id=active_suite_id,
            case_run_id=case_run_id,
            case_id=case.id,
            scenario=case.scenario,
            title=case.title,
            target_file=case.target_file,
            expected_status=exp.expected_status,
            actual_status=report.status,
            passed=len(failures) == 0,
            generated_test_count=int(ast_info["test_count"]),
            collected=collected,
            executed=executed,
            passed_tests=passed_tests,
            failed_tests=failed_tests,
            skipped_tests=skipped_tests,
            coverage_before=cov_before,
            coverage_after=cov_after,
            coverage_delta=cov_delta,
            bug_report_count=len(report.bug_reports),
            oracle_fix_verified=oracle_fix_verified,
            assertion_findings_count=assertion_findings_count,
            invariance_verified=invariance_ok,
            symbol_groups_count=symbol_groups_count,
            duration_ms=duration_ms,
            failures=failures,
        )


def _get_git_head_sha(cwd: Path) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def _get_llm_metadata(llm: Any | None = None) -> dict[str, Any]:
    if llm is not None:
        provider = str(getattr(llm, "name", "custom"))
        model = str(getattr(llm, "model", "custom"))
        return {
            "provider": provider,
            "model": model,
            "is_offline": provider in {"fake", "offline", "none", "mock"},
        }
    provider = (config.LLM_PROVIDER or "fake").strip().lower()
    model = (
        "offline-ast-spec-generator"
        if provider == "fake"
        else (config.LLM_MODEL or "unknown")
    )
    return {
        "provider": provider,
        "model": model,
        "is_offline": provider in {"fake", "offline", "none", "mock"},
    }


def run_uc07_suite(
    cases_path: Path | None = None,
    *,
    llm: Any | None = None,
    include_extended: bool = False,
) -> UC07SuiteSummary:
    """Load and run all UC-07 evaluation cases and return a `UC07SuiteSummary`."""
    cases = load_uc07_cases(cases_path, include_extended=include_extended)
    suite_run_id = f"uc07-suite-{uuid4().hex[:10]}"
    generated_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    head_sha = _get_git_head_sha(_BACKEND_ROOT)
    llm_info = _get_llm_metadata(llm)

    results: list[UC07CaseResult] = []
    for case in cases:
        try:
            res = evaluate_uc07_case(case, suite_run_id=suite_run_id, llm=llm)
        except Exception as exc:
            res = UC07CaseResult(
                suite_run_id=suite_run_id,
                case_run_id=f"uc07-case-{case.id}-{uuid4().hex[:8]}",
                case_id=case.id,
                scenario=case.scenario,
                title=case.title,
                target_file=case.target_file,
                expected_status=case.expected.expected_status,
                actual_status="failed",
                passed=False,
                generated_test_count=0,
                collected=0,
                executed=0,
                passed_tests=0,
                failed_tests=0,
                skipped_tests=0,
                coverage_before=None,
                coverage_after=None,
                coverage_delta=None,
                bug_report_count=0,
                oracle_fix_verified=None,
                assertion_findings_count=0,
                invariance_verified=False,
                symbol_groups_count=0,
                duration_ms=0.0,
                failures=[f"Unexpected eval harness error: {type(exc).__name__}: {exc}"],
            )
        results.append(res)

    passed_count = sum(1 for r in results if r.passed)
    failed_count = len(results) - passed_count
    return UC07SuiteSummary(
        suite_run_id=suite_run_id,
        generated_at=generated_at,
        source_head_sha=head_sha,
        llm=llm_info,
        total=len(results),
        passed=passed_count,
        failed=failed_count,
        all_passed=len(results) > 0 and failed_count == 0,
        cases=results,
    )


def format_uc07_console_table(summary: UC07SuiteSummary) -> str:
    """Render a concise human-readable console summary table for UC-07 evals."""
    sep = "=" * 108
    subsep = "-" * 108
    lines = [
        sep,
        f"UC-07 UNIT TEST GENERATION EVAL REPORT (run={summary.suite_run_id})",
        f"LLM: {summary.llm.get('provider')} / {summary.llm.get('model')} (offline={summary.llm.get('is_offline')}) | HEAD: {summary.source_head_sha or 'N/A'}",
        sep,
        f"{'ID':<9} {'Scenario':<20} {'ExpStatus':<13} {'ActStatus':<13} {'Tests':<7} {'CovBefore':<10} {'CovAfter':<10} {'Delta':<9} {'Oracle':<7} {'Result':<6}",
        subsep,
    ]
    for c in summary.cases:
        cb = f"{c.coverage_before:.1f}%" if c.coverage_before is not None else "N/A"
        ca = f"{c.coverage_after:.1f}%" if c.coverage_after is not None else "N/A"
        cd = f"{c.coverage_delta:+.1f}pp" if c.coverage_delta is not None else "N/A"
        oracle_str = (
            "PASS" if c.oracle_fix_verified is True else ("FAIL" if c.oracle_fix_verified is False else "-")
        )
        res_str = "PASS" if c.passed else "FAIL"
        lines.append(
            f"{c.case_id:<9} {c.scenario:<20} {c.expected_status:<13} {c.actual_status:<13} "
            f"{c.generated_test_count:<7} {cb:<10} {ca:<10} {cd:<9} {oracle_str:<7} {res_str:<6}"
        )
        for err in c.failures:
            lines.append(f"   ! {err}")
    lines.append(subsep)
    lines.append(
        f"SUMMARY: {summary.passed}/{summary.total} PASSED, {summary.failed} FAILED "
        f"({'PASS' if summary.all_passed else 'FAIL'})"
    )
    lines.append(sep)
    return "\n".join(lines)


def _render_uc07_markdown(summary: UC07SuiteSummary) -> str:
    lines = [
        "# UC-07 Unit Test Generation Evaluation Report",
        "",
        f"- **Suite Run ID**: `{summary.suite_run_id}`",
        f"- **Generated At**: `{summary.generated_at}`",
        f"- **Source HEAD SHA**: `{summary.source_head_sha or 'N/A'}`",
        f"- **LLM**: `{summary.llm.get('provider')}` / `{summary.llm.get('model')}` (offline=`{summary.llm.get('is_offline')}`)",
        f"- **Result**: **{summary.passed}/{summary.total} PASSED** (`all_passed={summary.all_passed}`)",
        "",
        "| Case ID | Scenario | Expected | Actual | Tests | Cov Before | Cov After | Delta (pp) | Bugs | Oracle Fix | Invariant | Result | Duration (ms) |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---|---|---|---:|",
    ]
    for c in summary.cases:
        cb = f"{c.coverage_before:.2f}%" if c.coverage_before is not None else "N/A"
        ca = f"{c.coverage_after:.2f}%" if c.coverage_after is not None else "N/A"
        cd = f"{c.coverage_delta:+.2f}" if c.coverage_delta is not None else "N/A"
        oracle = "PASS" if c.oracle_fix_verified is True else ("FAIL" if c.oracle_fix_verified is False else "N/A")
        lines.append(
            f"| {c.case_id} | {c.scenario} | `{c.expected_status}` | `{c.actual_status}` | "
            f"{c.generated_test_count} | {cb} | {ca} | {cd} | {c.bug_report_count} | "
            f"{oracle} | {c.invariance_verified} | {'PASS' if c.passed else 'FAIL'} | {c.duration_ms:.1f} |"
        )
    failing = [c for c in summary.cases if c.failures]
    if failing:
        lines.extend(["", "## Failures", ""])
        for c in failing:
            lines.append(f"- **{c.case_id}**: " + "; ".join(c.failures))
    lines.append("")
    return "\n".join(lines)


def export_uc07_reports(summary: UC07SuiteSummary, output_dir: Path | None = None) -> dict[str, Path]:
    """Write `uc07_latest_report.{json,md,csv}` and timestamped snapshots into `output_dir`."""
    out_dir = Path(output_dir) if output_dir is not None else DEFAULT_UC07_REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    json_text = json.dumps(summary.to_dict(), ensure_ascii=False, indent=2)
    md_text = _render_uc07_markdown(summary)

    latest_json = out_dir / "uc07_latest_report.json"
    ts_json = out_dir / f"uc07_report_{ts}.json"
    latest_md = out_dir / "uc07_latest_report.md"
    ts_md = out_dir / f"uc07_report_{ts}.md"
    latest_csv = out_dir / "uc07_latest_report.csv"
    ts_csv = out_dir / f"uc07_report_{ts}.csv"

    latest_json.write_text(json_text, encoding="utf-8")
    ts_json.write_text(json_text, encoding="utf-8")
    latest_md.write_text(md_text, encoding="utf-8")
    ts_md.write_text(md_text, encoding="utf-8")

    csv_rows = [c.to_csv_row() for c in summary.cases]
    fieldnames = list(csv_rows[0].keys()) if csv_rows else []
    for csv_path in (latest_csv, ts_csv):
        with open(csv_path, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            if fieldnames:
                writer.writeheader()
                writer.writerows(csv_rows)

    return {
        "latest_json": latest_json,
        "latest_md": latest_md,
        "latest_csv": latest_csv,
        "timestamped_json": ts_json,
        "timestamped_md": ts_md,
        "timestamped_csv": ts_csv,
    }


def run_uc07_evals_cli(
    cases_path: Path | None = None,
    output_dir: Path | None = None,
    *,
    include_extended: bool = False,
) -> int:
    """CLI entry point for UC-07 evals: returns 0 iff all cases pass, 1 on failure, 3 on dataset error."""
    try:
        summary = run_uc07_suite(cases_path=cases_path, include_extended=include_extended)
    except UC07DatasetError as exc:
        sys.stderr.write(f"\nUC-07 EVAL DATASET ERROR: {exc}\n\n")
        return 3

    print(format_uc07_console_table(summary))
    export_uc07_reports(summary, output_dir=output_dir)
    return 0 if summary.all_passed else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.uc07_evals", description="Run UC-07 offline evaluation suite")
    parser.add_argument("--cases", type=Path, default=None, help="Optional JSONL dataset path")
    parser.add_argument("-o", "--output-dir", type=Path, default=None, help="Output directory for UC-07 reports")
    parser.add_argument(
        "--include-extended",
        action="store_true",
        help="Include pinned-provenance extended offline fixtures from cases_uc07_extended.jsonl",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_uc07_evals_cli(
        cases_path=args.cases,
        output_dir=args.output_dir,
        include_extended=args.include_extended,
    )


if __name__ == "__main__":
    raise SystemExit(main())
