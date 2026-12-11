"""Standalone CLI entry point for UC-07 (`python -m agent_system.subagents.test_generation_agent`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from pydantic import ValidationError

from agent_system.subagents.test_generation_agent.agent import generate_unit_tests
from agent_system.subagents.test_generation_agent.contracts import TestGenerationRequest


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m agent_system.subagents.test_generation_agent",
        description="UC-07 Unit Test Generation Subagent CLI",
    )
    parser.add_argument("--repo-path", default=".", help="Path to target Python repository")
    parser.add_argument("--target", dest="target_file", default=None, help="Workspace-relative target .py file")
    parser.add_argument("--dotted-module", default=None, help="Dotted Python module path (e.g. pkg.mod)")
    parser.add_argument(
        "--symbol",
        dest="symbols",
        action="append",
        default=None,
        help="Target public symbol name (repeatable)",
    )
    parser.add_argument("--spec", dest="specification", default=None, help="Inline spec text or workspace-relative spec path")
    parser.add_argument("--min-coverage-delta", type=float, default=20.0, help="Minimum module line coverage delta (pp)")
    parser.add_argument("--max-retries", type=int, default=2, help="Maximum bounded repair retries (0-5)")
    parser.add_argument("--timeout", type=int, default=120, help="Timeout in seconds per pytest run")
    parser.add_argument("--out-dir", default=None, help="Optional directory to save report artifacts")
    parser.add_argument("--enable-mutation", action="store_true", help="Enable opt-in bounded AST mutation check")
    parser.add_argument("--max-mutants", type=int, default=10, help="Maximum mutants when --enable-mutation is set (1-50)")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Print full TestGenerationReport JSON")
    parser.add_argument("--trace", action="store_true", help="Print structured trace steps in text output")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        request = TestGenerationRequest(
            repo_path=args.repo_path,
            target_file=args.target_file,
            dotted_module=args.dotted_module,
            target_symbols=args.symbols,
            specification=args.specification,
            min_coverage_delta=args.min_coverage_delta,
            max_retries=args.max_retries,
            timeout=args.timeout,
            enable_mutation_check=args.enable_mutation,
            max_mutants=args.max_mutants,
        )
    except ValidationError as exc:
        if args.as_json:
            print(json.dumps({"status": "failed", "error_code": "invalid_request", "message": str(exc)}, indent=2))
        else:
            print(f"Invalid arguments: {exc}", file=sys.stderr)
        return 2

    report = generate_unit_tests(request)

    if args.out_dir:
        out_dir = Path(args.out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"report_{report.run_id}.json").write_text(
            report.model_dump_json(indent=2), encoding="utf-8"
        )
        (out_dir / f"summary_{report.run_id}.md").write_text(
            report.summary_markdown, encoding="utf-8"
        )
        if (
            report.status in {"completed", "bug_detected"}
            and report.invariance is not None
            and report.invariance.run_created_test_file
            and report.generated_test_source
            and report.generated_test_path
        ):
            test_filename = Path(report.generated_test_path).name
            (out_dir / test_filename).write_text(report.generated_test_source, encoding="utf-8")

    if args.as_json:
        print(report.model_dump_json(indent=2))
    else:
        print(report.summary_markdown)
        if args.trace:
            print("## Trace Steps")
            print(json.dumps(report.trace, ensure_ascii=False, indent=2))

    return 0 if report.status in {"completed", "bug_detected"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
