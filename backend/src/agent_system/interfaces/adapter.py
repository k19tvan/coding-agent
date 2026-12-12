"""
Adapter between the interfaces (CLI, server) and the backend public API.

Callers can inject a processor (Callable[[IssueRequest], IssueResult]) so unit tests can use test doubles
without global mocking. It never falls back to a fake backend or keyword-based classification.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Protocol

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.security.policy import denied_path_reason

if TYPE_CHECKING:
    from agent_system.orchestrator.process import ChatOutcome, ChatTurn

# Allow dynamic Phase-2 fields (e.g. approval_requests, citations) on IssueResult instances
# without modifying core/contracts.py.
try:
    IssueResult.model_config["extra"] = "allow"
    IssueResult.model_rebuild(force=True)
except Exception:
    pass


class BackendMissingError(RuntimeError):
    """Raised when the backend orchestrator or subagent is not implemented or cannot be found."""

    code = "backend_missing"
    status = HTTPStatus.SERVICE_UNAVAILABLE


class BackendExecutionError(RuntimeError):
    """Raised when the backend fails while running the pipeline."""

    code = "backend_error"
    status = HTTPStatus.INTERNAL_SERVER_ERROR


class InvalidInputError(ValueError, RuntimeError):
    """Raised when caller input fails validation."""

    code = "invalid_input"
    status = HTTPStatus.BAD_REQUEST


class NotFoundError(RuntimeError):
    """Raised when a requested resource (session, approval, run) does not exist."""

    code = "not_found"
    status = HTTPStatus.NOT_FOUND


class ConflictError(RuntimeError):
    """Raised when an action conflicts with current state (e.g. duplicate approval decision)."""

    code = "conflict"
    status = HTTPStatus.CONFLICT


# Module-level registry of paused checkpointed IssueAgent instances keyed by run_id.
_PENDING_RUN_AGENTS: dict[str, tuple[Any, Any]] = {}


def register_pending_run_agent(run_id: str, agent: Any, trace: Any = None) -> None:
    """Explicitly register a paused IssueAgent instance for a given run_id."""
    if run_id and isinstance(run_id, str):
        _PENDING_RUN_AGENTS[run_id.strip()] = (agent, trace)


def _ensure_issue_agent_hook() -> None:
    """Hook IssueAgent.run when IssueAgent.resume exists so paused runs can be resumed by run_id."""
    try:
        from agent_system.subagents.issue_agent.graph import IssueAgent
    except ImportError:
        try:
            from agent_system.subagents.issue_agent import IssueAgent  # type: ignore[attr-defined]
        except ImportError:
            return

    if not hasattr(IssueAgent, "resume") or getattr(IssueAgent, "_n5_run_hooked", False):
        return

    orig_run = IssueAgent.run

    def _hooked_run(self: Any, request: Any, trace: Any = None, *args: Any, **kwargs: Any) -> Any:
        result = orig_run(self, request, trace, *args, **kwargs)
        run_id = getattr(result, "run_id", None)
        if run_id and get_approval_requests(result):
            _PENDING_RUN_AGENTS[str(run_id)] = (self, trace)
        return result

    IssueAgent.run = _hooked_run  # type: ignore[method-assign]
    setattr(IssueAgent, "_n5_run_hooked", True)


def to_dict(obj: Any) -> Any:
    """Recursively convert Pydantic models, dataclasses, mappings, and sequences to plain Python objects."""
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Mapping):
        return {str(k): to_dict(v) for k, v in obj.items()}
    if hasattr(obj, "model_dump"):
        d = obj.model_dump(mode="json")
        extra = getattr(obj, "model_extra", None) or {}
        for k, v in extra.items():
            if k not in d:
                d[k] = to_dict(v)
        obj_dict = getattr(obj, "__dict__", {})
        for k in ("approval_requests", "citations"):
            if k in obj_dict and k not in d:
                d[k] = to_dict(obj_dict[k])
        return {str(k): to_dict(v) for k, v in d.items()}
    if is_dataclass(obj) and not isinstance(obj, type):
        return {str(k): to_dict(v) for k, v in asdict(obj).items()}
    if isinstance(obj, Sequence) and not isinstance(obj, (str, bytes, bytearray)):
        return [to_dict(item) for item in obj]
    if hasattr(obj, "__dict__"):
        return {
            str(k): to_dict(v)
            for k, v in vars(obj).items()
            if not str(k).startswith("_")
        }
    return obj


def to_json(obj: Any, *, indent: int | None = 2) -> str:
    """Serialize any supported backend object into a JSON string."""
    return json.dumps(to_dict(obj), ensure_ascii=False, indent=indent)


def normalize_trace(trace: Any) -> list[dict[str, Any]]:
    """Normalize a TraceRecorder or sequence of trace steps into a list of dicts."""
    if trace is None:
        return []
    if hasattr(trace, "steps"):
        steps = getattr(trace, "steps")
    elif isinstance(trace, Sequence) and not isinstance(trace, (str, bytes, bytearray)):
        steps = trace
    else:
        return []

    normalized: list[dict[str, Any]] = []
    for step in steps:
        item = to_dict(step)
        if isinstance(item, Mapping):
            normalized.append(dict(item))
        else:
            normalized.append({"step": str(item)})
    return normalized


def extract_citations_from_text(text: str) -> list[dict[str, Any]]:
    """Parse the same citation labels as QA, including quoted Unicode paths and names without extensions."""
    if not text or not isinstance(text, str):
        return []
    from agent_system.subagents.rag_agent.citations import extract_source_ranges

    return [
        {
            "file_path": path,
            "start_line": start,
            "end_line": end,
            "raw": f"{path}:L{start}" + (f"-L{end}" if start != end else ""),
        }
        for path, start, end in dict.fromkeys(extract_source_ranges(text))
    ]


def validate_citations_against_repo(
    citations: Sequence[Mapping[str, Any]] | None,
    repo_path: str | Path | None,
    *,
    indexed_only: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Validate citation items against a target repository root.
    Returns `(valid_citations, invalid_citations)`.
    """
    if not citations:
        return [], []

    has_repo = (
        repo_path is not None
        and str(repo_path).strip() != ""
        and not str(repo_path).strip().startswith("bridge://")
    )
    repo_root = Path(str(repo_path)).resolve() if has_repo else None

    valid_citations: list[dict[str, Any]] = []
    invalid_citations: list[dict[str, Any]] = []
    seen_valid: set[tuple[str, int, int]] = set()

    for raw_item in citations:
        if not isinstance(raw_item, Mapping):
            item = to_dict(raw_item)
            if not isinstance(item, Mapping):
                continue
        else:
            item = dict(raw_item)

        raw_path = str(item.get("file_path") or item.get("path") or "").strip().replace("\\", "/")
        while raw_path.startswith("./"):
            raw_path = raw_path[2:]

        raw_start = item.get("start_line") if item.get("start_line") is not None else item.get("startLine")
        raw_end = item.get("end_line") if item.get("end_line") is not None else item.get("endLine")
        if raw_end is None and raw_start is not None:
            raw_end = raw_start

        try:
            start_line = int(raw_start)  # type: ignore[arg-type]
            end_line = int(raw_end)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            invalid_citations.append(
                {
                    "file_path": raw_path,
                    "start_line": raw_start,
                    "end_line": raw_end,
                    "reason": "invalid_line_range",
                }
            )
            continue

        base_entry: dict[str, Any] = {
            "file_path": raw_path,
            "start_line": start_line,
            "end_line": end_line,
        }
        if not indexed_only and item.get("snippet") is not None:
            base_entry["snippet"] = str(item["snippet"])
        if item.get("symbol") is not None:
            base_entry["symbol"] = str(item["symbol"])
        if item.get("raw") is not None:
            base_entry["raw"] = str(item["raw"])

        if start_line < 1 or end_line < start_line:
            invalid_citations.append({**base_entry, "reason": "invalid_line_range"})
            continue

        if repo_root is None:
            key = (raw_path, start_line, end_line)
            if key not in seen_valid:
                seen_valid.add(key)
                valid_citations.append(base_entry)
            continue

        if not raw_path:
            invalid_citations.append({**base_entry, "reason": "file_not_found"})
            continue

        # Reject absolute paths or paths resolving outside repo_root
        is_abs = (
            Path(raw_path).is_absolute()
            or raw_path.startswith("/")
            or (len(raw_path) >= 2 and raw_path[1] == ":")
        )
        if is_abs or ".." in Path(raw_path).parts:
            invalid_citations.append({**base_entry, "reason": "path_outside_repo"})
            continue

        target = repo_root / raw_path
        norm_path = target.relative_to(repo_root).as_posix()
        key = (norm_path, start_line, end_line)
        if key in seen_valid:
            continue
        try:
            if denied_path_reason(raw_path) or target.resolve() != target:
                invalid_citations.append({**base_entry, "reason": "path_outside_repo"})
                continue
            if indexed_only:
                from agent_system.subagents.rag_agent.indexer import read_indexable_text

                content = read_indexable_text(repo_root, target)
            elif target.is_file() and target.stat().st_nlink == 1:
                content = target.read_text(encoding="utf-8", errors="replace")
            else:
                content = None
        except (OSError, RuntimeError, ValueError):
            content = None
        if content is None:
            invalid_citations.append({**base_entry, "reason": "file_not_found"})
            continue

        lines = content.splitlines()
        if start_line > len(lines) or end_line > len(lines):
            invalid_citations.append(
                {
                    **base_entry,
                    "reason": "line_range_out_of_bounds",
                    "total_lines": len(lines),
                }
            )
            continue

        seen_valid.add(key)

        valid_entry = dict(base_entry)
        valid_entry["file_path"] = norm_path
        if not valid_entry.get("snippet"):
            valid_entry["snippet"] = "\n".join(lines[start_line - 1 : end_line])
        valid_citations.append(valid_entry)

    return valid_citations, invalid_citations


def get_approval_requests(result: Any) -> list[dict[str, Any]]:
    """Extract raw approval request dicts from an IssueResult or mapping."""
    if result is None:
        return []

    raw: Any = None
    if isinstance(result, Mapping):
        raw = result.get("approval_requests")
    else:
        raw = getattr(result, "approval_requests", None)
        if raw is None:
            raw = getattr(result, "__dict__", {}).get("approval_requests")
        if raw is None:
            extra = getattr(result, "model_extra", None)
            if isinstance(extra, Mapping):
                raw = extra.get("approval_requests")

    if raw is None:
        trace = result.get("trace") if isinstance(result, Mapping) else getattr(result, "trace", None)
        if isinstance(trace, Sequence) and not isinstance(trace, (str, bytes)):
            extracted_from_trace: list[dict[str, Any]] = []
            for step in trace:
                if isinstance(step, Mapping):
                    if isinstance(step.get("approval_requests"), Sequence):
                        for r in step["approval_requests"]:
                            if isinstance(r, Mapping):
                                extracted_from_trace.append(dict(r))
                    elif isinstance(step.get("approval_request"), Mapping):
                        extracted_from_trace.append(dict(step["approval_request"]))
            if extracted_from_trace:
                return extracted_from_trace
        return []

    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        out: list[dict[str, Any]] = []
        for item in raw:
            d = to_dict(item)
            if isinstance(d, Mapping):
                out.append(dict(d))
        return out
    return []


def normalize_approval_request(
    raw: Mapping[str, Any],
    *,
    session_id: str | None = None,
    run_id: str | None = None,
    status: str = "pending",
) -> dict[str, Any]:
    """Normalize a raw HITL approval request into the standard UI/CLI schema."""
    approval_id = str(raw.get("approval_id") or raw.get("request_id") or uuid.uuid4().hex[:12])
    request_id = str(raw.get("request_id") or approval_id)
    resolved_run_id = raw.get("run_id") or run_id
    action_type = str(raw.get("action_type") or "tool_execution")
    tool_name = str(raw.get("tool_name") or action_type)
    payload = dict(raw.get("payload") or {})

    if "input" in payload and "kwargs" in payload and isinstance(payload.get("input"), Mapping):
        editable_input = dict(payload["input"])
    else:
        editable_input = dict(payload)

    command_preview = (
        raw.get("command_preview")
        or editable_input.get("command")
        or editable_input.get("cmd")
    )
    if command_preview is None and tool_name in (
        "delete_file",
        "rename_file",
        "write_file",
        "apply_patch",
        "run_command",
    ):
        target_file = (
            editable_input.get("file_path")
            or editable_input.get("path")
            or editable_input.get("src")
            or ""
        )
        if tool_name == "rename_file":
            dst = editable_input.get("new_path") or editable_input.get("dst") or ""
            command_preview = f"{tool_name} {target_file} -> {dst}".strip()
        elif target_file:
            command_preview = f"{tool_name} {target_file}".strip()

    diff_preview = (
        raw.get("diff_preview")
        or editable_input.get("diff")
        or editable_input.get("patch")
        or editable_input.get("content")
    )
    allowed_decisions = list(raw.get("allowed_decisions") or ["approve", "reject", "edit"])

    return {
        "approval_id": approval_id,
        "request_id": request_id,
        "run_id": resolved_run_id,
        "session_id": raw.get("session_id") or session_id,
        "action_type": action_type,
        "tool_name": tool_name,
        "risk_level": str(raw.get("risk_level") or "high"),
        "reason": str(
            raw.get("reason")
            or f"Action '{tool_name}' requires human approval before execution."
        ),
        "payload": payload,
        "editable_input": editable_input,
        "command_preview": str(command_preview) if command_preview is not None else None,
        "diff_preview": str(diff_preview) if diff_preview is not None else None,
        "allowed_decisions": allowed_decisions,
        "can_edit": "edit" in allowed_decisions,
        "status": str(raw.get("status") or status),
    }


def normalize_issue_result(result: Any) -> dict[str, Any]:
    """Normalize an IssueResult (or dict) into a plain dict, preserving approval_requests and citations."""
    if result is None:
        return {}
    d = to_dict(result)
    if not isinstance(d, Mapping):
        return {"message": str(d)}
    out = dict(d)

    approvals = get_approval_requests(result)
    if approvals:
        out["approval_requests"] = [
            normalize_approval_request(r, run_id=out.get("run_id"))
            for r in approvals
        ]

    citations = (
        result.get("citations")
        if isinstance(result, Mapping)
        else getattr(result, "citations", None)
        or getattr(result, "__dict__", {}).get("citations")
    )
    if citations is not None:
        out["citations"] = to_dict(citations)

    if "trace" in out:
        out["trace"] = normalize_trace(out["trace"])
    return out


def normalize_outcome(outcome: Any) -> dict[str, Any]:
    """Normalize a ChatOutcome or mapping into a plain dict."""
    if outcome is None:
        return {}
    if isinstance(outcome, Mapping):
        d = dict(outcome)
    else:
        d = to_dict(outcome)
    if d.get("result") is not None:
        d["result"] = normalize_issue_result(
            outcome.get("result") if isinstance(outcome, Mapping) else getattr(outcome, "result", None)
        )
    if "trace" in d:
        d["trace"] = normalize_trace(d["trace"])
    return d


def call_llm_info() -> dict[str, Any]:
    """Return LLM provider and offline status information."""
    try:
        from agent_system.core.config import config

        provider = (config.LLM_PROVIDER or "fake").strip().lower()
        model = config.LLM_MODEL or "offline-rules"
    except Exception:
        provider = "fake"
        model = "offline-rules"

    return {
        "provider": provider,
        "model": model,
        "is_offline": provider in ("fake", "offline", "none", "mock"),
    }


class IssueProcessor(Protocol):
    def __call__(self, request: IssueRequest | None, *, thread_id: str | None = None) -> IssueResult: ...


def resolve_processor() -> IssueProcessor:
    """
    Load `process_issue` from `agent_system.orchestrator`.

    Raises:
        BackendMissingError: The orchestrator module or process_issue is missing.
        BackendExecutionError: The module exists but one of its dependencies fails to import.
    """
    try:
        from agent_system.orchestrator import process_issue

        if not callable(process_issue):
            raise BackendMissingError(
                "The 'process_issue' object in agent_system.orchestrator is not callable."
            )
        return process_issue
    except ModuleNotFoundError as e:
        # Distinguish a missing orchestrator module from a missing internal dependency
        if e.name == "agent_system.orchestrator" or (
            e.name and e.name.endswith(".orchestrator")
        ):
            raise BackendMissingError(
                "Backend orchestrator is not implemented: "
                "'agent_system.orchestrator.process_issue' was not found."
            ) from e
        raise BackendExecutionError(
            f"Failed to import a dependency of the backend orchestrator: {e}"
        ) from e
    except AttributeError as e:
        raise BackendMissingError(
            f"Module agent_system.orchestrator does not provide 'process_issue': {e}"
        ) from e
    except Exception as e:
        raise BackendExecutionError(
            f"Unknown error while initialising the backend orchestrator: {e}"
        ) from e


def call_agent(
    request: IssueRequest | None,
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    *,
    thread_id: str | None = None,
) -> IssueResult:
    """
    Send an IssueRequest to the agent through the adapter.

    Args:
        request: A valid issue request, or None to resume a saved thread.
        processor: Optional callable taking an IssueRequest and returning an IssueResult.
                   If None, the real backend is loaded via resolve_processor().

    Raises:
        BackendMissingError: The real backend does not exist (when processor is None).
        BackendExecutionError: The backend raised an error or returned the wrong type.
    """
    _ensure_issue_agent_hook()
    try:
        if processor is not None:
            if request is None:
                raise BackendExecutionError("A custom processor cannot resume a checkpoint")
            result = processor(request)
        else:
            target_fn = resolve_processor()
            result = target_fn(request, thread_id=thread_id) if thread_id is not None else target_fn(request)
        if not isinstance(result, IssueResult):
            raise BackendExecutionError(
                f"Backend returned a result of the wrong type: {type(result)}. "
                "Expected an instance of agent_system.core.contracts.IssueResult."
            )
        return result
    except (BackendMissingError, BackendExecutionError):
        raise
    except Exception as e:
        raise BackendExecutionError(
            f"Error while running process_issue: {e}"
        ) from e


call_issue_agent = call_agent


def resolve_chat_turn() -> Callable[[ChatTurn], ChatOutcome]:
    """
    Load `run_chat_turn` (chat path: text -> router -> issue agent) from the orchestrator.

    Raises:
        BackendMissingError: The orchestrator is missing or does not export run_chat_turn.
    """
    try:
        from agent_system.orchestrator import run_chat_turn
    except ImportError as e:
        raise BackendMissingError(
            f"The orchestrator chat path is not available: {e}"
        ) from e
    return run_chat_turn


def call_chat_turn(
    user_text: str,
    repo_path: str | None,
    pending: IssueRequest | None = None,
    chat_turn: Callable[[ChatTurn], ChatOutcome] | None = None,
    *, triage_only: bool = False,
) -> ChatOutcome:
    """
    Send a natural-language message through the chat path, the same flow the UI uses.

    Args:
        user_text: The user's message.
        repo_path: Repository analysed by the chat session.
        triage_only: Keep the classification ticket instead of executing a specialist task.
        pending: Issue awaiting clarification; if set, the message is treated as the answer.
        chat_turn: Optional callable replacing run_chat_turn (for unit tests).
                   If None, the real backend is loaded via resolve_chat_turn().

    Returns:
        ChatOutcome with the route, the reply, and the IssueResult if the message went to the issue agent.

    Raises:
        BackendMissingError: The real backend does not exist (when chat_turn is None).
        BackendExecutionError: The backend raised an error or returned the wrong type.
    """
    from agent_system.orchestrator.process import ChatOutcome, ChatTurn

    _ensure_issue_agent_hook()
    target_fn = chat_turn if chat_turn is not None else resolve_chat_turn()
    try:
        outcome = target_fn(
            ChatTurn(user_text=user_text, history=[], repo_path=repo_path, pending=pending, triage_only=triage_only)
        )
        if not isinstance(outcome, ChatOutcome):
            raise BackendExecutionError(
                f"Backend returned a result of the wrong type: {type(outcome)}. "
                "Expected an instance of agent_system.orchestrator.process.ChatOutcome."
            )
        return outcome
    except (BackendMissingError, BackendExecutionError):
        raise
    except Exception as e:
        raise BackendExecutionError(
            f"Error while running run_chat_turn: {e}"
        ) from e


def call_resume_run(
    run_id: str,
    decision: Mapping[str, Any],
    *,
    resumer: Callable[..., Any] | None = None,
    original_payload: Mapping[str, Any] | None = None,
    thread_id: str | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Resume a paused HITL run with a structured decision ('approve', 'reject', or 'edit').

    Returns:
        Tuple of `(normalized_issue_result_dict, normalized_trace_list)`.
    """
    if not isinstance(run_id, str) or not run_id.strip():
        raise InvalidInputError("Field 'run_id' must be a non-empty string.")
    if not isinstance(decision, Mapping):
        raise InvalidInputError("Field 'decision' must be a JSON object.")

    act = decision.get("decision")
    if act not in ("approve", "reject", "edit"):
        raise InvalidInputError("Field 'decision' must be one of: 'approve', 'reject', 'edit'.")

    raw_payload = (
        decision.get("payload")
        if "payload" in decision
        else decision.get("edited_payload")
    )

    if act == "edit":
        if not isinstance(raw_payload, Mapping) or len(raw_payload) == 0:
            raise InvalidInputError("Edit decision requires a non-empty JSON object payload.")
        if (
            isinstance(original_payload, Mapping)
            and "input" in original_payload
            and "kwargs" in original_payload
            and "input" not in raw_payload
        ):
            effective_payload: dict[str, Any] | None = {
                "input": dict(raw_payload),
                "kwargs": dict(original_payload.get("kwargs") or {}),
            }
        else:
            effective_payload = dict(raw_payload)
    else:
        if raw_payload is not None:
            raise InvalidInputError("Payload is only allowed when decision is 'edit'.")
        effective_payload = None

    normalized_decision: dict[str, Any] = {"decision": act}
    if decision.get("request_id"):
        normalized_decision["request_id"] = str(decision["request_id"])
    if effective_payload is not None:
        normalized_decision["payload"] = effective_payload

    clean_run_id = run_id.strip()

    if resumer is not None:
        out = resumer(clean_run_id, normalized_decision)
        if isinstance(out, tuple) and len(out) == 2:
            res, trace = out
        else:
            res, trace = out, None
        norm_res = normalize_issue_result(res)
        norm_trace = normalize_trace(trace if trace is not None else norm_res.get("trace"))
        return norm_res, norm_trace

    entry = _PENDING_RUN_AGENTS.get(clean_run_id)
    if entry is not None:
        agent_inst, saved_trace = entry
        res = agent_inst.resume(clean_run_id, normalized_decision)
        if not get_approval_requests(res):
            _PENDING_RUN_AGENTS.pop(clean_run_id, None)
        norm_res = normalize_issue_result(res)
        norm_trace = normalize_trace(saved_trace if saved_trace is not None else norm_res.get("trace"))
        return norm_res, norm_trace

    try:
        from agent_system.orchestrator.process import PendingApprovalNotFound, resume_approval
    except ImportError as exc:
        raise BackendMissingError("HITL checkpoint resume backend (#25/#23) is not available.") from exc
    try:
        result = resume_approval(thread_id or clean_run_id, normalized_decision, run_id=clean_run_id)
    except PendingApprovalNotFound as exc:
        raise NotFoundError(f"No paused checkpointed run found for run_id '{clean_run_id}'.") from exc
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    except Exception as exc:
        raise BackendExecutionError(f"Error while resuming tool approval: {exc}") from exc
    normalized = normalize_issue_result(result)
    return normalized, normalize_trace(normalized.get("trace"))


def _resolve_rag_callable() -> Callable[..., Any]:
    """Load the public QA entry point when the endpoint is used."""
    try:
        from agent_system.subagents.rag_agent import query_codebase
    except ImportError as exc:
        raise BackendMissingError("RAG Q&A backend is not available.") from exc
    return query_codebase


def call_rag_query(
    query: str,
    repo_path: str | None = None,
    *,
    top_k: int = 5,
    history: Sequence[dict[str, str]] = (),
    rag_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """
    Execute a grounded codebase Q&A query and validate returned citations against the repository.
    """
    if not isinstance(query, str) or not query.strip():
        raise InvalidInputError("Field 'query' must be a non-empty string.")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not (1 <= top_k <= 50):
        raise InvalidInputError("Field 'top_k' must be an integer between 1 and 50.")

    resolved_repo: str | None = None
    if repo_path is not None and str(repo_path).strip() != "":
        p = Path(str(repo_path).strip())
        if not p.exists() or not p.is_dir():
            raise InvalidInputError(
                f"Repository path does not exist or is not a directory: '{repo_path}'."
            )
        resolved_repo = str(p.resolve())

    if resolved_repo is None:
        raise InvalidInputError("Field 'repo_path' is required for codebase Q&A.")

    target_fn = rag_fn if rag_fn is not None else _resolve_rag_callable()
    clean_query = query.strip()

    # Keep the three-argument contract for injected CLI and test backends.
    kwargs = {"history": history} if rag_fn is None and history else {}
    raw = target_fn(query=clean_query, repo_path=resolved_repo, top_k=top_k, **kwargs)

    if isinstance(raw, str):
        raw_dict: dict[str, Any] = {"answer": raw}
    else:
        converted = to_dict(raw)
        raw_dict = dict(converted) if isinstance(converted, Mapping) else {"answer": str(raw)}

    answer = str(
        raw_dict.get("answer")
        or raw_dict.get("reply")
        or raw_dict.get("message")
        or ""
    )

    explicit_citations = raw_dict.get("citations")
    candidate_citations: list[Mapping[str, Any]] = []
    if isinstance(explicit_citations, Sequence) and not isinstance(explicit_citations, (str, bytes)):
        for c in explicit_citations:
            if isinstance(c, Mapping):
                candidate_citations.append(c)
            else:
                cd = to_dict(c)
                if isinstance(cd, Mapping):
                    candidate_citations.append(cd)

    inline_citations = extract_citations_from_text(answer)
    for ic in inline_citations:
        candidate_citations.append(ic)

    valid_citations, invalid_citations = validate_citations_against_repo(
        candidate_citations, resolved_repo, indexed_only=rag_fn is None,
    )

    insufficient_evidence = bool(raw_dict.get("insufficient_evidence", False)) or (
        len(valid_citations) == 0 and len(invalid_citations) > 0
    )

    return {
        "query": clean_query,
        "run_id": raw_dict.get("run_id"),
        "repo_path": resolved_repo,
        "answer": answer,
        "citations": valid_citations,
        "invalid_citations": invalid_citations,
        "grounded": bool(valid_citations) and not invalid_citations and not insufficient_evidence,
        "insufficient_evidence": insufficient_evidence,
        "trace": normalize_trace(raw_dict.get("trace")),
    }


def call_test_generation(
    request: Mapping[str, Any] | Any,
    *,
    generator: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Invoke UC-07 TestGenerationAgent and return a normalized JSON-serializable report dict."""
    try:
        from agent_system.subagents.test_generation_agent import (
            TestGenerationError,
            TestGenerationRequest,
            generate_unit_tests,
        )
    except ImportError as exc:
        raise BackendMissingError(f"UC-07 test generation backend is not available: {exc}") from exc

    from pydantic import ValidationError

    try:
        if isinstance(request, TestGenerationRequest):
            validated = request
        elif isinstance(request, Mapping):
            validated = TestGenerationRequest.model_validate(dict(request))
        else:
            raise InvalidInputError("Test generation request must be a mapping or TestGenerationRequest.")
    except ValidationError as exc:
        raise InvalidInputError(f"Invalid UC-07 test generation request: {exc}") from exc

    target_fn = generator if generator is not None else generate_unit_tests
    try:
        raw = target_fn(validated)
    except TestGenerationError as exc:
        raise InvalidInputError(str(exc)) from exc
    except (BackendMissingError, BackendExecutionError, InvalidInputError):
        raise
    except Exception as exc:
        raise BackendExecutionError(f"Error while running UC-07 test generation: {exc}") from exc

    converted = to_dict(raw)
    if not isinstance(converted, Mapping):
        raise BackendExecutionError(
            f"UC-07 backend returned unexpected type: {type(raw).__name__}"
        )
    out = dict(converted)
    if "trace" in out:
        out["trace"] = normalize_trace(out["trace"])
    return out


def call_release_notes(
    payload: Mapping[str, Any],
    *,
    release_notes_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Execute UC-09 grounded PR description and Keep-a-Changelog generation through the adapter."""
    if not isinstance(payload, Mapping):
        raise InvalidInputError("Release notes request must be a JSON object.")

    try:
        from pydantic import ValidationError as PydanticValidationError
        from agent_system.subagents.release_notes_agent import (
            ReleaseNotesRequest,
            generate_release_notes,
        )
    except ImportError as exc:
        raise BackendMissingError("UC-09 release notes backend (T14) is not available.") from exc

    raw_repo = payload.get("repo_path", ".")
    if not isinstance(raw_repo, str) or not raw_repo.strip():
        raise InvalidInputError("Field 'repo_path' must be a non-empty string.")
    repo_dir = Path(raw_repo.strip())
    if not repo_dir.exists() or not repo_dir.is_dir():
        raise InvalidInputError(
            f"Repository path does not exist or is not a directory: '{raw_repo}'."
        )

    request_data = dict(payload)
    request_data["repo_path"] = str(repo_dir.resolve())
    try:
        req = ReleaseNotesRequest.model_validate(request_data)
    except (PydanticValidationError, ValueError, TypeError) as exc:
        raise InvalidInputError(f"Invalid UC-09 request: {exc}") from exc

    target_fn = release_notes_fn if release_notes_fn is not None else generate_release_notes
    try:
        report = target_fn(req)
    except (InvalidInputError, BackendMissingError, BackendExecutionError):
        raise
    except Exception as exc:
        raise BackendExecutionError(f"Error while running UC-09 release notes pipeline: {exc}") from exc

    out = to_dict(report)
    if not isinstance(out, dict):
        raise BackendExecutionError("UC-09 backend returned an invalid report structure.")
    if "trace" in out:
        out["trace"] = normalize_trace(out["trace"])
    return out


def _feature_agent(agent: Any | None) -> Any:
    if agent is not None:
        return agent
    try:
        from agent_system.core.llm.client import create_llm_client
        from agent_system.subagents.feature_agent import FeatureAgent
    except ImportError as exc:
        raise BackendMissingError(f"UC-04 feature agent backend is not available: {exc}") from exc
    return FeatureAgent(create_llm_client())


def _feature_call(action: Callable[[], Any]) -> dict[str, Any]:
    try:
        from agent_system.subagents.feature_agent import TaskIdConflict, TaskNotFound
    except ImportError as exc:
        raise BackendMissingError(f"UC-04 feature agent backend is not available: {exc}") from exc
    try:
        report = action()
    except TaskNotFound as exc:
        raise NotFoundError(str(exc)) from exc
    except TaskIdConflict as exc:
        raise ConflictError(str(exc)) from exc
    except (InvalidInputError, BackendMissingError, BackendExecutionError):
        raise
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    except Exception as exc:
        raise BackendExecutionError(f"Error while running UC-04 feature task: {exc}") from exc
    out = to_dict(report)
    if not isinstance(out, dict):
        raise BackendExecutionError("UC-04 backend returned an invalid report structure.")
    return out


def call_feature_task(payload: Mapping[str, Any], *, agent: Any | None = None) -> dict[str, Any]:
    """Start UC-04 (plan -> step-by-step execution) in a persistent workspace copy."""
    if not isinstance(payload, Mapping):
        raise InvalidInputError("Feature task request must be a JSON object.")
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        raise InvalidInputError("Field 'title' must be a non-empty string.")
    description = payload.get("description")
    description = description.strip() if isinstance(description, str) and description.strip() else title.strip()
    raw_repo = payload.get("repo_path", ".")
    if not isinstance(raw_repo, str) or not raw_repo.strip() or not Path(raw_repo.strip()).is_dir():
        raise InvalidInputError(f"Repository path does not exist or is not a directory: '{raw_repo}'.")
    task_id = payload.get("task_id")
    if task_id is not None and not isinstance(task_id, str):
        raise InvalidInputError("Field 'task_id' must be a string.")

    try:
        from pydantic import ValidationError as PydanticValidationError
        from agent_system.subagents.feature_agent import FeatureTaskRequest

        request = FeatureTaskRequest(
            issue=IssueRequest(
                title=title.strip(), description=description, repo_path=str(Path(raw_repo.strip()).resolve()),
            ),
            acceptance_criteria=payload.get("acceptance_criteria") or [],
            affected_files=payload.get("affected_files") or [],
        )
    except ImportError as exc:
        raise BackendMissingError(f"UC-04 feature agent backend is not available: {exc}") from exc
    except PydanticValidationError as exc:
        raise InvalidInputError(f"Invalid UC-04 request: {exc}") from exc
    runner = _feature_agent(agent)
    return _feature_call(lambda: runner.start(request, task_id or None))


def call_resume_task(task_id: str, *, agent: Any | None = None) -> dict[str, Any]:
    """Continue a UC-04 task from its last checkpoint."""
    runner = _feature_agent(agent)
    return _feature_call(lambda: runner.resume(task_id))


def call_task_status(task_id: str, *, agent: Any | None = None) -> dict[str, Any]:
    """Read the saved state of a UC-04 task without running anything."""
    runner = _feature_agent(agent)
    return _feature_call(lambda: runner.status(task_id))


def _memory_for(repo_path: Any):
    from agent_system.orchestrator.memory import RepoMemory

    if not isinstance(repo_path, str) or not repo_path.strip() or not Path(repo_path.strip()).is_dir():
        raise InvalidInputError(f"Repository path does not exist or is not a directory: '{repo_path}'.")
    return RepoMemory(repo_path.strip())


def _memory_call(action: Any) -> Any:
    try:
        return action()
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    except OSError as exc:
        raise BackendExecutionError(f"Could not access repository memory: {exc}") from exc


def call_memory_list(repo_path: Any) -> dict[str, Any]:
    """List the conventions learned for a repository, with their source run and creation time."""
    memory = _memory_for(repo_path)
    entries = _memory_call(memory.entries)
    return {"repo_path": str(memory.path.parents[1]), "entries": [entry.to_dict() for entry in entries]}


def call_memory_set(repo_path: Any, key: Any, value: Any) -> dict[str, Any]:
    """Add or edit one convention by hand; it is recorded with the source `manual`."""
    memory = _memory_for(repo_path)
    entry = _memory_call(lambda: memory.set(key, value, "manual"))
    return {"entry": entry.to_dict()}


def call_memory_delete(repo_path: Any, key: Any = None) -> dict[str, Any]:
    """Delete one convention, or every convention when `key` is omitted."""
    memory = _memory_for(repo_path)
    if key is None:
        return {"deleted": _memory_call(memory.clear)}
    if not isinstance(key, str) or not key.strip():
        raise InvalidInputError("Memory key must be a non-empty string.")
    if not _memory_call(lambda: memory.delete(key.strip())):
        raise NotFoundError(f"No memory entry named '{key.strip()}'.")
    return {"deleted": 1}


def call_safe_refactor(
    payload: Mapping[str, Any],
    *,
    refactor_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Execute UC-10 behavior-preserving safe refactor through the adapter."""
    if not isinstance(payload, Mapping):
        raise InvalidInputError("Safe refactor request must be a JSON object.")

    try:
        from pydantic import ValidationError as PydanticValidationError
        from agent_system.subagents.safe_refactor_agent import (
            RefactorRequest,
            run_safe_refactor,
        )
    except ImportError as exc:
        raise BackendMissingError("UC-10 safe refactor backend (T15) is not available.") from exc

    raw_repo = payload.get("repo_path", ".")
    if not isinstance(raw_repo, str) or not raw_repo.strip():
        raise InvalidInputError("Field 'repo_path' must be a non-empty string.")
    repo_dir = Path(raw_repo.strip())
    if not repo_dir.exists() or not repo_dir.is_dir():
        raise InvalidInputError(
            f"Repository path does not exist or is not a directory: '{raw_repo}'."
        )

    request_data = dict(payload)
    request_data["repo_path"] = str(repo_dir.resolve())
    try:
        req = RefactorRequest.model_validate(request_data)
    except (PydanticValidationError, ValueError, TypeError) as exc:
        raise InvalidInputError(f"Invalid UC-10 request: {exc}") from exc

    target_fn = refactor_fn if refactor_fn is not None else run_safe_refactor
    try:
        report = target_fn(req)
    except (InvalidInputError, BackendMissingError, BackendExecutionError, NotFoundError, ConflictError):
        raise
    except Exception as exc:
        raise BackendExecutionError(f"Error while running UC-10 safe refactor pipeline: {exc}") from exc

    out = to_dict(report)
    if not isinstance(out, dict):
        raise BackendExecutionError("UC-10 backend returned an invalid report structure.")
    if "trace" in out:
        out["trace"] = normalize_trace(out["trace"])
    return out


def call_safe_refactor_resume(
    payload: Mapping[str, Any],
    *,
    resume_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Resume a paused UC-10 Safe Refactor run with an explicit human decision."""
    if not isinstance(payload, Mapping):
        raise InvalidInputError("Safe refactor resume request must be a JSON object.")

    try:
        from pydantic import ValidationError as PydanticValidationError
        from agent_system.subagents.safe_refactor_agent import (
            ApprovalResumeRequest,
            resume_safe_refactor,
        )
    except ImportError as exc:
        raise BackendMissingError("UC-10 safe refactor backend (T15) is not available.") from exc

    try:
        resume_req = ApprovalResumeRequest.model_validate(dict(payload))
    except (PydanticValidationError, ValueError, TypeError) as exc:
        raise InvalidInputError(f"Invalid UC-10 resume request: {exc}") from exc

    target_fn = resume_fn if resume_fn is not None else resume_safe_refactor
    try:
        report = (
            target_fn(resume_req.thread_id, resume_req, checkpoint_db_path=resume_req.checkpoint_db_path)
            if resume_fn is None
            else target_fn(resume_req.thread_id, resume_req)
        )
    except KeyError as exc:
        raise NotFoundError(f"UC-10 refactor thread not found or already finalized: {resume_req.thread_id}") from exc
    except (InvalidInputError, BackendMissingError, BackendExecutionError, NotFoundError, ConflictError):
        raise
    except Exception as exc:
        raise BackendExecutionError(f"Error while resuming UC-10 safe refactor: {exc}") from exc

    out = to_dict(report)
    if not isinstance(out, dict):
        raise BackendExecutionError("UC-10 backend returned an invalid report structure.")
    if "trace" in out:
        out["trace"] = normalize_trace(out["trace"])
    return out
