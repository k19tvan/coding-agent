"""
Command-line interface for UC-01 (issue intake & triage), HITL approvals, and RAG codebase Q&A.

Reads the issue or query from arguments or a bundled sample, validates it, calls the backend through
`agent_system.interfaces.adapter` and prints the result (human-readable, or JSON with `--json`).

Exit codes:
    0: success (status == "completed")
    1: invalid arguments or input
    2: needs_user (clarification required)
    3: backend execution error (status == "failed" or BackendExecutionError)
    4: backend not implemented (BackendMissingError)
    130: interrupted by the user (Ctrl+C)
"""

from __future__ import annotations

import argparse
import builtins
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Callable

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    call_agent,
    call_llm_info,
    call_rag_query,
    call_resume_run,
    call_test_generation,
    extract_citations_from_text,
    get_approval_requests,
    normalize_approval_request,
    normalize_issue_result,
    validate_citations_against_repo,
)

# Backend root directory (contains examples/, evals/, tests/)
BACKEND_ROOT = Path(__file__).resolve().parents[3]

# Make sure the Windows console can print UTF-8
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

EXIT_SUCCESS = 0
EXIT_INPUT_ERROR = 1
EXIT_USAGE_ERROR = 1
EXIT_NEEDS_USER = 2
EXIT_FAILED = 3
EXIT_BACKEND_MISSING = 4
EXIT_INTERRUPT = 130

_ORIGINAL_INPUT = builtins.input


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="issue-agent-cli",
        description="Demo CLI for the AI Issue Agent — UC-01 triage, HITL approvals, and RAG Q&A",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Triage a bug
  python -m agent_system.interfaces.cli -t "Division by zero in calculator" -d "divide() crashes when b=0" -r tests/fixtures/sample_repo

  # Plan and implement a feature step by step, then continue it after an interruption
  python -m agent_system.interfaces.cli implement -t "Add a power function" -r tests/fixtures/sample_repo --task-id power-1
  python -m agent_system.interfaces.cli resume power-1

  # Show or clear the conventions the agent learned for a repository
  python -m agent_system.interfaces.cli memory list -r tests/fixtures/sample_repo
  python -m agent_system.interfaces.cli memory clear -r tests/fixtures/sample_repo

  # Ask a grounded codebase question (RAG Q&A)
  python -m agent_system.interfaces.cli --query "How does divide handle zero?" -r tests/fixtures/sample_repo

  # Print the raw JSON result (suitable for scripts/CI)
  python -m agent_system.interfaces.cli -t "New feature" -d "Add a power function to the calculator" --json

  # Show the detailed trace of the steps the agent ran
  python -m agent_system.interfaces.cli -t "Question about the repo" -d "Which methods does the UserService class have?" --trace

  # Run a bundled sample from examples/sample_issues.json
  python -m agent_system.interfaces.cli --sample SAMPLE-01
        """,
    )

    parser.add_argument("--progress", action="store_true", help="Print actual trace events to stderr while the agent runs")
    parser.add_argument(
        "-t",
        "--title",
        type=str,
        default=None,
        help="Title of the issue to triage",
    )
    parser.add_argument(
        "-d",
        "--description",
        type=str,
        default=None,
        help="Detailed description of the issue",
    )
    parser.add_argument(
        "-r",
        "--repo-path",
        "--repo",
        dest="repo_path",
        type=str,
        default=".",
        help="Path to the target repository (default: '.')",
    )
    parser.add_argument(
        "-c",
        "--clarified-text",
        type=str,
        default=None,
        help="Additional clarification from the user (optional)",
    )
    parser.add_argument(
        "-q",
        "--query",
        type=str,
        default=None,
        help="Codebase question for grounded RAG Q&A",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Maximum number of retrieved chunks for --query (default: 5)",
    )
    parser.add_argument(
        "--decision",
        type=str,
        default=None,
        help="HITL approval decision when a run pauses for approval (approve, reject, edit)",
    )
    parser.add_argument(
        "--edit-payload",
        type=str,
        default=None,
        help="Replacement JSON object payload when --decision edit is used",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_mode",
        help="Print only the result to stdout as valid JSON",
    )
    parser.add_argument(
        "--trace",
        "--verbose",
        "-v",
        action="store_true",
        dest="trace",
        help="Show the detailed trace of every step the agent ran",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Enable interactive mode: ask for clarification or HITL approval decisions",
    )
    parser.add_argument(
        "--sample",
        type=str,
        default=None,
        help="ID of a sample issue from examples/sample_issues.json (for example: SAMPLE-01)",
    )
    checkpoint = parser.add_mutually_exclusive_group()
    checkpoint.add_argument("--thread-id", help="Save this issue under a thread ID for recovery")
    checkpoint.add_argument("--resume", metavar="THREAD_ID", help="Continue an issue from its last checkpoint")
    parser.add_argument(
        "--info",
        action="store_true",
        help="Show configured LLM provider and model information",
    )
    parser.add_argument(
        "--generate-tests",
        action="store_true",
        dest="generate_tests",
        help="Run UC-07 safe unit test generation with AST assertion checks and pytest-cov",
    )
    parser.add_argument(
        "--target",
        dest="target_file",
        type=str,
        default=None,
        help="UC-07: workspace-relative target Python module path",
    )
    parser.add_argument(
        "--dotted-module",
        dest="dotted_module",
        type=str,
        default=None,
        help="UC-07: dotted Python module name (e.g. pkg.mod)",
    )
    parser.add_argument(
        "--symbol",
        dest="target_symbols",
        action="append",
        default=None,
        help="UC-07/UC-10: target symbol name (repeatable for UC-07; single symbol for UC-10 semantic rename)",
    )
    parser.add_argument(
        "--spec",
        dest="specification",
        type=str,
        default=None,
        help="UC-07: inline specification text or workspace-relative spec path",
    )
    parser.add_argument(
        "--min-coverage-delta",
        dest="min_coverage_delta",
        type=float,
        default=20.0,
        help="UC-07: minimum coverage delta in percentage points (default: 20.0)",
    )
    parser.add_argument(
        "--max-retries",
        dest="max_retries",
        type=int,
        default=2,
        help="UC-07: maximum bounded repair retries (default: 2)",
    )
    parser.add_argument(
        "--timeout",
        dest="timeout",
        type=int,
        default=120,
        help="UC-07: timeout in seconds per pytest execution (default: 120)",
    )
    parser.add_argument(
        "--release-notes",
        action="store_true",
        dest="release_notes",
        help="Run UC-09 grounded PR description and Keep-a-Changelog generator",
    )
    parser.add_argument(
        "--base",
        dest="base_ref",
        type=str,
        default="HEAD~1",
        help="UC-09: base commit/tag/branch reference (default: HEAD~1)",
    )
    parser.add_argument(
        "--head",
        dest="head_ref",
        type=str,
        default="HEAD",
        help="UC-09: head commit/tag/branch reference (default: HEAD)",
    )
    parser.add_argument(
        "--issue",
        dest="linked_issues",
        action="append",
        default=[],
        help="UC-09: linked issue as '<id>|<title>[|<body>]' or JSON object (repeatable)",
    )
    parser.add_argument(
        "--version-tag",
        dest="version_tag",
        type=str,
        default="Unreleased",
        help="UC-09: Keep-a-Changelog version heading (default: Unreleased)",
    )
    parser.add_argument(
        "--release-date",
        dest="release_date",
        type=str,
        default=None,
        help="UC-09: optional release date YYYY-MM-DD",
    )
    parser.add_argument(
        "--out-dir",
        dest="out_dir",
        type=str,
        default=None,
        help="UC-07/UC-09: optional output directory for generated reports and artifacts",
    )
    parser.add_argument(
        "--safe-refactor",
        action="store_true",
        dest="safe_refactor",
        help="Run UC-10 behavior-preserving safe refactor agent",
    )
    parser.add_argument(
        "--refactor-resume",
        dest="refactor_resume",
        type=str,
        default=None,
        help="UC-10: resume a paused safe refactor thread by thread_id",
    )
    parser.add_argument(
        "--goal",
        dest="refactor_goal",
        type=str,
        default=None,
        help="UC-10: refactoring objective description",
    )
    parser.add_argument(
        "--scope",
        dest="refactor_scopes",
        action="append",
        default=[],
        help="UC-10: relative path limiting refactor scope (repeatable)",
    )
    parser.add_argument(
        "--new-name",
        dest="refactor_new_name",
        type=str,
        default=None,
        help="UC-10: replacement symbol name for semantic rename",
    )
    parser.add_argument(
        "--allow-api-change",
        action="store_true",
        dest="allow_api_change",
        help="UC-10: allow proposing public API changes for HITL approval",
    )
    parser.add_argument(
        "--approver",
        dest="approver",
        type=str,
        default=None,
        help="UC-10: approver identity recorded in audit log",
    )
    parser.add_argument(
        "--request-id",
        dest="request_id",
        type=str,
        default=None,
        help="UC-10: approval request_id for validation on resume",
    )
    parser.add_argument(
        "--audit-log",
        dest="audit_log_path",
        type=str,
        default=None,
        help="UC-10: optional audit log JSONL path",
    )
    parser.add_argument(
        "--checkpoint-db",
        dest="checkpoint_db_path",
        type=str,
        default=None,
        help="UC-10: optional SQLite checkpoint DB path",
    )
    parser.add_argument(
        "--keep-workspace",
        action="store_true",
        dest="keep_workspace",
        help="UC-10: retain owned temporary workspace after completion",
    )

    routing = parser.add_mutually_exclusive_group()
    routing.add_argument("--confirm-route", action="store_true",
                         help="Show the proposed destination and ask before executing it.")
    routing.add_argument("--dispatch", action="store_true",
                        help="Confirm dispatch of this issue ticket to its target agent (fix runs in a copy).")
    return parser


def load_sample_issue(sample_id: str, sample_file: Path | None = None) -> dict | None:
    """Load a sample issue from a JSON file."""
    if sample_file is None:
        sample_file = BACKEND_ROOT / "examples" / "sample_issues.json"

    if not sample_file.exists():
        return None

    try:
        with open(sample_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            issues = data.get("issues", [])
            for item in issues:
                if item.get("id") == sample_id:
                    return item
    except Exception as e:
        sys.stderr.write(f"Error while reading the sample issue file: {e}\n")
    return None


def _format_citation_line(c: Mapping[str, Any]) -> str:
    file_path = c.get("file_path") or c.get("path") or "unknown"
    start_line = c.get("start_line") or c.get("startLine") or 1
    end_line = c.get("end_line") or c.get("endLine") or start_line
    return f"{file_path}:L{start_line}-L{end_line}"


def render_rag_human_result(rag_out: Mapping[str, Any], show_trace: bool = False) -> None:
    """Print grounded RAG Q&A output with citations."""
    sep = "=" * 72
    subsep = "-" * 72
    print("\n" + sep)
    print("🔎 CODEBASE Q&A RESULT (RAG)")
    print(sep)
    print(f"Question   : {rag_out.get('query', '')}")
    print(f"Grounded   : {'Yes' if rag_out.get('grounded') else 'No'}")
    print(subsep)
    print("Answer:")
    print(rag_out.get("answer") or "(No answer returned)")
    print(subsep)
    print("Citations:")
    citations = rag_out.get("citations") or []
    if citations:
        for c in citations:
            if isinstance(c, Mapping):
                print(f"  - {_format_citation_line(c)}")
    else:
        print("  (none)")

    if show_trace:
        print(subsep)
        print("🔍 EXECUTION STEP TRACE LOG:")
        trace = rag_out.get("trace") or []
        if trace:
            for idx, step in enumerate(trace, 1):
                if isinstance(step, Mapping):
                    step_name = step.get("step") or step.get("action") or f"Step {idx}"
                    detail = json.dumps(
                        {k: v for k, v in step.items() if k not in ("step", "action")},
                        ensure_ascii=False,
                    )
                    print(f"  [{idx:02d}] {step_name}: {detail}")
        else:
            print("  (No trace log was recorded by the backend)")
    print(sep + "\n")


def render_human_result(result: IssueResult, show_trace: bool = False) -> None:
    """Print the structured result in a human-friendly format on the console."""
    sep = "=" * 72
    subsep = "-" * 72

    print("\n" + sep)
    print("📋 ISSUE PROCESSING RESULT (UC-01)")
    print(sep)

    status_label = {
        "completed": "✅ COMPLETED (completed)",
        "needs_user": "⚠️ NEEDS USER CLARIFICATION (needs_user)",
        "failed": "❌ FAILED (failed)",
    }.get(result.status, result.status.upper())

    print(f"Status     : {status_label}")
    print(f"Run ID     : {result.run_id or 'N/A'}")
    if result.message:
        print(f"Message    : {result.message}")

    ticket: IssueTicket | None = result.ticket
    if ticket is not None:
        print(subsep)
        print("📌 ISSUE TICKET DETAILS:")
        print(f"  • Issue type (Type)        : {ticket.type}")
        print(f"  • Priority                 : {ticket.priority}")
        print(f"  • Priority reason          : {ticket.priority_reason}")
        print(f"  • Summary                  : {ticket.summary or '(None)'}")

        route_desc = {
            "answer": "answer (Answer a question about the source code)",
            "fix": "fix (Hand off to code fixing — UC-01 routing stage, code is not modified yet)",
            "implement": "implement (Hand off to feature/refactor/docs work — UC-01 routing stage)",
            "ask_user": "ask_user (More information is needed from the user)",
            "reject": "reject (Request is out of scope or invalid)",
        }.get(ticket.route, ticket.route)
        print(f"  • Route                    : {route_desc}")

        if ticket.affected_files:
            print("  • Affected files (up to 5 existing files):")
            for f in ticket.affected_files:
                print(f"      - {f}")
        else:
            print("  • Affected files           : (Unknown)")

        if ticket.acceptance_criteria:
            print("  • Acceptance criteria:")
            for ac in ticket.acceptance_criteria:
                print(f"      [ ] {ac}")
        else:
            print("  • Acceptance criteria      : (None yet)")

        if ticket.reproduction_steps:
            print("  • Reproduction steps:")
            for step in ticket.reproduction_steps:
                print(f"      1. {step}")

        if ticket.missing_info:
            print("  • Missing information:")
            for mi in ticket.missing_info:
                print(f"      ! {mi}")

        if ticket.clarification_questions:
            print("  • Clarification questions for the user:")
            for cq in ticket.clarification_questions:
                print(f"      ❓ {cq}")
    else:
        print(subsep)
        print("ℹ️ No ticket information (ticket=None).")

    citations = getattr(result, "citations", None) or getattr(result, "__dict__", {}).get("citations")
    if not citations and result.message:
        citations = extract_citations_from_text(result.message)
    if citations and isinstance(citations, Sequence):
        print(subsep)
        print("📚 Citations:")
        for c in citations:
            if isinstance(c, Mapping):
                print(f"  - {_format_citation_line(c)}")

    if result.warnings:
        print(subsep)
        print("⚠️ WARNINGS:")
        for w in result.warnings:
            print(f"  - {w}")

    if show_trace:
        print(subsep)
        print("🔍 EXECUTION STEP TRACE LOG:")
        if result.trace:
            for idx, step in enumerate(result.trace, 1):
                step_name = step.get("step") or step.get("action") or f"Step {idx}"
                detail = json.dumps(
                    {k: v for k, v in step.items() if k not in ("step", "action")},
                    ensure_ascii=False,
                )
                print(f"  [{idx:02d}] {step_name}: {detail}")
        else:
            print("  (No trace log was recorded by the backend)")

    print(sep + "\n")


def _dict_to_issue_result(data: Mapping[str, Any], fallback_run_id: str = "") -> IssueResult:
    """Convert a normalized result dict back into an IssueResult model instance."""
    status = str(data.get("status") or "completed")
    if status not in ("completed", "needs_user", "failed"):
        status = "completed"
    raw_ticket = data.get("ticket")
    ticket: IssueTicket | None = None
    if isinstance(raw_ticket, IssueTicket):
        ticket = raw_ticket
    elif isinstance(raw_ticket, Mapping):
        try:
            ticket = IssueTicket.model_validate(raw_ticket)
        except Exception:
            ticket = None

    extra_kwargs: dict[str, Any] = {}
    if "approval_requests" in data:
        extra_kwargs["approval_requests"] = data["approval_requests"]
    if "citations" in data:
        extra_kwargs["citations"] = data["citations"]

    res = IssueResult(
        status=status,  # type: ignore[arg-type]
        ticket=ticket,
        message=str(data.get("message") or ""),
        warnings=list(data.get("warnings") or []),
        run_id=str(data.get("run_id") or fallback_run_id),
        trace=list(data.get("trace") or []),
        **extra_kwargs,
    )
    for k, v in extra_kwargs.items():
        try:
            object.__setattr__(res, k, v)
        except Exception:
            pass
    return res


def _can_prompt_interactively(interactive_flag: bool) -> bool:
    if interactive_flag:
        return True
    if builtins.input is not _ORIGINAL_INPUT:
        return True
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except Exception:
        return False


def _handle_pending_approvals(
    result: IssueResult,
    approvals: list[dict[str, Any]],
    *,
    parsed: argparse.Namespace,
    resumer: Callable[..., Any] | None = None,
) -> tuple[IssueResult | None, int | None]:
    """
    Display pending HITL approval request(s), collect a decision (via CLI flags or interactive prompt),
    and call `call_resume_run`.
    """
    req = approvals[0]
    req_id = str(req.get("request_id") or req.get("approval_id") or "")
    run_id = str(req.get("run_id") or result.run_id or req_id or "run-hitl")

    if not parsed.json_mode:
        sep = "=" * 72
        print("\n" + sep)
        print("🛑 [APPROVAL REQUIRED] Human-in-the-Loop Action Review")
        print(sep)
        print(f"  Approval ID : {req.get('approval_id')}")
        print(f"  Tool        : {req.get('tool_name')} ({req.get('action_type')})")
        print(f"  Risk Level  : {req.get('risk_level')}")
        print(f"  Reason      : {req.get('reason')}")
        preview = req.get("command_preview") or req.get("diff_preview")
        if preview:
            print(f"  Preview     : {preview}")
        print(f"  Input       : {json.dumps(req.get('editable_input') or {}, ensure_ascii=False)}")
        print(sep)

    decision_dict: dict[str, Any]

    if parsed.decision is not None:
        act = parsed.decision.strip().lower()
        if act not in ("approve", "reject", "edit"):
            sys.stderr.write(
                f"Input error: invalid --decision '{parsed.decision}'. Must be approve, reject, or edit.\n"
            )
            return None, EXIT_INPUT_ERROR
        decision_dict = {"decision": act, "request_id": req_id}
        if act == "edit":
            if not parsed.edit_payload:
                sys.stderr.write("Input error: --edit-payload is required when --decision is 'edit'.\n")
                return None, EXIT_INPUT_ERROR
            try:
                payload_obj = json.loads(parsed.edit_payload)
            except json.JSONDecodeError as exc:
                sys.stderr.write(f"Input error: invalid JSON in --edit-payload: {exc}\n")
                return None, EXIT_INPUT_ERROR
            if not isinstance(payload_obj, dict) or not payload_obj:
                sys.stderr.write("Input error: --edit-payload must be a non-empty JSON object.\n")
                return None, EXIT_INPUT_ERROR
            decision_dict["payload"] = payload_obj
    elif _can_prompt_interactively(parsed.interactive):
        try:
            raw_choice = input("Decision — [A]pprove / [R]eject / [E]dit (default: R): ").strip().lower()
        except KeyboardInterrupt:
            sys.stderr.write("\nInteractive mode stopped by the user.\n")
            return None, EXIT_INTERRUPT
        except EOFError:
            raw_choice = "r"

        if raw_choice in ("a", "approve"):
            decision_dict = {"decision": "approve", "request_id": req_id}
        elif raw_choice in ("e", "edit"):
            try:
                raw_json = input("Enter replacement JSON payload: ").strip()
            except KeyboardInterrupt:
                sys.stderr.write("\nInteractive mode stopped by the user.\n")
                return None, EXIT_INTERRUPT
            except EOFError:
                sys.stderr.write("\nInput error: missing replacement JSON payload for edit decision.\n")
                return None, EXIT_INPUT_ERROR

            try:
                parsed_payload = json.loads(raw_json)
            except json.JSONDecodeError as exc:
                sys.stderr.write(f"Input error: replacement payload is not valid JSON: {exc}\n")
                return None, EXIT_INPUT_ERROR
            if not isinstance(parsed_payload, dict) or not parsed_payload:
                sys.stderr.write("Input error: replacement payload must be a non-empty JSON object.\n")
                return None, EXIT_INPUT_ERROR
            decision_dict = {
                "decision": "edit",
                "request_id": req_id,
                "payload": parsed_payload,
            }
        elif raw_choice in ("", "r", "reject"):
            decision_dict = {"decision": "reject", "request_id": req_id}
        else:
            sys.stderr.write(f"Input error: unrecognised decision '{raw_choice}'.\n")
            return None, EXIT_INPUT_ERROR
    else:
        return result, None

    try:
        resumed_dict, trace = call_resume_run(
            run_id,
            decision_dict,
            resumer=resumer,
            original_payload=req.get("payload"),
            thread_id=parsed.resume or parsed.thread_id,
        )
    except BackendMissingError as e:
        sys.stderr.write(f"\n❌ BACKEND ERROR: {e}\n\n")
        return None, EXIT_BACKEND_MISSING
    except InvalidInputError as e:
        sys.stderr.write(f"\n❌ INPUT ERROR: {e}\n\n")
        return None, EXIT_INPUT_ERROR
    except (BackendExecutionError, NotFoundError, ConflictError) as e:
        sys.stderr.write(f"\n❌ EXECUTION ERROR: {e}\n\n")
        return None, EXIT_FAILED

    if trace and not resumed_dict.get("trace"):
        resumed_dict["trace"] = trace
    resumed_result = _dict_to_issue_result(resumed_dict, fallback_run_id=run_id)
    return resumed_result, None


def _run_cli(
    args: list[str] | None = None,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    *,
    resumer: Callable[..., Any] | None = None,
    rag_fn: Callable[..., Any] | None = None,
) -> int:
    """
    Main entry point of the CLI. Accepts an optional argument list and optional test doubles.

    Returns:
        int: The exit code.
    """
    from agent_system.interfaces.memory_cli import MEMORY_COMMAND, run_memory_command
    from agent_system.interfaces.task_cli import TASK_COMMANDS, run_task_command

    argv = sys.argv[1:] if args is None else list(args)
    if argv and argv[0] in TASK_COMMANDS:
        return run_task_command(argv)
    if argv and argv[0] == MEMORY_COMMAND:
        return run_memory_command(argv[1:])

    parser = build_parser()
    parsed = parser.parse_args(args)

    if parsed.resume and (parsed.dispatch or parsed.confirm_route):
        sys.stderr.write("Resume the existing checkpoint before requesting a new dispatch.\n")
        return EXIT_INPUT_ERROR

    if parsed.info:
        info = call_llm_info()
        if parsed.json_mode:
            sys.stdout.write(json.dumps({"llm": info}, ensure_ascii=False, indent=2) + "\n")
        else:
            print(f"LLM Provider: {info['provider']} | Model: {info['model']} | Offline: {info['is_offline']}")
        return EXIT_SUCCESS

    repo_path = parsed.repo_path

    # Handle Phase-3 UC-07 Unit Test Generation (--generate-tests)
    if parsed.generate_tests:
        repo_dir = Path(repo_path)
        if not repo_dir.exists() or not repo_dir.is_dir():
            sys.stderr.write(
                f"Input error: the target repository path does not exist or is not a directory: '{repo_path}'.\n"
            )
            return EXIT_INPUT_ERROR
        try:
            report = call_test_generation(
                {
                    "repo_path": str(repo_path),
                    "target_file": parsed.target_file,
                    "dotted_module": parsed.dotted_module,
                    "target_symbols": parsed.target_symbols,
                    "specification": parsed.specification,
                    "min_coverage_delta": parsed.min_coverage_delta,
                    "max_retries": parsed.max_retries,
                    "timeout": parsed.timeout,
                }
            )
        except InvalidInputError as e:
            sys.stderr.write(f"Input error: {e}\n")
            return EXIT_INPUT_ERROR
        except BackendMissingError as e:
            sys.stderr.write(f"\n❌ BACKEND ERROR: {e}\n\n")
            return EXIT_BACKEND_MISSING
        except BackendExecutionError as e:
            sys.stderr.write(f"\n❌ PIPELINE EXECUTION ERROR: {e}\n\n")
            return EXIT_FAILED

        if parsed.out_dir:
            out_dir = Path(parsed.out_dir).resolve()
            out_dir.mkdir(parents=True, exist_ok=True)
            run_id_str = str(report.get("run_id") or "uc07")
            (out_dir / f"report_{run_id_str}.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            if report.get("summary_markdown"):
                (out_dir / f"summary_{run_id_str}.md").write_text(
                    str(report["summary_markdown"]), encoding="utf-8"
                )
            inv_info = report.get("invariance") if isinstance(report.get("invariance"), Mapping) else {}
            if (
                report.get("status") in ("completed", "bug_detected")
                and inv_info.get("run_created_test_file")
                and report.get("generated_test_source")
                and report.get("generated_test_path")
            ):
                (out_dir / Path(str(report["generated_test_path"])).name).write_text(
                    str(report["generated_test_source"]), encoding="utf-8"
                )

        if parsed.json_mode:
            sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
            sys.stdout.flush()
        else:
            print(report.get("summary_markdown") or json.dumps(report, ensure_ascii=False, indent=2))
            if parsed.trace:
                print(json.dumps(report.get("trace") or [], ensure_ascii=False, indent=2))

        return EXIT_SUCCESS if report.get("status") in ("completed", "bug_detected") else EXIT_FAILED

    # Handle UC-09 grounded PR description & Keep-a-Changelog generation (--release-notes)
    if parsed.release_notes:
        from agent_system.subagents.release_notes_agent.__main__ import run_release_notes_cli

        rn_argv: list[str] = [
            "--repo-path",
            str(repo_path),
            "--base",
            str(parsed.base_ref),
            "--head",
            str(parsed.head_ref),
            "--version-tag",
            str(parsed.version_tag),
        ]
        if parsed.release_date:
            rn_argv.extend(["--release-date", str(parsed.release_date)])
        for raw_iss in parsed.linked_issues or []:
            rn_argv.extend(["--issue", str(raw_iss)])
        if parsed.out_dir:
            rn_argv.extend(["--out-dir", str(parsed.out_dir)])
        if parsed.json_mode:
            rn_argv.append("--json")
        if parsed.trace:
            rn_argv.append("--trace")
        return run_release_notes_cli(rn_argv)

    # Handle UC-10 behavior-preserving safe refactor (--safe-refactor / --refactor-resume)
    if parsed.safe_refactor or parsed.refactor_resume:
        if parsed.safe_refactor and parsed.refactor_resume:
            sys.stderr.write("Input error: --safe-refactor and --refactor-resume cannot be used together.\n")
            return EXIT_INPUT_ERROR
        from agent_system.subagents.safe_refactor_agent.__main__ import run_safe_refactor_cli

        sr_argv: list[str] = []
        if parsed.refactor_resume:
            sr_argv.extend(["--resume", str(parsed.refactor_resume)])
            if parsed.decision:
                sr_argv.extend(["--decision", str(parsed.decision)])
            if parsed.approver:
                sr_argv.extend(["--approver", str(parsed.approver)])
            if parsed.request_id:
                sr_argv.extend(["--request-id", str(parsed.request_id)])
            if parsed.edit_payload:
                sr_argv.extend(["--edit-payload", str(parsed.edit_payload)])
            if parsed.checkpoint_db_path:
                sr_argv.extend(["--checkpoint-db", str(parsed.checkpoint_db_path)])
        else:
            sr_argv.extend(["--repo-path", str(repo_path)])
            if parsed.refactor_goal:
                sr_argv.extend(["--goal", str(parsed.refactor_goal)])
            for sc in parsed.refactor_scopes or []:
                sr_argv.extend(["--scope", str(sc)])
            if parsed.target_symbols:
                if len(parsed.target_symbols) > 1:
                    sys.stderr.write("Input error: --safe-refactor accepts at most one --symbol.\n")
                    return EXIT_INPUT_ERROR
                sr_argv.extend(["--symbol", str(parsed.target_symbols[0])])
            if parsed.refactor_new_name:
                sr_argv.extend(["--new-name", str(parsed.refactor_new_name)])
            if parsed.allow_api_change:
                sr_argv.append("--allow-api-change")
            if parsed.thread_id:
                sr_argv.extend(["--thread-id", str(parsed.thread_id)])
            if parsed.approver:
                sr_argv.extend(["--approver", str(parsed.approver)])
            if parsed.audit_log_path:
                sr_argv.extend(["--audit-log", str(parsed.audit_log_path)])
            if parsed.checkpoint_db_path:
                sr_argv.extend(["--checkpoint-db", str(parsed.checkpoint_db_path)])
            if parsed.keep_workspace:
                sr_argv.append("--keep-workspace")
        if parsed.json_mode:
            sr_argv.append("--json")
        if parsed.trace:
            sr_argv.append("--trace")
        return run_safe_refactor_cli(sr_argv)

    # Handle Phase-2 RAG Codebase Q&A (--query / -q)
    if parsed.query is not None:
        if not parsed.query.strip():
            sys.stderr.write("Input error: the query (--query or -q) must not be empty.\n")
            return EXIT_INPUT_ERROR

        repo_dir = Path(repo_path)
        if not repo_dir.exists() or not repo_dir.is_dir():
            sys.stderr.write(
                f"Input error: the target repository path does not exist or is not a directory: '{repo_path}'.\n"
            )
            return EXIT_INPUT_ERROR

        try:
            rag_out = call_rag_query(
                parsed.query,
                repo_path=str(repo_path),
                top_k=parsed.top_k,
                rag_fn=rag_fn,
            )
        except BackendMissingError as e:
            if parsed.json_mode:
                err_obj = {
                    "status": "failed",
                    "error": "backend_missing",
                    "message": str(e),
                    "exit_code": EXIT_BACKEND_MISSING,
                }
                sys.stderr.write(json.dumps(err_obj, ensure_ascii=False, indent=2) + "\n")
            else:
                sys.stderr.write(f"\n❌ BACKEND ERROR: {e}\n\n")
            return EXIT_BACKEND_MISSING
        except InvalidInputError as e:
            sys.stderr.write(f"Input error: {e}\n")
            return EXIT_INPUT_ERROR
        except Exception as e:
            sys.stderr.write(f"\n❌ PIPELINE EXECUTION ERROR: {e}\n\n")
            return EXIT_FAILED

        if parsed.json_mode:
            sys.stdout.write(json.dumps(rag_out, ensure_ascii=False, indent=2) + "\n")
            sys.stdout.flush()
        else:
            render_rag_human_result(rag_out, show_trace=parsed.trace)
        return EXIT_SUCCESS

    title = parsed.title
    description = parsed.description
    clarified_text = parsed.clarified_text

    if parsed.sample:
        sample = load_sample_issue(parsed.sample)
        if sample is None:
            sys.stderr.write(
                f"Error: sample issue with ID '{parsed.sample}' not found.\n"
                f"Check the list in examples/sample_issues.json.\n"
            )
            return EXIT_INPUT_ERROR
        if not title:
            title = sample.get("title")
        if not description:
            description = sample.get("description")
        if not clarified_text and sample.get("clarified_text"):
            clarified_text = sample.get("clarified_text")
        if parsed.repo_path == "." and sample.get("repo_path"):
            repo_path = sample.get("repo_path")

    request = None
    if parsed.resume is not None:
        if title or description or clarified_text or parsed.sample or repo_path != ".":
            sys.stderr.write("Input error: --resume uses the issue already stored in the checkpoint.\n")
            return EXIT_INPUT_ERROR
    else:
        if not title or not title.strip():
            sys.stderr.write("Input error: the issue title (--title or -t) must not be empty.\n")
            return EXIT_INPUT_ERROR
        if not description or not description.strip():
            sys.stderr.write("Input error: the issue description (--description or -d) must not be empty.\n")
            return EXIT_INPUT_ERROR
        repo_dir = Path(repo_path)
        if not repo_dir.exists() or not repo_dir.is_dir():
            sys.stderr.write(
                f"Input error: the target repository path does not exist or is not a directory: '{repo_path}'.\n"
            )
            return EXIT_INPUT_ERROR
        request = IssueRequest(
            title=title.strip(),
            description=description.strip(),
            repo_path=str(repo_path),
            clarified_text=clarified_text.strip() if clarified_text else None,
        )

    def _dispatch_request(req: IssueRequest | None) -> tuple[IssueResult | None, int | None]:
        try:
            res = call_agent(req, processor=processor, thread_id=parsed.resume or parsed.thread_id)
            return res, None
        except BackendMissingError as e:
            if parsed.json_mode:
                err_obj = {
                    "status": "failed",
                    "error": "backend_missing",
                    "message": str(e),
                    "exit_code": EXIT_BACKEND_MISSING,
                }
                sys.stderr.write(json.dumps(err_obj, ensure_ascii=False, indent=2) + "\n")
            else:
                sys.stderr.write(f"\n❌ BACKEND ERROR: {e}\n\n")
            return None, EXIT_BACKEND_MISSING
        except BackendExecutionError as e:
            if parsed.json_mode:
                err_obj = {
                    "status": "failed",
                    "error": "backend_execution_error",
                    "message": str(e),
                    "exit_code": EXIT_FAILED,
                }
                sys.stderr.write(json.dumps(err_obj, ensure_ascii=False, indent=2) + "\n")
            else:
                sys.stderr.write(f"\n❌ PIPELINE EXECUTION ERROR: {e}\n\n")
            return None, EXIT_FAILED
        except KeyboardInterrupt:
            sys.stderr.write("\nCancelled by the user (Ctrl+C).\n")
            return None, EXIT_INTERRUPT

    result, exit_code = _dispatch_request(request)
    if exit_code is not None or result is None:
        return exit_code if exit_code is not None else EXIT_FAILED

    raw_approvals = get_approval_requests(result)
    if raw_approvals:
        normalized_approvals = [
            normalize_approval_request(r, run_id=result.run_id)
            for r in raw_approvals
        ]
        resumed_res, approval_exit = _handle_pending_approvals(
            result,
            normalized_approvals,
            parsed=parsed,
            resumer=resumer,
        )
        if approval_exit is not None or resumed_res is None:
            return approval_exit if approval_exit is not None else EXIT_FAILED
        result = resumed_res
    elif (
        parsed.interactive
        and request is not None
        and result.status == "needs_user"
        and not parsed.json_mode
    ):
        render_human_result(result, show_trace=parsed.trace)
        print("💡 The agent needs more information to process this issue.")
        try:
            user_response = input("👉 Enter your clarification (press Enter to send): ").strip()
        except (KeyboardInterrupt, EOFError):
            sys.stderr.write("\nInteractive mode stopped by the user.\n")
            return EXIT_INTERRUPT

        if user_response:
            print("\nResubmitting the request with your clarification...")
            new_request = IssueRequest(
                title=request.title,
                description=request.description,
                repo_path=request.repo_path,
                clarified_text=user_response,
            )
            followup_result, followup_exit_code = _dispatch_request(new_request)
            if followup_exit_code is not None or followup_result is None:
                return followup_exit_code if followup_exit_code is not None else EXIT_FAILED
            result = followup_result
            request = new_request

    if (parsed.dispatch or parsed.confirm_route) and request is not None:
        from agent_system.orchestrator.issue_routes import dispatch_ticket
        from agent_system.orchestrator.process import get_llm_client

        confirmed = parsed.dispatch
        if (parsed.confirm_route and result.status == "completed" and result.ticket
                and result.ticket.route in {"fix", "answer", "implement"} and not result.approval_requests):
            print(f"Dispatch '{result.ticket.route}' for {request.repo_path}? [y/N]", file=sys.stderr)
            try:
                confirmed = input().strip().lower() in {"y", "yes"}
            except (EOFError, KeyboardInterrupt):
                confirmed = False
        routed = dispatch_ticket(request, result, llm=get_llm_client(), confirmed=confirmed)
        if parsed.json_mode:
            print(routed.model_dump_json(indent=2))
        else:
            render_human_result(routed.triage, show_trace=parsed.trace)
            print(routed.message)
            if routed.task:
                print(f"Feature task {routed.task.task_id}: {routed.task.status}")
                for step in routed.task.next_steps:
                    print(step)
            if routed.repair and routed.repair.diff:
                print(routed.repair.diff)
        if routed.status in {"needs_user", "blocked", "running"}:
            return EXIT_NEEDS_USER
        return EXIT_SUCCESS if routed.status in {"completed", "rejected"} else EXIT_FAILED

    # Validate any citations attached to result against repo_path
    norm_res_dict = normalize_issue_result(result)
    cits = norm_res_dict.get("citations")
    if isinstance(cits, Sequence) and not isinstance(cits, (str, bytes)):
        valid_cits, _ = validate_citations_against_repo(cits, str(repo_path))
        try:
            object.__setattr__(result, "citations", valid_cits)
        except Exception:
            pass

    if parsed.json_mode:
        # Only pure JSON goes to stdout so the output stays machine-parseable
        sys.stdout.write(result.model_dump_json(indent=2) + "\n")
        sys.stdout.flush()
    else:
        render_human_result(result, show_trace=parsed.trace)

    if result.status == "completed":
        return EXIT_SUCCESS
    elif result.status == "needs_user":
        return EXIT_NEEDS_USER
    else:
        return EXIT_FAILED


def run_cli(args=None, processor=None, *, resumer=None, rag_fn=None) -> int:
    from contextlib import nullcontext
    from agent_system.core.trace import subscribe_trace

    progress = "--progress" in (sys.argv[1:] if args is None else args)

    def on_event(event):
        print(f"[agent] {event['step']}", file=sys.stderr, flush=True)

    with subscribe_trace(on_event) if progress else nullcontext():
        return _run_cli(args, processor, resumer=resumer, rag_fn=rag_fn)


def main() -> None:
    """Entry point when run as a command-line module."""
    try:
        code = run_cli()
        sys.exit(code)
    except KeyboardInterrupt:
        sys.stderr.write("\nProgram stopped by the user (Ctrl+C).\n")
        sys.exit(EXIT_INTERRUPT)


if __name__ == "__main__":
    main()
