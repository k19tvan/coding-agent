"""Sandboxed pytest execution, verified coverage measurement, and comparison for UC-07."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

from agent_system.core.contracts import RunTestsInput, RunTestsOutput
from agent_system.subagents.issue_agent.tools.run_tests import (
    run_sandboxed,
    sandbox_env,
    write_network_guard,
)
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.test_generation_agent.contracts import (
    CoverageComparison,
    CoverageSnapshot,
    ModuleASTAnalysis,
    TestGenerationError,
    TestRunSummary,
)

_STATIC_COV_SNIPPET = (
    "import json, sys; "
    "from coverage import Coverage; "
    "cov = Coverage(data_file=None); "
    "_, stmts, excl, missing, _ = cov.analysis2(sys.argv[1]); "
    "print(json.dumps({'num_statements': len(stmts), 'missing_lines': list(missing), 'excluded_lines': list(excl)}))"
)


def summarize_test_run(out: RunTestsOutput) -> TestRunSummary:
    """Convert a `RunTestsOutput` into a `TestRunSummary`."""
    executed = max(0, out.passed + out.failed + out.errors)
    return TestRunSummary(
        status=out.status,
        exit_code=out.exit_code,
        collected=max(0, out.collected),
        executed=executed,
        passed=max(0, out.passed),
        failed=max(0, out.failed),
        errors=max(0, out.errors),
        skipped=max(0, out.skipped),
        test_ids=list(out.test_ids),
        failures=list(out.failures),
        duration_seconds=max(0.0, float(out.duration)),
        command=list(out.command),
    )


def _canonical_sha256(payload: Any) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _match_coverage_file_entry(
    ws: Workspace,
    abs_target: Path,
    target_rel: str,
    files_map: dict[str, Any],
) -> dict[str, Any] | None:
    norm_target = target_rel.replace("\\", "/").lstrip("./")
    for raw_key, entry in files_map.items():
        if not isinstance(entry, dict):
            continue
        norm_key = str(raw_key).replace("\\", "/").lstrip("./")
        if norm_key == norm_target:
            return entry
        try:
            key_path = Path(raw_key)
            resolved_key = key_path.resolve() if key_path.is_absolute() else (ws.root / key_path).resolve()
            if resolved_key == abs_target:
                return entry
        except (OSError, ValueError):
            continue
    return None


def _measure_zero_tests_static_coverage(
    ws: Workspace,
    abs_target: Path,
    target_rel: str,
    source_sha256: str,
    out: RunTestsOutput,
    timeout: int,
) -> CoverageSnapshot:
    """Measure static statement count of `abs_target` without importing or executing it."""
    with tempfile.TemporaryDirectory(prefix="uc07-static-cov-") as tmp:
        tmp_path = Path(tmp)
        write_network_guard(tmp_path)
        env = sandbox_env(tmp_path)
        env["COVERAGE_FILE"] = str(tmp_path / ".coverage")
        argv = [sys.executable, "-c", _STATIC_COV_SNIPPET, str(abs_target)]
        code, stdout, stderr, timed_out = run_sandboxed(
            argv, ws.root, min(timeout, 30), env
        )
    if timed_out or code != 0:
        raise TestGenerationError(
            f"Static baseline coverage analysis failed (exit={code}, timed_out={timed_out}): {stderr[-500:]}",
            code="static_coverage_failed",
            status="inconclusive",
        )
    try:
        data = json.loads(stdout.strip().splitlines()[-1])
        num_statements = int(data["num_statements"])
        missing_lines = [int(x) for x in data.get("missing_lines", [])]
        excluded_lines = [int(x) for x in data.get("excluded_lines", [])]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise TestGenerationError(
            f"Invalid output from static baseline coverage analysis: {exc}",
            code="static_coverage_invalid",
            status="inconclusive",
        ) from exc

    if num_statements <= 0:
        raise TestGenerationError(
            f"Target file '{target_rel}' has {num_statements} measurable statements.",
            code="zero_statements",
            status="inconclusive",
        )

    canonical_payload = {
        "measured_file": target_rel,
        "measurement_mode": "zero_tests_static_coverage",
        "num_statements": num_statements,
        "missing_lines": missing_lines,
        "excluded_lines": excluded_lines,
    }
    return CoverageSnapshot(
        measured_file=target_rel,
        source_sha256=source_sha256,
        num_statements=num_statements,
        covered_statements=0,
        missing_lines=missing_lines,
        excluded_lines=excluded_lines,
        percent_covered=0.0,
        measurement_mode="zero_tests_static_coverage",
        pytest_exit_code=out.exit_code if out.exit_code is not None else 5,
        command=list(out.command),
        report_sha256=_canonical_sha256(canonical_payload),
    )


def run_coverage_measurement(
    ws: Workspace,
    analysis: ModuleASTAnalysis,
    *,
    registry: Any,
    selector: str | None = None,
    timeout: int = 120,
    is_baseline: bool = False,
) -> tuple[TestRunSummary, CoverageSnapshot]:
    """Run pytest with coverage through `registry` and return verified summary + snapshot."""
    try:
        abs_target = ws.resolve(analysis.target_file)
        current_sha256 = hashlib.sha256(abs_target.read_bytes()).hexdigest()
    except (WorkspaceError, OSError) as exc:
        raise TestGenerationError(
            f"Cannot read target module '{analysis.target_file}': {exc}",
            code="target_unreadable",
            status="failed",
        ) from exc

    if current_sha256 != analysis.source_sha256:
        raise TestGenerationError(
            f"Target source '{analysis.target_file}' changed during run.",
            code="target_source_modified",
            status="failed",
        )

    raw_out = registry.call(
        "run_tests",
        RunTestsInput(
            repo_path=str(ws.root),
            selector=selector,
            timeout=timeout,
            cov_target=analysis.cov_target,
        ),
    )
    out = raw_out if isinstance(raw_out, RunTestsOutput) else RunTestsOutput.model_validate(raw_out)
    summary = summarize_test_run(out)

    if out.status == "timeout":
        raise TestGenerationError(
            out.error or "Coverage test run timed out.",
            code="pytest_timeout",
            status="inconclusive",
            details={"output_tail": out.output_tail},
        )
    if out.exit_code is None or out.exit_code in {2, 3, 4}:
        raise TestGenerationError(
            out.error or f"pytest failed to execute cleanly (exit_code={out.exit_code}).",
            code="pytest_execution_error",
            status="inconclusive",
            details={"exit_code": out.exit_code, "output_tail": out.output_tail},
        )

    if not is_baseline and (
        out.no_tests_collected
        or out.exit_code == 5
        or out.status == "error"
        or (out.passed + out.failed + out.errors) == 0
    ):
        raise TestGenerationError(
            out.error or "Generated test suite collected or executed 0 tests.",
            code="no_generated_tests_collected",
            status="invalid_tests",
            details={"exit_code": out.exit_code, "output_tail": out.output_tail},
        )

    files_map = out.coverage_json.get("files") if isinstance(out.coverage_json, dict) else None
    matched_entry = (
        _match_coverage_file_entry(ws, abs_target, analysis.target_file, files_map)
        if isinstance(files_map, dict)
        else None
    )

    if is_baseline and out.no_tests_collected and out.errors == 0 and matched_entry is None:
        snapshot = _measure_zero_tests_static_coverage(
            ws, abs_target, analysis.target_file, current_sha256, out, timeout
        )
        return summary, snapshot

    if out.coverage_json is None or not isinstance(files_map, dict):
        raise TestGenerationError(
            out.error or "pytest did not produce a valid coverage JSON report.",
            code="missing_coverage_json",
            status="inconclusive",
            details={"exit_code": out.exit_code, "output_tail": out.output_tail},
        )

    if matched_entry is None:
        raise TestGenerationError(
            f"Coverage report does not contain target file '{analysis.target_file}'.",
            code="wrong_coverage_target",
            status="inconclusive",
            details={"measured_files": sorted(files_map.keys())},
        )

    summary_obj = matched_entry.get("summary")
    if not isinstance(summary_obj, dict):
        raise TestGenerationError(
            f"Coverage entry for '{analysis.target_file}' is missing summary statistics.",
            code="invalid_coverage_json",
            status="inconclusive",
        )

    try:
        num_statements = int(summary_obj["num_statements"])
        covered_statements = int(summary_obj["covered_lines"])
        missing_lines = [int(x) for x in matched_entry.get("missing_lines", [])]
        excluded_lines = [int(x) for x in matched_entry.get("excluded_lines", [])]
        raw_percent = float(summary_obj["percent_covered"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TestGenerationError(
            f"Malformed coverage statistics for '{analysis.target_file}': {exc}",
            code="invalid_coverage_json",
            status="inconclusive",
        ) from exc

    if num_statements <= 0:
        raise TestGenerationError(
            f"Target file '{analysis.target_file}' reported {num_statements} statements.",
            code="zero_statements",
            status="inconclusive",
        )

    percent_covered = max(0.0, min(100.0, raw_percent))
    snapshot = CoverageSnapshot(
        measured_file=analysis.target_file,
        source_sha256=current_sha256,
        num_statements=num_statements,
        covered_statements=max(0, covered_statements),
        missing_lines=missing_lines,
        excluded_lines=excluded_lines,
        percent_covered=percent_covered,
        measurement_mode="pytest_cov_json",
        pytest_exit_code=out.exit_code,
        command=list(out.command),
        report_sha256=_canonical_sha256(matched_entry),
    )
    return summary, snapshot


def compare_coverage(
    before: CoverageSnapshot,
    after: CoverageSnapshot,
    *,
    min_required_delta: float,
) -> CoverageComparison:
    """Verify snapshot compatibility and compute coverage delta against `min_required_delta`."""
    if before.measured_file != after.measured_file:
        raise TestGenerationError(
            f"Coverage measured file mismatch: '{before.measured_file}' vs '{after.measured_file}'.",
            code="coverage_file_mismatch",
            status="inconclusive",
        )
    if before.source_sha256 != after.source_sha256:
        raise TestGenerationError(
            "Target source SHA-256 changed between baseline and post-generation coverage runs.",
            code="source_hash_mismatch",
            status="failed",
        )
    if before.num_statements != after.num_statements:
        raise TestGenerationError(
            f"Statement count changed between runs ({before.num_statements} vs {after.num_statements}).",
            code="statement_count_mismatch",
            status="inconclusive",
        )

    delta_percentage_points = round(after.percent_covered - before.percent_covered, 2)
    threshold_attainable = (100.0 - before.percent_covered) >= (min_required_delta - 1e-9)
    threshold_met = threshold_attainable and (delta_percentage_points >= (min_required_delta - 1e-9))

    return CoverageComparison(
        before=before,
        after=after,
        delta_percentage_points=delta_percentage_points,
        min_required_delta=min_required_delta,
        threshold_attainable=threshold_attainable,
        threshold_met=threshold_met,
    )
