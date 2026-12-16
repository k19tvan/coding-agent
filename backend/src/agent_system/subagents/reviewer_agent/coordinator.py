"""The host owns the Coder callback. The reviewer never receives Coder permissions."""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from .agent import ReviewerAgent
from .contracts import ReviewReport
from .diff import ReviewError


class ReviewOutcome(BaseModel):
    status: Literal["approved", "needs_revision", "needs_human"]
    reports: list[ReviewReport]
    reason: str | None = None


def coordinate_review(reviewer: ReviewerAgent, diff: str, *,
                      revise: Callable[[str, ReviewReport], str] | None = None,
                      task_context: str = "") -> ReviewOutcome:
    """Revise once against the same base and review the complete replacement diff."""
    reports = []
    for round_number in (1, 2):
        try:
            report = (reviewer.review(diff, round_number=round_number, task_context=task_context)
                      if task_context else reviewer.review(diff, round_number=round_number))
        except Exception as exc:
            reason = f"Review unavailable ({type(exc).__name__})"
            break
        reports.append(report)
        if report.verdict == "approve":
            return ReviewOutcome(status="approved", reports=reports)
        if round_number == 2:
            reason = "Changes remain after two reviews"
            break
        if revise is None:
            return ReviewOutcome(status="needs_revision", reports=reports)
        reviewer.trace.add("coder_revision", round=round_number, next_round=round_number + 1)
        try:
            diff = revise(diff, report.model_copy(deep=True))
            if not isinstance(diff, str):
                raise ReviewError("Coder must return a complete replacement diff")
        except Exception as exc:
            reason = f"Coder revision unavailable ({type(exc).__name__})"
            break
    reviewer.trace.add("human_handoff", round=round_number, reason=reason)
    return ReviewOutcome(status="needs_human", reports=reports, reason=reason)
