"""
Entry points of the orchestrator.

- `process_issue(request)`: handle one issue directly (CLI, evals, API /api/issues).
- `run_chat_turn(turn)`: handle one chat message; the orchestrator decides between issue and conversation.

Hooks for offline tests and evals:
- `set_llm_client(FakeLLM([...]))` replaces the LLM for every call; `set_llm_client(None)` restores the default.
- Or pass it directly: `process_issue(request, llm=..., registry=...)`.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from langgraph.types import Command, Interrupt

from agent_system.core.config import config
from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import FakeLLM, LLMClient, LLMError, create_llm_client
from agent_system.core.security.hitl_gate import ApprovalDecision
from agent_system.core.trace import RUN_SUMMARY, TraceRecorder
from agent_system.orchestrator.checkpointer import open_checkpointer, thread_config
from agent_system.orchestrator.compaction import ChatMessage, CompactionPolicy
from agent_system.orchestrator.graph import OrchestratorContext, OrchestratorState, build_orchestrator
from agent_system.orchestrator.offline import OfflineAssistantLLM
from agent_system.orchestrator.router import ISSUE

__all__ = [
    "ChatOutcome",
    "ChatTurn",
    "FakeLLM",
    "get_llm_client",
    "process_issue",
    "resume_approval",
    "run_chat_turn",
    "set_llm_client",
]

logger = logging.getLogger(__name__)

_llm_override: LLMClient | None = None


class PendingApprovalNotFound(LookupError):
    """The specified run has no pending tool decision."""


def set_llm_client(client: LLMClient | None) -> None:
    """Use `client` for every call (tests/evals). None restores the env-based configuration."""
    global _llm_override
    _llm_override = client


def get_llm_client() -> LLMClient:
    """
    Return the active LLM client: the one set via the hook, or one created from LLM_PROVIDER.

    LLM_PROVIDER=fake uses OfflineAssistantLLM (deterministic rules, no network).

    Raises:
        LLMConfigError: Unsupported provider or missing configuration.
    """
    if _llm_override is not None:
        return _llm_override
    if config.LLM_PROVIDER.strip().lower() == "fake":
        return OfflineAssistantLLM()
    return create_llm_client()


def process_issue(
    request: IssueRequest | None = None,
    *,
    llm: LLMClient | None = None,
    registry: Any | None = None,
    thread_id: str | None = None,
    checkpoint_path: str | Path | None = None,
) -> IssueResult:
    """
    Process one issue through the orchestrator. Always returns an IssueResult (errors are not raised).

    Args:
        request: Issue from the application. Omit it to recover work using the same thread_id.
        llm: LLM client for this call (takes precedence over set_llm_client).
        registry: ToolRegistry for the issue agent (defaults to `default_registry`).
    """
    run_id = uuid.uuid4().hex[:12]
    trace = TraceRecorder(run_id)

    try:
        state_in = None
        if request is not None:
            request = request.model_copy(update={
                "request_id": request.request_id or f"req-{uuid.uuid4().hex[:12]}",
                "repo_path": str(Path(request.repo_path).resolve()),
            })
            state_in = OrchestratorState(
                history=[], user_text=request.description, repo_path=request.repo_path, route=ISSUE, request=request
            )
        final_state = _execute_turn(
            state_in, thread_id, checkpoint_path, llm, registry, trace, chat=False
        )
        result = final_state["result"]
        _finalize(trace, result.status, result.trace)
        return result
    except LLMError as exc:
        # Usually a configuration error while creating the client (missing API key, wrong provider)
        trace.add("llm_error", error_type=exc.kind, error=str(exc))
        message = f"Could not initialise the LLM ({exc.kind}): {exc}"
    except Exception as exc:
        logger.exception("process_issue failed unexpectedly (run=%s)", trace.run_id)
        trace.add("unexpected_error", error=f"{type(exc).__name__}: {exc}")
        message = f"Internal error while processing the issue: {type(exc).__name__}: {exc}"

    trace.add("finish", status="failed")
    _finalize(trace, "failed")
    return IssueResult(status="failed", ticket=None, message=message, run_id=trace.run_id, trace=trace.steps)


def resume_approval(
    thread_id: str,
    decision: dict[str, Any],
    *,
    run_id: str | None = None,
    checkpoint_path: str | Path | None = None,
    llm: LLMClient | None = None,
    registry: Any | None = None,
) -> IssueResult:
    """Apply a tool approval decision to the existing checkpoint."""
    validated = ApprovalDecision.model_validate(decision)
    trace = TraceRecorder(thread_id)
    state = _execute_turn(
        None, thread_id, checkpoint_path, llm, registry, trace,
        chat=None, approval=validated, expected_run_id=run_id,
    )
    result = state["result"]
    _finalize(trace, result.status, result.trace)
    return result


@dataclass(frozen=True)
class ChatTurn:
    """One chat turn: the new message, previous history, the repo in use and the issue awaiting clarification."""

    user_text: str
    history: Sequence[ChatMessage]
    repo_path: str | None
    pending: IssueRequest | None = None


@dataclass
class ChatOutcome:
    route: str
    reply: str
    run_id: str
    result: IssueResult | None = None
    pending: IssueRequest | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)


def run_chat_turn(
    turn: ChatTurn | None = None,
    *,
    llm: LLMClient | None = None,
    registry: Any | None = None,
    thread_id: str | None = None,
    checkpoint_path: str | Path | None = None,
    compaction: CompactionPolicy | None = None,
) -> ChatOutcome:
    """
    Process one message, or recover an unfinished turn by passing only its thread_id.
    A message on a thread awaiting clarification supplies the answer to the saved interrupt.
    """
    run_id = uuid.uuid4().hex[:12]
    trace = TraceRecorder(run_id)
    state_in = None
    if turn is not None:
        state_in = OrchestratorState(history=list(turn.history), user_text=turn.user_text, repo_path=turn.repo_path)
        if turn.pending is not None:
            clarified = "\n".join(t for t in (turn.pending.clarified_text, turn.user_text) if t)
            state_in["request"] = turn.pending.model_copy(update={
                "clarified_text": clarified,
                "repo_path": str(Path(turn.pending.repo_path).resolve()),
            })
            state_in["route"] = ISSUE

    try:
        final_state = _execute_turn(
            state_in, thread_id, checkpoint_path, llm, registry, trace, chat=True, compaction=compaction
        )
    except LLMError as exc:
        trace.add("llm_error", error_type=exc.kind, error=str(exc))
        return _failed_outcome(state_in, f"Could not initialise the LLM ({exc.kind}): {exc}", trace)
    except Exception as exc:
        logger.exception("run_chat_turn failed unexpectedly (run=%s)", trace.run_id)
        trace.add("unexpected_error", error=f"{type(exc).__name__}: {exc}")
        return _failed_outcome(state_in, f"Internal error: {type(exc).__name__}: {exc}", trace)

    result = final_state.get("result")
    pending = None
    if result is not None and result.status == "needs_user" and not result.approval_requests:
        pending = final_state.get("request")

    # If the user invoked /qa directly or the issue was routed to "answer", run QAAgent (UC-02)
    user_trimmed = turn.user_text.strip()
    is_explicit_qa = user_trimmed.startswith("/qa ")
    is_answer_route = (result is not None and result.ticket is not None and result.ticket.route == "answer")

    if turn.repo_path and (is_explicit_qa or is_answer_route):
        try:
            from agent_system.subagents.rag_agent import QAAgent
            qa_query = user_trimmed[4:].strip() if is_explicit_qa else user_trimmed
            qa_req = IssueRequest(
                title=qa_query.splitlines()[0][:80] if qa_query else "Codebase QA",
                description=qa_query,
                repo_path=turn.repo_path,
            )
            qa_agent = QAAgent(llm=llm or get_llm_client())
            qa_res = qa_agent.run(qa_req, trace)
            if qa_res.status == "completed":
                result = qa_res
                final_state["reply"] = qa_res.message
        except Exception as exc:
            logger.warning("Codebase QA subagent invocation failed: %s", exc)

    outcome_trace = list(final_state.get("trace_steps", []))
    _finalize(trace, result.status if result is not None else "completed", outcome_trace,
              result.trace if result is not None else None)
    return ChatOutcome(
        route="issue" if is_explicit_qa else final_state["route"],
        reply=final_state["reply"],
        run_id=final_state["run_id"],
        result=result,
        pending=pending,
        trace=outcome_trace,
    )


def _execute_turn(
    state_in: OrchestratorState | None,
    thread_id: str | None,
    checkpoint_path: str | Path | None,
    llm: LLMClient | None,
    registry: Any,
    trace: TraceRecorder,
    *,
    chat: bool | None,
    compaction: CompactionPolicy | None = None,
    approval: ApprovalDecision | None = None,
    expected_run_id: str | None = None,
) -> OrchestratorState:
    if state_in is None and thread_id is None:
        raise ValueError("Resuming requires a thread_id")
    checkpoint_config = thread_config(trace.run_id if thread_id is None else thread_id)
    with open_checkpointer(checkpoint_path) as saver:
        graph = build_orchestrator(saver)
        saved = graph.get_state(checkpoint_config)
        saved_input = saved.values
        if saved.next == ("__start__",):
            entry = saver.get_tuple(checkpoint_config)
            saved_input = entry.checkpoint["channel_values"]["__start__"]
        if chat is not None and saved_input and saved_input["chat"] != chat:
            raise ValueError("thread_id already belongs to a different workflow type")

        payload: dict[str, Any] | Command | None
        if state_in is None or saved.interrupts:
            approvals = _tool_approvals(saved.interrupts)
            if approval is not None and (
                not approvals or (expected_run_id is not None and saved_input.get("run_id") != expected_run_id)
            ):
                raise PendingApprovalNotFound("No pending tool approval exists for this run")
            if not saved_input:
                raise ValueError("No checkpoint found for thread_id")
            trace.run_id = saved_input["run_id"]
            trace.steps[:] = saved_input.get("trace_steps", [])
            if approval is not None:
                if len(approvals) != 1:
                    raise ValueError("Resume one pending approval at a time")
                pending = approvals[0]
                if approval.request_id is not None and approval.request_id != pending.value["request_id"]:
                    raise ValueError("Approval request ID does not match the pending action")
                payload = Command(resume={pending.id: approval.model_dump(mode="json", exclude_none=True)})
            elif approvals or (state_in is None and (saved.interrupts or not saved.next)):
                return _with_tool_approvals(saved.values, approvals)
            else:
                payload = Command(resume=state_in["user_text"]) if saved.interrupts else None
        else:
            if saved.next:
                raise ValueError("Thread has unfinished work. Resume it without passing new input")
            payload = {
                "chat": chat,
                "run_id": trace.run_id,
                "trace_steps": [],
                "request": None,
                "result": None,
                "route": None,
                "reply": "",
                **state_in,
            }
            if payload["repo_path"]:
                payload["repo_path"] = str(Path(payload["repo_path"]).resolve())

        context = OrchestratorContext(llm or get_llm_client(), trace, registry, compaction or CompactionPolicy())
        result = graph.invoke(payload, checkpoint_config, context=context, durability="sync")
        return _with_tool_approvals(result, _tool_approvals(result.get("__interrupt__", ())))


def _tool_approvals(interrupts: Sequence[Interrupt]) -> list[Interrupt]:
    return [
        item for item in interrupts
        if isinstance(item.value, dict) and {"request_id", "tool_name", "payload"} <= item.value.keys()
    ]


def _with_tool_approvals(state: OrchestratorState, approvals: Sequence[Interrupt]) -> OrchestratorState:
    if not approvals:
        return state
    result = IssueResult(
        status="needs_user",
        run_id=state["run_id"],
        message="A tool action requires your approval before this run can continue.",
        trace=state.get("trace_steps", []),
        approval_requests=[item.value for item in approvals],
    )
    return {**state, "result": result, "reply": result.message}


def _failed_outcome(
    state_in: OrchestratorState | None,
    message: str,
    trace: TraceRecorder,
) -> ChatOutcome:
    trace.add("finish", status="failed")
    _finalize(trace, "failed")
    return ChatOutcome(
        route=(state_in or {}).get("route") or "",
        reply=message,
        run_id=trace.run_id,
        result=None,
        pending=None,
        trace=trace.steps,
    )


def _finalize(trace: TraceRecorder, status: str, *returned_steps: list[dict[str, Any]] | None) -> None:
    """Add the run_summary, write the JSONL trace, and show the summary in the step lists we return."""
    summary = trace.finish_run(status)
    trace.write()
    for steps in returned_steps:
        if steps is not None:
            steps[:] = [s for s in steps if s.get("step") != RUN_SUMMARY]
            steps.append(summary)
