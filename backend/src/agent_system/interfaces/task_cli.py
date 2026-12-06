"""CLI sub-commands of the UC-04 feature agent: `implement`, `resume` and `task-status`."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    call_feature_task,
    call_resume_task,
    call_task_status,
)

TASK_COMMANDS = ("implement", "resume", "task-status")

EXIT_SUCCESS = 0
EXIT_INPUT_ERROR = 1
EXIT_NEEDS_USER = 2
EXIT_FAILED = 3
EXIT_BACKEND_MISSING = 4

_EXIT_BY_STATUS = {"completed": EXIT_SUCCESS, "needs_user": EXIT_NEEDS_USER, "blocked": EXIT_NEEDS_USER}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="issue-agent",
        description="Plan, execute and resume a feature task in a persistent workspace copy.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    implement = commands.add_parser("implement", help="Plan a feature and implement it step by step")
    implement.add_argument("-t", "--title", required=True, help="Short feature title")
    implement.add_argument("-d", "--description", help="Detailed description (defaults to the title)")
    implement.add_argument("-r", "--repo-path", default=".", help="Target repository (copied, never modified)")
    implement.add_argument("--task-id", help="Stable task id; generated when omitted")
    implement.add_argument("--criteria", action="append", default=[], help="Acceptance criterion (repeatable)")
    for name, help_text in (("resume", "Continue a task from its last checkpoint"),
                            ("task-status", "Show the saved plan and step statuses of a task")):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("task_id")
    for sub in commands.choices.values():
        sub.add_argument("--json", dest="json_mode", action="store_true", help="Print the raw JSON report")
    return parser


def render_report(report: Mapping[str, Any]) -> str:
    plan = report.get("plan") or {}
    lines = [f"Task {report.get('task_id')}: {report.get('status')}"
             + (f" ({report['stop_reason']})" if report.get("stop_reason") else "")]
    if report.get("detail"):
        lines.append(f"  {report['detail']}")
    if plan.get("goal"):
        lines.append(f"Goal: {plan['goal']}")
    for step in plan.get("steps", []):
        lines.append(f"  [{step['status']:>6}] {step['id']}: {step['title']}")
    if report.get("files_changed"):
        lines.append("Files changed: " + ", ".join(report["files_changed"]))
    if report.get("workspace"):
        lines.append(f"Workspace: {report['workspace']}")
    lines.extend(report.get("next_steps") or [])
    return "\n".join(lines)


def run_task_command(args: Sequence[str], *, agent: Any | None = None) -> int:
    try:
        parsed = _build_parser().parse_args(list(args))
    except SystemExit as exc:
        return EXIT_SUCCESS if exc.code in (0, None) else EXIT_INPUT_ERROR
    try:
        if parsed.command == "implement":
            report = call_feature_task(
                {
                    "title": parsed.title, "description": parsed.description, "repo_path": parsed.repo_path,
                    "task_id": parsed.task_id, "acceptance_criteria": parsed.criteria,
                },
                agent=agent,
            )
        elif parsed.command == "resume":
            report = call_resume_task(parsed.task_id, agent=agent)
        else:
            report = call_task_status(parsed.task_id, agent=agent)
    except (InvalidInputError, NotFoundError, ConflictError) as exc:
        sys.stderr.write(f"Input error: {exc}\n")
        return EXIT_INPUT_ERROR
    except BackendMissingError as exc:
        sys.stderr.write(f"Backend error: {exc}\n")
        return EXIT_BACKEND_MISSING
    except BackendExecutionError as exc:
        sys.stderr.write(f"Execution error: {exc}\n")
        return EXIT_FAILED
    if parsed.json_mode:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        print(render_report(report))
    return _EXIT_BY_STATUS.get(report.get("status"), EXIT_FAILED if parsed.command != "task-status" else EXIT_SUCCESS)
