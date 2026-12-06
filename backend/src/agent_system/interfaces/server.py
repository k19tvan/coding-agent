"""
REST API (and static host for the built web UI) for the AI Issue Agent.

Uses only the Python standard library (http.server). Every message goes through
`agent_system.orchestrator.run_chat_turn`, which decides between conversation (conversation agent) and
issue handling (issue agent). Chat sessions live in memory only and are lost on restart.

Run (from backend/):
    python -m agent_system.interfaces.server                 # Listens on http://127.0.0.1:8000
    python -m agent_system.interfaces.server --port 8080      # Listens on port 8080

The web UI lives in frontend/ (React). If frontend/dist has been built, this server serves it at `/`;
during development run `npm run dev` in frontend/ (it proxies /api to this server).

Endpoints:
    GET    /                                   UI (if the frontend is built)
    GET    /assets/<file>                      JS/CSS/font files of the built UI
    GET    /api/info                           LLM information
    GET    /api/sessions                       List chat sessions -> {sessions}
    POST   /api/sessions                       {repo_path?} -> new chat session
    GET    /api/sessions/<id>                  Session detail with messages
    DELETE /api/sessions/<id>                  Delete a session -> {ok}
    POST   /api/sessions/<id>/messages         {content, repo_path?} -> {user_message, assistant_message, session}
    POST   /api/sessions/<id>/resume           {decision, payload?, approval_id?} -> resume paused HITL run
    GET    /api/approvals                      List HITL approval requests -> {approvals}
    POST   /api/approvals/<id>/respond         {decision, payload?, session_id?, run_id?} -> resolve approval
    POST   /api/rag/query                      {query, repo_path?, session_id?, top_k?} -> grounded answer + citations
    POST   /api/issues                         {title, description, repo_path, clarified_text} -> IssueResult
"""

from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import sys
import threading
import urllib.parse
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

# Backend root directory (contains examples/, evals/, tests/); must be on sys.path to import internal modules
BACKEND_ROOT = Path(__file__).resolve().parents[3]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from pydantic import ValidationError

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    _ensure_issue_agent_hook,
    call_agent,
    call_rag_query,
    call_release_notes,
    call_resume_run,
    call_safe_refactor,
    call_safe_refactor_resume,
    extract_citations_from_text,
    get_approval_requests,
    normalize_approval_request,
    normalize_issue_result,
    normalize_trace,
    validate_citations_against_repo,
)
from agent_system.orchestrator import ChatTurn, run_chat_turn
from agent_system.subagents.issue_agent.tools.list_files import (
    _BINARY_EXTENSIONS,
    _is_ignored_dir,
)
from agent_system.subagents.issue_agent.tools.read_file import (
    _ENCODINGS_TO_TRY,
    _is_denied,
)

logger = logging.getLogger(__name__)

# The React UI is built into frontend/dist (override with the FRONTEND_DIST environment variable)
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST") or BACKEND_ROOT.parent / "frontend" / "dist")
ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}
DEFAULT_REPO_PATH = "tests/fixtures/sample_repo"
DEFAULT_SESSION_TITLE = "New chat"
MAX_BODY_BYTES = 1_000_000
MAX_MESSAGE_CHARS = 8_000
MAX_TITLE_CHARS = 40
SESSION_PREFIX = "/api/sessions/"
APPROVAL_PREFIX = "/api/approvals/"

# Optional hooks for unit tests and test doubles
_TEST_PROCESSOR: Callable[[IssueRequest], IssueResult] | None = None
_TEST_RESUMER: Callable[..., Any] | None = None
_TEST_RAG_FN: Callable[..., Any] | None = None

_sessions: dict[str, "ChatSession"] = {}
_approvals: dict[str, dict[str, Any]] = {}
_sessions_lock = threading.RLock()
_uc10_resume_lock = threading.RLock()


def set_test_processor(processor: Callable[[IssueRequest], IssueResult] | None) -> None:
    """Set an optional processor for /api/issues (useful for unit tests)."""
    global _TEST_PROCESSOR
    _TEST_PROCESSOR = processor


def set_test_resumer(resumer: Callable[..., Any] | None) -> None:
    """Set an optional resumer for HITL approval endpoints (useful for unit tests)."""
    global _TEST_RESUMER
    _TEST_RESUMER = resumer


def set_test_rag_fn(rag_fn: Callable[..., Any] | None) -> None:
    """Set an optional RAG query callable for /api/rag/query (useful for unit tests)."""
    global _TEST_RAG_FN
    _TEST_RAG_FN = rag_fn


class ApiError(Exception):
    """API error carrying a specific HTTP status and a JSON message."""

    def __init__(self, status: HTTPStatus, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code or status.name.lower()


def resolve_repo_path(raw: Any) -> str:
    """
    Normalise repo_path and check that it exists.
    Relative paths are resolved from the backend/ directory, independent of the server's cwd.
    """
    if raw is not None and not isinstance(raw, str):
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            "The repository path must be a valid string",
            code="invalid_repo_path",
        )
    cleaned = (raw or "").strip() or DEFAULT_REPO_PATH
    path = Path(cleaned).expanduser()
    if not path.is_absolute():
        path = BACKEND_ROOT / path
    path = path.resolve()
    if not path.is_dir():
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            f"The repository path does not exist or is not a directory: {raw or DEFAULT_REPO_PATH}",
            code="invalid_repo_path",
        )
    return str(path)


def get_llm_info() -> dict[str, Any]:
    """Return the model and whether it runs offline or online."""
    try:
        from agent_system.core.config import config

        provider = (config.LLM_PROVIDER or "fake").strip().lower()
        model = config.LLM_MODEL or "offline-rules"
    except Exception:
        provider = "fake"
        model = "offline-rules"

    is_offline = provider in ("fake", "offline", "none", "mock")
    return {
        "provider": provider,
        "model": model,
        "is_offline": is_offline,
    }


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _required_text(body: dict[str, Any], key: str, max_chars: int) -> str:
    raw = body.get(key)
    if not isinstance(raw, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Field '{key}' must be a string", f"invalid_{key}")
    text = raw.strip()
    if not text:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Field '{key}' must not be empty", f"empty_{key}")
    if len(text) > max_chars:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Message exceeds {max_chars} characters", "message_too_long")
    return text


def _optional_repo_path(body: dict[str, Any]) -> str | None:
    raw = body.get("repo_path")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        return resolve_repo_path(raw)
    except ApiError as exc:
        raise ApiError(exc.status, f"Repository path not found or not a directory: {raw}", exc.code) from exc


def _new_message(role: str, content: str, **extra: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex[:12], "role": role, "content": content, "created_at": _now(), **extra}


@dataclass
class ChatSession:
    id: str
    repo_path: str | None
    created_at: str
    updated_at: str
    title: str = DEFAULT_SESSION_TITLE
    messages: list[dict[str, Any]] = field(default_factory=list)
    pending: IssueRequest | None = None
    pending_approvals: list[str] = field(default_factory=list)
    busy: bool = False

    @property
    def session_id(self) -> str:
        return self.id

    def _session_pending_approvals(self, store: "SessionStore | None" = None) -> list[dict[str, Any]]:
        active_store = store or _default_store
        return active_store.list_approvals(session_id=self.id, status="pending")

    def summary(self, store: "SessionStore | None" = None) -> dict[str, Any]:
        approvals = self._session_pending_approvals(store)
        return {
            "id": self.id,
            "session_id": self.id,
            "title": self.title,
            "repo_path": self.repo_path,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": len(self.messages),
            "has_pending": self.pending is not None or len(approvals) > 0,
            "pending_approvals": approvals,
        }

    def detail(self, store: "SessionStore | None" = None) -> dict[str, Any]:
        approvals = self._session_pending_approvals(store)
        return {
            "id": self.id,
            "session_id": self.id,
            "title": self.title,
            "repo_path": self.repo_path,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": list(self.messages),
            "pending": (
                self.pending.model_dump(mode="json")
                if hasattr(self.pending, "model_dump")
                else self.pending
            ),
            "pending_approvals": approvals,
            "message_count": len(self.messages),
            "has_pending": self.pending is not None or len(approvals) > 0,
        }

    def to_dict(self, store: "SessionStore | None" = None) -> dict[str, Any]:
        return self.detail(store=store)


Session = ChatSession


class SessionStore:
    """Thread-safe store for chat sessions and HITL approval requests."""

    def __init__(self, *, use_global: bool = False) -> None:
        self._use_global = use_global
        self._local_lock = threading.RLock()
        self._local_sessions: dict[str, ChatSession] = {}
        self._local_approvals: dict[str, dict[str, Any]] = {}

    @property
    def _lock(self) -> threading.RLock:
        return _sessions_lock if self._use_global else self._local_lock

    @property
    def _sessions_map(self) -> dict[str, ChatSession]:
        return _sessions if self._use_global else self._local_sessions

    @property
    def _approvals_map(self) -> dict[str, dict[str, Any]]:
        return _approvals if self._use_global else self._local_approvals

    def create(self, repo_path: str | None = None) -> ChatSession:
        now = _now()
        session = ChatSession(
            id=uuid.uuid4().hex[:12],
            repo_path=repo_path,
            created_at=now,
            updated_at=now,
        )
        with self._lock:
            self._sessions_map[session.id] = session
        return session

    def get(self, session_id: str) -> ChatSession | None:
        with self._lock:
            return self._sessions_map.get(session_id)

    def list(self) -> list[ChatSession]:
        with self._lock:
            sessions = list(self._sessions_map.values())
        sessions.sort(key=lambda s: s.updated_at, reverse=True)
        return sessions

    def delete(self, session_id: str) -> bool:
        with self._lock:
            if session_id not in self._sessions_map:
                return False
            del self._sessions_map[session_id]
            to_delete = [
                aid
                for aid, app in self._approvals_map.items()
                if app.get("session_id") == session_id
            ]
            for aid in to_delete:
                del self._approvals_map[aid]
            return True

    def register_approval(
        self,
        raw: Mapping[str, Any],
        *,
        session_id: str | None = None,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        norm = normalize_approval_request(raw, session_id=session_id, run_id=run_id)
        approval_id = norm["approval_id"]
        with self._lock:
            self._approvals_map[approval_id] = dict(norm)
            resolved_sid = norm.get("session_id")
            if resolved_sid and resolved_sid in self._sessions_map:
                sess = self._sessions_map[resolved_sid]
                if approval_id not in sess.pending_approvals:
                    sess.pending_approvals.append(approval_id)
        return dict(norm)

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self._lock:
            if approval_id in self._approvals_map:
                return dict(self._approvals_map[approval_id])
            for app in self._approvals_map.values():
                if app.get("request_id") == approval_id:
                    return dict(app)
        return None

    def list_approvals(
        self,
        *,
        session_id: str | None = None,
        status: str | None = "pending",
    ) -> list[dict[str, Any]]:
        with self._lock:
            items: list[dict[str, Any]] = []
            for app in self._approvals_map.values():
                app_sid = app.get("session_id")
                # If global _sessions was reset in a test fixture, ignore orphaned session approvals
                if self._use_global and app_sid and app_sid not in self._sessions_map and session_id is None:
                    continue
                if session_id is not None and app_sid != session_id:
                    continue
                if status is not None and status != "all" and app.get("status") != status:
                    continue
                items.append(dict(app))
        return items

    def update_approval(self, approval_id: str, **updates: Any) -> dict[str, Any]:
        with self._lock:
            target_key = approval_id if approval_id in self._approvals_map else None
            if target_key is None:
                for k, app in self._approvals_map.items():
                    if app.get("request_id") == approval_id:
                        target_key = k
                        break
            if target_key is None:
                raise NotFoundError(f"Approval request not found: {approval_id}")
            current = self._approvals_map[target_key]
            current.update(updates)
            resolved_sid = current.get("session_id")
            if current.get("status") != "pending" and resolved_sid and resolved_sid in self._sessions_map:
                sess = self._sessions_map[resolved_sid]
                if target_key in sess.pending_approvals:
                    sess.pending_approvals.remove(target_key)
            return dict(current)


_default_store = SessionStore(use_global=True)


def _get_session_locked(session_id: str, store: SessionStore | None = None) -> ChatSession:
    active_store = store or _default_store
    session = active_store._sessions_map.get(session_id)
    if session is None:
        raise ApiError(HTTPStatus.NOT_FOUND, f"Chat not found: {session_id}", "session_not_found")
    return session


def handle_info() -> dict[str, Any]:
    """Endpoint GET /api/info."""
    return {"llm": get_llm_info()}


_EXTENSION_LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".json": "json",
    ".md": "markdown",
    ".markdown": "markdown",
    ".css": "css",
    ".html": "html",
    ".htm": "html",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".sh": "bash",
    ".bash": "bash",
    ".sql": "sql",
    ".txt": "text",
    ".toml": "toml",
    ".ini": "ini",
    ".env_example": "text",
}


def handle_repo_tree(raw_repo_path: Any = None) -> dict[str, Any]:
    """Endpoint GET /api/repo/tree: Return the directory tree of the repository."""
    resolved_str = resolve_repo_path(raw_repo_path)
    root = Path(resolved_str)

    def _build_tree(dir_path: Path, rel_dir: str = "", depth: int = 0) -> list[dict[str, Any]]:
        if depth > 12:
            return []
        items: list[dict[str, Any]] = []
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            for entry in entries:
                if entry.name.startswith(".") and entry.name not in (".gitignore", ".env.example"):
                    continue
                if entry.is_dir() and _is_ignored_dir(entry.name):
                    continue
                rel_path = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
                if entry.is_dir():
                    children = _build_tree(entry, rel_path, depth + 1)
                    items.append({
                        "name": entry.name,
                        "path": rel_path,
                        "type": "directory",
                        "children": children,
                    })
                elif entry.is_file():
                    if entry.suffix.lower() in _BINARY_EXTENSIONS:
                        continue
                    try:
                        size = entry.stat().st_size
                    except OSError:
                        size = 0
                    items.append({
                        "name": entry.name,
                        "path": rel_path,
                        "type": "file",
                        "size": size,
                    })
        except OSError:
            pass
        return items

    return {
        "repo_path": str(root),
        "root_name": root.name,
        "tree": _build_tree(root),
    }


def handle_repo_file(raw_repo_path: Any, file_path_str: Any) -> dict[str, Any]:
    """Endpoint GET /api/repo/file: Return the contents of a file inside the repository."""
    if not file_path_str or not isinstance(file_path_str, str) or not file_path_str.strip():
        raise ApiError(HTTPStatus.BAD_REQUEST, "Parameter 'path' is required", "missing_path")

    resolved_repo = Path(resolve_repo_path(raw_repo_path))
    target = (resolved_repo / file_path_str.strip()).resolve()

    try:
        target.relative_to(resolved_repo)
    except (ValueError, OSError) as exc:
        raise ApiError(
            HTTPStatus.FORBIDDEN,
            f"Path traversal or symlink escape blocked: '{file_path_str}'",
            "access_denied",
        ) from exc

    denied, reason = _is_denied(target)
    if denied:
        raise ApiError(HTTPStatus.FORBIDDEN, reason, "access_denied")

    if not target.exists():
        raise ApiError(HTTPStatus.NOT_FOUND, f"File not found: {file_path_str}", "file_not_found")
    if target.is_dir():
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Path is a directory, not a file: {file_path_str}", "is_a_directory")
    if target.suffix.lower() in _BINARY_EXTENSIONS:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Cannot view binary file: {target.name}", "binary_file")

    content: str | None = None
    for enc in _ENCODINGS_TO_TRY:
        try:
            content = target.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, OSError):
            continue

    if content is None:
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            f"Could not decode file '{target.name}' with supported encodings",
            "decode_error",
        )

    rel_path = str(target.relative_to(resolved_repo)).replace("\\", "/")
    language = _EXTENSION_LANGUAGES.get(target.suffix.lower(), "text")
    lines_count = len(content.splitlines()) if content else 0

    return {
        "repo_path": str(resolved_repo),
        "path": rel_path,
        "name": target.name,
        "content": content,
        "size": len(content.encode("utf-8")),
        "lines": lines_count,
        "language": language,
    }


def handle_list_sessions(store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint GET /api/sessions: list chat sessions, newest first."""
    active_store = store or _default_store
    with active_store._lock:
        summaries = [s.summary(store=active_store) for s in active_store._sessions_map.values()]
    summaries.sort(key=lambda s: s["updated_at"], reverse=True)
    return {"sessions": summaries}


def handle_create_session(body: dict[str, Any], store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint POST /api/sessions: create a new chat session."""
    active_store = store or _default_store
    repo_path = _optional_repo_path(body)
    session = active_store.create(repo_path=repo_path)
    return session.detail(store=active_store)


def handle_get_session(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint GET /api/sessions/<id>."""
    active_store = store or _default_store
    with active_store._lock:
        return _get_session_locked(session_id, store=active_store).detail(store=active_store)


def handle_delete_session(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint DELETE /api/sessions/<id>."""
    active_store = store or _default_store
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing a message, try again later", "session_busy")
        active_store.delete(session_id)
    return {"ok": True}


def handle_send_message(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
    *,
    chat_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/messages: send a message and return the orchestrator's reply."""
    active_store = store or _default_store
    content = _required_text(body, "content", MAX_MESSAGE_CHARS)
    requested_repo = _optional_repo_path(body)

    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing the previous message", "session_busy")
        session.busy = True
        history = [{"role": m["role"], "content": m["content"]} for m in session.messages]
        pending = session.pending
        repo_path = requested_repo or session.repo_path

    _ensure_issue_agent_hook()
    target_turn_fn = chat_fn if chat_fn is not None else run_chat_turn
    try:
        outcome = target_turn_fn(
            ChatTurn(user_text=content, history=history, repo_path=repo_path, pending=pending)
        )
    finally:
        with active_store._lock:
            session.busy = False

    if isinstance(outcome, Mapping):
        outcome_route = str(outcome.get("route") or "")
        outcome_reply = str(outcome.get("reply") or "")
        outcome_run_id = str(outcome.get("run_id") or "")
        outcome_result = outcome.get("result")
        outcome_pending = outcome.get("pending")
    else:
        outcome_route = outcome.route
        outcome_reply = outcome.reply
        outcome_run_id = outcome.run_id
        outcome_result = outcome.result
        outcome_pending = outcome.pending

    result_dict: dict[str, Any] | None = (
        normalize_issue_result(outcome_result) if outcome_result is not None else None
    )

    raw_approvals = get_approval_requests(outcome_result)
    if not raw_approvals and result_dict and isinstance(result_dict.get("approval_requests"), Sequence):
        raw_approvals = list(result_dict["approval_requests"])

    registered_approvals: list[dict[str, Any]] = []
    if raw_approvals:
        resolved_run_id = (result_dict or {}).get("run_id") or outcome_run_id
        for req in raw_approvals:
            reg = active_store.register_approval(
                req,
                session_id=session_id,
                run_id=resolved_run_id,
            )
            registered_approvals.append(reg)
        if result_dict is not None:
            result_dict["approval_requests"] = registered_approvals

    # Extract and validate citations against effective repo
    raw_citations: list[Mapping[str, Any]] = []
    if result_dict and isinstance(result_dict.get("citations"), Sequence):
        for c in result_dict["citations"]:
            if isinstance(c, Mapping):
                raw_citations.append(c)
    for ic in extract_citations_from_text(outcome_reply):
        raw_citations.append(ic)
    if result_dict and isinstance(result_dict.get("message"), str):
        for ic in extract_citations_from_text(result_dict["message"]):
            raw_citations.append(ic)

    valid_citations, _ = validate_citations_against_repo(raw_citations, repo_path)
    if result_dict is not None and valid_citations:
        result_dict["citations"] = valid_citations

    user_message = _new_message("user", content)
    assistant_extra: dict[str, Any] = {
        "route": outcome_route,
        "result": result_dict,
        "citations": valid_citations,
    }
    if registered_approvals:
        assistant_extra["approval_requests"] = registered_approvals

    assistant_message = _new_message(
        "assistant",
        outcome_reply,
        **assistant_extra,
    )
    with active_store._lock:
        session.repo_path = repo_path
        # Do NOT set session.pending (UC-01 missing field clarification) when paused for HITL tool approval
        if registered_approvals:
            session.pending = None
        else:
            session.pending = outcome_pending
        session.messages.extend([user_message, assistant_message])
        if session.title == DEFAULT_SESSION_TITLE:
            session.title = content.splitlines()[0][:MAX_TITLE_CHARS]
        session.updated_at = _now()
        summary = session.summary(store=active_store)

    return {
        "user_message": user_message,
        "assistant_message": assistant_message,
        "session": summary,
        "citations": valid_citations,
        "approval_requests": registered_approvals,
        "pending_approvals": registered_approvals,
    }


def handle_list_approvals(
    store: SessionStore | None = None,
    *,
    session_id: str | None = None,
    status: str | None = "pending",
) -> dict[str, Any]:
    """Endpoint GET /api/approvals: list HITL approval requests."""
    active_store = store or _default_store
    approvals = active_store.list_approvals(session_id=session_id, status=status)
    return {"approvals": approvals}


def handle_respond_approval(
    approval_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
    *,
    resumer: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/approvals/<id>/respond: resolve a pending HITL approval request."""
    active_store = store or _default_store
    if not isinstance(body, dict):
        raise InvalidInputError("Request body must be a JSON object.")
    if not approval_id or not isinstance(approval_id, str) or not approval_id.strip():
        raise InvalidInputError("Approval ID is required.")

    approval = active_store.get_approval(approval_id.strip())
    if approval is None:
        raise NotFoundError(f"Approval request not found: {approval_id}")

    if approval.get("status") != "pending":
        raise ConflictError(
            f"Approval '{approval_id}' has already been resolved with status '{approval.get('status')}'."
        )

    req_session_id = body.get("session_id")
    if (
        req_session_id is not None
        and approval.get("session_id") is not None
        and str(req_session_id) != str(approval["session_id"])
    ):
        raise ConflictError("Approval does not belong to the specified session_id.")

    req_run_id = body.get("run_id")
    if (
        req_run_id is not None
        and approval.get("run_id") is not None
        and str(req_run_id) != str(approval["run_id"])
    ):
        raise ConflictError("Approval does not belong to the specified run_id.")

    decision_str = body.get("decision")
    if decision_str not in ("approve", "reject", "edit"):
        raise InvalidInputError("Field 'decision' must be one of: 'approve', 'reject', 'edit'.")

    if decision_str == "edit" and not approval.get("can_edit", True):
        raise InvalidInputError("This approval request does not allow editing.")

    decision_input: dict[str, Any] = {
        "decision": decision_str,
        "request_id": approval.get("request_id") or approval["approval_id"],
    }
    if "payload" in body:
        decision_input["payload"] = body["payload"]
    elif "edited_payload" in body:
        decision_input["edited_payload"] = body["edited_payload"]

    effective_resumer = resumer if resumer is not None else _TEST_RESUMER
    target_run_id = str(approval.get("run_id") or approval["approval_id"])

    resumed_result, trace = call_resume_run(
        target_run_id,
        decision_input,
        resumer=effective_resumer,
        original_payload=approval.get("payload"),
    )

    status_map = {
        "approve": "approved",
        "reject": "rejected",
        "edit": "edited",
    }
    new_status = status_map[decision_str]
    edited_payload = (
        body.get("payload")
        if "payload" in body
        else body.get("edited_payload")
    ) if decision_str == "edit" else None

    updated_approval = active_store.update_approval(
        approval["approval_id"],
        status=new_status,
        decision=decision_str,
        edited_payload=edited_payload,
        resolved_at=_now(),
    )

    session_obj: ChatSession | None = None
    assistant_msg: dict[str, Any] | None = None
    bound_session_id = approval.get("session_id")
    if bound_session_id:
        session_obj = active_store.get(str(bound_session_id))
        if session_obj is not None:
            followup_approvals_raw = get_approval_requests(resumed_result)
            followup_registered: list[dict[str, Any]] = []
            for freq in followup_approvals_raw:
                f_reg = active_store.register_approval(
                    freq,
                    session_id=str(bound_session_id),
                    run_id=resumed_result.get("run_id") or target_run_id,
                )
                followup_registered.append(f_reg)
            if followup_registered:
                resumed_result["approval_requests"] = followup_registered

            raw_cits: list[Mapping[str, Any]] = []
            if isinstance(resumed_result.get("citations"), Sequence):
                for c in resumed_result["citations"]:
                    if isinstance(c, Mapping):
                        raw_cits.append(c)
            if isinstance(resumed_result.get("message"), str):
                for ic in extract_citations_from_text(resumed_result["message"]):
                    raw_cits.append(ic)
            valid_cits, _ = validate_citations_against_repo(raw_cits, session_obj.repo_path)
            if valid_cits:
                resumed_result["citations"] = valid_cits

            msg_content = resumed_result.get("message") or f"Decision '{decision_str}' applied."
            assistant_msg = _new_message(
                "assistant",
                msg_content,
                route="issue_agent",
                result=resumed_result,
                trace=trace,
                citations=valid_cits,
            )
            with active_store._lock:
                session_obj.messages.append(assistant_msg)
                session_obj.updated_at = _now()

    return {
        "approval": updated_approval,
        "result": resumed_result,
        "trace": trace,
        "session": session_obj.to_dict(store=active_store) if session_obj is not None else None,
        "assistant_message": assistant_msg,
    }


def handle_resume_session(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
    *,
    resumer: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/resume: resume a paused HITL approval on a session."""
    active_store = store or _default_store
    if not isinstance(body, dict):
        raise InvalidInputError("Request body must be a JSON object.")

    session = active_store.get(session_id)
    if session is None:
        raise NotFoundError(f"Chat not found: {session_id}")

    approval_id = body.get("approval_id") or body.get("request_id")
    if approval_id:
        approval = active_store.get_approval(str(approval_id))
        if approval is None:
            raise NotFoundError(f"Approval request not found: {approval_id}")
        return handle_respond_approval(
            approval["approval_id"],
            {**body, "session_id": session_id},
            active_store,
            resumer=resumer,
        )

    pending = active_store.list_approvals(session_id=session_id, status="pending")
    if not pending:
        all_approvals = active_store.list_approvals(session_id=session_id, status="all")
        if all_approvals:
            raise ConflictError("All approvals for this session have already been resolved.")
        raise ConflictError("Session has no pending approval to resume.")

    return handle_respond_approval(
        pending[0]["approval_id"],
        {**body, "session_id": session_id},
        active_store,
        resumer=resumer,
    )


def handle_rag_query(
    body: dict[str, Any],
    *,
    store: SessionStore | None = None,
    rag_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/rag/query: run a grounded codebase Q&A query."""
    active_store = store or _default_store
    if not isinstance(body, dict):
        raise InvalidInputError("Request body must be a JSON object.")

    raw_repo = body.get("repo_path")
    if (raw_repo is None or (isinstance(raw_repo, str) and not raw_repo.strip())) and body.get("session_id"):
        sess = active_store.get(str(body["session_id"]))
        if sess is not None and sess.repo_path:
            raw_repo = sess.repo_path

    resolved_repo: str | None = None
    if raw_repo is not None:
        if not isinstance(raw_repo, str):
            raise InvalidInputError("Field 'repo_path' must be a string.")
        cleaned = raw_repo.strip()
        if cleaned:
            candidate = Path(cleaned).expanduser()
            if not candidate.is_absolute():
                backend_candidate = (BACKEND_ROOT / candidate).resolve()
                if backend_candidate.exists():
                    candidate = backend_candidate
            resolved_repo = str(candidate)

    effective_rag_fn = rag_fn if rag_fn is not None else _TEST_RAG_FN
    top_k = body.get("top_k", 5)
    return call_rag_query(
        body.get("query"),  # type: ignore[arg-type]
        repo_path=resolved_repo,
        top_k=top_k,
        rag_fn=effective_rag_fn,
    )


def handle_issue(
    body: dict[str, Any],
    processor: Callable[[IssueRequest], IssueResult] | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/issues: accept an issue, call the agent and return the structured result."""
    active_store = store or _default_store
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_body")

    raw_title = body.get("title")
    if raw_title is None or not isinstance(raw_title, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Issue title is required and must be a string", "missing_title")
    title = raw_title.strip()
    if not title:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Issue title must not be empty or whitespace only", "missing_title")

    raw_description = body.get("description")
    if raw_description is None or not isinstance(raw_description, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Issue description is required and must be a string", "missing_description")
    description = raw_description.strip()
    if not description:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Issue description must not be empty or whitespace only", "missing_description")

    raw_repo_path = body.get("repo_path")
    repo_path = resolve_repo_path(raw_repo_path)

    raw_clarified = body.get("clarified_text")
    if raw_clarified is not None and not isinstance(raw_clarified, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Field clarified_text must be a string if provided", "invalid_clarified_text")
    clarified_text = raw_clarified.strip() if raw_clarified and raw_clarified.strip() else None

    try:
        request = IssueRequest(
            title=title,
            description=description,
            repo_path=repo_path,
            clarified_text=clarified_text,
        )
    except ValidationError as exc:
        fields = ", ".join(str(e.get("loc", ["?"])[0]) for e in exc.errors())
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Invalid issue data: {fields}", "validation_error") from exc

    effective_processor = processor if processor is not None else _TEST_PROCESSOR
    try:
        result = call_agent(request, processor=effective_processor)
    except BackendMissingError as exc:
        raise ApiError(HTTPStatus.SERVICE_UNAVAILABLE, str(exc), "backend_missing") from exc
    except BackendExecutionError as exc:
        raise ApiError(HTTPStatus.INTERNAL_SERVER_ERROR, str(exc), "backend_error") from exc

    out = normalize_issue_result(result)
    raw_approvals = get_approval_requests(result)
    if raw_approvals:
        out["approval_requests"] = [
            active_store.register_approval(req, run_id=out.get("run_id"))
            for req in raw_approvals
        ]

    raw_citations: list[Mapping[str, Any]] = []
    if isinstance(out.get("citations"), Sequence):
        for c in out["citations"]:
            if isinstance(c, Mapping):
                raw_citations.append(c)
    if isinstance(out.get("message"), str):
        for ic in extract_citations_from_text(out["message"]):
            raw_citations.append(ic)
    valid_citations, _ = validate_citations_against_repo(raw_citations, repo_path)
    if valid_citations:
        out["citations"] = valid_citations

    return out


def handle_release_notes(
    body: dict[str, Any],
    *,
    release_notes_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/release-notes: generate grounded PR description and Keep-a-Changelog entry."""
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    repo_path = resolve_repo_path(body.get("repo_path"))
    payload = {**body, "repo_path": repo_path}
    out = call_release_notes(payload, release_notes_fn=release_notes_fn)
    if out.get("status") == "failed" and out.get("error_code") in ("invalid_request", "invalid_git_ref", "empty_diff"):
        raise ApiError(HTTPStatus.BAD_REQUEST, str(out.get("message") or "Invalid UC-09 request"), str(out.get("error_code")))
    return out


def handle_safe_refactor(
    body: dict[str, Any],
    *,
    refactor_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/safe-refactor: execute UC-10 behavior-preserving refactor."""
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    repo_path = resolve_repo_path(body.get("repo_path"))
    payload = {**body, "repo_path": repo_path}
    return call_safe_refactor(payload, refactor_fn=refactor_fn)


def handle_safe_refactor_resume(
    body: dict[str, Any],
    *,
    resume_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/safe-refactor/resume: submit HITL decision for a paused UC-10 run."""
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    with _uc10_resume_lock:
        return call_safe_refactor_resume(body, resume_fn=resume_fn)


class Handler(BaseHTTPRequestHandler):
    """HTTP request handler for the Issue Agent web app."""

    server_version = "IssueAgentWeb/1.0"
    store: SessionStore = _default_store

    def do_GET(self) -> None:  # noqa: N802
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query)

        if path in ("/", "/index.html"):
            index_path = FRONTEND_DIST / "index.html"
            if not index_path.exists():
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": "Frontend is not built. Run `npm run build` in frontend/, or use `npm run dev`."},
                )
                return
            self._send_file(index_path, "text/html; charset=utf-8")
        elif path in ("/favicon.png", "/favicon.ico", "/icon.png") or (
            path.startswith("/assets/") and Path(path).suffix in ASSET_TYPES
        ):
            asset_path = FRONTEND_DIST / Path(path.lstrip("/"))
            if not asset_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
                return
            self._send_file(asset_path, ASSET_TYPES.get(asset_path.suffix, "application/octet-stream"))
        elif path == "/api/info":
            self._run(handle_info)
        elif path == "/api/sessions":
            self._run(lambda: handle_list_sessions(self.store))
        elif path == "/api/approvals":
            session_param = query.get("session_id", [None])[0]
            status_param = query.get("status", ["pending"])[0]
            self._run(
                lambda: handle_list_approvals(
                    self.store,
                    session_id=session_param,
                    status=status_param,
                )
            )
        elif path == "/api/repo/tree":
            repo_param = query.get("repo_path", [None])[0]
            self._run(lambda: handle_repo_tree(repo_param))
        elif path == "/api/repo/file":
            repo_param = query.get("repo_path", [None])[0]
            file_param = query.get("path", [None])[0]
            self._run(lambda: handle_repo_file(repo_param, file_param))
        elif path.startswith(SESSION_PREFIX):
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):])
            self._run(lambda: handle_get_session(session_id, self.store))
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path

        is_message_route = path.startswith(SESSION_PREFIX) and path.endswith("/messages")
        is_resume_route = path.startswith(SESSION_PREFIX) and path.endswith("/resume")
        is_approval_respond_route = path.startswith(APPROVAL_PREFIX) and path.endswith("/respond")

        if (
            path
            not in (
                "/api/sessions",
                "/api/issues",
                "/api/rag/query",
                "/api/release-notes",
                "/api/safe-refactor",
                "/api/safe-refactor/resume",
            )
            and not is_message_route
            and not is_resume_route
            and not is_approval_respond_route
        ):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return

        try:
            body = self._read_json()
        except ApiError as exc:
            self._send_json(exc.status, {"error": str(exc), "code": exc.code})
            return

        if path == "/api/sessions":
            self._run(lambda: handle_create_session(body, self.store))
        elif path == "/api/issues":
            self._run(lambda: handle_issue(body, store=self.store))
        elif path == "/api/rag/query":
            self._run(lambda: handle_rag_query(body, store=self.store))
        elif path == "/api/release-notes":
            self._run(lambda: handle_release_notes(body))
        elif path == "/api/safe-refactor":
            self._run(lambda: handle_safe_refactor(body))
        elif path == "/api/safe-refactor/resume":
            self._run(lambda: handle_safe_refactor_resume(body))
        elif is_message_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/messages")])
            self._run(lambda: handle_send_message(session_id, body, self.store))
        elif is_resume_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/resume")])
            self._run(lambda: handle_resume_session(session_id, body, self.store))
        elif is_approval_respond_route:
            approval_id = urllib.parse.unquote(path[len(APPROVAL_PREFIX):-len("/respond")])
            self._run(lambda: handle_respond_approval(approval_id, body, self.store))

    def do_DELETE(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith(SESSION_PREFIX):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return
        session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):])
        self._run(lambda: handle_delete_session(session_id, self.store))

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.info("%s %s", self.address_string(), fmt % args)

    def _run(self, fn: Callable[[], Any]) -> None:
        try:
            result = fn()
            self._send_json(HTTPStatus.OK, result)
        except ApiError as exc:
            self._send_json(exc.status, {"error": str(exc), "code": exc.code})
        except ConflictError as exc:
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": str(exc), "code": getattr(exc, "code", "conflict")},
            )
        except NotFoundError as exc:
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {"error": str(exc), "code": getattr(exc, "code", "not_found")},
            )
        except InvalidInputError as exc:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": str(exc), "code": getattr(exc, "code", "invalid_input")},
            )
        except BackendMissingError as exc:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": str(exc), "code": getattr(exc, "code", "backend_missing")},
            )
        except BackendExecutionError as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": str(exc), "code": getattr(exc, "code", "backend_error")},
            )
        except Exception as exc:
            logger.exception("Error while handling request %s", self.path)
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": f"{type(exc).__name__}: {exc}", "code": "internal_error"},
            )

    def _read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (ValueError, TypeError):
            length = 0

        if length > MAX_BODY_BYTES:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Request size exceeds the 1MB limit")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except json.JSONDecodeError as exc:
            raise ApiError(HTTPStatus.BAD_REQUEST, f"Request body is not valid JSON: {exc}", "invalid_json") from exc
        if not isinstance(data, dict):
            raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
        return data

    def _send_json(self, status: HTTPStatus, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8")

    def _send_file(self, path: Path, content_type: str) -> None:
        self._send(HTTPStatus.OK, path.read_bytes(), content_type)

    def _send(self, status: HTTPStatus, data: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(data)


_Handler = Handler


def create_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer instance."""
    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    """Start the web server from the command line."""
    parser = argparse.ArgumentParser(
        prog="issue-agent-web",
        description="Chat interface for the AI Issue Agent",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="IP address to listen on (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to listen on (default: 8000)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    server = create_server(args.host, args.port)
    info = get_llm_info()
    print("=" * 65)
    print(f"  AI Issue Agent API: http://{args.host}:{server.server_port}")
    print(f"  LLM Provider: {info['provider']} | Model: {info['model']}")
    print(f"  Mode: {'Offline Test Double' if info['is_offline'] else 'Live Model'}")
    ui = "served at /" if (FRONTEND_DIST / "index.html").exists() else "not built (use `npm run dev` in frontend/)"
    print(f"  UI: {ui}")
    print("=" * 65)
    print("Press Ctrl+C to stop the server.")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping the web server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
