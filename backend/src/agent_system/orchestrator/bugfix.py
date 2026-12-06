"""Opt-in UC-01 -> UC-03 dispatch; existing chat/triage remains read-only by default."""

from pydantic import BaseModel, ConfigDict

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import LLMClient
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixConfig, BugFixReport, BugFixRequest
from agent_system.subagents.bugfix_agent.ports import ContextProvider, RepairBackend


class RoutedFixOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    triage: IssueResult
    repair: BugFixReport | None = None
    message: str


def dispatch_fix(
    triage: IssueResult, request: BugFixRequest, *, llm: LLMClient,
    backend: RepairBackend | None = None, confirmed: bool = False,
    context: ContextProvider | None = None, config: BugFixConfig | None = None,
) -> RoutedFixOutcome:
    """The caller must explicitly confirm repair in a host-selected isolated workspace.

    This confirmation is NOT tool approval: T03 must still enforce HITL.
    Other routes remain the responsibility of T17.
    """
    if (
        triage.status != "completed" or triage.ticket is None
        or triage.ticket.route != "fix" or triage.approval_requests
    ):
        return RoutedFixOutcome(triage=triage, message="No completed fix route to dispatch.")
    if not confirmed:
        return RoutedFixOutcome(triage=triage, message="Confirm repair in an isolated workspace first.")
    trace = TraceRecorder(triage.run_id)
    trace.steps = list(triage.trace)
    trace.add("route_dispatch", selected="fix", target="bugfix_agent", confirmed=True)
    report = BugFixAgent(llm, backend, context=context, config=config).run(request, trace)
    return RoutedFixOutcome(triage=triage, repair=report, message=report.stop_reason)


def process_issue_and_fix(
    issue: IssueRequest, *, llm: LLMClient, backend: RepairBackend | None = None,
    confirmed: bool = False, selector: list[str] | None = None,
    config: BugFixConfig | None = None, context: ContextProvider | None = None,
    checkpoint_path=None,
) -> RoutedFixOutcome:
    """Explicit application entry point, without changing IssueTicket or HTTP schemas."""
    from agent_system.orchestrator.process import process_issue

    triage = process_issue(issue, llm=llm, checkpoint_path=checkpoint_path)
    request = BugFixRequest(issue=issue, selector=selector or [])
    return dispatch_fix(
        triage, request, llm=llm, backend=backend, confirmed=confirmed,
        context=context, config=config,
    )
