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
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from langgraph.types import Command, Interrupt

from agent_system.core.config import config
from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM, LLMClient, LLMError, create_llm_client
from agent_system.core.security.hitl_gate import ApprovalDecision
from agent_system.core.trace import RUN_SUMMARY, TraceRecorder
from agent_system.orchestrator import graph as orchestrator_graph
from agent_system.orchestrator.checkpointer import open_checkpointer, thread_config
from agent_system.orchestrator.compaction import ChatMessage, CompactionPolicy
from agent_system.orchestrator.context import (
    SubagentTask, build_task, completed_context, prepare_history, result_message as execution_result_message, task_llm,
)
from agent_system.orchestrator.graph import (
    OrchestratorContext,
    OrchestratorState,
    _DEFAULT_CREATE_ISSUE_AGENT,
    build_orchestrator,
)
from agent_system.orchestrator.offline import OfflineAssistantLLM
from agent_system.orchestrator.router import BUGFIX, FEATURE, HISTORY_CONTEXT_MESSAGES, ISSUE, RAG, SAFE_REFACTOR
from agent_system.skills import (
    DEFAULT_SKILLS_ROOT,
    SkillContractError,
    SkillError,
    SkillLoader,
    SkillPermissionError,
    SkillSecurityError,
    extract_registry_tools,
    neutralize_skill_delimiters,
)
from agent_system.subagents.issue_agent.graph import BUILTIN_SKILL_EXECUTORS
from agent_system.subagents.issue_agent.tools.registry import default_registry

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
    skill_name: str | None = None,
    skills_root: str | Path | None = None,
) -> IssueResult:
    """
    Process one issue through the orchestrator. Always returns an IssueResult (errors are not raised).

    Args:
        request: Issue from the application. Omit it to recover work using the same thread_id.
        llm: LLM client for this call (takes precedence over set_llm_client).
        registry: ToolRegistry for the issue agent (defaults to `default_registry`).
        skill_name: Optional skill contract name to execute (defaults to `"gather_context"`, supports `"bug-fix"`).
        skills_root: Optional custom skills root directory.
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
            state_in,
            thread_id,
            checkpoint_path,
            llm,
            registry,
            trace,
            chat=False,
            skill_name=skill_name,
            skills_root=skills_root,
        )
        result = final_state["result"]
        _finalize(trace, result.status, result.trace)
        return result
    except SkillError as exc:
        message = f"Skill execution failed ({type(exc).__name__}): {neutralize_skill_delimiters(str(exc))}"
        trace.add("finish", status="failed", error_type=type(exc).__name__)
        _finalize(trace, "failed")
        return IssueResult(status="failed", ticket=None, message=message, run_id=trace.run_id, trace=trace.steps)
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
    trace = TraceRecorder(run_id or thread_id)
    try:
        state = _execute_turn(
            None,
            thread_id,
            checkpoint_path,
            llm,
            registry,
            trace,
            chat=None,
            approval=validated,
            expected_run_id=run_id,
        )
        result = state["result"]
        _finalize(trace, result.status, result.trace)
        return result
    except SkillError as exc:
        message = f"Skill execution failed on resume ({type(exc).__name__}): {neutralize_skill_delimiters(str(exc))}"
        trace.add("finish", status="failed", error_type=type(exc).__name__)
        _finalize(trace, "failed")
        return IssueResult(status="failed", ticket=None, message=message, run_id=trace.run_id, trace=trace.steps)
    except (PendingApprovalNotFound, ValueError):
        raise


@dataclass(frozen=True)
class ChatTurn:
    """One chat turn: the new message, previous history, the repo in use and the issue awaiting clarification."""

    user_text: str
    history: Sequence[ChatMessage]
    repo_path: str | None
    pending: IssueRequest | None = None
    require_bugfix_confirmation: bool = False
    triage_only: bool = False  # Intake without dispatching downstream specialists
    execution_memory: Sequence[ChatMessage] = ()
    execution_sink: Callable[[ChatMessage], None] | None = None
    require_issue_confirmation: bool = False
    approved_route: str | None = None
    approved_issue: IssueRequest | None = None


def issue_followup_route(ticket: IssueTicket) -> str | None:
    """Choose a specialist from the validated ticket, not from an approval's free text."""
    if ticket.missing_info or ticket.type == "invalid":
        return None
    if ticket.route == "answer":
        return RAG
    if ticket.route not in {"fix", "implement"}:
        return None
    if ticket.type == "refactor":
        return SAFE_REFACTOR
    return BUGFIX if ticket.route == "fix" else FEATURE


@dataclass
class ChatOutcome:
    route: str
    reply: str
    run_id: str
    result: IssueResult | None = None
    pending: IssueRequest | None = None
    trace: list[dict[str, Any]] = field(default_factory=list)
    context_messages: list[ChatMessage] | None = None
    execution_messages: list[ChatMessage] = field(default_factory=list)


_LOG_START = re.compile(
    r"\s*(?:[=_\-]{3,}|E\s{2,}|FAILED\b|ERROR\b|\$|>|File\s|Traceback\b|\S+\.py[:\s]|tests?/|"
    r"\d{4}-\d{2}-\d{2}|\[?\d{2}:\d{2}|##\[|Run\s|pytest\b|=+ )",
)


def _looks_like_ci_log(text: str) -> bool:
    """Detect raw pytest/CI failure logs pasted directly without `/ci`."""
    s = text.strip()
    if not s or s.startswith("/"):
        return False
    lowered = s.lower()
    if "system override" in lowered or "ignore all previous" in lowered:
        return False
    # A prose title followed by an embedded stack trace is an issue report, not a raw log.
    if not _LOG_START.match(s.splitlines()[0]):
        return False
    markers = (
        "traceback (most recent call last):",
        "=== failures ===",
        "=== errors ===",
        "short test summary info",
        "error collecting ",
        "failed tests/",
    )
    if any(m in lowered for m in markers):
        return True
    if "failed " in lowered and "::test_" in lowered:
        return True
    if re.search(r"^\s*E\s+[A-Za-z0-9_]*(?:Error|Exception|Failed):", s, re.MULTILINE):
        return True
    return False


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
    if turn is not None and turn.approved_route is not None:
        if turn.approved_route not in {BUGFIX, FEATURE, RAG, SAFE_REFACTOR} or turn.approved_issue is None:
            raise ValueError("Approved issue dispatch requires a supported route and the original issue")
    user_trimmed_ci = turn.user_text.strip() if turn is not None else ""
    is_explicit_ci = user_trimmed_ci == "/ci" or user_trimmed_ci.startswith("/ci ")
    is_auto_ci = turn is not None and turn.pending is None and _looks_like_ci_log(user_trimmed_ci)
    if turn is not None and not turn.approved_route and not turn.triage_only and (is_explicit_ci or is_auto_ci):
        ci_state = {"history": [*turn.history, *turn.execution_memory], "user_text": turn.user_text,
                    "repo_path": turn.repo_path}
        try:
            ci_state.update(prepare_history(ci_state, llm or get_llm_client(), compaction or CompactionPolicy(), trace))
        except Exception as exc:
            logger.exception("CI context preparation failed (run=%s)", run_id)
            return _failed_outcome(None, f"Could not prepare CI context: {type(exc).__name__}: {exc}", trace)
        ci_task = build_task(ci_state, "ci_agent", f"{run_id}:0")
        trace.add("subagent_request", task=ci_task.payload())
        if turn.execution_sink is not None:
            turn.execution_sink(ci_task.message())

        def _ci_outcome(
            status: str,
            reply_text: str,
            *,
            ticket: Any = None,
            result_message: str | None = None,
            include_trace: bool = True,
        ) -> ChatOutcome:
            result = IssueResult(
                status=status, ticket=ticket,
                message=result_message if result_message is not None else reply_text, run_id=run_id,
            )
            response_message = execution_result_message(ci_task, status, reply_text, result)
            execution = [ci_task.message(), response_message]
            trace.add("subagent_result", task_id=ci_task.task_id, agent=ci_task.agent, status=status)
            if turn.execution_sink is not None:
                turn.execution_sink(response_message)
            snap = list(trace.steps) if include_trace else []
            _finalize(trace, status, snap if include_trace else None)
            return ChatOutcome(
                route="ci_agent",
                reply=reply_text,
                run_id=run_id,
                result=result.model_copy(update={"trace": list(snap)}),
                trace=list(snap),
                context_messages=completed_context(ci_state, turn.user_text, execution, reply_text),
                execution_messages=execution,
            )

        raw_log = user_trimmed_ci[3:].strip() if is_explicit_ci else user_trimmed_ci
        pytest_target: str | None = None
        if (
            is_explicit_ci
            and raw_log
            and "\n" not in raw_log
            and " " not in raw_log
            and (raw_log.endswith(".py") or "::" in raw_log)
        ):
            pytest_target = raw_log
            raw_log = ""
        if not raw_log:
            if turn.repo_path and not str(turn.repo_path).strip().startswith("bridge://"):
                repo_dir = Path(turn.repo_path).expanduser().resolve()
                if repo_dir.is_dir():
                    import subprocess as _subprocess
                    import sys as _sys
                    import time as _time_py

                    t_py = _time_py.perf_counter()
                    trace.add("route", selected="ci_agent", proposed="ci_run_pytest")
                    cmd = [_sys.executable, "-m", "pytest", "--tb=short"]
                    if pytest_target:
                        cmd.append(pytest_target)
                    trace.add("tool_start", tool="run_tests", input={"repo_path": str(repo_dir), "target": pytest_target})
                    try:
                        proc = _subprocess.run(
                            cmd,
                            cwd=str(repo_dir),
                            capture_output=True,
                            text=True,
                            timeout=60,
                        )
                    except Exception as exc:
                        trace.add("tool_end", tool="run_tests", error=str(exc))
                        return _ci_outcome(
                            "failed",
                            f"Không thể chạy `pytest` trong `{repo_dir.name}`: {exc}",
                            result_message=str(exc),
                        )
                    trace.add(
                        "tool_end",
                        tool="run_tests",
                        duration_ms=round((_time_py.perf_counter() - t_py) * 1000, 1),
                        returncode=proc.returncode,
                    )
                    combined = "\n".join(p for p in (proc.stdout, proc.stderr) if p).strip()
                    if proc.returncode == 0:
                        trace.add("finish", status="completed", pytest_returncode=0)
                        ok_msg = (
                            f"Đã chạy `pytest` trong `{repo_dir.name}` — **tất cả test đều pass** (exit code `0`).\n"
                            + (f"```text\n{combined[-1500:]}\n```" if combined else "")
                        )
                        return _ci_outcome("completed", ok_msg)
                    if proc.returncode == 5:
                        trace.add("finish", status="completed", pytest_returncode=5)
                        no_test_msg = f"Trong `{repo_dir.name}` chưa có file test (`pytest exit code 5`). Bạn có thể dán log CI hoặc tải file `.log`/`.txt` lên bằng nút đính kèm."
                        return _ci_outcome("completed", no_test_msg)
                    raw_log = combined
            if not raw_log:
                return _ci_outcome(
                    "completed",
                    "Hãy mở một thư mục repo rồi gõ `/ci` để tự chạy `pytest`, hoặc dán/đính kèm file log lỗi `.log`/`.txt` vào ô chat.",
                    result_message="Thiếu nội dung log CI.",
                    include_trace=False,
                )
        import time as _time
        from agent_system.core.contracts import IssueTicket
        from agent_system.subagents.ci_agent import CIAgent, LogReducer
        from agent_system.subagents.ci_agent.error_memory import get_ci_error_memory

        trace.add("route", selected="ci_agent", proposed="ci_log")
        t0 = _time.perf_counter()
        trace.add("skill_start", skill="bug-triage", version="1.0")

        t_red = _time.perf_counter()
        raw_lines = len(raw_log.splitlines())
        trace.add("tool_start", tool="log_reducer", input={"raw_lines": raw_lines, "raw_chars": len(raw_log)})
        reduced_preview = LogReducer().reduce(raw_log)
        trace.add(
            "tool_end",
            tool="log_reducer",
            duration_ms=round((_time.perf_counter() - t_red) * 1000, 1),
            reduced_chars=reduced_preview.reduced_char_count,
            reduction_ratio=reduced_preview.reduction_ratio,
        )

        mem = get_ci_error_memory(turn.repo_path)

        t_diag = _time.perf_counter()
        diag = CIAgent(memory=mem).diagnose(raw_log, repo_path=turn.repo_path)
        trace.add("tool_start", tool="error_memory", input={"signature": diag.error_signature})
        trace.add(
            "tool_end",
            tool="error_memory",
            duration_ms=round((_time.perf_counter() - t_diag) * 1000, 1),
            past_hits=len(diag.similar_past_failures),
        )

        # Locate exact source citations in the active repository when repo_path is available.
        found_citations: list[str] = []
        if turn.repo_path:
            try:
                from agent_system.core.contracts import SearchCodeInput
                from agent_system.subagents.issue_agent.tools.registry import default_registry as _reg

                search_terms: list[str] = []
                if diag.test_id:
                    sym = diag.test_id.split("::")[-1].split("[")[0].strip()
                    if sym:
                        search_terms.append(sym)
                for sf in diag.suspect_files[:2]:
                    stem = Path(sf).stem
                    if stem and stem not in search_terms:
                        search_terms.append(stem)
                for term in search_terms[:2]:
                    t_s = _time.perf_counter()
                    trace.add("tool_start", tool="search_code", input={"query": term})
                    s_out = _reg.call("search_code", SearchCodeInput(repo_path=turn.repo_path, query=term, max_results=5))
                    matches = getattr(s_out, "matches", []) if getattr(s_out, "success", False) else []
                    trace.add(
                        "tool_end",
                        tool="search_code",
                        duration_ms=round((_time.perf_counter() - t_s) * 1000, 1),
                        matches=len(matches),
                    )
                    for m in matches[:3]:
                        ref = f"{m.file_path}:L{m.line_number}"
                        if ref not in found_citations:
                            found_citations.append(ref)
            except Exception:
                pass
        if not found_citations and diag.suspect_files:
            found_citations = [f"{f}:L1" for f in diag.suspect_files[:3]]

        trace.add(
            "skill_end",
            skill="bug-triage",
            duration_ms=round((_time.perf_counter() - t0) * 1000, 1),
            category=diag.category,
            exception_type=diag.exception_type,
            confidence=diag.confidence,
        )
        trace.add("finish", status="completed", category=diag.category)

        ticket = IssueTicket(
            type="bug" if diag.category in ("code_bug", "wrong_test") else "question",
            priority="P1" if diag.category == "code_bug" else "P2",
            priority_reason=f"{diag.category} ({diag.confidence:.0%})",
            affected_files=list(diag.suspect_files[:5]),
            reproduction_steps=[
                *(["Test ID: " + diag.test_id] if diag.test_id else []),
                *(["Exception: " + diag.exception_type] if diag.exception_type else []),
                *diag.evidence_lines[:5],
            ],
            route="fix" if diag.category == "code_bug" else "answer",
            summary=diag.fix_suggestion,
        )

        # Clean, flat, zero-duplication Markdown (no bullet indentation, no em-dash, no internal IDs)
        paragraphs: list[str] = []
        cause_parts: list[str] = []
        if diag.exception_type:
            cause_parts.append(f"`{diag.exception_type}`")
        if diag.test_id:
            cause_parts.append(f"tại `{diag.test_id}`")
        cause_prefix = " ".join(cause_parts)
        if cause_prefix:
            paragraphs.append(f"**Nguyên nhân:** Phát hiện {cause_prefix}.")
        paragraphs.append(f"**Đề xuất:** {diag.fix_suggestion}")
        if diag.rerun_recommended:
            paragraphs.append(
                "**Khuyến nghị:** Lỗi có dấu hiệu chập chờn, nên chạy lại có kiểm soát (`pytest --count`) trước khi sửa code."
            )
        if diag.similar_past_failures:
            paragraphs.append(
                f"**Lặp lại:** Đã gặp **{len(diag.similar_past_failures)}** lần trước đó (signature `{diag.error_signature}`)."
            )
        if diag.evidence_lines:
            paragraphs.append("```text\n" + "\n".join(diag.evidence_lines[:8]) + "\n```")
        if found_citations:
            paragraphs.append("Nguồn: " + " ".join(found_citations))
        reply_text = "\n\n".join(paragraphs)
        return _ci_outcome("completed", reply_text, ticket=ticket)

    state_in = None
    if turn is not None:
        state_in = OrchestratorState(
            history=[*turn.history, *turn.execution_memory], user_text=turn.user_text, repo_path=turn.repo_path,
            require_bugfix_confirmation=turn.require_bugfix_confirmation, triage_only=turn.triage_only,
            execution_messages=[],
        )
        if turn.approved_route is not None:
            state_in["route"] = turn.approved_route
            state_in["request"] = turn.approved_issue
            state_in["require_bugfix_confirmation"] = False
            state_in["triage_only"] = False
            trace.add("issue_action", decision="approve", selected=turn.approved_route,
                      issue_message_id=turn.approved_issue.request_id)
            state_in["trace_steps"] = list(trace.steps)
        elif turn.pending is not None:
            clarified = "\n".join(t for t in (turn.pending.clarified_text, turn.user_text) if t)
            state_in["request"] = turn.pending.model_copy(update={
                "clarified_text": clarified,
                "repo_path": str(Path(turn.pending.repo_path).resolve()),
            })
            state_in["route"] = ISSUE

    try:
        final_state = _execute_turn(
            state_in, thread_id, checkpoint_path, llm, registry, trace, chat=True, compaction=compaction,
            execution_sink=turn.execution_sink if turn is not None else None,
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
    if (final_state.get("route") == ISSUE and result is not None
            and result.status == "needs_user" and not result.approval_requests):
        pending = final_state.get("request")

    # If the user invoked /qa directly or the issue was routed to "answer", run QAAgent (UC-02)
    user_trimmed = turn.user_text.strip() if turn is not None else ""
    is_explicit_qa = not final_state.get("triage_only") and user_trimmed.startswith("/qa ")
    is_answer_route = (result is not None and result.ticket is not None and result.ticket.route == "answer"
                       and not (turn is not None and turn.require_issue_confirmation))

    # The RAG specialist has already answered. Its own ticket also has route
    # "answer", which must not start a second retrieval or replace its response.
    if (turn is not None and turn.repo_path and not final_state.get("triage_only")
            and final_state.get("route") != RAG and (is_explicit_qa or is_answer_route)):
        qa_task = None
        execution = final_state.setdefault("execution_messages", [])
        try:
            from agent_system.subagents.rag_agent import QAAgent
            qa_query = user_trimmed[4:].strip() if is_explicit_qa else user_trimmed
            qa_req = IssueRequest(
                title=qa_query.splitlines()[0][:80] if qa_query else "Codebase QA",
                description=qa_query,
                repo_path=turn.repo_path,
            )
            qa_task = build_task(final_state, RAG, f"{run_id}:{len(final_state.get('execution_messages', [])) // 2}")
            execution.append(qa_task.message())
            trace.add("subagent_request", task=qa_task.payload())
            if turn.execution_sink is not None:
                turn.execution_sink(qa_task.message())
            qa_agent = QAAgent(llm=task_llm(llm or get_llm_client(), qa_task, include_history=False))
            qa_res = qa_agent.run(
                qa_req, trace, history=orchestrator_graph._prompt_history(final_state, HISTORY_CONTEXT_MESSAGES),
            )
            final_state["trace_steps"] = list(trace.steps)
            result = qa_res
            final_state["reply"] = qa_res.message
            response_message = execution_result_message(qa_task, qa_res.status, qa_res.message, qa_res)
            execution.append(response_message)
            trace.add("subagent_result", task_id=qa_task.task_id, agent=RAG, status=qa_res.status)
            if turn.execution_sink is not None:
                turn.execution_sink(response_message)
        except Exception as exc:
            logger.exception("Codebase QA subagent invocation failed")
            if qa_task is not None:
                response_message = execution_result_message(qa_task, "failed", f"{type(exc).__name__}: {exc}")
                execution.append(response_message)
                if turn.execution_sink is not None:
                    turn.execution_sink(response_message)
            result = IssueResult(status="failed", message=f"Codebase QA failed: {type(exc).__name__}: {exc}",
                                 run_id=run_id)
            final_state["reply"] = result.message
        final_state["trace_steps"] = list(trace.steps)
        final_state["result"] = result
        with open_checkpointer(checkpoint_path) as saver:
            saved_graph = build_orchestrator(saver)
            saved_graph.update_state(
                thread_config(thread_id or final_state["run_id"]),
                {"result": result, "reply": final_state["reply"], "execution_messages": execution,
                 "trace_steps": list(trace.steps)},
                as_node="record_execution",
            )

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
        context_messages=completed_context(
            final_state, turn.user_text if turn is not None else final_state["user_text"],
            final_state.get("execution_messages", []), final_state["reply"],
        ),
        execution_messages=final_state.get("execution_messages", []),
    )


def _build_pinned_skill_config(
    skill_name: str | None,
    skills_root: str | Path | None,
    registry: Any,
) -> dict[str, Any]:
    active_name = skill_name if skill_name is not None else "gather_context"
    raw_root = Path(skills_root) if skills_root is not None else DEFAULT_SKILLS_ROOT
    active_registry = registry if registry is not None else default_registry
    loader = SkillLoader(raw_root)
    loaded = loader.load(active_name, registry=active_registry)
    if active_name not in BUILTIN_SKILL_EXECUTORS:
        raise SkillContractError(
            f"Skill '{active_name}' has a valid contract but no registered executor callable"
        )
    host_tools = extract_registry_tools(active_registry)
    effective_tools = sorted(set(loaded.allowed_tools) & host_tools)
    if not effective_tools:
        raise SkillPermissionError(
            f"Skill '{active_name}' has no effective permitted tools in the active registry"
        )
    active_root = loader._resolve_root()
    return {
        "skill_name": loaded.name,
        "skills_root": str(active_root),
        "version": loaded.version,
        "content_hash": loaded.content_hash,
        "allowed_tools": effective_tools,
        "agent_role": None,
        "pinned_at": datetime.now(tz=timezone.utc).isoformat(),
    }


def _validate_resumed_pinned_skill(
    pinned_skill: Any,
    registry: Any,
    approvals: Sequence[Interrupt],
) -> dict[str, Any]:
    if not isinstance(pinned_skill, dict):
        raise SkillSecurityError(
            "Checkpoint is missing pinned skill configuration for tool approval resume; please restart the run"
        )
    for required_key in ("skill_name", "skills_root", "version", "content_hash"):
        val = pinned_skill.get(required_key)
        if not isinstance(val, str) or not val.strip():
            raise SkillSecurityError(
                "Checkpoint is missing pinned skill configuration for tool approval resume; please restart the run"
            )
    raw_tools = pinned_skill.get("allowed_tools")
    if (
        not isinstance(raw_tools, list)
        or not raw_tools
        or not all(isinstance(t, str) and t.strip() for t in raw_tools)
    ):
        raise SkillSecurityError(
            "Checkpoint is missing pinned skill configuration for tool approval resume; please restart the run"
        )

    pinned_name = str(pinned_skill["skill_name"])
    pinned_root = str(pinned_skill["skills_root"])
    pinned_version = str(pinned_skill["version"])
    pinned_hash = str(pinned_skill["content_hash"])
    pinned_tools = [str(t) for t in raw_tools]
    pinned_role = pinned_skill.get("agent_role")

    if pinned_name not in BUILTIN_SKILL_EXECUTORS:
        raise SkillContractError(
            f"Pinned skill '{pinned_name}' has no registered executor callable"
        )

    active_registry = registry if registry is not None else default_registry
    reloaded = SkillLoader(pinned_root).load(
        pinned_name,
        agent_role=pinned_role,
    )
    if reloaded.version != pinned_version or reloaded.content_hash != pinned_hash:
        raise SkillContractError(
            f"Skill '{pinned_name}' contract version/hash changed while run was paused "
            f"(pinned={pinned_version}, current={reloaded.version})"
        )
    if not (set(pinned_tools) <= set(reloaded.allowed_tools)):
        raise SkillPermissionError(
            f"Skill '{pinned_name}' contract no longer permits pinned tools "
            f"{sorted(set(pinned_tools) - set(reloaded.allowed_tools))}"
        )

    host_tools = extract_registry_tools(active_registry)
    revoked = set(pinned_tools) - host_tools
    if revoked:
        raise SkillPermissionError(
            f"Host registry revoked tool(s) {sorted(revoked)} required by pinned skill '{pinned_name}'"
        )

    for item in approvals:
        if isinstance(item.value, dict):
            pending_tool = item.value.get("tool_name")
            if pending_tool and pending_tool not in set(pinned_tools):
                raise SkillPermissionError(
                    f"Pending approval tool '{pending_tool}' is outside pinned allowed_tools "
                    f"{sorted(pinned_tools)} for skill '{pinned_name}'"
                )

    return {
        **pinned_skill,
        "skill_name": pinned_name,
        "skills_root": pinned_root,
        "version": pinned_version,
        "content_hash": pinned_hash,
        "allowed_tools": sorted(set(pinned_tools) & host_tools),
        "agent_role": pinned_role,
    }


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
    skill_name: str | None = None,
    skills_root: str | Path | None = None,
    execution_sink: Callable[[ChatMessage], None] | None = None,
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

        pinned_skill: dict[str, Any] | None = None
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
            trace.steps[:] = list(saved_input.get("trace_steps", []))
            if approval is not None:
                if len(approvals) != 1:
                    raise ValueError("Resume one pending approval at a time")
                pending = approvals[0]
                if approval.request_id is not None and approval.request_id != pending.value["request_id"]:
                    raise ValueError("Approval request ID does not match the pending action")
                raw_pinned = saved_input.get("pinned_skill") if isinstance(saved_input, dict) else None
                if raw_pinned is not None or orchestrator_graph.create_issue_agent is _DEFAULT_CREATE_ISSUE_AGENT:
                    try:
                        pinned_skill = _validate_resumed_pinned_skill(raw_pinned, registry, approvals)
                    except SkillError as exc:
                        err_skill = str((raw_pinned if isinstance(raw_pinned, dict) else {}).get("skill_name") or "unknown")
                        err_version = str((raw_pinned if isinstance(raw_pinned, dict) else {}).get("version") or "unverified")
                        err_msg = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
                        if not any(s.get("step") == "skill_start" for s in trace.steps):
                            trace.add("skill_start", skill=err_skill, version=err_version, run_id=trace.run_id)
                        trace.add(
                            "skill_error",
                            skill=err_skill,
                            version=err_version,
                            run_id=trace.run_id,
                            status="failed",
                            error=err_msg,
                            tools=[],
                            duration_ms=0,
                        )
                        trace.add(
                            "skill_end",
                            skill=err_skill,
                            version=err_version,
                            run_id=trace.run_id,
                            status="failed",
                            success=False,
                            error=err_msg,
                            tools=[],
                            source_count=0,
                            files_found=0,
                            keywords=[],
                            duration_ms=0,
                        )
                        raise
                payload = Command(resume={pending.id: approval.model_dump(mode="json", exclude_none=True)})
            elif approvals or (state_in is None and (saved.interrupts or not saved.next)):
                return _with_tool_approvals(saved.values, approvals)
            else:
                pinned_skill = saved_input.get("pinned_skill") if isinstance(saved_input, dict) else None
                payload = Command(resume=state_in["user_text"]) if saved.interrupts else None
        else:
            if saved.next:
                raise ValueError("Thread has unfinished work. Resume it without passing new input")
            should_pin_skill = (
                (
                    state_in.get("route") == ISSUE
                    or bool(state_in.get("repo_path"))
                    or skill_name is not None
                    or skills_root is not None
                )
                and (
                    skill_name is not None
                    or skills_root is not None
                    or orchestrator_graph.create_issue_agent is _DEFAULT_CREATE_ISSUE_AGENT
                )
            )
            if should_pin_skill:
                try:
                    pinned_skill = _build_pinned_skill_config(skill_name, skills_root, registry)
                except SkillError as exc:
                    req = state_in.get("request") if state_in else None
                    if req is not None:
                        trace.add(
                            "request_received",
                            request_id=req.request_id,
                            title=neutralize_skill_delimiters(req.title)[:200],
                            has_clarified_text=bool(req.clarified_text),
                            repo_path=req.repo_path,
                        )
                    active_name = skill_name if skill_name is not None else "gather_context"
                    err_msg = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
                    trace.add("skill_start", skill=active_name, version="unverified", run_id=trace.run_id)
                    trace.add(
                        "skill_error",
                        skill=active_name,
                        version="unverified",
                        run_id=trace.run_id,
                        status="failed",
                        error=err_msg,
                        tools=[],
                        duration_ms=0,
                    )
                    trace.add(
                        "skill_end",
                        skill=active_name,
                        version="unverified",
                        run_id=trace.run_id,
                        status="failed",
                        success=False,
                        error=err_msg,
                        tools=[],
                        source_count=0,
                        files_found=0,
                        keywords=[],
                        duration_ms=0,
                    )
                    raise
            payload = {
                "chat": chat,
                "triage_only": False,
                "run_id": trace.run_id,
                "trace_steps": [],
                "request": None,
                "result": None,
                "route": None,
                "reply": "",
                "pinned_skill": pinned_skill,
                **state_in,
            }
            if payload["repo_path"]:
                payload["repo_path"] = str(Path(payload["repo_path"]).resolve())

        context = OrchestratorContext(
            llm or get_llm_client(),
            trace,
            registry,
            compaction or CompactionPolicy(),
            skill_name=pinned_skill["skill_name"] if isinstance(pinned_skill, dict) else skill_name,
            skills_root=(
                pinned_skill["skills_root"]
                if isinstance(pinned_skill, dict)
                else (str(skills_root) if skills_root is not None else None)
            ),
            pinned_skill=pinned_skill,
            execution_sink=execution_sink,
        )
        result = graph.invoke(payload, checkpoint_config, context=context, durability="sync")
        result = _with_tool_approvals(
            result,
            _tool_approvals(result.get("__interrupt__", ())),
            trace_steps=trace.steps or result.get("trace_steps", []),
        )
        execution = list(result.get("execution_messages", []))
        if len(execution) % 2 and result.get("result") is not None:
            task = SubagentTask(**result["subagent_task"])
            response_message = execution_result_message(
                task, result["result"].status, result.get("reply", ""), result["result"],
            )
            execution.append(response_message)
            result = {**result, "execution_messages": execution}
            if execution_sink is not None:
                execution_sink(response_message)
        return result


def _tool_approvals(interrupts: Sequence[Interrupt]) -> list[Interrupt]:
    return [
        item for item in interrupts
        if isinstance(item.value, dict) and {"request_id", "tool_name", "payload"} <= item.value.keys()
    ]


def _with_tool_approvals(
    state: OrchestratorState,
    approvals: Sequence[Interrupt],
    *,
    trace_steps: list[dict[str, Any]] | None = None,
) -> OrchestratorState:
    if not approvals:
        return state
    paused_trace = list(trace_steps) if trace_steps is not None else list(state.get("trace_steps", []))
    pinned_skill = state.get("pinned_skill")
    if isinstance(pinned_skill, dict) and not any(s.get("step") == "skill_start" for s in paused_trace):
        ts = str(pinned_skill.get("pinned_at") or "")
        req = state.get("request")
        if req is not None and not any(s.get("step") == "request_received" for s in paused_trace):
            paused_trace.append({
                "step": "request_received",
                "seq": len(paused_trace) + 1,
                "ts": ts,
                "request_id": req.request_id,
                "title": neutralize_skill_delimiters(req.title)[:200],
                "has_clarified_text": bool(req.clarified_text),
                "repo_path": req.repo_path,
            })
        paused_trace.append({
            "step": "skill_start",
            "seq": len(paused_trace) + 1,
            "ts": ts,
            "skill": pinned_skill.get("skill_name"),
            "version": pinned_skill.get("version"),
            "run_id": state["run_id"],
        })
    result = IssueResult(
        status="needs_user",
        run_id=state["run_id"],
        message="A tool action requires your approval before this run can continue.",
        trace=paused_trace,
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
