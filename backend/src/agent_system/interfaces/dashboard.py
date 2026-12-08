"""Read completed evaluation reports and decision metadata for the web dashboard."""

import json
import os
from pathlib import Path
import re

from agent_system.core.security.audit_logger import AuditLogError, AuditLogger

from .adapter import BackendExecutionError, InvalidInputError, NotFoundError

REPORT_PREFIX = "/api/evals/reports"
_REPORT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.json")


def reports_root() -> Path:
    default = Path(__file__).resolve().parents[3] / "evals" / "reports"
    return Path(os.environ.get("EVAL_REPORT_DIR") or default).expanduser().resolve()


def read_report(report_id: str) -> dict:
    # Reject traversal, symlinks, and JSON files that are not suite reports.
    if len(report_id) > 255 or not _REPORT_ID.fullmatch(report_id):
        raise InvalidInputError("Invalid report ID.")
    path = reports_root() / report_id
    if path.is_symlink() or not path.is_file():
        raise NotFoundError("Evaluation report not found.")
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotFoundError("Could not read the evaluation report.") from exc
    if not isinstance(report, dict) or not isinstance(report.get("run_id"), str) or not isinstance(report.get("suites"), list):
        raise NotFoundError("Evaluation report not found.")
    return report


def list_reports() -> dict:
    reports = []
    for path in reports_root().glob("*.json"):
        try:
            report = read_report(path.name)
        except (InvalidInputError, NotFoundError):
            continue
        suites = [
            {key: value for key, value in suite.items() if key != "cases"}
            for suite in report["suites"] if isinstance(suite, dict)
        ]
        reports.append({**report, "id": path.name, "suites": suites})
    reports.sort(key=lambda report: (str(report.get("created_at") or ""), report["run_id"]), reverse=True)
    return {"reports": reports}


def read_audit() -> dict:
    audit = AuditLogger()
    if not audit.path.exists():
        return {"events": []}
    try:
        records = audit.records()
    except AuditLogError as exc:
        raise BackendExecutionError(str(exc)) from exc
    fields = ("event_id", "timestamp", "run_id", "thread_id", "action_type",
              "user_decision", "executed_status", "approver")
    # History only needs decision metadata. Payloads and edited inputs stay in the audit journal.
    return {"events": [{field: event.get(field) for field in fields} for event in reversed(records)]}
