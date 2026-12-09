"""Grade UC-01 classification and actual dispatch on the pinned T02 repository."""

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from agent_system.core.config import config
from agent_system.core.contracts import IssueRequest, IssueTicket
from agent_system.orchestrator.issue_routes import dispatch_ticket
from agent_system.orchestrator.process import get_llm_client, process_issue
from agent_system.subagents.bugfix_agent import BugFixConfig
from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.issue_agent.validation.path_guard import check_affected_files
from scripts.fetch_target import TARGET_COMMIT_SHA, get_default_target_dir, verify_target_checkout

from .usage import trace_usage

ROOT = Path(__file__).resolve().parents[2]
CASES = Path(__file__).with_name("datasets") / "uc01_sqlparse.jsonl"


def evaluate(repo: Path, *, traces: Path | None = None) -> list[dict]:
    """Return freshly graded T17 cases. Export only the trace metadata used as evidence."""
    if not verify_target_checkout(repo)["valid"]:
        raise ValueError("Expected the clean, pinned T02 sqlparse checkout (run scripts/fetch_target.py)")
    mode = "offline" if config.LLM_PROVIDER.lower() == "fake" else "live"
    if traces is not None:
        traces.mkdir(parents=True, exist_ok=True)
    # Retrieval stays reproducible with the locked dependencies even when the chat model is live.
    embedder = os.environ.setdefault("RAG_EMBEDDER", "hash")
    llm = get_llm_client()
    rows = []
    with TemporaryDirectory() as tmp:
        for case in map(json.loads, CASES.read_text(encoding="utf-8").splitlines()):
            started = perf_counter()
            request = IssueRequest(title=case["title"], description=case["description"], repo_path=str(repo.resolve()))
            triage = process_issue(request, llm=llm, checkpoint_path=Path(tmp) / "triage.sqlite")
            ticket = triage.ticket
            repair_config = BugFixConfig(max_iterations=1, time_limit_seconds=90)
            if ticket and ticket.route == "implement":
                # T09 can learn on completion. Keep that state off the pinned benchmark checkout.
                with Workspace.create(repo) as source:
                    scoped = request.model_copy(update={"repo_path": str(source.root)})
                    result = dispatch_ticket(scoped, triage, llm=llm, confirmed=True, repair_config=repair_config)
            else:
                result = dispatch_ticket(request, triage, llm=llm, confirmed=True, repair_config=repair_config)
            schema_ok = bool(ticket and IssueTicket.model_validate_json(ticket.model_dump_json()))
            paths_ok = bool(ticket and not check_affected_files(ticket.affected_files, request.repo_path)[1])
            steps = result.triage.trace
            names = [s["step"] for s in steps]
            route = ticket.route if ticket else ""
            expected = case["route"]
            reached = {"answer": "rag_qa_start" in names and bool(result.citations),
                       "fix": "bugfix_start" in names and result.repair is not None,
                       "ask_user": result.status == "needs_user" and bool(ticket and ticket.clarification_questions),
                       "implement": bool(result.task and "feature_task_result" in names and any(
                           s.get("step") == "feature_step" and s.get("node") == "plan_task"
                           for s in result.task.trace)),
                       "reject": result.status == "rejected"}[expected]
            if expected not in ("fix", "answer", "implement"):
                reached = reached and "route_dispatch" not in names
            row = dict(case=case["id"], provider=config.LLM_PROVIDER, model=llm.model, embedder=embedder, target_sha=TARGET_COMMIT_SHA,
                       run_id=triage.run_id, expected_type=case["type"], actual_type=ticket.type if ticket else "",
                       expected_route=expected, actual_route=route, schema_valid=schema_ok, paths_valid=paths_ok,
                       route_verified=reached and route == expected, status=result.status,
                       feature_task=result.task.task_id if result.task else "",
                       feature_stop=result.task.stop_reason if result.task else "",
                       repair_stop=result.repair.stop_reason if result.repair else "")
            # The parent trace includes triage and immediate dispatch. T08 records its child run separately.
            usage = trace_usage(steps + (result.task.trace if result.task else []))
            rows.append({**row, **usage, "latency_ms": (perf_counter() - started) * 1000})
            # Publish event names and routing metadata only; full local traces may contain source text.
            events = [{k: s[k] for k in ("seq", "step", "selected", "target", "status", "node", "stop_reason", "error_type", "child_run_id", "task_id") if k in s}
                      for s in steps]
            if traces is None:
                continue
            (traces / f"{case['id']}.json").write_text(json.dumps({"run_id": triage.run_id, "mode": mode,
                    "events": events, **({"feature_steps": [
                        {"seq": s["seq"], "node": s["node"]} for s in result.task.trace
                        if s["step"] == "feature_step"
                    ]} if result.task else {})}, indent=2) + "\n", encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--repo", type=Path, default=get_default_target_dir())
    parser.add_argument("--out", type=Path)
    parser.add_argument("--traces", type=Path)
    args = parser.parse_args()
    offline = config.LLM_PROVIDER.lower() == "fake"
    if args.live == offline:
        parser.error("Use LLM_PROVIDER=fake for offline runs, or configure a real provider and pass --live")
    if not verify_target_checkout(args.repo)["valid"]:
        parser.error("Expected the clean, pinned T02 sqlparse checkout (run scripts/fetch_target.py)")
    mode = "live" if args.live else "offline"
    date = datetime.now(timezone.utc).date()
    out = args.out or ROOT / "docs/evidence" / f"{mode}_eval_{date}.csv"
    traces = args.traces or ROOT / "traces/samples/uc01" / mode
    out.parent.mkdir(parents=True, exist_ok=True)
    traces.mkdir(parents=True, exist_ok=True)
    rows = evaluate(args.repo, traces=traces)
    with out.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    accuracy = sum(r["expected_type"] == r["actual_type"] for r in rows) / len(rows)
    passed = accuracy >= .8 and all(r["schema_valid"] and r["paths_valid"] and r["route_verified"] for r in rows)
    print(f"{mode}: type accuracy={accuracy:.1%}; verified routes={sum(r['route_verified'] for r in rows)}/{len(rows)}; {out}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
