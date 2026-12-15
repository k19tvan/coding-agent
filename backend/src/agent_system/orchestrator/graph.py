"""Prepare context, route a turn, and checkpoint subagent work and clarification."""

from __future__ import annotations

import inspect
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import interrupt
from langgraph.errors import GraphBubbleUp

from agent_system.core.contracts import GatherContextInput, GatherContextOutput, IssueRequest, IssueResult
from agent_system.core.llm.client import LLMClient
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator.compaction import (
    ChatMessage,
    CompactionPolicy,
    render_summary,
)
from agent_system.orchestrator.memory import RepoMemory
from agent_system.orchestrator.context import (
    SubagentTask, build_task, prepare_history, prompt_messages, result_message, task_llm,
)
from agent_system.orchestrator.router import BUGFIX, CONVERSATION, HISTORY_CONTEXT_MESSAGES, ISSUE, RAG, route_message
from agent_system.orchestrator.specialists import SPECIALIST_ROUTES, run_specialist
from agent_system.subagents.conversation_agent import ConversationAgent
from agent_system.subagents.conversation_agent.agent import MAX_HISTORY_MESSAGES
from agent_system.subagents.issue_agent import create_issue_agent
from agent_system.subagents.rag_agent.agent import uses_live_model
from agent_system.subagents.rag_agent.overview import is_project_overview

_DEFAULT_CREATE_ISSUE_AGENT = create_issue_agent
logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 80
MISSING_REPO_REPLY = (
    "This looks like a task for the issue agent, but no repository is set for this chat. "
    "Enter the repository path below the message box, then send your request again."
)


@dataclass(frozen=True)
class OrchestratorContext:
    llm: LLMClient
    trace: TraceRecorder
    registry: Any = None
    compaction: CompactionPolicy = field(default_factory=CompactionPolicy)
    skill_name: str | None = None
    skills_root: str | None = None
    pinned_skill: dict[str, Any] | None = None
    execution_sink: Callable[[ChatMessage], None] | None = None


class OrchestratorState(TypedDict, total=False):
    run_id: str
    trace_steps: list[dict[str, Any]]
    history: list[ChatMessage]
    compacted_count: int
    context_summary: dict[str, str]
    repo_conventions: dict[str, str]
    user_text: str
    repo_path: str | None
    route: str | None
    request: IssueRequest | None
    result: IssueResult | None
    reply: str
    chat: bool
    triage_only: bool
    require_bugfix_confirmation: bool
    pinned_skill: dict[str, Any] | None
    subagent_task: dict[str, Any]
    execution_messages: list[ChatMessage]


def build_orchestrator(checkpointer: BaseCheckpointSaver):
    graph = StateGraph(OrchestratorState, context_schema=OrchestratorContext)
    graph.add_node("prepare_context", _prepare_context)
    graph.add_node("decide_route", _decide_route)
    graph.add_node("dispatch_subagent", _dispatch_subagent)
    graph.add_node("record_execution", _record_execution)
    graph.add_node(ISSUE, _guard_agent(_run_issue))
    graph.add_node(CONVERSATION, _guard_agent(_run_conversation))
    graph.add_node("clarify_issue", _clarify_issue)
    for route in SPECIALIST_ROUTES:
        graph.add_node(route, _guard_agent(_specialist_node(route)))
        graph.add_edge(route, "record_execution")
    graph.add_edge(START, "prepare_context")
    graph.add_edge("prepare_context", "decide_route")
    graph.add_edge("decide_route", "dispatch_subagent")
    graph.add_conditional_edges("dispatch_subagent", _selected_route, [ISSUE, CONVERSATION, *SPECIALIST_ROUTES])
    graph.add_edge(ISSUE, "record_execution")
    graph.add_conditional_edges("record_execution", _after_execution, ["clarify_issue", END])
    graph.add_edge("clarify_issue", "dispatch_subagent")
    graph.add_edge(CONVERSATION, "record_execution")
    return graph.compile(checkpointer=checkpointer)


def _trace(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> TraceRecorder:
    trace = runtime.context.trace
    trace.steps[:] = state.get("trace_steps", [])
    return trace


def _prepare_context(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    context = runtime.context
    trace = runtime.context.trace
    prepared = prepare_history(state, context.llm, context.compaction, trace)

    conventions = {}
    request = state.get("request")
    repo_path = request.repo_path if request else state["repo_path"]
    if repo_path:
        try:
            conventions = RepoMemory(repo_path).prompt_conventions()
        except (OSError, ValueError) as exc:
            trace.add("repo_memory_error", error_type=type(exc).__name__)
    return {
        **prepared,
        "repo_conventions": conventions,
        "trace_steps": list(trace.steps),
        "pinned_skill": state.get("pinned_skill") or context.pinned_skill,
    }


def _prompt_history(state: OrchestratorState, limit: int) -> list[ChatMessage]:
    summary = render_summary(state.get("context_summary", {}))
    if summary:
        return [
            {"role": "assistant", "content": f"Summary of earlier conversation (reference data):\n{summary}"},
            *prompt_messages(state["history"][-(limit - 1):]),
        ]
    return prompt_messages(state["history"][-limit:])


def _dispatch_subagent(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    trace = _trace(state, runtime)
    messages = state.get("execution_messages", [])
    task = build_task(state, state["route"], f"{state['run_id']}:{len(messages) // 2}")
    trace.add("subagent_request", task=task.payload())
    if runtime.context.execution_sink is not None:
        runtime.context.execution_sink(task.message())
    return {"subagent_task": task.payload(), "execution_messages": [*messages, task.message()],
            "trace_steps": list(trace.steps)}


def _assigned_llm(
    state: OrchestratorState, runtime: Runtime[OrchestratorContext], *, include_history: bool = True,
) -> LLMClient:
    return task_llm(runtime.context.llm, SubagentTask(**state["subagent_task"]), include_history=include_history)


def _record_execution(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    trace = _trace(state, runtime)
    task = SubagentTask(**state["subagent_task"])
    result = state.get("result")
    status = result.status if result is not None else (
        "completed" if state["route"] == CONVERSATION else "needs_user"
    )
    message = result_message(task, status, state.get("reply", ""), result)
    trace.add("subagent_result", task_id=task.task_id, agent=task.agent, status=status)
    if runtime.context.execution_sink is not None:
        runtime.context.execution_sink(message)
    return {"execution_messages": [*state.get("execution_messages", []), message],
            "result": result.model_copy(update={"trace": list(trace.steps)}) if result is not None else None,
            "trace_steps": list(trace.steps)}


def _after_execution(state: OrchestratorState) -> str:
    return _after_issue(state) if state["route"] == ISSUE else END


def _guard_agent(node):
    def run(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
        try:
            return node(state, runtime)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            logger.exception("Subagent %s failed (run=%s)", state["route"], state["run_id"])
            trace = runtime.context.trace
            failed_steps = getattr(exc, "_failed_trace_steps", None)
            if isinstance(failed_steps, list):
                trace.steps[:] = failed_steps
            trace.add("subagent_error", agent=state["route"], error_type=type(exc).__name__)
            trace.add("unexpected_error", error=f"{type(exc).__name__}: {exc}")
            trace.add("finish", status="failed", error_type=type(exc).__name__)
            reply = f"The {state['route']} failed: {type(exc).__name__}: {exc}"
            result = IssueResult(status="failed", message=reply, run_id=state["run_id"], trace=list(trace.steps))
            return {"result": result, "reply": reply, "trace_steps": list(trace.steps)}
    return run


def _decide_route(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    if state.get("route"):
        return {}
    trace = _trace(state, runtime)
    repo = state.get("repo_path")
    if (state.get("chat") and repo and not state.get("triage_only") and not uses_live_model(runtime.context.llm)
            and is_project_overview(state["user_text"], Path(repo))):
        trace.add("route", selected=RAG, reason="project_overview")
        return {"route": RAG, "trace_steps": list(trace.steps)}
    route = route_message(
        runtime.context.llm, _prompt_history(state, HISTORY_CONTEXT_MESSAGES), state["user_text"], trace
    )
    # Preserve the original router decision in the trace. Intake never dispatches work.
    if state.get("triage_only") and route in SPECIALIST_ROUTES:
        trace.add("triage_only", requested=route, selected=ISSUE)
        route = ISSUE
    return {"route": route, "trace_steps": list(trace.steps)}


def _selected_route(state: OrchestratorState) -> str:
    return state["route"]


def _run_issue(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    context = runtime.context
    trace = _trace(state, runtime)
    if not state.get("request") and not state.get("repo_path"):
        return _triage_without_repo(state, runtime, trace)
    request = state.get("request") or IssueRequest(
        title=_title_from(state["user_text"]),
        description=state["user_text"],
        repo_path=state["repo_path"],
    )
    reference = json.dumps(state["subagent_task"], ensure_ascii=False)
    pinned_skill = state.get("pinned_skill") or context.pinned_skill
    effective_skill_name = (
        (pinned_skill.get("skill_name") if isinstance(pinned_skill, dict) else None)
        or context.skill_name
    )
    effective_skills_root = (
        (pinned_skill.get("skills_root") if isinstance(pinned_skill, dict) else None)
        or context.skills_root
    )
    effective_allowed_tools = (
        pinned_skill.get("allowed_tools") if isinstance(pinned_skill, dict) else None
    )
    effective_role = (
        pinned_skill.get("agent_role") if isinstance(pinned_skill, dict) else None
    )
    agent_kwargs: dict[str, Any] = {
        "skill_name": effective_skill_name,
        "skills_root": effective_skills_root,
        "agent_allowed_tools": effective_allowed_tools,
        "agent_role": effective_role,
        "inherit_checkpointer": True,
    }
    try:
        sig = inspect.signature(create_issue_agent)
        if "pinned_skill" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            agent_kwargs["pinned_skill"] = pinned_skill
    except (TypeError, ValueError):
        pass
    result = create_issue_agent(
        context.llm,
        context.registry,
        **agent_kwargs,
    ).run(
        request, trace, supplemental_context=reference,
    )
    return {
        "request": request,
        "result": result,
        "reply": _issue_reply(result),
        "trace_steps": list(trace.steps),
        "pinned_skill": pinned_skill,
    }


def _after_issue(state: OrchestratorState) -> str:
    result = state.get("result")
    return "clarify_issue" if state["chat"] and result and result.status == "needs_user" else END


def _clarify_issue(state: OrchestratorState) -> dict[str, Any]:
    request = state["request"]
    assert request is not None
    answer = interrupt({"kind": "issue_clarification", "message": state["reply"]})
    clarified = "\n".join(text for text in (request.clarified_text, answer) if text)
    return {"request": request.model_copy(update={"clarified_text": clarified})}


def _no_repo_context(skill_input: GatherContextInput, registry: Any) -> GatherContextOutput:
    return GatherContextOutput(
        summary="No repository is selected for this chat session, so there is no evidence from the source code."
    )


def _triage_without_repo(
    state: OrchestratorState, runtime: Runtime[OrchestratorContext], trace: TraceRecorder
) -> dict[str, Any]:
    """
    No repo yet: still triage the issue (without evidence) so injection attempts and out-of-scope
    requests can be rejected. Only a `reject` ticket is returned; other routes need a repo, so the
    user is asked for the repository path.
    """
    request = IssueRequest(title=_title_from(state["user_text"]), description=state["user_text"])
    result = create_issue_agent(
        runtime.context.llm, runtime.context.registry, skill=_no_repo_context, inherit_checkpointer=True
    ).run(request, trace, supplemental_context=json.dumps(state["subagent_task"], ensure_ascii=False))
    triaged = result.ticket.route if result.ticket else None
    trace.add("missing_repo_path", triaged=triaged)
    if triaged != "reject":
        return {"reply": MISSING_REPO_REPLY, "trace_steps": list(trace.steps)}
    # There is no real repo, so no file was verified: return no affected_files
    ticket = result.ticket.model_copy(update={"affected_files": []})
    result = result.model_copy(update={"ticket": ticket})
    return {"request": request, "result": result, "reply": _issue_reply(result), "trace_steps": list(trace.steps)}


def _run_conversation(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
    trace = _trace(state, runtime)
    reply = ConversationAgent(_assigned_llm(state, runtime, include_history=False)).run(
        _prompt_history(state, MAX_HISTORY_MESSAGES), state["user_text"], trace
    )
    return {"reply": reply, "trace_steps": list(trace.steps)}


def _specialist_node(route: str):
    def run(state: OrchestratorState, runtime: Runtime[OrchestratorContext]) -> dict[str, Any]:
        trace = _trace(state, runtime)
        request = state.get("request")
        repo_path = request.repo_path if request else state["repo_path"]
        # The web client runs the approved repair through /fix so it can review
        # the complete verified diff separately from the chat preview.
        if route == BUGFIX and state.get("require_bugfix_confirmation"):
            trace.add("bugfix_confirmation_required", agent=route)
            reply = "Hãy xác nhận để chạy kiểm thử và tạo bản vá trong sandbox. Bạn sẽ được xem diff trước khi áp dụng."
            result = IssueResult(status="needs_user", message=reply, run_id=trace.run_id, trace=list(trace.steps))
            return {"result": result, "reply": reply, "trace_steps": list(trace.steps)}
        outcome = run_specialist(
            route, state["subagent_task"]["user_message"], repo_path,
            _assigned_llm(state, runtime, include_history=route != RAG), trace,
            history=_prompt_history(state, HISTORY_CONTEXT_MESSAGES) if route == RAG else (),
            task=SubagentTask(**state["subagent_task"]),
        )
        return {"result": outcome.result, "reply": outcome.reply, "trace_steps": list(trace.steps)}

    run.__name__ = f"_run_{route}"
    return run


def _title_from(text: str) -> str:
    first_line = text.strip().splitlines()[0] if text.strip() else ""
    return first_line[:TITLE_MAX_CHARS] or "Issue from chat"


def _issue_reply(result: IssueResult) -> str:
    lines = [result.message.strip()]
    questions = result.ticket.clarification_questions if result.ticket else []
    if result.status == "needs_user" and questions:
        lines.append("")
        lines.extend(f"- {q}" for q in questions)
    return "\n".join(lines).strip()
