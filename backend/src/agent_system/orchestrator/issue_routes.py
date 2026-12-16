"""Dispatch a validated UC-01 ticket after a host confirmation."""

from typing import Literal

from pydantic import BaseModel, Field

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import LLMClient
from agent_system.core.trace import RUN_SUMMARY, TraceRecorder
from agent_system.orchestrator.feature import dispatch_implement
from agent_system.subagents.feature_agent import FeatureTaskReport
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixConfig, BugFixReport, BugFixRequest
from agent_system.subagents.bugfix_agent.backend import create_backend
from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.issue_agent.validation.path_guard import check_affected_files
from agent_system.subagents.rag_agent import query_codebase


class RouteOutcome(BaseModel):
    triage: IssueResult
    status: Literal["completed", "needs_user", "failed", "unsupported", "rejected", "running", "blocked"]
    message: str
    repair: BugFixReport | None = None
    task: FeatureTaskReport | None = None
    citations: list[dict] = Field(default_factory=list)


def dispatch_ticket(request: IssueRequest, triage: IssueResult, *, llm: LLMClient,
                    confirmed: bool = False, repair_config: BugFixConfig | None = None) -> RouteOutcome:
    trace = TraceRecorder(triage.run_id)
    trace.steps = [s for s in triage.trace if s.get("step") != RUN_SUMMARY]
    ticket = triage.ticket
    route = ticket.route if ticket else None
    outcome = RouteOutcome(triage=triage, status=triage.status, message=triage.message)
    try:
        if triage.approval_requests and triage.status != "failed":
            outcome.status = "needs_user"
        elif triage.status == "failed":
            pass  # Existing HITL and failure outcomes take precedence over ticket routing.
        elif ticket is None:
            if triage.status == "completed":
                outcome.status, outcome.message = "failed", "Triage returned no ticket."
        elif route == "ask_user":
            outcome.status = "needs_user"
            outcome.message = "\n".join(ticket.clarification_questions) or triage.message
        elif triage.status != "completed":
            pass
        elif route == "reject":
            outcome.status, outcome.message = "rejected", ticket.summary
        elif not confirmed:
            outcome.status, outcome.message = "needs_user", f"Confirmation required for route {route}."
        else:
            _, invalid, _ = check_affected_files(ticket.affected_files, request.repo_path)
            if invalid:
                raise ValueError("Invalid affected file in routed ticket")
            if route == "answer":
                trace.add("route_dispatch", selected=route, target="qa_agent")
                question = "\n".join(filter(None, [request.title, request.description, request.clarified_text]))
                answer = query_codebase(question, request.repo_path, top_k=15, trace=trace, llm=llm)
                outcome.message, outcome.citations = answer["answer"], answer["citations"]
            elif route == "implement":
                trace.add("route_dispatch", selected=route, target="feature_agent")
                routed = dispatch_implement(triage, request, llm=llm, confirmed=confirmed)
                if routed.task is None:
                    raise RuntimeError("Confirmed feature dispatch returned no task")
                task = routed.task
                outcome.task, outcome.status, outcome.message = task, task.status, routed.message
                trace.add("feature_task_result", task_id=task.task_id, child_run_id=task.run_id,
                          status=task.status, stop_reason=task.stop_reason)
            elif route == "fix":
                with Workspace.create(request.repo_path) as workspace:
                    backend = create_backend(workspace.root, triage.run_id)
                    trace.add("route_dispatch", selected=route, target="bugfix_agent")
                    issue = request.model_copy(update={"repo_path": str(workspace.root)})
                    repair = BugFixAgent(llm, backend, config=repair_config).run(BugFixRequest(issue=issue), trace)
                    from .handoff import review_repair
                    repair = review_repair(repair, request.repo_path, trace, llm,
                                           task_context=request.title + "\n" + request.description)
                    outcome.repair = repair
                    outcome.message = repair.stop_reason
                    outcome.status = {"success": "completed", "needs_user": "needs_user"}.get(repair.status, "failed")
    except Exception as exc:
        trace.add("dispatch_error", error_type=type(exc).__name__)
        outcome.status, outcome.message = "failed", f"Dispatch failed ({type(exc).__name__})."
    trace.steps[:] = [s for s in trace.steps if s["step"] != RUN_SUMMARY]
    trace.add("route_outcome", selected=route, status=outcome.status)
    trace.finish_run(outcome.status)
    trace.write()
    outcome.triage = triage.model_copy(update={"trace": trace.steps})
    return outcome
