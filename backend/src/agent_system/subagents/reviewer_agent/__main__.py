"""Run a read-only UC-06 review against a Git checkout or supplied diff."""

import argparse
import json
from pathlib import Path

from . import ReviewerAgent, coordinate_review


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--diff", type=Path, help="Full unified diff to review")
    source.add_argument("--ref", default="HEAD", help="Git base or range")
    parser.add_argument("--revised-diff", type=Path, help="Full Coder revision against the same base")
    args = parser.parse_args()
    try:
        reviewer = ReviewerAgent(args.repo)
        diff = args.diff.read_text(encoding="utf-8") if args.diff else reviewer.workspace_diff(args.ref)
        revise = None
        if args.revised_diff:
            def revise(previous, report):
                return args.revised_diff.read_text(encoding="utf-8")
        result = coordinate_review(reviewer, diff, revise=revise)
        print(json.dumps({**result.model_dump(), "trace": reviewer.trace.steps}, ensure_ascii=False, indent=2))
        return 0 if result.status == "approved" else 1
    except Exception as exc:
        parser.exit(2, f"Review could not start ({type(exc).__name__})\n")


if __name__ == "__main__":
    raise SystemExit(main())
