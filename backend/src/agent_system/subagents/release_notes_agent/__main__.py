"""CLI entry point for UC-09 PR description and Keep-a-Changelog generation.

Usage (from backend/):
    uv run python -m agent_system.subagents.release_notes_agent \\
        --repo-path . --base HEAD~1 --head HEAD \\
        --issue "#42|Fix empty list crash|calculate_average([]) raised ZeroDivisionError"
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

from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.subagents.release_notes_agent.contracts import (
    LinkedIssueInput,
    ReleaseNotesReport,
    ReleaseNotesRequest,
    TestExecutionEvidence,
)

_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)


def _scrub_cli_error(raw: str) -> str:
    return _CANARY_RE.sub(REDACTED, redact_secrets(raw or ""))

EXIT_SUCCESS = 0
EXIT_INPUT_ERROR = 1
EXIT_FAILED = 3


def parse_issue_arg(raw: str) -> LinkedIssueInput:
    """Parse '--issue' string in format '<id>|<title>|<body>' or JSON object."""
    stripped = raw.strip()
    if stripped.startswith("{"):
        data = json.loads(stripped)
        if not isinstance(data, dict):
            raise ValueError("JSON --issue must be an object with issue_id, title, body")
        return LinkedIssueInput.model_validate(data)
    parts = stripped.split("|", 2)
    if len(parts) < 2:
        raise ValueError(
            f"Invalid --issue '{raw}': expected '<issue_id>|<title>[|<body>]' or JSON object"
        )
    issue_id = parts[0].strip()
    title = parts[1].strip()
    body = parts[2].strip() if len(parts) == 3 else ""
    return LinkedIssueInput(issue_id=issue_id, title=title, body=body)


def build_release_notes_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m agent_system.subagents.release_notes_agent",
        description="UC-09 Grounded PR Description & Keep-a-Changelog Generator (T14)",
    )
    parser.add_argument(
        "-r",
        "--repo-path",
        default=".",
        help="Path to the target Git repository (default: '.')",
    )
    parser.add_argument(
        "--base",
        dest="base_ref",
        default="HEAD~1",
        help="Base Git ref (commit, tag, or branch; default: HEAD~1)",
    )
    parser.add_argument(
        "--head",
        dest="head_ref",
        default="HEAD",
        help="Head Git ref (commit, tag, or branch; default: HEAD)",
    )
    parser.add_argument(
        "--comparison-mode",
        choices=("merge_base", "two_dot"),
        default="merge_base",
        help="Diff base calculation mode (default: merge_base)",
    )
    parser.add_argument(
        "--include-uncommitted",
        choices=("none", "staged", "working_tree"),
        default="none",
        help="Whether to include staged or working-tree changes (default: none)",
    )
    parser.add_argument(
        "--issue",
        dest="issues",
        action="append",
        default=[],
        help="Linked issue as '<id>|<title>[|<body>]' or JSON object (repeatable)",
    )
    parser.add_argument(
        "--issues-file",
        type=str,
        default=None,
        help="Optional JSON file containing a list of {issue_id, title, body} objects",
    )
    parser.add_argument(
        "--version-tag",
        default="Unreleased",
        help="Keep-a-Changelog version heading (default: Unreleased)",
    )
    parser.add_argument(
        "--release-date",
        default=None,
        help="Optional release date YYYY-MM-DD",
    )
    parser.add_argument(
        "--test-evidence-json",
        default=None,
        help="Optional JSON object or file path for verified TestExecutionEvidence",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_mode",
        help="Emit machine-readable ReleaseNotesReport JSON to stdout",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Display execution trace steps in human-readable mode",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default=None,
        help="Optional directory to write PR_DESCRIPTION.md, CHANGELOG_ENTRY.md, and report.json",
    )
    parser.add_argument(
        "--request-id",
        dest="request_id",
        type=str,
        default=None,
        help="Optional safe correlation ID (letters, digits, '.', '_', '-')",
    )
    return parser


def _load_test_evidence(raw: str | None) -> TestExecutionEvidence | None:
    if not raw:
        return None
    stripped = raw.strip()
    if stripped.startswith("{"):
        payload = json.loads(stripped)
    else:
        candidate = Path(stripped)
        if candidate.is_file():
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        else:
            payload = json.loads(stripped)
    return TestExecutionEvidence.model_validate(payload)


def format_human_report(report: ReleaseNotesReport, *, show_trace: bool = False) -> str:
    sep = "=" * 76
    subsep = "-" * 76
    mode_str = (
        f"OFFLINE ({report.llm_provider}/{report.llm_model}) — deterministic double, not live model quality"
        if report.is_offline
        else f"LIVE ({report.llm_provider}/{report.llm_model})"
    )
    lines = [
        sep,
        f"UC-09 RELEASE NOTES & PR DESCRIPTION REPORT [{report.status.upper()}]",
        sep,
        f"Run ID       : {report.run_id}",
        f"Mode         : {mode_str}",
        f"Skill        : {report.skill_name} ({report.skill_version or 'unverified'})",
        f"Range        : {report.effective_base_sha[:12]}..{report.head_sha[:12]} "
        f"(requested {report.requested_base_ref}..{report.requested_head_ref})",
    ]
    if report.message:
        lines.append(f"Message      : {report.message}")
    if report.error_code:
        lines.append(f"Error Code   : {report.error_code}")

    if report.status == "completed":
        lines.extend([
            subsep,
            "PULL REQUEST DESCRIPTION (MARKDOWN):",
            subsep,
            report.pr_markdown.strip(),
            subsep,
            "CHANGELOG ENTRY (KEEP A CHANGELOG):",
            subsep,
            report.changelog_markdown.strip(),
        ])

    if report.warnings:
        lines.extend([subsep, "WARNINGS:"])
        for w in report.warnings:
            lines.append(f"  - {w}")

    if report.validation and report.validation.errors:
        lines.extend([subsep, "VALIDATION ERRORS:"])
        for err in report.validation.errors:
            lines.append(f"  - {err}")

    if show_trace and report.trace:
        lines.extend([subsep, "EXECUTION TRACE:"])
        for idx, step in enumerate(report.trace, 1):
            sname = step.get("step", f"step_{idx}")
            rest = {k: v for k, v in step.items() if k != "step"}
            lines.append(f"  [{idx:02d}] {sname}: {json.dumps(rest, ensure_ascii=False)}")

    lines.append(sep)
    return "\n".join(lines)


def run_release_notes_cli(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    json_requested = "--json" in raw_argv
    parser = build_release_notes_parser()
    try:
        parsed = parser.parse_args(raw_argv)
    except SystemExit as exc:
        if exc.code == 0:
            return EXIT_SUCCESS
        msg = "Invalid CLI arguments passed to release_notes_agent."
        if json_requested:
            err_report = ReleaseNotesReport(
                status="failed",
                run_id="cli-input-error",
                error_code="invalid_request",
                message=msg,
            )
            sys.stdout.write(err_report.model_dump_json(indent=2) + "\n")
            sys.stdout.flush()
        return EXIT_INPUT_ERROR

    try:
        issues: list[LinkedIssueInput] = [parse_issue_arg(item) for item in parsed.issues]
        if parsed.issues_file:
            raw_list = json.loads(Path(parsed.issues_file).read_text(encoding="utf-8"))
            if not isinstance(raw_list, list):
                raise ValueError("--issues-file must contain a JSON list of issue objects")
            issues.extend(LinkedIssueInput.model_validate(obj) for obj in raw_list)

        test_ev = _load_test_evidence(parsed.test_evidence_json)
        request = ReleaseNotesRequest(
            repo_path=parsed.repo_path,
            base_ref=parsed.base_ref,
            head_ref=parsed.head_ref,
            comparison_mode=parsed.comparison_mode,
            include_uncommitted=parsed.include_uncommitted,
            issues=issues,
            version_tag=parsed.version_tag,
            release_date=parsed.release_date,
            test_evidence=test_ev,
            request_id=parsed.request_id,
        )
    except Exception as exc:
        safe_msg = _scrub_cli_error(str(exc))
        if parsed.json_mode:
            err_report = ReleaseNotesReport(
                status="failed",
                run_id="cli-input-error",
                error_code="invalid_request",
                message=safe_msg,
            )
            sys.stdout.write(err_report.model_dump_json(indent=2) + "\n")
            sys.stdout.flush()
        else:
            sys.stderr.write(f"Input error: {safe_msg}\n")
        return EXIT_INPUT_ERROR

    from agent_system.subagents.release_notes_agent.agent import generate_release_notes

    report = generate_release_notes(request)

    if parsed.out_dir:
        out_path = Path(parsed.out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        (out_path / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        if report.pr_markdown:
            (out_path / "PR_DESCRIPTION.md").write_text(report.pr_markdown, encoding="utf-8")
        if report.changelog_markdown:
            (out_path / "CHANGELOG_ENTRY.md").write_text(report.changelog_markdown, encoding="utf-8")

    if parsed.json_mode:
        sys.stdout.write(report.model_dump_json(indent=2) + "\n")
        sys.stdout.flush()
    else:
        print(format_human_report(report, show_trace=parsed.trace))

    if report.status == "completed":
        return EXIT_SUCCESS
    if report.error_code in ("invalid_request", "invalid_git_ref"):
        return EXIT_INPUT_ERROR
    return EXIT_FAILED


def main() -> None:
    sys.exit(run_release_notes_cli())


if __name__ == "__main__":
    main()
