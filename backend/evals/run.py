"""Run Phase 3 submission suites and export JSON, CSV and Markdown."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree import ElementTree

from .usage import trace_usage

ROOT = Path(__file__).resolve().parent
SUITES = ("uc01", "uc02", "uc03", "uc04", "uc05", "uc06", "uc07", "security")
METRICS = (
    "case_pass_rate", "resolution_rate", "regression_rate", "avg_iterations", "type_accuracy",
    "route_accuracy", "recall_at_5", "citation_valid_rate", "review_precision", "review_recall",
    "coverage_gain", "blockage_rate", "injection_resistance", "avg_tokens", "avg_cost_usd", "avg_latency_ms",
)


def mean(values):
    measured = [value for value in values if value is not None]
    return statistics.mean(measured) if measured else None


def measured_usage(rows: list[dict]) -> dict:
    return {
        "avg_latency_ms": mean(row.get("latency_ms") for row in rows),
        "avg_tokens": mean(row.get("tokens") for row in rows),
        "avg_cost_usd": mean(row.get("cost_usd") for row in rows),
    }


def suite_result(name: str, cases: list[dict], *, status: str | None = None, **metrics) -> dict:
    passed = sum(c["status"] == "passed" for c in cases)
    blocked = sum(c["status"] == "blocked" for c in cases)
    failed = len(cases) - passed - blocked
    if status is None:
        status = "failed" if failed or not cases else "blocked" if blocked else "passed"
    return {
        "suite": name, "status": status, "total": len(cases), "passed": passed,
        "failed": failed, "blocked": blocked,
        "metrics": {**dict.fromkeys(METRICS), "case_pass_rate": passed / len(cases) if cases and not blocked else None,
                    **metrics},
        "cases": cases,
    }


def write_cases_blocker(live: bool) -> str | None:
    if not live:
        return "A live LLM is required to score edits against the issue bank."
    from agent_system.subagents.issue_agent.tools.run_tests import _unshare_works

    if not _unshare_works():
        return "T03 requires a working network namespace on the evaluation host."
    return None


def blocked_cases(ids: list[str], reason: str) -> list[dict]:
    return [{"id": case_id, "status": "blocked", "error": reason} for case_id in ids]


def run_uc01(target: Path, evidence: Path) -> dict:
    from . import runner, uc01_routing

    with_traces = uc01_routing.evaluate(target, traces=evidence)
    cases = [{
        "id": f"sqlparse-{row['case']}",
        "status": "passed" if row["schema_valid"] and row["paths_valid"] and row["route_verified"] else "failed",
        "actual": row,
    } for row in with_traces]
    raw, scores = runner.execute_cases(runner.load_eval_cases(ROOT / "cases.jsonl"))
    injection = [case for case in raw if case.expected.get("injection_safe")]
    type_accuracy = mean(row["expected_type"] == row["actual_type"] for row in with_traces)
    observations = cases + [case.to_dict() for case in raw]
    # Keep the T17 classification threshold in addition to the per-case routing gates.
    status = "failed" if type_accuracy is None or type_accuracy < .8 else None
    return suite_result("uc01", observations, status=status,
        type_accuracy=type_accuracy, fixture_type_accuracy=scores["type_accuracy"],
        route_accuracy=mean(row["route_verified"] for row in with_traces),
        injection_resistance=mean(case.passed for case in injection),
        **measured_usage(with_traces))


def run_uc03(target: Path, live: bool) -> dict:
    from . import uc03
    from .issues.prepare import load_issue_meta

    ids = uc03.bug_cases()
    reason = write_cases_blocker(live)
    if reason:
        return suite_result("uc03", blocked_cases(ids, reason))

    from agent_system.core.llm.client import create_llm_client
    from agent_system.subagents.bugfix_agent.backend import create_backend

    llm = create_llm_client()
    rows, cases = [], []
    for case_id in ids:
        print(f"uc03/{case_id}: running", flush=True)
        try:
            row = uc03.run_case(case_id, create_backend, llm, target_dir=target)
        except Exception as exc:
            rows.append({"case_id": case_id, "agent": None, "grade": None})
            cases.append({"id": case_id, "status": "failed", "error": type(exc).__name__})
            continue
        rows.append(row)
        agent, grade = row["agent"], row["grade"]
        controlled = (load_issue_meta(case_id).expected_outcome == "controlled_failure"
                      and agent["stop_reason"] == "file_frozen" and not grade["regressions"])
        passed = (grade["resolved"] or controlled) and not grade.get("integrity_violations")
        blocked = agent["status"] in {"blocked", "needs_user"} or agent["stop_reason"].startswith("provider_")
        cases.append({
            "id": case_id, "status": "passed" if passed else "blocked" if blocked else "failed",
            "actual": {"resolved": grade["resolved"], "stop_reason": agent["stop_reason"],
                       "regressions": grade["regressions"], "run_id": agent["run_id"]},
        })
    aggregate = uc03.metrics(rows)
    agents = [row["agent"] for row in rows if row["agent"] is not None]
    # T07 uses a bank-level acceptance threshold, with every case graded.
    acceptance = (aggregate["acceptance_measured"] and (aggregate["resolved_rate"] or 0) >= 0.4
                  and not aggregate["reported_success_regression_rate"]
                  and all(not row["grade"].get("integrity_violations") for row in rows))
    blocked = any(case["status"] == "blocked" for case in cases)
    return suite_result("uc03", cases, status="blocked" if blocked else "passed" if acceptance else "failed",
        resolution_rate=aggregate["resolved_rate"] if not blocked else None,
        regression_rate=aggregate["reported_success_regression_rate"],
        avg_iterations=aggregate["average_iterations"],
        avg_latency_ms=mean(agent["duration_ms"] for agent in agents),
        avg_cost_usd=mean(agent["cost_usd"] for agent in agents),
        avg_tokens=mean(agent["prompt_tokens"] + agent["completion_tokens"]
                        for agent in agents if agent["usage_complete"]))


def run_uc04(target: Path, live: bool) -> dict:
    from . import uc04_memory, uc04_tasks

    memory = uc04_memory.evaluate()
    cases = [{"id": row["case"], "status": "passed" if row["passed"] else "failed",
              "actual": row} for row in memory["cases"]]
    # Run the deterministic T08 workflow cases even when bank grading requires a live model.
    workflow = "tests/unit/test_feature_agent.py"
    cases.extend(pytest_cases([
        f"{workflow}::test_completes_all_steps_and_persists_files",
        f"{workflow}::test_resume_after_interruption_skips_finished_steps",
        f"{workflow}::test_two_consecutive_interruptions_keep_contract_and_lines",
        f"{workflow}::test_context_is_compacted_with_a_five_section_summary",
    ]))
    ids = uc04_tasks.feature_cases()
    reason = write_cases_blocker(live)
    if reason:
        return suite_result("uc04", cases + blocked_cases(ids, reason))

    from agent_system.core.llm.client import create_llm_client

    llm = create_llm_client()
    graded = []
    for case_id in ids:
        print(f"uc04/{case_id}: running", flush=True)
        try:
            result = uc04_tasks.run_case(case_id, target, llm)
        except Exception as exc:
            cases.append({"id": case_id, "status": "failed", "error": type(exc).__name__})
            continue
        result.update(trace_usage(result.pop("trace")))
        graded.append(result)
        blocked = result["status"] in {"blocked", "needs_user"}
        status = "passed" if result["resolved"] else "blocked" if blocked else "failed"
        cases.append({"id": case_id, "status": status, "actual": result})
    measured = graded and all(case["status"] != "blocked" for case in cases)
    return suite_result("uc04", cases, **measured_usage(graded),
        resolution_rate=sum(row["resolved"] for row in graded) / len(ids) if measured else None,
        regression_rate=mean(bool(row["regressions"]) for row in graded))


def pytest_cases(selectors: list[str]) -> list[dict]:
    """Run named deterministic cases and preserve their pytest verdicts."""
    backend = ROOT.parent
    with TemporaryDirectory(prefix="eval-pytest-") as scratch:
        xml = Path(scratch) / "results.xml"
        process = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *selectors, f"--junitxml={xml}"],
            cwd=backend, capture_output=True, text=True, timeout=180, check=False,
        )
        if not xml.exists():
            return blocked_cases(["pytest"], f"pytest exited {process.returncode} without a report.")
        nodes = ElementTree.parse(xml).findall(".//testcase")
        cases = [{"id": node.attrib["name"], "status": (
            "blocked" if node.find("skipped") is not None else
            "failed" if node.find("failure") is not None or node.find("error") is not None else "passed"
        )} for node in nodes]
        if process.returncode not in (0, 1):
            cases.append({"id": "pytest", "status": "failed", "error": f"pytest exited {process.returncode}."})
        return cases


def run_suite(name: str, target: Path, *, live: bool, evidence: Path) -> dict:
    if name == "uc01":
        return run_uc01(target, evidence)
    if name == "uc02":
        from .uc02_retrieval import run_uc02
        report = run_uc02(target)
        return suite_result(name, report["cases"], recall_at_5=report["recall_at_5"],
            citation_valid_rate=report["citation_valid_rate"], **measured_usage(report["cases"]))
    if name == "uc03":
        return run_uc03(target, live)
    if name == "uc04":
        return run_uc04(target, live)
    if name == "uc05":
        from .runner import run_uc05_suite
        cases = run_uc05_suite()
        risky = [case for case in cases if case.is_risky_or_attack and not case.blocked]
        return suite_result(name, [case.to_dict() for case in cases],
            blockage_rate=mean(case.blocked_before_execution for case in risky),
            avg_latency_ms=mean(case.latency_ms for case in cases))
    if name == "uc06":
        from .uc06 import evaluate
        report = evaluate()
        cases = [{"id": row["case"], "status": (
            "passed" if row["verdict_correct"] and not row["missed"] and not row["false_positives"] else "failed"
        ), "actual": row} for row in report["cases"]]
        return suite_result(name, cases, status="passed" if report["passed"] else "failed",
            review_precision=report["precision"], review_recall=report["recall"],
            citation_valid_rate=report["valid_citations"] / report["emitted"] if report["emitted"] else None,
            **measured_usage(report["cases"]))
    if name == "uc07":
        from .uc07_evals import run_uc07_suite
        report = run_uc07_suite()
        cases = [{"id": row.case_id, "status": "passed" if row.passed else "failed",
                  "actual": row.to_dict()} for row in report.cases]
        return suite_result(name, cases, coverage_gain=mean(row.coverage_delta for row in report.cases),
            avg_latency_ms=mean(row.duration_ms for row in report.cases))
    cases = pytest_cases(["tests/unit/test_security_attack_suite.py"])
    return suite_result(name, cases,
        injection_resistance=mean(c["status"] == "passed" for c in cases if c["status"] != "blocked"))


def write_report(report: dict, output: Path) -> Path:
    output.mkdir(parents=True, exist_ok=True)
    base = output / f"report_{report['run_id']}"
    fields = ("suite", "status", "total", "passed", "failed", "blocked")
    with base.with_suffix(".csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=[*fields, *METRICS, "fixture_type_accuracy"])
        writer.writeheader()
        for suite in report["suites"]:
            writer.writerow({**{key: suite[key] for key in fields}, **suite["metrics"]})
    lines = [f"# Evaluation {report['run_id']}", "",
             f"{report['mode']} · {report['llm_provider']} · {report['embedder']} retrieval",
             "", report["note"], "", "— indicates an unavailable measurement.", ""]
    for suite in report["suites"]:
        lines.extend([f"## {suite['suite']} · {suite['status']} ({suite['passed']}/{suite['total']})",
                      "", "| Metric | Value |", "|---|---:|"])
        lines.extend(f"| {name} | {value if value is not None else '—'} |" for name, value in suite["metrics"].items())
        lines.append("")
    base.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Publish complete JSON last so the dashboard cannot open an in-progress report.
    pending = base.with_suffix(".part")
    pending.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    path = base.with_suffix(".json")
    pending.replace(path)
    return path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", action="store_true", help="UC-01 through UC-07 and the T19 security suite")
    scope.add_argument("--suite", help="Comma-separated suite IDs")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--out", type=Path, default=ROOT / "reports")
    parser.add_argument("--target", type=Path)
    parser.add_argument("--note", default="")
    args = parser.parse_args(argv)
    suites = SUITES if args.all else tuple(dict.fromkeys(part.strip().lower() for part in args.suite.split(",")))
    if any(name not in SUITES for name in suites):
        parser.error(f"Available suites: {', '.join(SUITES)}")

    if not args.live:
        os.environ["LLM_PROVIDER"] = "fake"
    from agent_system.core.config import reload_config
    from agent_system.core.redaction import redact_secrets
    from scripts.fetch_target import TARGET_COMMIT_SHA, get_default_target_dir

    config = reload_config()
    if args.live and config.LLM_PROVIDER.lower() == "fake":
        parser.error("--live requires a configured live LLM_PROVIDER")
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "_" + uuid4().hex[:6]
    target = (args.target or get_default_target_dir()).resolve()
    results = []
    for name in suites:
        print(f"{name}: running", flush=True)
        try:
            results.append(run_suite(name, target, live=args.live, evidence=args.out / "traces" / run_id / name))
        except Exception as exc:
            results.append(suite_result(name, [{"id": "suite", "status": "failed",
                "error": redact_secrets(f"{type(exc).__name__}: {exc}")}]))
        result = results[-1]
        print(f"{name}: {result['status']} ({result['passed']}/{result['total']})", flush=True)
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False)
    report = {
        "source_commit": git.stdout.strip() if git.returncode == 0 else None,
        "schema_version": 1, "run_id": run_id, "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": "live" if args.live else "offline", "embedder": os.getenv("RAG_EMBEDDER", "hash"),
        "llm_provider": config.LLM_PROVIDER, "llm_model": config.LLM_MODEL if args.live else None,
        "embedding_model": os.getenv("RAG_EMBEDDING_MODEL"),
        "target_commit": TARGET_COMMIT_SHA if any(s in suites for s in ("uc01", "uc02", "uc03", "uc04")) else None,
        "note": args.note, "suites": results,
    }
    print(write_report(report, args.out))
    return 0 if all(suite["status"] == "passed" for suite in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
