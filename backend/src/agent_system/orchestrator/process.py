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

from langgraph.types import Command

from agent_system.core.config import config
from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import FakeLLM, LLMClient, LLMError, create_llm_client
from agent_system.core.trace import TraceRecorder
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
    "run_chat_turn",
    "set_llm_client",
]

logger = logging.getLogger(__name__)

_llm_override: LLMClient | None = None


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
        return final_state["result"]
    except LLMError as exc:
        # Usually a configuration error while creating the client (missing API key, wrong provider)
        trace.add("llm_error", error_type=exc.kind, error=str(exc))
        message = f"Could not initialise the LLM ({exc.kind}): {exc}"
    except Exception as exc:
        logger.exception("process_issue failed unexpectedly (run=%s)", trace.run_id)
        trace.add("unexpected_error", error=f"{type(exc).__name__}: {exc}")
        message = f"Internal error while processing the issue: {type(exc).__name__}: {exc}"

    trace.add("finish", status="failed")
    return IssueResult(status="failed", ticket=None, message=message, run_id=trace.run_id, trace=trace.steps)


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
    if result is not None and result.status == "needs_user":
        pending = final_state.get("request")
    return ChatOutcome(
        route=final_state["route"],
        reply=final_state["reply"],
        run_id=final_state["run_id"],
        result=result,
        pending=pending,
        trace=final_state.get("trace_steps", []),
    )


def _execute_turn(
    state_in: OrchestratorState | None,
    thread_id: str | None,
    checkpoint_path: str | Path | None,
    llm: LLMClient | None,
    registry: Any,
    trace: TraceRecorder,
    *,
    chat: bool,
    compaction: CompactionPolicy | None = None,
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
        if saved_input and saved_input["chat"] != chat:
            raise ValueError("thread_id already belongs to a different workflow type")

        payload: dict[str, Any] | Command | None
        if state_in is None or saved.interrupts:
            if not saved_input:
                raise ValueError("No checkpoint found for thread_id")
            trace.run_id = saved_input["run_id"]
            trace.steps[:] = saved_input.get("trace_steps", [])
            if state_in is None and (saved.interrupts or not saved.next):
                return saved.values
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
        return graph.invoke(payload, checkpoint_config, context=context, durability="sync")


def _failed_outcome(
    state_in: OrchestratorState | None,
    message: str,
    trace: TraceRecorder,
) -> ChatOutcome:
    trace.add("finish", status="failed")
    return ChatOutcome(
        route=(state_in or {}).get("route") or "",
        reply=message,
        run_id=trace.run_id,
        result=None,
        pending=None,
        trace=trace.steps,
    )
