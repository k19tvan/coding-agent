"""Opt-in UC-01 -> UC-04 dispatch: only a confirmed `implement` ticket starts a feature task."""

from pydantic import BaseModel, ConfigDict

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import LLMClient
from agent_system.subagents.feature_agent import (
    FeatureAgent,
    FeatureAgentConfig,
    FeatureTaskReport,
    FeatureTaskRequest,
)


class RoutedFeatureOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    triage: IssueResult
    task: FeatureTaskReport | None = None
    message: str


def dispatch_implement(
    triage: IssueResult, issue: IssueRequest, *, llm: LLMClient, confirmed: bool = False,
    task_id: str | None = None, agent: FeatureAgent | None = None, config: FeatureAgentConfig | None = None,
) -> RoutedFeatureOutcome:
    """Start the feature agent in a persistent workspace copy once the caller confirmed it.

    The confirmation is NOT tool approval: the sandbox tools still enforce HITL themselves.
    """
    if (
        triage.status != "completed" or triage.ticket is None
        or triage.ticket.route != "implement" or triage.approval_requests
    ):
        return RoutedFeatureOutcome(triage=triage, message="No completed implement route to dispatch.")
    if not confirmed:
        return RoutedFeatureOutcome(triage=triage, message="Confirm the task before the agent edits a workspace copy.")
    ticket = triage.ticket
    request = FeatureTaskRequest(
        issue=issue, acceptance_criteria=ticket.acceptance_criteria[:20], affected_files=ticket.affected_files[:20],
    )
    runner = agent or FeatureAgent(llm, config=config)
    report = runner.start(request, task_id)
    return RoutedFeatureOutcome(triage=triage, task=report, message=report.stop_reason or report.status)


def process_issue_and_implement(
    issue: IssueRequest, *, llm: LLMClient, confirmed: bool = False, task_id: str | None = None,
    agent: FeatureAgent | None = None, config: FeatureAgentConfig | None = None, checkpoint_path=None,
) -> RoutedFeatureOutcome:
    """Explicit application entry point, without changing IssueTicket or HTTP schemas."""
    from agent_system.orchestrator.process import process_issue

    triage = process_issue(issue, llm=llm, checkpoint_path=checkpoint_path)
    return dispatch_implement(
        triage, issue, llm=llm, confirmed=confirmed, task_id=task_id, agent=agent, config=config,
    )
