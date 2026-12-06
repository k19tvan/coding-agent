"""CLI entry point for UC-10 Safe Refactor (T15).

Usage (from backend/):
    uv run python -m agent_system.subagents.safe_refactor_agent \
        --repo-path /path/to/repo --goal "Extract helper" --scope src/app.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Sequence

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from pydantic import ValidationError

from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.subagents.safe_refactor_agent.agent import (
    resume_safe_refactor,
    run_safe_refactor,
)
from agent_system.subagents.safe_refactor_agent.contracts import (
    ApprovalResumeRequest,
    RefactorReport,
    RefactorRequest,
)

_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)

EXIT_SUCCESS = 0
EXIT_INPUT_ERROR = 1
EXIT_AWAITING_APPROVAL = 2
EXIT_FAILED = 3


def _scrub_cli_error(raw: str) -> str:
    return _CANARY_RE.sub(REDACTED, redact_secrets(raw or ""))


def build_safe_refactor_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m agent_system.subagents.safe_refactor_agent",
        description="UC-10 Behavior-Preserving Safe Refactor Agent (T15)",
    )
    parser.add_argument(
        "-r",
        "--repo-path",
        default=".",
        help="Path to the target repository (default: '.')",
    )
    parser.add_argument(
        "--goal",
        default=None,
        help="Refactor objective description",
    )
    parser.add_argument(
        "--scope",
        dest="scope_paths",
        action="append",
        default=[],
        help="Relative path limiting refactor scope (repeatable)",
    )
    parser.add_argument(
        "--symbol",
        dest="target_symbol",
        default=None,
        help="Target symbol name for semantic rename",
    )
    parser.add_argument(
        "--new-name",
        dest="new_symbol_name",
        default=None,
        help="New symbol name for semantic rename",
    )
    parser.add_argument(
        "--allow-api-change",
        action="store_true",
        help="Allow proposing public API changes for HITL approval",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=6,
        help="Maximum refactor steps (1-15, default: 6)",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=2,
        help="Maximum retries per step (0-5, default: 2)",
    )
    parser.add_argument(
        "--test-timeout",
        type=int,
        default=120,
        help="Test timeout per verification run in seconds (default: 120)",
    )
    parser.add_argument(
        "--thread-id",
        default=None,
        help="Optional LangGraph thread_id",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Optional run_id",
    )
    parser.add_argument(
        "--checkpoint-db",
        dest="checkpoint_db_path",
        default=None,
        help="Optional SQLite checkpoint database path",
    )
    parser.add_argument(
        "--audit-log",
        dest="audit_log_path",
        default=None,
        help="Optional audit log JSONL path",
    )
    parser.add_argument(
        "--keep-workspace",
        action="store_true",
        help="Keep owned temporary workspace after completion",
    )
    parser.add_argument(
        "--resume",
        dest="resume_thread_id",
        default=None,
        help="Resume a paused UC-10 run by thread_id",
    )
    parser.add_argument(
        "--decision",
        choices=("approve", "reject", "edit"),
        default=None,
        help="Approval decision when resuming (--resume)",
    )
    parser.add_argument(
        "--approver",
        default=None,
        help="Approver identity recorded in audit log",
    )
    parser.add_argument(
        "--request-id",
        default=None,
        help="Optional approval request_id for validation on resume",
    )
    parser.add_argument(
        "--edit-payload",
        default=None,
        help="JSON object payload when --decision edit is used",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_mode",
        help="Print structured JSON RefactorReport to stdout",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Include trace steps in human-readable output",
    )
    return parser


def _render_human_report(report: RefactorReport, *, show_trace: bool = False) -> str:
    lines = [
        f"UC-10 Safe Refactor — status={report.status}",
        f"Run ID   : {report.run_id}",
        f"Thread ID: {report.thread_id}",
        f"Reason   : {report.reason}",
    ]
    if report.baseline_tests is not None:
        lines.append(
            f"Baseline : {report.baseline_tests.status} "
            f"(passed={report.baseline_tests.passed}, failed={report.baseline_tests.failed})"
        )
    if report.final_tests is not None:
        lines.append(
            f"Final    : {report.final_tests.status} "
            f"(passed={report.final_tests.passed}, failed={report.final_tests.failed})"
        )
    if report.api_invariants is not None:
        lines.append(f"API      : {report.api_invariants.invariant_status} — {report.api_invariants.summary}")
    if report.pending_approval is not None:
        lines.append(
            f"Approval : request_id={report.pending_approval.request_id} "
            f"action={report.pending_approval.action_type} paths={report.pending_approval.paths}"
        )
    if report.steps:
        lines.append(f"Steps    : {len(report.steps)}")
        for step in report.steps:
            lines.append(f"  - [{step.status}] {step.step_id}: {step.title}")
    if show_trace and report.trace:
        lines.append(f"Trace ({len(report.trace)} events):")
        for item in report.trace:
            lines.append(f"  #{item.get('seq')} {item.get('step')}")
    return "\n".join(lines)


def _exit_code_for_report(report: RefactorReport) -> int:
    if report.status == "completed":
        return EXIT_SUCCESS
    if report.status == "awaiting_approval":
        return EXIT_AWAITING_APPROVAL
    return EXIT_FAILED


def run_safe_refactor_cli(argv: Sequence[str] | None = None) -> int:
    parser = build_safe_refactor_parser()
    try:
        parsed = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return EXIT_INPUT_ERROR if exc.code != 0 else EXIT_SUCCESS

    try:
        if parsed.resume_thread_id:
            if not parsed.decision or not parsed.approver:
                sys.stderr.write("Input error: --resume requires both --decision and --approver.\n")
                return EXIT_INPUT_ERROR
            edited_payload = None
            if parsed.decision == "edit":
                if not parsed.edit_payload:
                    sys.stderr.write("Input error: --decision edit requires --edit-payload.\n")
                    return EXIT_INPUT_ERROR
                edited_payload = json.loads(parsed.edit_payload)
                if not isinstance(edited_payload, dict):
                    sys.stderr.write("Input error: --edit-payload must be a JSON object.\n")
                    return EXIT_INPUT_ERROR
            resume_req = ApprovalResumeRequest(
                thread_id=parsed.resume_thread_id,
                run_id=parsed.run_id,
                request_id=parsed.request_id,
                decision=parsed.decision,
                approver=parsed.approver,
                edited_payload=edited_payload,
            )
            report = resume_safe_refactor(
                parsed.resume_thread_id,
                resume_req,
                checkpoint_db_path=parsed.checkpoint_db_path,
            )
        else:
            if not parsed.goal or not str(parsed.goal).strip():
                sys.stderr.write("Input error: --goal is required.\n")
                return EXIT_INPUT_ERROR
            repo_dir = Path(parsed.repo_path)
            if not repo_dir.exists() or not repo_dir.is_dir():
                sys.stderr.write(f"Input error: repo path does not exist: '{parsed.repo_path}'.\n")
                return EXIT_INPUT_ERROR
            req = RefactorRequest(
                repo_path=str(repo_dir.resolve()),
                goal=parsed.goal,
                scope_paths=list(parsed.scope_paths or []),
                target_symbol=parsed.target_symbol,
                new_symbol_name=parsed.new_symbol_name,
                allow_api_change=bool(parsed.allow_api_change),
                max_steps=parsed.max_steps,
                max_retries_per_step=parsed.max_retries,
                test_timeout_seconds=parsed.test_timeout,
                thread_id=parsed.thread_id,
                run_id=parsed.run_id,
                approver=parsed.approver,
                checkpoint_db_path=parsed.checkpoint_db_path,
                audit_log_path=parsed.audit_log_path,
                keep_workspace=bool(parsed.keep_workspace),
            )
            report = run_safe_refactor(req)
    except (ValidationError, ValueError, json.JSONDecodeError, KeyError) as exc:
        sys.stderr.write(f"Input error: {_scrub_cli_error(str(exc))}\n")
        return EXIT_INPUT_ERROR
    except Exception as exc:
        sys.stderr.write(f"Execution error: {_scrub_cli_error(str(exc))}\n")
        return EXIT_FAILED

    if parsed.json_mode:
        sys.stdout.write(report.model_dump_json(indent=2) + "\n")
        sys.stdout.flush()
    else:
        print(_render_human_report(report, show_trace=parsed.trace))
    return _exit_code_for_report(report)


def main() -> None:
    sys.exit(run_safe_refactor_cli())


if __name__ == "__main__":
    main()
