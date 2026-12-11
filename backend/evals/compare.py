"""Compare evaluation reports, enforce required-suite policies, and guard against regressions."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
import math
from pathlib import Path
import sys
from typing import Any

from .policy import (
    METRIC_SPECS,
    PROFILES,
    SUITE_ABSOLUTE_THRESHOLDS,
    resolve_required_suites,
)

VALID_CASE_STATUSES = frozenset({"passed", "failed", "blocked"})
VALID_SUITE_STATUSES = frozenset({"passed", "failed", "blocked"})
EXIT_OK = 0
EXIT_REGRESSION_OR_POLICY_FAIL = 1
EXIT_INVALID_OR_INCOMPATIBLE = 2


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def validate_report(report: Any, *, label: str = "report") -> list[str]:
    """Validate structural integrity, case uniqueness, and finite metric ranges of a report."""
    errors: list[str] = []
    if not isinstance(report, dict):
        return [f"{label}: expected JSON object, got {type(report).__name__}."]

    run_id = report.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        errors.append(f"{label}: missing or empty 'run_id'.")

    suites = report.get("suites")
    if not isinstance(suites, list) or not suites:
        errors.append(f"{label}: 'suites' must be a non-empty list.")
        return errors

    seen_suites: set[str] = set()
    for idx, suite in enumerate(suites):
        if not isinstance(suite, dict):
            errors.append(f"{label}.suites[{idx}]: expected object.")
            continue
        name = suite.get("suite")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{label}.suites[{idx}]: missing suite name.")
            continue
        if name in seen_suites:
            errors.append(f"{label}: duplicate suite '{name}'.")
        seen_suites.add(name)

        status = suite.get("status")
        if status not in VALID_SUITE_STATUSES:
            errors.append(f"{label}.{name}: invalid suite status {status!r}.")

        metrics = suite.get("metrics")
        if not isinstance(metrics, dict):
            errors.append(f"{label}.{name}: 'metrics' must be an object.")
        else:
            for m_name, m_val in metrics.items():
                if m_val is None:
                    continue
                if not _is_finite_number(m_val):
                    errors.append(f"{label}.{name}.metrics.{m_name}: invalid non-finite/non-numeric value {m_val!r}.")
                    continue
                spec = METRIC_SPECS.get(m_name)
                if spec is not None:
                    fval = float(m_val)
                    if spec.min_bound is not None and fval < spec.min_bound - 1e-9:
                        errors.append(
                            f"{label}.{name}.metrics.{m_name}: value {fval} below minimum {spec.min_bound}."
                        )
                    if spec.max_bound is not None and fval > spec.max_bound + 1e-9:
                        errors.append(
                            f"{label}.{name}.metrics.{m_name}: value {fval} exceeds maximum {spec.max_bound}."
                        )

        cases = suite.get("cases")
        if not isinstance(cases, list):
            errors.append(f"{label}.{name}: 'cases' must be a list.")
            continue
        if not cases and status != "blocked":
            errors.append(f"{label}.{name}: suite has 0 cases.")

        seen_cases: set[str] = set()
        for c_idx, case in enumerate(cases):
            if not isinstance(case, dict):
                errors.append(f"{label}.{name}.cases[{c_idx}]: expected object.")
                continue
            cid = case.get("id", case.get("case_id"))
            if not isinstance(cid, str) or not cid.strip():
                errors.append(f"{label}.{name}.cases[{c_idx}]: missing case ID.")
                continue
            if cid in seen_cases:
                errors.append(f"{label}.{name}: duplicate case ID '{cid}'.")
            seen_cases.add(cid)
            c_status = case.get("status")
            if c_status not in VALID_CASE_STATUSES:
                errors.append(f"{label}.{name}.{cid}: invalid case status {c_status!r}.")

    return errors


def _evaluate_thresholds(suite_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for suite_name, thresholds in sorted(SUITE_ABSOLUTE_THRESHOLDS.items()):
        suite = suite_map.get(suite_name)
        if suite is None or suite.get("status") == "blocked":
            continue
        metrics = suite.get("metrics") or {}
        for metric_name, threshold in sorted(thresholds.items()):
            val = metrics.get(metric_name)
            spec = METRIC_SPECS.get(metric_name)
            direction = spec.direction if spec else "higher_is_better"
            if not _is_finite_number(val):
                violations.append(
                    {
                        "suite": suite_name,
                        "metric": metric_name,
                        "threshold": threshold,
                        "actual": val,
                        "direction": direction,
                        "reason": f"{suite_name}.{metric_name} is missing (required {direction}: {threshold}).",
                    }
                )
                continue
            fval = float(val)
            failed = (
                fval < threshold - 1e-9
                if direction == "higher_is_better"
                else fval > threshold + 1e-9
            )
            if failed:
                op = ">=" if direction == "higher_is_better" else "<="
                violations.append(
                    {
                        "suite": suite_name,
                        "metric": metric_name,
                        "threshold": threshold,
                        "actual": fval,
                        "direction": direction,
                        "reason": f"{suite_name}.{metric_name}={fval:.4f} violates {op} {threshold}.",
                    }
                )
    return violations


def check_policy(
    report: Any,
    *,
    profile: str | None = None,
    required_suites: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Validate a single evaluation report against structural rules, required suites, and absolute thresholds."""
    validation_errors = validate_report(report, label="report")
    if validation_errors:
        return {
            "run_id": report.get("run_id") if isinstance(report, dict) else None,
            "profile": profile or (report.get("profile") if isinstance(report, dict) else None),
            "validation_errors": validation_errors,
            "missing_required_suites": [],
            "unready_required_suites": [],
            "threshold_violations": [],
            "passed": False,
        }

    effective_profile = profile if profile is not None else report.get("profile")
    if effective_profile not in PROFILES and required_suites is None:
        effective_profile = None
    required = resolve_required_suites(effective_profile, required_suites)

    suite_map = {s["suite"]: s for s in report["suites"]}
    missing_required = [name for name in required if name not in suite_map]
    unready_required = [
        f"{name}:{suite_map[name]['status']}"
        for name in required
        if name in suite_map and suite_map[name].get("status") != "passed"
    ]
    threshold_violations = _evaluate_thresholds(suite_map)

    passed = (
        not validation_errors
        and not missing_required
        and not unready_required
        and not threshold_violations
    )
    return {
        "run_id": report.get("run_id"),
        "profile": effective_profile,
        "required_suites": list(required),
        "validation_errors": validation_errors,
        "missing_required_suites": missing_required,
        "unready_required_suites": unready_required,
        "threshold_violations": threshold_violations,
        "passed": passed,
    }


def _check_provenance_compatibility(
    a: dict[str, Any],
    b: dict[str, Any],
    *,
    allow_setup_drift: bool,
) -> tuple[bool, list[str], dict[str, dict[str, Any]]]:
    setup: dict[str, dict[str, Any]] = {}
    for field in ("mode", "llm_provider", "llm_model", "embedder", "embedding_model", "target_commit"):
        if a.get(field) != b.get(field):
            setup[field] = {"before": a.get(field), "after": b.get(field)}

    reasons: list[str] = []
    if not allow_setup_drift:
        mode_a, mode_b = a.get("mode"), b.get("mode")
        if mode_a is not None and mode_b is not None and mode_a != mode_b:
            reasons.append(f"Incompatible mode: baseline is '{mode_a}' while current is '{mode_b}'.")
        tc_a, tc_b = a.get("target_commit"), b.get("target_commit")
        if tc_a is not None and tc_b is not None and tc_a != tc_b:
            reasons.append(
                f"Incompatible target_commit: baseline={tc_a} vs current={tc_b}."
            )
        emb_a, emb_b = a.get("embedder"), b.get("embedder")
        if emb_a is not None and emb_b is not None and emb_a != emb_b:
            reasons.append(f"Incompatible embedder: baseline='{emb_a}' vs current='{emb_b}'.")

    return len(reasons) == 0, reasons, setup


def compare(
    a: Any,
    b: Any,
    *,
    profile: str | None = None,
    required_suites: Sequence[str] | None = None,
    allow_setup_drift: bool = False,
    strict_timing: bool = False,
) -> dict[str, Any]:
    """Compare two evaluation reports for missing suites/cases, regressions, thresholds, and provenance."""
    validation_errors = [
        *validate_report(a, label="baseline"),
        *validate_report(b, label="current"),
    ]
    if validation_errors:
        return {
            "before": a.get("run_id") if isinstance(a, dict) else None,
            "after": b.get("run_id") if isinstance(b, dict) else None,
            "notes": [
                a.get("note") if isinstance(a, dict) else None,
                b.get("note") if isinstance(b, dict) else None,
            ],
            "setup_changes": {},
            "compatible_provenance": False,
            "incompatible_reasons": [],
            "validation_errors": validation_errors,
            "missing_suites": [],
            "added_suites": [],
            "missing_required_suites": [],
            "unready_required_suites": [],
            "regressions": [],
            "missing_cases": [],
            "added_cases": [],
            "metric_regressions": [],
            "threshold_violations": [],
            "metrics": [],
            "passed": False,
        }

    compatible, incompatible_reasons, setup = _check_provenance_compatibility(
        a, b, allow_setup_drift=allow_setup_drift
    )

    previous = {s["suite"]: s for s in a["suites"]}
    current_suites = {s["suite"]: s for s in b["suites"]}

    rows: list[dict[str, Any]] = []
    regressions: list[str] = []
    missing: list[str] = []
    added_cases: list[str] = []
    metric_regressions: list[dict[str, Any]] = []

    missing_suites = [name for name in previous if name not in current_suites]
    added_suites = [name for name in current_suites if name not in previous]

    for suite in b["suites"]:
        suite_name = suite["suite"]
        old = previous.get(suite_name, {})
        old_metrics = old.get("metrics") or {}
        for metric, current_val in suite["metrics"].items():
            before_val = old_metrics.get(metric)
            delta = (
                current_val - before_val
                if _is_finite_number(before_val) and _is_finite_number(current_val)
                else None
            )
            rows.append(
                {
                    "suite": suite_name,
                    "metric": metric,
                    "before": before_val,
                    "after": current_val,
                    "delta": delta,
                }
            )
            if delta is not None and old:
                spec = METRIC_SPECS.get(metric)
                if spec is not None and (spec.gating_by_default or strict_timing):
                    tol = max(1e-9, abs(float(before_val)) * spec.relative_tolerance)
                    regressed = (
                        delta < -tol
                        if spec.direction == "higher_is_better"
                        else delta > tol
                    )
                    if regressed:
                        metric_regressions.append(
                            {
                                "suite": suite_name,
                                "metric": metric,
                                "direction": spec.direction,
                                "before": before_val,
                                "after": current_val,
                                "delta": delta,
                            }
                        )

        old_cases = {c.get("id", c.get("case_id")): c for c in old.get("cases", [])}
        new_cases = {c.get("id", c.get("case_id")): c for c in suite.get("cases", [])}
        for cid, case in old_cases.items():
            if cid not in new_cases:
                missing.append(f"{suite_name}:{cid}")
            elif case["status"] == "passed" and new_cases[cid]["status"] != "passed":
                regressions.append(f"{suite_name}:{cid}")
        if old:
            for cid in new_cases:
                if cid not in old_cases:
                    added_cases.append(f"{suite_name}:{cid}")

    for name, suite in previous.items():
        if name not in current_suites:
            for c in suite.get("cases", []):
                cid = c.get("id", c.get("case_id"))
                missing.append(f"{name}:{cid}")

    missing_required: list[str] = []
    unready_required: list[str] = []
    if profile is not None or required_suites is not None:
        required = resolve_required_suites(profile, required_suites)
        missing_required = [name for name in required if name not in current_suites]
        unready_required = [
            f"{name}:{current_suites[name]['status']}"
            for name in required
            if name in current_suites and current_suites[name].get("status") != "passed"
        ]

    threshold_violations = _evaluate_thresholds(current_suites)
    passed = (
        not validation_errors
        and compatible
        and not missing_suites
        and not missing_required
        and not unready_required
        and not regressions
        and not missing
        and not metric_regressions
        and not threshold_violations
    )

    return {
        "before": a["run_id"],
        "after": b["run_id"],
        "notes": [a.get("note"), b.get("note")],
        "setup_changes": setup,
        "compatible_provenance": compatible,
        "incompatible_reasons": incompatible_reasons,
        "validation_errors": validation_errors,
        "missing_suites": missing_suites,
        "added_suites": added_suites,
        "missing_required_suites": missing_required,
        "unready_required_suites": unready_required,
        "regressions": regressions,
        "missing_cases": missing,
        "added_cases": added_cases,
        "metric_regressions": metric_regressions,
        "threshold_violations": threshold_violations,
        "metrics": rows,
        "passed": passed,
    }


def _load_report_json(path: Path) -> dict[str, Any]:
    target = path
    if target.is_dir():
        candidates = sorted(target.glob("report_*.json"))
        if not candidates:
            raise ValueError(f"No report_*.json files found in directory: {target}")
        target = candidates[-1]
    if not target.is_file():
        raise ValueError(f"Report file not found: {target}")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not parse JSON report '{target}': {exc}") from exc


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="*", type=Path, help="report_a [report_b] (or single report with --check-policy)")
    parser.add_argument("--check-policy", action="store_true", help="Validate a single report or report directory against suite/threshold policy")
    parser.add_argument("--profile", choices=tuple(PROFILES), default=None)
    parser.add_argument("--required-suites", default=None, help="Comma-separated required suite IDs")
    parser.add_argument("--allow-setup-drift", action="store_true")
    parser.add_argument("--strict-timing", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    explicit_required = (
        [p.strip() for p in args.required_suites.split(",") if p.strip()]
        if args.required_suites is not None
        else None
    )

    if args.check_policy:
        if len(args.reports) != 1:
            parser.error("--check-policy requires exactly one report path or report directory.")
        try:
            report = _load_report_json(args.reports[0])
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return EXIT_INVALID_OR_INCOMPATIBLE
        verdict = check_policy(report, profile=args.profile, required_suites=explicit_required)
        print(json.dumps(verdict, indent=2))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.with_suffix(".json").write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
        if verdict["validation_errors"]:
            return EXIT_INVALID_OR_INCOMPATIBLE
        return EXIT_OK if verdict["passed"] else EXIT_REGRESSION_OR_POLICY_FAIL

    if len(args.reports) != 2:
        parser.error("Provide <report_a> <report_b>, or pass --check-policy <report>.")

    try:
        report_a = _load_report_json(args.reports[0])
        report_b = _load_report_json(args.reports[1])
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_INVALID_OR_INCOMPATIBLE

    result = compare(
        report_a,
        report_b,
        profile=args.profile,
        required_suites=explicit_required,
        allow_setup_drift=args.allow_setup_drift,
        strict_timing=args.strict_timing,
    )
    lines = [f"# Evaluation comparison · {result['before']} → {result['after']}", ""]
    for run_label, note in zip(("Baseline", "Current"), result["notes"], strict=True):
        if note:
            lines.append(f"- {run_label} · {note}")
    for field, values in result["setup_changes"].items():
        lines.append(f"- {field} · {values['before']} → {values['after']}")
    if result["validation_errors"]:
        lines.extend(["", "Validation errors:", *[f"- {err}" for err in result["validation_errors"]]])
    if result["incompatible_reasons"]:
        lines.extend(["", "Incompatible provenance:", *[f"- {r}" for r in result["incompatible_reasons"]]])
    lines.extend(["", "| Suite | Metric | Before | After | Delta |", "|---|---|---|---|---|"])
    lines.extend(
        f"| {r['suite']} | {r['metric']} | {r['before']} | {r['after']} | {r['delta']} |"
        for r in result["metrics"]
        if r["before"] is not None or r["after"] is not None
    )
    lines += [
        "",
        f"Missing suites: {result['missing_suites']}",
        f"Added suites: {result['added_suites']}",
        f"Missing required suites: {result['missing_required_suites']}",
        f"Regressions: {result['regressions']}",
        f"Missing cases: {result['missing_cases']}",
        f"Added cases: {result['added_cases']}",
        f"Metric regressions: {result['metric_regressions']}",
        f"Threshold violations: {result['threshold_violations']}",
    ]
    print("\n".join(lines))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        args.out.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    if result["validation_errors"] or not result["compatible_provenance"]:
        return EXIT_INVALID_OR_INCOMPATIBLE
    return EXIT_OK if result["passed"] else EXIT_REGRESSION_OR_POLICY_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
