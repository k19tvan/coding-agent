"""UC-03 handover runner. Requires a real T03 backend factory to run the benchmark.

From backend/: uv run python -m evals.uc03 --list
Without --adapter this exits 2 and writes a BLOCKED report, not a fake success rate.
"""

from __future__ import annotations

import argparse
import csv
import importlib
import json
import tempfile
from pathlib import Path
from typing import Callable
from uuid import uuid4

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import LLMError, create_llm_client
from agent_system.core.trace import TraceRecorder
from agent_system.skills import neutralize_skill_delimiters
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixConfig, BugFixRequest
from agent_system.subagents.bugfix_agent.prompts import sanitize_data

from evals.issues.grade import grade_workspace
from evals.issues.prepare import ISSUES_ROOT, load_issue_meta, prepare_workspace


def bug_cases() -> list[str]:
    return sorted(
        path.parent.name for path in ISSUES_ROOT.glob("*/meta.yaml")
        if load_issue_meta(path.parent.name).type == "bug"
    )


def metrics(rows: list[dict]) -> dict:
    """Hidden-test grades, not the agent's own status, determine resolved rate."""
    attempted = [row for row in rows if row.get("agent") is not None]
    graded = [row for row in rows if row.get("grade") is not None]
    successes = [row for row in graded if row["grade"].get("resolved") is True]
    reported_success = [row for row in attempted if row["agent"]["status"] == "success"]
    regressions = [
        row for row in reported_success
        if row.get("grade") is None or row["grade"].get("regressions")
    ]
    return {
        "total": len(rows), "attempted": len(attempted), "graded": len(graded),
        "provider_rate_limited": sum(
            row["agent"].get("stop_reason") == "provider_rate_limited" for row in attempted
        ),
        "resolved_rate": len(successes) / len(rows) if attempted and rows else None,
        "reported_success_regression_rate": (
            len(regressions) / len(reported_success) if reported_success else None
        ),
        "average_iterations": (
            sum(len(row["agent"]["iterations"]) for row in attempted) / len(attempted)
            if attempted else None
        ),
        "prompt_tokens": sum(row["agent"]["prompt_tokens"] for row in attempted),
        "completion_tokens": sum(row["agent"]["completion_tokens"] for row in attempted),
        "estimated_tokens": sum(row["agent"]["estimated_tokens"] for row in attempted),
        "cost_usd": (
            sum(row["agent"]["cost_usd"] for row in attempted)
            if attempted and all(row["agent"]["cost_usd"] is not None for row in attempted)
            else None
        ),
        "acceptance_measured": len(graded) == len(rows) and bool(rows),
    }


def run_case(case_id: str, backend_factory: Callable, llm, *,
             config: BugFixConfig | None = None, monitor: bool = False,
             target_dir: Path | None = None) -> dict:
    if case_id not in bug_cases():
        raise ValueError("UC-03 accepts only registered bug case IDs")
    with tempfile.TemporaryDirectory(prefix=f"uc03-{case_id}-") as temp:
        workspace = Path(temp) / "workspace"
        prepare_workspace(case_id, workspace, target_dir=target_dir, allow_network=False)
        # Only issue.md crosses the agent boundary. Never pass seed.patch, hidden
        # tests, meta.files_touched, expected outcomes or grader objects to it.
        issue_text = (ISSUES_ROOT / case_id / "issue.md").read_text(encoding="utf-8")
        request = BugFixRequest(issue=IssueRequest(
            title=issue_text.splitlines()[0].lstrip("# ").strip(),
            description=issue_text, repo_path=str(workspace),
        ))
        run_id = uuid4().hex[:12]
        agent = BugFixAgent(llm, backend_factory(workspace, run_id), config=config)
        if monitor:
            from agent_system.interfaces.jobs import observe_repair
            report = observe_repair(run_id, case_id, lambda: agent.run(request, TraceRecorder(run_id)))
        else:
            report = agent.run(request, TraceRecorder(run_id))
        # Grading happens only AFTER the agent returns, in T02's isolated grader.
        grade = grade_workspace(case_id, workspace, target_dir=target_dir, allow_network=False)
        return {
            "case_id": case_id, "agent": report.model_dump(mode="json"),
            "grade": grade,
        }


def save_report(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(sanitize_data(payload), ensure_ascii=False, indent=2)
                    + "\n", encoding="utf-8")
    with path.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "case_id", "status", "stop_reason", "resolved", "regressions", "iterations",
            "prompt_tokens", "completion_tokens", "estimated_tokens", "cost_usd", "duration_ms",
        ])
        writer.writeheader()
        for row in payload["cases"]:
            agent, grade = row.get("agent") or {}, row.get("grade") or {}
            writer.writerow({
                "case_id": row["case_id"], "status": agent.get("status", "blocked"),
                "stop_reason": agent.get("stop_reason", ""),
                "resolved": grade.get("resolved", ""),
                "regressions": len(grade["regressions"]) if "regressions" in grade else "",
                "iterations": len(agent["iterations"]) if "iterations" in agent else "",
                **{key: agent.get(key, "") for key in (
                    "prompt_tokens", "completion_tokens", "estimated_tokens", "cost_usd", "duration_ms",
                )},
            })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monitor", action="store_true", help="Publish a read-only web run link using the shared trace directory (Linux)")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--case", action="append", dest="case_ids")
    adapters = parser.add_mutually_exclusive_group()
    adapters.add_argument("--adapter", help="Trusted host factory module:function(workspace, run_id)")
    adapters.add_argument("--t03", action="store_true", help="Use the built-in T03 production adapter")
    parser.add_argument("--test-timeout", type=float, default=30)
    parser.add_argument("--time-limit", type=float, default=600)
    parser.add_argument("--max-tokens", type=int, default=60000)
    parser.add_argument("--out", type=Path, default=Path("evals/reports/uc03.json"))
    args = parser.parse_args(argv)
    if args.t03:
        args.adapter = "agent_system.subagents.bugfix_agent.backend:create_backend"
    config = BugFixConfig(test_timeout_seconds=args.test_timeout,
                         time_limit_seconds=args.time_limit, max_tokens=args.max_tokens)
    ids = args.case_ids or bug_cases()
    if any(case not in bug_cases() for case in ids):
        parser.error("Unknown bug case ID")
    if len(ids) != len(set(ids)):
        parser.error("Duplicate bug case IDs")
    if args.list:
        print("\n".join(ids))
        return 0
    rows = [{"case_id": case, "agent": None, "grade": None} for case in ids]
    if not args.adapter:
        save_report(args.out, {
            "status": "blocked", "reason": "T03 adapter not configured",
            "cases": rows, "metrics": metrics(rows),
        })
        print("BLOCKED: T03 adapter not configured. No benchmark success rate was measured.")
        return 2
    module, separator, name = args.adapter.partition(":")
    if not separator or not module or not name:
        parser.error("--adapter must be module:function")
    try:
        factory = getattr(importlib.import_module(module), name)
        if not callable(factory):
            raise ValueError("Adapter factory is not callable")
        llm = create_llm_client()
    except (ImportError, AttributeError, ValueError, RuntimeError, LLMError) as exc:
        parser.error(neutralize_skill_delimiters(str(exc)))
    for index, case in enumerate(ids):
        print(f"[{index + 1}/{len(ids)}] {case}: running", flush=True)
        try:
            rows[index] = run_case(case, factory, llm, config=config, monitor=args.monitor)
        except Exception as exc:
            rows[index]["error"] = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
        row = rows[index]
        print(f"{case}: {(row.get('agent') or {}).get('status', 'error')}; "
              f"resolved={(row.get('grade') or {}).get('resolved', False)}", flush=True)
        save_report(args.out, {"status": "running", "cases": rows, "metrics": metrics(rows)})
    summary = metrics(rows)
    payload = {"status": "completed" if summary["acceptance_measured"] else "incomplete",
               "cases": rows, "metrics": summary,
               "model": llm.model, "provider": llm.name,
               "config": config.model_dump(),
               "full_benchmark": set(ids) == set(bug_cases())}
    save_report(args.out, payload)
    return 0 if summary["acceptance_measured"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
