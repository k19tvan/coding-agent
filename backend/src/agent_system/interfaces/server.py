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
    POST   /api/sessions/<id>/save-file        Save a confirmed manual edit against a file revision
    POST   /api/sessions/<id>/messages         {content, repo_path?} -> {user_message, assistant_message, session}
    POST   /api/sessions/<id>/resume           {decision, payload?, approval_id?} -> resume paused HITL run
    POST   /api/runs                    Start an asynchronous chat, Q&A, or issue job
    GET    /api/runs/<run_id>/events    Replay and stream trace events
    GET    /api/runs/<run_id>/trace            Saved trace steps of a run -> {run_id, trace}
    GET    /api/evals/reports                  List completed evaluation reports
    GET    /api/evals/reports/<id>              Read one evaluation report
    GET    /api/audit                          Read decision history metadata
    GET    /api/approvals                      List HITL approval requests -> {approvals}
    POST   /api/approvals/<id>/respond         {decision, payload?, session_id?, run_id?} -> resolve approval
    POST   /api/rag/query                      {query, repo_path?, session_id?, top_k?} -> grounded answer + citations
    POST   /api/test-generation                {repo_path, target_file?, dotted_module?, ...} -> TestGenerationReport
    POST   /api/release-notes                  {repo_path, base_ref?, head_ref?, ...} -> ReleaseNotesReport
    POST   /api/safe-refactor                  {repo_path, goal?, scope_paths?, ...} -> RefactorReport
    POST   /api/safe-refactor/resume           {thread_id, decision, approver, ...} -> RefactorReport
    POST   /api/issues                         {title, description, repo_path, clarified_text} -> IssueResult
    POST   /api/tasks                          {title, description?, repo_path, task_id?, acceptance_criteria?} -> FeatureTaskReport
    GET    /api/tasks/<task_id>                Saved plan, step statuses and workspace of a feature task
    POST   /api/tasks/<task_id>/resume         Continue a feature task from its last checkpoint
    POST   /api/tasks/<task_id>/apply          Apply a completed feature task's diff to its repository
    POST   /api/tasks/<task_id>/revert         Revert an applied feature task patch using its backup_id
    GET    /api/memory?repo_path=              Conventions learned for a repository -> {repo_path, entries}
    PUT    /api/memory                         {repo_path, key, value} -> add or edit one convention
    DELETE /api/memory?repo_path=[&key=]       Delete one convention, or all when key is omitted -> {deleted}
"""

from __future__ import annotations

import argparse
import base64
import datetime
import hashlib
import json
import logging
import os
import queue
import sqlite3
import subprocess
import re
import sys
import threading
import urllib.parse
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

# Backend root directory (contains examples/, evals/, tests/); must be on sys.path to import internal modules
BACKEND_ROOT = Path(__file__).resolve().parents[3]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from pydantic import ValidationError

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.core.trace import read_trace_file, subscribe_trace
from agent_system.interfaces import manual_edit, repo_upload
from agent_system.interfaces.adapter import (
    BackendExecutionError,
    BackendMissingError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    _ensure_issue_agent_hook,
    call_agent,
    call_rag_query,
    call_feature_task,
    call_memory_delete,
    call_memory_list,
    call_memory_set,
    call_release_notes,
    call_resume_task,
    call_task_status,
    call_resume_run,
    call_safe_refactor,
    call_safe_refactor_resume,
    call_test_generation,
    extract_citations_from_text,
    get_approval_requests,
    normalize_approval_request,
    normalize_issue_result,
    normalize_trace,
    validate_citations_against_repo,
)
from agent_system.orchestrator import ChatOutcome, ChatTurn, run_chat_turn
from agent_system.orchestrator.process import issue_followup_route
from agent_system.orchestrator.compaction import CompactionPolicy, history_tokens
from agent_system.orchestrator.context import safe_payload
from agent_system.orchestrator.router import HISTORY_CONTEXT_MESSAGES, ISSUE, RAG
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
FRONTEND_PUBLIC = BACKEND_ROOT.parent / "frontend" / "public"
PUBLIC_ICONS = {"/favicon.png", "/favicon.ico", "/icon.png"}
ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}
SAMPLE_REPO_PATH = "tests/fixtures/sample_repo"
DEFAULT_REPO_PATH = os.getenv("DEFAULT_REPO_PATH") or SAMPLE_REPO_PATH
DEFAULT_SESSION_TITLE = "New chat"
MAX_BODY_BYTES = 1_000_000
MAX_MESSAGE_CHARS = 8_000
MAX_TITLE_CHARS = 40
SESSION_PREFIX = "/api/sessions/"
APPROVAL_PREFIX = "/api/approvals/"
RUN_PREFIX = "/api/runs/"
TASK_PREFIX = "/api/tasks/"

# Optional hooks for unit tests and test doubles
_TEST_PROCESSOR: Callable[[IssueRequest], IssueResult] | None = None
_TEST_RESUMER: Callable[..., Any] | None = None
_TEST_RAG_FN: Callable[..., Any] | None = None
_TEST_BROWSE_FN: Callable[..., Any] | None = None

_sessions: dict[str, "ChatSession"] = {}
_approvals: dict[str, dict[str, Any]] = {}
_task_patch_backups: dict[str, dict[str, Any]] = {}
_sessions_lock = threading.RLock()
_patch_lock = threading.Lock()
_uc10_resume_lock = threading.RLock()
_active_feature_tasks: set[str] = set()
_feature_tasks_lock = threading.Lock()
_http_activity_lock = threading.RLock()
_active_requests = 0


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


def set_test_browse_fn(browse_fn: Callable[..., Any] | None) -> None:
    """Set an optional browse callable for /api/repo/browse (useful for unit tests)."""
    global _TEST_BROWSE_FN
    _TEST_BROWSE_FN = browse_fn


class ApiError(Exception):
    """API error carrying a specific HTTP status and a JSON message."""

    def __init__(self, status: HTTPStatus, message: str, code: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code or status.name.lower()


def check_allowed_repo(path: Path) -> None:
    resolved = path.resolve()
    uploads = repo_upload.upload_root()
    if uploads and resolved.is_relative_to(uploads):
        if not repo_upload.is_uploaded_repo(resolved):
            raise InvalidInputError("Hãy chọn một dự án đã tải lên hoàn tất.")
        return
    if allowed := os.getenv("AGENT_ALLOWED_REPO_ROOT"):
        if not resolved.is_relative_to(Path(allowed).resolve()):
            raise InvalidInputError("Repository must be inside the configured server workspace.")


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
    if is_bridge_repo_path(cleaned):
        return cleaned
    if cleaned == SAMPLE_REPO_PATH:
        cleaned = DEFAULT_REPO_PATH
    if cleaned == "__agent__":
        cleaned = str(BACKEND_ROOT)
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
    check_allowed_repo(path)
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
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def _required_text(body: dict[str, Any], key: str, max_chars: int, *, preserve_whitespace: bool = False) -> str:
    raw = body.get(key)
    if not isinstance(raw, str):
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Field '{key}' must be a string", f"invalid_{key}")
    text = raw.strip()
    if not text:
        raise ApiError(HTTPStatus.BAD_REQUEST, f"Field '{key}' must not be empty", f"empty_{key}")
    if preserve_whitespace:
        text = raw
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
    archived_messages: list[dict[str, Any]] = field(default_factory=list)
    pending: IssueRequest | None = None
    pending_approvals: list[str] = field(default_factory=list)
    patch_backups: dict[str, dict[str, Any]] = field(default_factory=dict)
    busy: bool = False
    context_memory: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    execution_messages: list[dict[str, str]] = field(default_factory=list)
    execution_cursors: dict[str, int] = field(default_factory=dict)

    def orchestrator_history(self, repo_path: str | None) -> list[dict[str, str]]:
        key = repo_path or ""
        history = list(self.context_memory.get(key, self.history_for_repo(repo_path)))
        # Include receipts persisted before an interrupted turn could update its context.
        for message in self.execution_messages[self.execution_cursors.get(key, 0):]:
            if json.loads(message["content"]).get("repo_path") == repo_path:
                history.append(message)
        return history

    def record_execution(self, message: dict[str, str]) -> None:
        payload = json.loads(message["content"])
        for index, previous in enumerate(self.execution_messages):
            if (previous["role"] == message["role"]
                    and json.loads(previous["content"])["task_id"] == payload["task_id"]):
                self.execution_messages[index] = message
                return
        self.execution_messages.append(message)

    def remember_messages(self, messages: Sequence[dict[str, Any]]) -> None:
        for message in messages:
            key = message.get("repo_path") or ""
            if key in self.context_memory:
                self.context_memory[key].append({"role": message["role"], "content": message["content"]})

    def orchestrator_context(self) -> dict[str, Any]:
        messages = safe_payload(self.orchestrator_history(self.repo_path))
        policy = CompactionPolicy()
        execution = [
            message for message in self.execution_messages
            if json.loads(message["content"]).get("repo_path") == self.repo_path
        ]
        return {
            "repo_path": self.repo_path,
            "messages": messages,
            "execution_messages": safe_payload(execution),
            "estimated_tokens": history_tokens(messages),
            "context_window": policy.context_window,
            "compaction_budget": policy.budget,
            "is_processing": self.busy,
        }

    @property
    def session_id(self) -> str:
        return self.id

    def history_for_repo(self, repo_path: str | None) -> list[dict[str, str]]:
        """Keep only turns attributed to the selected workspace, including after a folder switch."""
        history = []
        for message in self.messages:
            # Older chat responses only recorded the source repository on their result.
            source = message.get("repo_path", (message.get("result") or {}).get("repo_path"))
            if source == repo_path:
                history.append({"role": message["role"], "content": message["content"]})
        return history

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
            "archived_messages": list(self.archived_messages),
            "execution_messages": list(self.execution_messages),
            "orchestrator_context": self.orchestrator_context(),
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


from agent_system.interfaces.bridge import (
    active_bridge_session_id,
    bridge_hub,
    bridge_root_name,
    is_bridge_repo_path,
)


class SessionStore:
    """Thread-safe store for chat sessions and HITL approval requests (with optional SQLite persistence)."""

    def __init__(self, *, use_global: bool = False, db_path: str | None = None) -> None:
        self._use_global = use_global
        self._local_lock = threading.RLock()
        self._local_sessions: dict[str, ChatSession] = {}
        self._local_approvals: dict[str, dict[str, Any]] = {}
        raw_db = db_path if db_path is not None else os.getenv("OPENCUBEX_DB_PATH", "")
        self._db_path = Path(raw_db).expanduser() if raw_db.strip() else None
        if self._db_path is not None:
            self._init_db()
            self._load_db()

    def _connect_db(self) -> sqlite3.Connection:
        assert self._db_path is not None
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(str(self._db_path), timeout=10.0)

    def _init_db(self) -> None:
        with self._connect_db() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    updated_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _load_db(self) -> None:
        with self._connect_db() as conn:
            rows = conn.execute("SELECT payload_json FROM sessions ORDER BY updated_at DESC").fetchall()
        with self._lock:
            for (raw_json,) in rows:
                try:
                    data = json.loads(raw_json)
                    sess = ChatSession(
                        id=data["id"],
                        title=data.get("title") or "New chat",
                        repo_path=data.get("repo_path"),
                        created_at=data.get("created_at") or _now(),
                        updated_at=data.get("updated_at") or _now(),
                        patch_backups=data.get("patch_backups") or {},
                        messages=list(data.get("messages") or []),
                        archived_messages=list(data.get("archived_messages") or []),
                        pending=IssueRequest.model_validate(data["pending"]) if data.get("pending") else None,
                        pending_approvals=list(data.get("pending_approvals") or []),
                        context_memory=data.get("context_memory") or {},
                        execution_messages=list(data.get("execution_messages") or []),
                        execution_cursors=data.get("execution_cursors") or {},
                    )
                    # Older databases persisted receipts but did not store the undo data.
                    for message in sess.messages:
                        result = message.get("result") or {}
                        if result.get("applied") and result.get("backup_id") not in sess.patch_backups:
                            result.pop("backup_id", None)
                    self._sessions_map[sess.id] = sess
                except Exception:
                    continue

    def save(self, session: ChatSession) -> None:
        """Persist ``session`` to SQLite when ``OPENCUBEX_DB_PATH`` is enabled."""
        if self._db_path is None:
            return
        with self._connect_db() as conn:
            self._write_session(conn, session)

    @staticmethod
    def _write_session(conn: sqlite3.Connection, session: ChatSession) -> None:
        payload = {
            "patch_backups": session.patch_backups,
            "id": session.id,
            "title": session.title,
            "repo_path": session.repo_path,
            "created_at": session.created_at,
            "updated_at": session.updated_at,
            "messages": list(session.messages),
            "archived_messages": list(session.archived_messages),
            "context_memory": session.context_memory,
            "execution_messages": list(session.execution_messages),
            "execution_cursors": session.execution_cursors,
            "pending": (
                session.pending.model_dump(mode="json")
                if hasattr(session.pending, "model_dump")
                else session.pending
            ),
            "pending_approvals": list(session.pending_approvals),
        }
        raw = json.dumps(payload, ensure_ascii=False, default=str)
        conn.execute(
            "INSERT INTO sessions (id, updated_at, payload_json) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at, payload_json=excluded.payload_json",
            (session.id, session.updated_at, raw),
        )

    def invalidate_demo_undo(self, repo_path: str) -> None:
        """Discard obsolete undo handles across chats without changing messages or their order."""
        with self._lock:
            updates = {}
            for session in self._sessions_map.values():
                stale = {k for k, v in session.patch_backups.items() if v.get("repo_path") == repo_path}
                if not stale:
                    continue
                messages = []
                for msg in session.messages:
                    result = msg.get("result") or {}
                    if result.get("backup_id") in stale:
                        msg = {**msg, "result": {k: v for k, v in result.items() if k != "backup_id"}}
                    messages.append(msg)
                updates[session.id] = replace(
                    session, messages=messages,
                    patch_backups={k: v for k, v in session.patch_backups.items() if k not in stale},
                )
            if self._db_path and updates:
                with self._connect_db() as conn:
                    for updated in updates.values():
                        self._write_session(conn, updated)
            self._sessions_map.update(updates)
        with _patch_lock:
            for key in [k for k, v in _task_patch_backups.items() if v.get("repo_path") == repo_path]:
                del _task_patch_backups[key]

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
        self.save(session)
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
        if self._db_path is not None:
            with self._connect_db() as conn:
                conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
                conn.commit()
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

    def has_pending_approvals(self) -> bool:
        """Live approval payloads must remain available until a decision is made."""
        with self._lock:
            return any(item.get("status") == "pending" for item in self._approvals_map.values())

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
    info = {"llm": get_llm_info()}
    if repo := os.getenv("DEFAULT_REPO_PATH"):
        info["default_repo_path"] = repo
    return info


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


def handle_repo_tree(raw_repo_path: Any = None, *, session_id: str | None = None) -> dict[str, Any]:
    """Endpoint GET /api/repo/tree: Return the directory tree of the repository."""
    if isinstance(raw_repo_path, str) and is_bridge_repo_path(raw_repo_path):
        if not session_id:
            raise ApiError(HTTPStatus.BAD_REQUEST, "session_id is required for bridge repo tree", "missing_session_id")
        try:
            tree_data = bridge_hub.call(session_id, "file_tree", {}, timeout=30.0)
        except Exception as exc:
            raise ApiError(HTTPStatus.BAD_GATEWAY, str(exc), "bridge_error") from exc
        return {
            "repo_path": raw_repo_path.strip(),
            "root_name": (tree_data or {}).get("root_name") or bridge_root_name(raw_repo_path),
            "tree": (tree_data or {}).get("tree") or [],
        }

    resolved_str = resolve_repo_path(raw_repo_path)
    root = Path(resolved_str)

    def _build_tree(dir_path: Path, rel_dir: str = "", depth: int = 0) -> list[dict[str, Any]]:
        if depth > 12:
            return []
        items: list[dict[str, Any]] = []
        try:
            entries = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            for entry in entries:
                if entry.is_symlink():
                    continue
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


def handle_repo_file(
    raw_repo_path: Any,
    file_path_str: Any,
    *,
    session_id: str | None = None,
) -> dict[str, Any]:
    """Endpoint GET /api/repo/file: Return the contents of a file inside the repository."""
    if not file_path_str or not isinstance(file_path_str, str) or not file_path_str.strip():
        raise ApiError(HTTPStatus.BAD_REQUEST, "Parameter 'path' is required", "missing_path")

    if isinstance(raw_repo_path, str) and is_bridge_repo_path(raw_repo_path):
        if not session_id:
            raise ApiError(HTTPStatus.BAD_REQUEST, "session_id is required for bridge file read", "missing_session_id")
        try:
            res = bridge_hub.call(session_id, "file_read", {"path": file_path_str.strip()}, timeout=30.0)
        except Exception as exc:
            raise ApiError(HTTPStatus.BAD_GATEWAY, str(exc), "bridge_error") from exc
        rel_path = str((res or {}).get("path") or file_path_str.strip()).replace("\\", "/")
        suffix = Path(rel_path).suffix.lower()
        return {
            "repo_path": raw_repo_path.strip(),
            "path": rel_path,
            "name": Path(rel_path).name,
            "language": _EXTENSION_LANGUAGES.get(suffix, "text"),
            "content": str((res or {}).get("content") or ""),
            "line_count": int((res or {}).get("line_count") or len(str((res or {}).get("content") or "").splitlines())),
            "size": int((res or {}).get("size") or len(str((res or {}).get("content") or "").encode("utf-8"))),
        }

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

    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Cannot read this file", "read_error") from exc
    content: str | None = None
    for enc in _ENCODINGS_TO_TRY:
        try:
            content = raw.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
            break
        except UnicodeDecodeError:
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
        "edit_version": manual_edit.edit_version(resolved_repo, file_path_str, raw),
    }


def handle_save_file(session_id: str, body: dict[str, Any], store: SessionStore) -> dict[str, Any]:
    # Never accept a client-supplied repository override or an agent action here.
    with _patch_lock, store._lock:
        session = _get_session_locked(session_id, store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Hãy chờ tác vụ hiện tại kết thúc trước khi lưu.", "session_busy")
        if not session.repo_path or is_bridge_repo_path(session.repo_path):
            raise InvalidInputError("Chọn thư mục trên máy chủ hoặc tải dự án lên trước khi lưu.")
        root = Path(resolve_repo_path(session.repo_path))
        return manual_edit.save_text(root, session_id, body)


def _ask_directory_native(initial_dir: str | None = None) -> str | None:
    """Open the modern native OS folder picker dialog using an isolated subprocess."""
    script = (
        "import sys\n"
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.attributes('-topmost', True)\n"
        "root.update()\n"
        "initial = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].strip() else None\n"
        "res = filedialog.askdirectory(parent=root, initialdir=initial, title='Select Project / Repository Folder')\n"
        "root.destroy()\n"
        "print(res or '', end='')\n"
    )
    cmd = [sys.executable, "-c", script]
    if initial_dir and os.path.exists(initial_dir):
        cmd.append(initial_dir)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
        out = proc.stdout.strip()
        if out:
            return out
        if proc.returncode == 0:
            return None
    except Exception as exc:
        logger.warning("tkinter folder picker failed, trying fallback: %s", exc)

    # Fallback on Windows using modern OpenFileDialog (not legacy FolderBrowserDialog)
    if sys.platform == "win32":
        init_esc = (initial_dir or "").replace("'", "''")
        ps_lines = [
            "Add-Type -AssemblyName System.Windows.Forms",
            "$owner = New-Object System.Windows.Forms.Form",
            "$owner.TopMost = $true",
            "$d = New-Object System.Windows.Forms.OpenFileDialog",
            "$d.Title = 'Select Project / Repository Folder'",
            "$d.ValidateNames = $false",
            "$d.CheckFileExists = $false",
            "$d.CheckPathExists = $true",
            "$d.FileName = 'Folder Selection'",
        ]
        if init_esc and os.path.isdir(initial_dir or ""):
            ps_lines.append(f"$d.InitialDirectory = '{init_esc}'")
        ps_lines.extend([
            "if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output ([System.IO.Path]::GetDirectoryName($d.FileName)) }",
            "$owner.Dispose()",
        ])
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", "; ".join(ps_lines)],
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            out = proc.stdout.strip()
            return out if out else None
        except Exception as exc:
            logger.warning("Failed to open Windows folder picker: %s", exc)
    return None


def handle_browse_repo(body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Endpoint POST /api/repo/browse: Open native OS folder picker dialog."""
    if _TEST_BROWSE_FN is not None:
        return _TEST_BROWSE_FN(body or {})

    initial_dir = (body or {}).get("initial_dir") if isinstance(body, dict) else None
    picked = _ask_directory_native(initial_dir)
    if picked:
        norm = str(Path(picked).resolve()).replace("\\", "/")
        return {"path": norm, "name": Path(picked).name, "canceled": False}
    return {"path": None, "name": None, "canceled": True}


def handle_resolve_repo(body: dict[str, Any] | None = None) -> dict[str, Any]:
    """Endpoint POST /api/repo/resolve: Resolve a folder path or name."""
    body = body or {}
    raw_path = body.get("path")
    raw_name = body.get("name")

    if raw_path and isinstance(raw_path, str) and raw_path.strip():
        try:
            resolved = resolve_repo_path(raw_path.strip())
            p = Path(resolved)
            return {
                "path": str(p).replace("\\", "/"),
                "name": p.name,
                "exists": p.is_dir(),
            }
        except Exception:
            return {"path": None, "name": None, "exists": False}

    if raw_name and isinstance(raw_name, str) and raw_name.strip():
        name_clean = raw_name.strip().lower()
        if allowed := os.getenv("AGENT_ALLOWED_REPO_ROOT"):
            root = Path(allowed).resolve()
            if root.is_dir() and root.name.lower() == name_clean:
                return {"path": str(root), "name": root.name, "exists": True}
            return {"path": None, "name": raw_name, "exists": False}
        candidates = [
            BACKEND_ROOT.parent,
            BACKEND_ROOT.parent.parent,
            BACKEND_ROOT,
            Path.cwd(),
            Path.home() / "Desktop",
            Path.home() / "Documents",
            Path.home() / "Downloads",
            Path.home(),
        ]
        # Also include drive root of workspace (e.g. D:\)
        anchor = Path(BACKEND_ROOT.anchor) if BACKEND_ROOT.anchor else None
        if anchor and anchor.exists():
            candidates.append(anchor)

        seen: set[Path] = set()
        for base in candidates:
            if not base or not base.exists() or not base.is_dir():
                continue
            try:
                resolved_base = base.resolve()
            except OSError:
                continue
            if resolved_base in seen:
                continue
            seen.add(resolved_base)

            if base.name.lower() == name_clean:
                return {"path": str(resolved_base).replace("\\", "/"), "name": base.name, "exists": True}
            direct = base / raw_name.strip()
            if direct.is_dir():
                return {"path": str(direct.resolve()).replace("\\", "/"), "name": direct.name, "exists": True}
            try:
                checked = 0
                subdirs: list[Path] = []
                for child in base.iterdir():
                    if child.name.startswith(".") or child.name.startswith("$") or _is_ignored_dir(child.name):
                        continue
                    if child.name in ("Windows", "Program Files", "Program Files (x86)", "ProgramData", "AppData"):
                        continue
                    if child.is_dir():
                        if child.name.lower() == name_clean:
                            return {"path": str(child.resolve()).replace("\\", "/"), "name": child.name, "exists": True}
                        subdirs.append(child)
                # Search one level deeper (e.g. D:\Project\<folder>)
                for sub in subdirs:
                    if checked >= 400:
                        break
                    try:
                        for grandchild in sub.iterdir():
                            checked += 1
                            if checked >= 400:
                                break
                            if grandchild.name.startswith(".") or _is_ignored_dir(grandchild.name):
                                continue
                            if grandchild.is_dir() and grandchild.name.lower() == name_clean:
                                return {
                                    "path": str(grandchild.resolve()).replace("\\", "/"),
                                    "name": grandchild.name,
                                    "exists": True,
                                }
                    except OSError:
                        pass
            except OSError:
                pass

    return {"path": None, "name": raw_name, "exists": False}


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
    raw_title = body.get("title") if isinstance(body, dict) else None
    if isinstance(raw_title, str) and raw_title.strip():
        session.title = raw_title.strip()[:80]
        active_store.save(session)
    return session.detail(store=active_store)


def _check_session_version(session: ChatSession, expected: str | None) -> None:
    if expected is not None and session.updated_at != expected:
        raise ApiError(HTTPStatus.CONFLICT, "Session changed during folder selection", "session_changed")


def handle_update_session(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint PATCH /api/sessions/<id>: rename session or update its workspace repo_path."""
    active_store = store or _default_store
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        _check_session_version(session, body.get("expected_updated_at"))
        if "dismiss_rollback" in body:
            backup_id = _required_text(body, "dismiss_rollback", 128)
            for message in reversed(session.messages):
                result = message.get("result") or {}
                if result.get("applied") and result.get("backup_id") == backup_id:
                    result["rollback_dismissed"] = True
                    break
            else:
                raise ApiError(HTTPStatus.NOT_FOUND, "Patch receipt not found", "receipt_not_found")
        if "title" in body and isinstance(body.get("title"), str):
            cleaned_title = body["title"].strip()
            if cleaned_title:
                session.title = cleaned_title[:80]
        if "repo_path" in body:
            repo_path = _optional_repo_path(body)
            if repo_path != session.repo_path:
                session.pending = None
            session.repo_path = repo_path
        session.updated_at = _now()
        active_store.save(session)
        return session.detail(store=active_store)


def handle_get_session(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint GET /api/sessions/<id>."""
    active_store = store or _default_store
    with active_store._lock:
        return _get_session_locked(session_id, store=active_store).detail(store=active_store)


def handle_delete_session(session_id: str, store: SessionStore | None = None, *, expected_updated_at: str | None = None) -> dict[str, Any]:
    """Endpoint DELETE /api/sessions/<id>."""
    active_store = store or _default_store
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        _check_session_version(session, expected_updated_at)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing a message, try again later", "session_busy")
        active_store.delete(session_id)
    return {"ok": True}


def handle_delete_session_log(
    session_id: str,
    message_id: str,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint DELETE /api/sessions/<id>/logs/<message_id>: clear trace logs for one turn."""
    active_store = store or _default_store
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing a message, try again later", "session_busy")
        found = False
        for collection in (session.messages, session.archived_messages):
            for msg in collection:
                if isinstance(msg, dict) and msg.get("id") == message_id:
                    found = True
                    res = msg.get("result")
                    if isinstance(res, dict) and "trace" in res:
                        res["trace"] = []
                    outcome = msg.get("outcome")
                    if isinstance(outcome, dict):
                        ores = outcome.get("result")
                        if isinstance(ores, dict) and "trace" in ores:
                            ores["trace"] = []
        if not found:
            raise ApiError(HTTPStatus.NOT_FOUND, f"Log entry not found: {message_id}", "not_found")
        session.updated_at = _now()
        active_store.save(session)
        detail = session.detail(active_store)
    return {"session": detail}


def handle_clear_session(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/clear: remove all messages while staying in the same session."""
    active_store = store or _default_store
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing a message, try again later", "session_busy")
        if session.messages:
            session.archived_messages.extend(session.messages)
        session.messages.clear()
        session.pending = None
        session.pending_approvals.clear()
        session.context_memory.clear()
        session.execution_messages.clear()
        session.execution_cursors.clear()
        session.updated_at = _now()
        active_store.save(session)
        detail = session.detail(active_store)
    return {"session": detail}


def handle_run_fix(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/fix: run UC-03 BugFixAgent inside an isolated workspace copy."""
    from agent_system.core.contracts import IssueRequest
    from agent_system.core.llm.client import create_llm_client
    from agent_system.core.trace import TraceRecorder
    from agent_system.orchestrator.handoff import review_repair
    from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixConfig, BugFixRequest
    from agent_system.subagents.bugfix_agent.backend import T03RepairBackend
    from agent_system.subagents.issue_agent.tools.workspace import Workspace

    active_store = store or _default_store
    title = _required_text(body, "title", MAX_MESSAGE_CHARS)
    raw_desc = body.get("description")
    description = (raw_desc.strip()[:MAX_MESSAGE_CHARS] if isinstance(raw_desc, str) and raw_desc.strip() else title)
    requested_repo = _optional_repo_path(body)
    confirmed = body.get("confirmed") is True

    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing the previous message", "session_busy")
        repo_path = requested_repo or session.repo_path
        if not repo_path:
            raise ApiError(HTTPStatus.BAD_REQUEST, "A repository folder must be selected first", "missing_repo_path")
        if not confirmed:
            reg = active_store.register_approval(
                {
                    "tool_name": "bugfix_sandbox",
                    "action_type": "run_bugfix_sandbox",
                    "summary": f"Chạy BugFixAgent trong bản sao cô lập của '{repo_path}'",
                    "payload": {"repo_path": repo_path, "title": title, "description": description},
                },
                session_id=session_id,
                run_id=f"fix-{uuid.uuid4().hex[:8]}",
            )
            return {"approval_required": True, "approval": reg}
        session.busy = True

    if isinstance(repo_path, str) and is_bridge_repo_path(repo_path):
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            "BugFixAgent (sandbox + pytest) hiện cần đường dẫn thư mục cục bộ trên backend (Browse Folder / nhập path). Chế độ bridge:// hiện hỗ trợ Code Explorer và Triage/Chat.",
            "bridge_fix_unsupported",
        )

    resolved_root = Path(resolve_repo_path(repo_path)).resolve()
    run_id = uuid.uuid4().hex[:12]
    trace = TraceRecorder(run_id)
    trace.add("route", selected="bugfix_agent", proposed="fix")

    try:
        with Workspace.create(resolved_root) as ws:
            backend = T03RepairBackend(
                ws.root,
                run_id,
                require_network_namespace=(os.name != "nt"),
            )
            req = BugFixRequest(
                issue=IssueRequest(title=title, description=description, repo_path=str(ws.root))
            )
            coder = create_llm_client()
            report = BugFixAgent(
                coder,
                backend,
                config=BugFixConfig(),
            ).run(req, trace)
            report = review_repair(report, resolved_root, trace, coder,
                                   task_context=title + "\n" + description)
    finally:
        with active_store._lock:
            session.busy = False

    report_dict = report.model_dump(mode="json")
    diff_text = str(report_dict.get("diff") or "").strip()
    reply_lines: list[str] = []
    if report.stop_reason == "review_required":
        reply_lines.append("Bản vá đã qua kiểm thử trong bản sao. Reviewer chưa phê duyệt, cần bạn xem xét.")
    elif report.status == "success" and diff_text:
        reply_lines.append("Đã tìm ra nguyên nhân và tạo bản vá trong bản sao cô lập (thư mục gốc chưa bị thay đổi).")
    else:
        reply_lines.append("Đã chạy kiểm tra và thử sửa lỗi trong bản sao cô lập nhưng chưa tạo được bản vá đạt yêu cầu.")
    if report.root_cause:
        label = "Nguyên nhân" if report.status == "success" or report.stop_reason == "review_required" else "Giả thuyết chưa xác minh"
        reply_lines.append(f"**{label}:** {report.root_cause}")
    if report.stop_reason and report.status != "success":
        reply_lines.append(f"**Lý do dừng:** {report.stop_reason}")
    if report.next_steps:
        for ns in report.next_steps[:2]:
            hint = (
                "pytest exit code 5 (repo hiện chưa có file `test_*.py` nào để `BugFixAgent` chạy kiểm thử)"
                if ns.strip() == "pytest exit code 5"
                else ns
            )
            reply_lines.append(f"**Chi tiết:** {hint}")
    elif report.status != "success":
        # Run T13 CIAgent automatically on recorded pytest/error logs from the failed run
        log_chunks: list[str] = []
        for it in report.iterations or []:
            if getattr(it, "error", ""):
                log_chunks.append(str(it.error))
            tt = getattr(it, "target_test", None)
            if tt is not None:
                if getattr(tt, "error", ""):
                    log_chunks.append(str(tt.error))
                if getattr(tt, "output", ""):
                    log_chunks.append(str(tt.output))
        if log_chunks:
            try:
                from agent_system.subagents.ci_agent import CIAgent
                from agent_system.subagents.ci_agent.error_memory import get_ci_error_memory

                ci_diag = CIAgent(memory=get_ci_error_memory(resolved_root)).diagnose(
                    "\n".join(log_chunks),
                    repo_path=str(resolved_root),
                )
                report_dict["ci_diagnosis"] = ci_diag.model_dump(mode="json")
                reply_lines.append(
                    f"**Chẩn đoán lỗi:** `{ci_diag.category}`: {ci_diag.fix_suggestion}"
                )
                if ci_diag.evidence_lines:
                    reply_lines.append(
                        "**Log lỗi rút gọn:** `" + " | ".join(ci_diag.evidence_lines[:3]) + "`"
                    )
                if ci_diag.similar_past_failures:
                    reply_lines.append(
                        f"**Lỗi lặp lại:** Đã gặp **{len(ci_diag.similar_past_failures)}** lần trước đó (`{ci_diag.error_signature}`)."
                    )
            except Exception:
                pass

    joined_reply = "\n\n".join(reply_lines)
    result_payload: dict[str, Any] = {
        "status": {"success": "completed", "needs_user": "needs_user"}.get(report.status, "failed"),
        "run_id": run_id,
        "message": joined_reply,
        "bugfix_report": report_dict,
        "repo_path": repo_path,
        "trace": trace.steps,
    }
    assistant_message = _new_message(
        "assistant",
        joined_reply,
        route="bugfix",
        result=result_payload,
    )
    with active_store._lock:
        session.messages.append(assistant_message)
        session.remember_messages([assistant_message])
        session.updated_at = _now()
        active_store.save(session)
        summary = session.summary(store=active_store)

    return {
        "assistant_message": assistant_message,
        "result": result_payload,
        "session": summary,
    }


def handle_apply_patch(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/apply-patch: apply a confirmed unified diff to the repo."""
    from agent_system.core.contracts import ApplyPatchInput
    from agent_system.subagents.bugfix_agent.patches import inspect_diff
    from agent_system.subagents.issue_agent.tools.registry import default_registry

    active_store = store or _default_store
    diff = _required_text(body, "diff", 200_000, preserve_whitespace=True)
    requested_repo = _optional_repo_path(body)
    confirmed = body.get("confirmed") is True
    if not confirmed:
        raise ApiError(HTTPStatus.BAD_REQUEST, "User confirmation is required before applying a patch", "confirmation_required")

    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        repo_path = requested_repo or session.repo_path
        if not repo_path:
            raise ApiError(HTTPStatus.BAD_REQUEST, "A repository folder must be selected first", "missing_repo_path")

    if isinstance(repo_path, str) and is_bridge_repo_path(repo_path):
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            "BugFixAgent (sandbox + pytest) hiện cần đường dẫn thư mục cục bộ trên backend (Browse Folder / nhập path). Chế độ bridge:// hiện hỗ trợ Code Explorer và Triage/Chat.",
            "bridge_fix_unsupported",
        )

    with _patch_lock:
        resolved_root = Path(resolve_repo_path(repo_path)).resolve()
        run_id = uuid.uuid4().hex[:12]
        diff_summary = inspect_diff(diff, resolved_root)
        backup_files: dict[str, bytes | None] = {}
        for rel_path in diff_summary.files:
            target_file = (resolved_root / rel_path).resolve()
            backup_files[rel_path] = target_file.read_bytes() if target_file.is_file() else None

        bound_registry = default_registry.for_workspace(resolved_root, run_id=run_id)
        from agent_system.core.security.approval import audited_action
        with audited_action(
            "web_apply", run_id=run_id, scope=str(resolved_root), requester="web-session",
            approver=f"session:{session_id}",
            payload={"files": list(diff_summary.files), "diff_sha256": hashlib.sha256(diff.encode()).hexdigest()},
        ):
            # Resume only this exact, confirmed diff. The registry normalizes it
            # and the gate re-checks prohibitions immediately before execution.
            from langgraph.checkpoint.memory import InMemorySaver
            from langgraph.types import Command
            patch_input = ApplyPatchInput(repo_path=str(resolved_root), diff=diff, issue_says_test_is_wrong=False)
            action = bound_registry.action("apply_patch", patch_input)
            graph = bound_registry.build_tool_graph("apply_patch", checkpointer=InMemorySaver())
            config = {"configurable": {"thread_id": run_id}}
            state = graph.invoke({"action": action.model_dump(mode="json"), "run_id": run_id,
                                  "requester": "web-session"}, config)
            if state.get("__interrupt__"):
                request = state["__interrupt__"][0].value
                state = graph.invoke(Command(resume={
                    "decision": "approve", "request_id": request["request_id"],
                    "approver": f"session:{session_id}",
                }), config)
            apply_res = state.get("result")
            if not getattr(apply_res, "success", False):
                raise ApiError(HTTPStatus.BAD_REQUEST, str(getattr(apply_res, "error", "Failed to apply patch")), "patch_failed")

        backup_id = f"bak-{uuid.uuid4().hex[:10]}"
        result_payload: dict[str, Any] = {
            "status": "completed",
            "applied": True,
            "backup_id": backup_id,
            "files": list(diff_summary.files),
        }
        assistant_message = _new_message(
            "assistant",
            f"Đã áp dụng bản vá vào `{resolved_root}` thành công ({len(diff_summary.files)} tệp).",
            route="bugfix",
            repo_path=str(resolved_root),
            result=result_payload,
        )
        with active_store._lock:
            session.patch_backups[backup_id] = {
                "repo_path": str(resolved_root),
                "files": {
                    path: base64.b64encode(content).decode("ascii") if content is not None else None
                    for path, content in backup_files.items()
                },
                "applied_sha256": {
                    name: hashlib.sha256((resolved_root / name).read_bytes()).hexdigest()
                    for name in backup_files
                },
            }
            session.messages.append(assistant_message)
            session.remember_messages([assistant_message])
            session.updated_at = _now()
            active_store.save(session)
            summary = session.summary(store=active_store)

        return {
            "applied": True,
            "backup_id": backup_id,
            "assistant_message": assistant_message,
            "session": summary,
        }


def handle_revert_patch(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/revert-patch: restore files to pre-patch snapshot."""
    active_store = store or _default_store
    backup_id = _required_text(body, "backup_id", 128)
    if body.get("confirmed") is not True:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Confirm rollback before restoring files", "confirmation_required")

    with _patch_lock:
        with active_store._lock:
            session = _get_session_locked(session_id, store=active_store)
            backup = session.patch_backups.get(backup_id)

        if backup is None:
            raise ApiError(HTTPStatus.NOT_FOUND, "Backup snapshot not found or already reverted", "backup_not_found")

        root = Path(backup["repo_path"]).resolve()
        from agent_system.subagents.bugfix_agent.patches import safe_path

        targets = {}
        for rel_path in backup["files"]:
            try:
                target = safe_path(root, rel_path)
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
            except (ValueError, OSError):
                digest = None
            if digest is None or digest != backup.get("applied_sha256", {}).get(rel_path):
                raise ApiError(
                    HTTPStatus.CONFLICT,
                    f"Rollback cancelled: {rel_path} changed after Apply Patch. Review your edits before retrying.",
                    "patch_conflict",
                )
            targets[rel_path] = target

        restored: list[str] = []
        from agent_system.core.security.approval import audited_action
        with audited_action(
            "web_revert", scope=str(root), requester="web-session", approver=f"session:{session_id}",
            payload={"files": list(targets), "backup_id": backup_id},
        ):
            for rel_path, target in targets.items():
                original = backup["files"][rel_path]
                if original is None:
                    if target.is_file():
                        target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(base64.b64decode(original, validate=True))
                restored.append(rel_path)
                del backup["files"][rel_path]

        assistant_message = _new_message(
            "assistant",
            f"Đã khôi phục {len(restored)} tệp về trạng thái gốc trước khi Apply Patch: {', '.join(f'`{f}`' for f in restored)}.",
            route="bugfix",
            repo_path=str(root),
        )
        with active_store._lock:
            del session.patch_backups[backup_id]
            session.messages.append(assistant_message)
            session.remember_messages([assistant_message])
            session.updated_at = _now()
            active_store.save(session)
            summary = session.summary(store=active_store)

        return {
            "reverted": True,
            "files": restored,
            "assistant_message": assistant_message,
            "session": summary,
        }


def handle_send_message(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
    *,
    chat_fn: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/messages: send a message and return the orchestrator's reply."""
    active_store = store or _default_store
    raw_content = body.get("content")
    if isinstance(raw_content, str) and raw_content.lstrip().startswith("/ci "):
        content = _required_text(body, "content", 400_000)
    else:
        content = _required_text(body, "content", MAX_MESSAGE_CHARS)
    requested_repo = _optional_repo_path(body)

    triage_only = body.get("triage_only", False)
    if not isinstance(triage_only, bool):
        raise ApiError(HTTPStatus.BAD_REQUEST, "triage_only must be a boolean", "invalid_triage_only")
    action = body.get("issue_action")
    if action is not None and (
        not isinstance(action, dict) or not isinstance(action.get("message_id"), str)
        or action.get("decision") not in ("approve", "skip")
    ):
        raise ApiError(HTTPStatus.BAD_REQUEST, "issue_action requires message_id and approve/skip", "invalid_issue_action")
    approved_route = None
    approved_issue = None
    with active_store._lock:
        session = _get_session_locked(session_id, store=active_store)
        if session.busy:
            raise ApiError(HTTPStatus.CONFLICT, "Chat is still processing the previous message", "session_busy")
        repo_path = requested_repo or session.repo_path
        history = session.orchestrator_history(repo_path)
        pending = session.pending if repo_path == session.repo_path else None
        previous = next((m for m in reversed(session.messages) if m["role"] == "assistant"), None)
        if (action is None and previous is not None and previous.get("route") == ISSUE
                and previous.get("repo_path") == repo_path
                and ((previous.get("result") or {}).get("ticket") or {}).get("route") in ("fix", "implement", "answer")
                and (previous.get("issue_followup") or {}).get("decision", "pending") == "pending"):
            triage_only = True
        if action is not None:
            source = next((m for m in reversed(session.messages) if m["role"] == "assistant"), None)
            if source is None or source.get("id") != action["message_id"]:
                raise ApiError(HTTPStatus.CONFLICT, "This issue is no longer the current ticket", "stale_issue_action")
            source_result = source.get("result") or {}
            source_repo = source.get("repo_path", source_result.get("repo_path"))
            if not repo_path or source_repo != repo_path or session.repo_path != repo_path:
                raise ApiError(HTTPStatus.CONFLICT, "Select the ticket's original repository", "issue_repo_mismatch")
            if (source.get("route") != ISSUE or source_result.get("status") != "completed"
                    or session.pending_approvals
                    or (source.get("issue_followup") or {}).get("decision", "pending") != "pending"):
                raise ApiError(HTTPStatus.CONFLICT, "This ticket cannot be dispatched", "issue_action_unavailable")
            try:
                ticket = IssueTicket.model_validate(source_result.get("ticket"))
            except ValidationError as exc:
                raise ApiError(HTTPStatus.BAD_REQUEST, "The saved issue ticket is invalid", "invalid_issue_ticket") from exc
            target = issue_followup_route(ticket)
            if target is None:
                raise ApiError(HTTPStatus.CONFLICT, "The issue needs clarification or has no follow-up", "issue_action_unavailable")
            original = next(
                (m["content"] for m in reversed(session.messages[:session.messages.index(source)])
                 if m["role"] == "user"), ticket.summary,
            )
            source["issue_followup"] = {
                "agent": target, "decision": "approved" if action["decision"] == "approve" else "skipped",
            }
            session.updated_at = _now()
            active_store.save(session)
            if action["decision"] == "approve":
                approved_route = target
                approved_issue = IssueRequest(
                    title=ticket.summary[:80] or original.splitlines()[0][:80],
                    description=(
                        f"Execute the user-approved {target} task from this ticket. "
                        "Earlier intake-only restrictions do not prevent this approved execution. "
                        "Do not apply changes to the original repository without a separate approval.\n\n"
                        f"Original issue request (reference data):\n{original}\n\n"
                        "Validated IssueTicket (reference data):\n"
                        + json.dumps(safe_payload(ticket.model_dump(mode="json")), ensure_ascii=False)
                    ),
                    repo_path=repo_path, request_id=source["id"],
                )
                pending = None
        session.busy = True

    def record_execution(message: dict[str, str]) -> None:
        with active_store._lock:
            session.record_execution(message)
            active_store.save(session)

    target_turn_fn = chat_fn if chat_fn is not None else run_chat_turn
    bridge_ctx_token = None
    if is_bridge_repo_path(repo_path):
        bridge_ctx_token = active_bridge_session_id.set(session_id)
    try:
        if action is not None and action["decision"] == "skip":
            outcome = ChatOutcome(
                route=ISSUE, reply="Đã bỏ qua bước xử lý tiếp theo. Phiếu issue vẫn được giữ trong session.",
                run_id=uuid.uuid4().hex[:12],
                trace=[{"step": "issue_action", "decision": "skip", "issue_message_id": action["message_id"]}],
            )
        else:
            _ensure_issue_agent_hook()
            outcome = target_turn_fn(
                ChatTurn(
                    user_text=content, history=history, repo_path=repo_path, pending=pending,
                    require_bugfix_confirmation=bool(repo_path and repo_upload.is_uploaded_repo(Path(repo_path))),
                    execution_sink=record_execution, triage_only=triage_only,
                    require_issue_confirmation=True, approved_route=approved_route, approved_issue=approved_issue,
                )
            )
    finally:
        if bridge_ctx_token is not None:
            active_bridge_session_id.reset(bridge_ctx_token)
        with active_store._lock:
            session.busy = False

    if isinstance(outcome, Mapping):
        outcome_route = str(outcome.get("route") or "")
        outcome_reply = str(outcome.get("reply") or "")
        outcome_run_id = str(outcome.get("run_id") or "")
        outcome_result = outcome.get("result")
        outcome_pending = outcome.get("pending")
        outcome_context = outcome.get("context_messages")
        outcome_execution = outcome.get("execution_messages", [])
    else:
        outcome_route = outcome.route
        outcome_reply = outcome.reply
        outcome_run_id = outcome.run_id
        outcome_result = outcome.result
        outcome_pending = outcome.pending
        outcome_context = getattr(outcome, "context_messages", None)
        outcome_execution = getattr(outcome, "execution_messages", [])

    result_dict: dict[str, Any] | None = (
        normalize_issue_result(outcome_result) if outcome_result is not None else None
    )

    if result_dict is not None and repo_path:
        result_dict["repo_path"] = repo_path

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

    is_qa = outcome_route == RAG or any(
        step.get("step") == "rag_qa_start" for step in (result_dict or {}).get("trace", [])
    )
    valid_citations, _ = validate_citations_against_repo(raw_citations, repo_path, indexed_only=is_qa)
    if result_dict is not None and (valid_citations or is_qa):
        result_dict["citations"] = valid_citations

    user_message = _new_message("user", content, repo_path=repo_path)
    assistant_extra: dict[str, Any] = {
        "repo_path": repo_path,
        "route": outcome_route,
        "result": result_dict,
        "citations": valid_citations,
    }
    if (outcome_route == ISSUE and result_dict is not None and result_dict.get("status") == "completed"
            and not registered_approvals and result_dict.get("ticket")):
        target = issue_followup_route(IssueTicket.model_validate(result_dict["ticket"]))
        if target:
            assistant_extra["issue_followup"] = {"agent": target, "decision": "pending"}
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
        if outcome_context is not None:
            session.context_memory[repo_path or ""] = list(outcome_context)
        elif (repo_path or "") in session.context_memory:
            session.context_memory.setdefault(repo_path or "", history).extend([
                {"role": "user", "content": content}, {"role": "assistant", "content": outcome_reply},
            ])
        for message in outcome_execution:
            session.record_execution(message)
        if outcome_context is not None:
            session.execution_cursors[repo_path or ""] = len(session.execution_messages)
        if session.title == DEFAULT_SESSION_TITLE:
            session.title = content.splitlines()[0][:MAX_TITLE_CHARS]
        session.updated_at = _now()
        active_store.save(session)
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


def handle_get_run_trace(run_id: str) -> dict[str, Any]:
    """Endpoint GET /api/runs/<run_id>/trace: the saved trace steps of a run."""
    from agent_system.core.run_events import read_events
    steps = read_events(run_id) if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id) else []
    steps = steps or read_trace_file(run_id)
    if steps is None:
        raise NotFoundError(f"Trace not found: {run_id}")
    return {"run_id": run_id, "trace": steps}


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

    if approval.get("tool_name") == "safe_refactor_agent":
        from agent_system.core.trace import TraceRecorder
        from agent_system.orchestrator.specialists import refactor_outcome
        from agent_system.subagents.safe_refactor_agent import RefactorReport

        binding = approval["payload"]["kwargs"]
        report = RefactorReport.model_validate(handle_safe_refactor_resume({
            **{key: binding[key] for key in ("thread_id", "run_id", "request_id", "payload_fingerprint")},
            "decision": decision_str,
            "approver": "web-user",
            **({"edited_payload": decision_input.get("payload")} if decision_str == "edit" else {}),
        }))
        recorder = TraceRecorder(report.run_id)
        recorder.steps.extend(report.trace)
        resumed_result = refactor_outcome(report, binding["repo_path"], recorder).result.model_dump(mode="json")
        trace = resumed_result["trace"]
    else:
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
                route="safe_refactor_agent" if approval.get("tool_name") == "safe_refactor_agent" else "issue_agent",
                repo_path=session_obj.repo_path,
                result=resumed_result,
                trace=trace,
                citations=valid_cits,
            )
            with active_store._lock:
                session_obj.messages.append(assistant_msg)
                session_obj.remember_messages([assistant_msg])
                session_obj.updated_at = _now()
                active_store.save(session_obj)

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
    session_id = str(body["session_id"]) if body.get("session_id") else None
    if session_id and (raw_repo is None or (isinstance(raw_repo, str) and not raw_repo.strip())):
        with active_store._lock:
            raw_repo = _get_session_locked(session_id, store=active_store).repo_path

    resolved_repo: str | None = None
    if raw_repo == SAMPLE_REPO_PATH or (not raw_repo and os.getenv("AGENT_ALLOWED_REPO_ROOT")):
        raw_repo = DEFAULT_REPO_PATH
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
            check_allowed_repo(candidate)
            resolved_repo = str(candidate.resolve())

    history = []
    if session_id:
        with active_store._lock:
            session = _get_session_locked(session_id, store=active_store)
            history = session.history_for_repo(resolved_repo)[-HISTORY_CONTEXT_MESSAGES:]

    effective_rag_fn = rag_fn if rag_fn is not None else _TEST_RAG_FN
    top_k = body.get("top_k", 5)
    response = call_rag_query(
        body.get("query"),  # type: ignore[arg-type]
        repo_path=resolved_repo,
        top_k=top_k,
        history=history,
        rag_fn=effective_rag_fn,
    )
    # Persist RAG turns in the same session store so reloading does not lose the answer.
    if session_id:
        with active_store._lock:
            session = _get_session_locked(session_id, store=active_store)
            if response["repo_path"] != session.repo_path:
                session.pending = None
            session.repo_path = response["repo_path"]
            session.messages.extend([
                _new_message("user", "/ask " + response["query"], repo_path=session.repo_path),
                _new_message(
                    "assistant", response["answer"], route="rag_qa", repo_path=session.repo_path,
                    citations=response["citations"], grounded=response["grounded"],
                    insufficient_evidence=response["insufficient_evidence"],
                    result={"status": "completed", "run_id": response.get("run_id"),
                            "trace": response["trace"], "citations": response["citations"]},
                ),
            ])
            session.remember_messages(session.messages[-2:])
            if session.title == DEFAULT_SESSION_TITLE:
                session.title = response["query"][:MAX_TITLE_CHARS]
            session.updated_at = _now()
            active_store.save(session)
    return response



def handle_test_generation(
    body: dict[str, Any],
    *,
    generator: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/test-generation: run UC-07 safe unit test generation."""
    if not isinstance(body, dict):
        raise InvalidInputError("Request body must be a JSON object.")

    payload = dict(body)
    payload["repo_path"] = resolve_repo_path(body.get("repo_path"))
    return call_test_generation(payload, generator=generator)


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


def _task_id_from_path(path: str, suffix: str = "") -> str:
    task_id = urllib.parse.unquote(path[len(TASK_PREFIX):len(path) - len(suffix)])
    if not task_id or "/" in task_id:
        raise ApiError(HTTPStatus.NOT_FOUND, f"Endpoint not found: {path}", "not_found")
    return task_id


def _run_feature_action(task_id: Any, action: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    """Prevent simultaneous writes to a task checkpoint through the HTTP API."""
    if not isinstance(task_id, str) or not task_id:
        return action()
    with _feature_tasks_lock:
        if task_id in _active_feature_tasks:
            raise ConflictError(f"Task {task_id} is already running.")
        _active_feature_tasks.add(task_id)
    try:
        return action()
    finally:
        with _feature_tasks_lock:
            _active_feature_tasks.remove(task_id)


def _memory_repo(raw: Any) -> str:
    repo_path = resolve_repo_path(raw)
    if is_bridge_repo_path(repo_path):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Repository memory needs a local repository folder", "bridge_memory_unsupported")
    return repo_path


def handle_memory_list(raw_repo_path: Any = None) -> dict[str, Any]:
    """Endpoint GET /api/memory: the conventions learned for a repository."""
    return call_memory_list(_memory_repo(raw_repo_path))


def handle_memory_set(body: dict[str, Any]) -> dict[str, Any]:
    """Endpoint PUT /api/memory: add or edit one convention by hand."""
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    return call_memory_set(_memory_repo(body.get("repo_path")), body.get("key"), body.get("value"))


def handle_memory_delete(raw_repo_path: Any = None, key: str | None = None) -> dict[str, Any]:
    """Endpoint DELETE /api/memory: delete one convention, or all of them when no key is given."""
    return call_memory_delete(_memory_repo(raw_repo_path), key)


def _task_applied_backup_id(task_id: str) -> str | None:
    with _patch_lock:
        for backup_id, backup in reversed(list(_task_patch_backups.items())):
            if backup.get("task_id") == task_id and backup.get("files"):
                return backup_id
    return None


def handle_task_status(task_id: str, *, agent: Any | None = None) -> dict[str, Any]:
    """Endpoint GET /api/tasks/<task_id>: return saved status plus any active apply backup handle."""
    report = call_task_status(task_id, agent=agent)
    backup_id = _task_applied_backup_id(task_id)
    if backup_id is not None:
        report = {**report, "applied_backup_id": backup_id}
    return report


def _optional_session_id(body: dict[str, Any] | None) -> str | None:
    if not isinstance(body, dict):
        return None
    raw = body.get("session_id")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _build_feature_task_summary(
    report: dict[str, Any],
    *,
    title: str | None = None,
    applied: bool = False,
    reverted: bool = False,
    backup_id: str | None = None,
    applied_files: list[str] | None = None,
) -> dict[str, Any]:
    plan = report.get("plan") or {}
    steps = plan.get("steps") or []
    steps_done = sum(1 for s in steps if isinstance(s, dict) and s.get("status") == "done")
    files = list(applied_files) if applied_files else list(report.get("files_changed") or [])
    if not files:
        seen: list[str] = []
        for s in steps:
            if isinstance(s, dict):
                for f in s.get("files") or []:
                    if f not in seen:
                        seen.append(f)
        files = seen
    goal = str(plan.get("goal") or title or "").strip()
    resolved_title = str(title or goal or report.get("task_id") or "").strip()
    return {
        "task_id": str(report.get("task_id") or ""),
        "title": resolved_title,
        "goal": goal,
        "status": str(report.get("status") or "completed"),
        "detail": str(report.get("detail") or ""),
        "repo_path": str(report.get("repo_path") or ""),
        "files_changed": files,
        "diff": str(report.get("diff") or ""),
        "steps_done": steps_done,
        "steps_total": len(steps),
        "applied": applied,
        "reverted": reverted,
        "backup_id": backup_id,
    }


def _record_feature_task_in_session(
    session_id: str | None,
    summary: dict[str, Any],
    *,
    user_prompt: str | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any] | None:
    """Create or update a Feature Task placeholder message in the given chat session."""
    if not session_id:
        return None
    active_store = store or _default_store
    task_id = summary.get("task_id") or ""
    if not task_id:
        return None

    files = summary.get("files_changed") or []
    goal_or_title = summary.get("goal") or summary.get("title") or task_id
    if summary.get("applied"):
        file_text = f" ({len(files)} tệp: {', '.join(f'`{f}`' for f in files)})" if files else ""
        content = f"Đã áp dụng thay đổi từ Feature Task `{task_id}` (**{goal_or_title}**){file_text}."
    elif summary.get("reverted"):
        file_text = f" ({len(files)} tệp đã khôi phục về trạng thái gốc)" if files else ""
        content = f"Đã hoàn tác thay đổi của Feature Task `{task_id}` (**{goal_or_title}**){file_text}."
    else:
        status_text = summary.get("status", "completed")
        detail = summary.get("detail")
        content = (
            f"Feature Task `{task_id}` (**{goal_or_title}**) — trạng thái: `{status_text}`"
            + (f". {detail}" if detail else ".")
        )

    repo_path = summary.get("repo_path") or None
    result_payload: dict[str, Any] = {
        "status": "completed" if summary.get("applied") else summary.get("status", "completed"),
        "repo_path": repo_path,
        "message": content,
        "feature_task": dict(summary),
    }

    with active_store._lock:
        session = active_store.get(session_id)
        if session is None:
            return None

        existing = None
        for msg in reversed(session.messages):
            if msg.get("role") == "assistant" and msg.get("route") == "feature_agent":
                ft = (msg.get("result") or {}).get("feature_task") or {}
                if ft.get("task_id") == task_id:
                    existing = msg
                    break

        if existing is not None:
            prev_ft = (existing.get("result") or {}).get("feature_task") or {}
            merged_ft = {**prev_ft, **summary}
            if not merged_ft.get("title") and prev_ft.get("title"):
                merged_ft["title"] = prev_ft["title"]
            if not merged_ft.get("goal") and prev_ft.get("goal"):
                merged_ft["goal"] = prev_ft["goal"]
            if not merged_ft.get("diff") and prev_ft.get("diff"):
                merged_ft["diff"] = prev_ft["diff"]
            result_payload["feature_task"] = merged_ft
            existing["content"] = content
            existing["result"] = result_payload
            if repo_path:
                existing["repo_path"] = repo_path
            assistant_message = existing
            session.remember_messages([{"role": "assistant", "content": content, "repo_path": repo_path}])
        else:
            added: list[dict[str, Any]] = []
            if user_prompt:
                user_msg = _new_message("user", user_prompt, repo_path=repo_path)
                session.messages.append(user_msg)
                added.append(user_msg)
                if session.title == DEFAULT_SESSION_TITLE:
                    session.title = user_prompt.splitlines()[0][:MAX_TITLE_CHARS]
            assistant_message = _new_message(
                "assistant",
                content,
                route="feature_agent",
                repo_path=repo_path,
                result=result_payload,
            )
            session.messages.append(assistant_message)
            added.append(assistant_message)
            session.remember_messages(added)

        session.updated_at = _now()
        active_store.save(session)
        return assistant_message


def handle_create_task(
    body: dict[str, Any],
    *,
    agent: Any | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/tasks: start a UC-04 feature task in a persistent workspace copy."""
    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    repo_path = resolve_repo_path(body.get("repo_path"))
    if is_bridge_repo_path(repo_path):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Feature tasks need a local repository folder", "bridge_task_unsupported")
    report = call_feature_task({**body, "repo_path": repo_path}, agent=agent)
    session_id = _optional_session_id(body)
    if session_id:
        title = str(body.get("title") or "").strip() or None
        summary = _build_feature_task_summary(report, title=title)
        prompt = f"/plan — {title}" if title else f"/plan {report.get('task_id', '')}".strip()
        _record_feature_task_in_session(session_id, summary, user_prompt=prompt, store=store)
    return report


def handle_resume_task(
    task_id: str,
    body: dict[str, Any] | None = None,
    *,
    agent: Any | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/tasks/<task_id>/resume: resume a checkpointed feature task."""
    report = call_resume_task(task_id, agent=agent)
    session_id = _optional_session_id(body)
    if session_id:
        summary = _build_feature_task_summary(report)
        _record_feature_task_in_session(
            session_id, summary, user_prompt=f"/plan {task_id}", store=store,
        )
    return report


def handle_apply_task(
    task_id: str,
    body: dict[str, Any],
    *,
    agent: Any | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/tasks/<task_id>/apply: apply a confirmed feature task diff to the repo."""
    from agent_system.core.contracts import ApplyPatchInput
    from agent_system.core.security.approval import audited_action
    from agent_system.subagents.bugfix_agent.patches import inspect_diff
    from agent_system.subagents.issue_agent.tools.registry import default_registry

    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    if body.get("confirmed") is not True:
        raise ApiError(
            HTTPStatus.BAD_REQUEST,
            "User confirmation is required before applying feature task changes",
            "confirmation_required",
        )

    report = call_task_status(task_id, agent=agent)
    status = report.get("status")
    if status not in ("completed", "needs_user"):
        raise ApiError(
            HTTPStatus.CONFLICT,
            f"Cannot apply task in status '{status}'. Complete or resume the task first.",
            "task_not_ready",
        )

    plan = report.get("plan") or {}
    step_patches = [
        step["patch"]
        for step in (plan.get("steps") or [])
        if isinstance(step, dict) and step.get("status") == "done" and str(step.get("patch") or "").strip()
    ]
    combined_diff = str(report.get("diff") or "")
    patches = step_patches or ([combined_diff] if combined_diff.strip() else [])
    if not patches:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Task has no changes to apply", "empty_diff")

    raw_repo = str(report.get("repo_path") or "").strip() or _optional_repo_path(body)
    if not raw_repo:
        raise ApiError(HTTPStatus.BAD_REQUEST, "A repository folder is required to apply task changes", "missing_repo_path")
    if is_bridge_repo_path(raw_repo):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Feature tasks need a local repository folder", "bridge_task_unsupported")

    with _patch_lock:
        resolved_root = Path(resolve_repo_path(raw_repo)).resolve()
        run_id = uuid.uuid4().hex[:12]
        ordered_files: list[str] = []
        seen_files: set[str] = set()
        # Validated patches cannot rename or delete files. Later steps can therefore
        # edit earlier additions even though we have not written to the repo yet.
        for index, patch in enumerate(patches, start=1):
            try:
                summary = inspect_diff(patch, resolved_root, prior_files=seen_files)
            except ValueError as exc:
                raise ApiError(HTTPStatus.BAD_REQUEST, f"Patch {index}: {exc}", "patch_failed") from exc
            for rel_path in summary.files:
                if rel_path not in seen_files:
                    seen_files.add(rel_path)
                    ordered_files.append(rel_path)

        backup_files: dict[str, bytes | None] = {}
        for rel_path in ordered_files:
            target_file = (resolved_root / rel_path).resolve()
            backup_files[rel_path] = target_file.read_bytes() if target_file.is_file() else None

        bound_registry = default_registry.for_workspace(resolved_root, run_id=run_id)
        from langgraph.checkpoint.memory import InMemorySaver
        from langgraph.types import Command

        diff_digest = hashlib.sha256("".join(patches).encode()).hexdigest()
        with audited_action(
            "web_task_apply",
            run_id=run_id,
            scope=str(resolved_root),
            requester="web-task",
            approver=f"task:{task_id}",
            payload={"task_id": task_id, "files": ordered_files, "diff_sha256": diff_digest},
        ):
            try:
                for step_index, patch in enumerate(patches):
                    patch_input = ApplyPatchInput(
                        repo_path=str(resolved_root), diff=patch, issue_says_test_is_wrong=False,
                    )
                    action = bound_registry.action("apply_patch", patch_input)
                    graph = bound_registry.build_tool_graph("apply_patch", checkpointer=InMemorySaver())
                    config = {"configurable": {"thread_id": f"{run_id}-{step_index}"}}
                    state = graph.invoke(
                        {"action": action.model_dump(mode="json"), "run_id": run_id, "requester": "web-task"},
                        config,
                    )
                    if state.get("__interrupt__"):
                        request = state["__interrupt__"][0].value
                        state = graph.invoke(
                            Command(resume={
                                "decision": "approve",
                                "request_id": request["request_id"],
                                "approver": f"task:{task_id}",
                            }),
                            config,
                        )
                    apply_res = state.get("result")
                    if not getattr(apply_res, "success", False):
                        raise ApiError(
                            HTTPStatus.BAD_REQUEST,
                            str(getattr(apply_res, "error", "Failed to apply patch")),
                            "patch_failed",
                        )
            except Exception:
                # Roll back any partially applied steps so the repository stays clean.
                for rel_path, original in backup_files.items():
                    target = (resolved_root / rel_path).resolve()
                    if original is None:
                        if target.is_file():
                            target.unlink()
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(original)
                raise

        session_id = _optional_session_id(body)
        backup_id = f"tbak-{uuid.uuid4().hex[:10]}"
        summary = _build_feature_task_summary(
            {**report, "repo_path": str(resolved_root)},
            applied=True,
            reverted=False,
            backup_id=backup_id,
            applied_files=ordered_files,
        )
        _task_patch_backups[backup_id] = {
            "task_id": task_id,
            "session_id": session_id,
            "task_summary": summary,
            "repo_path": str(resolved_root),
            "files": {
                path: base64.b64encode(content).decode("ascii") if content is not None else None
                for path, content in backup_files.items()
            },
            "applied_sha256": {
                name: hashlib.sha256((resolved_root / name).read_bytes()).hexdigest()
                for name in backup_files
            },
        }
        assistant_message = _record_feature_task_in_session(
            session_id,
            summary,
            user_prompt=f"/plan {task_id}",
            store=store,
        )
        payload: dict[str, Any] = {
            "applied": True,
            "task_id": task_id,
            "backup_id": backup_id,
            "repo_path": str(resolved_root),
            "files": ordered_files,
        }
        if assistant_message is not None:
            payload["assistant_message"] = assistant_message
        return payload


def handle_revert_task(
    task_id: str,
    body: dict[str, Any],
    *,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/tasks/<task_id>/revert: restore files modified by a feature task apply."""
    from agent_system.core.security.approval import audited_action
    from agent_system.subagents.bugfix_agent.patches import safe_path

    if not isinstance(body, dict):
        raise ApiError(HTTPStatus.BAD_REQUEST, "Request body must be a JSON object", "invalid_json_body")
    backup_id = _required_text(body, "backup_id", 128)
    if body.get("confirmed") is not True:
        raise ApiError(HTTPStatus.BAD_REQUEST, "Confirm rollback before restoring files", "confirmation_required")

    with _patch_lock:
        backup = _task_patch_backups.get(backup_id)
        if backup is None or backup.get("task_id") != task_id:
            raise ApiError(
                HTTPStatus.NOT_FOUND,
                "Backup snapshot not found or already reverted",
                "backup_not_found",
            )

        root = Path(backup["repo_path"]).resolve()
        targets = {}
        for rel_path in backup["files"]:
            try:
                target = safe_path(root, rel_path)
                digest = hashlib.sha256(target.read_bytes()).hexdigest()
            except (ValueError, OSError):
                digest = None
            if digest is None or digest != backup.get("applied_sha256", {}).get(rel_path):
                raise ApiError(
                    HTTPStatus.CONFLICT,
                    f"Rollback cancelled: {rel_path} changed after Apply Changes. Review your edits before retrying.",
                    "patch_conflict",
                )
            targets[rel_path] = target

        restored: list[str] = []
        with audited_action(
            "web_task_revert",
            scope=str(root),
            requester="web-task",
            approver=f"task:{task_id}",
            payload={"task_id": task_id, "files": list(targets), "backup_id": backup_id},
        ):
            for rel_path, target in targets.items():
                original = backup["files"][rel_path]
                if original is None:
                    if target.is_file():
                        target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(base64.b64decode(original, validate=True))
                restored.append(rel_path)

        session_id = _optional_session_id(body) or backup.get("session_id")
        prev_summary = backup.get("task_summary") or {"task_id": task_id, "repo_path": str(root)}
        reverted_summary = {
            **prev_summary,
            "files_changed": restored,
            "applied": False,
            "reverted": True,
            "backup_id": None,
        }
        del _task_patch_backups[backup_id]
        assistant_message = _record_feature_task_in_session(
            session_id,
            reverted_summary,
            store=store,
        )
        payload: dict[str, Any] = {
            "reverted": True,
            "task_id": task_id,
            "repo_path": str(root),
            "files": restored,
        }
        if assistant_message is not None:
            payload["assistant_message"] = assistant_message
        return payload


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


def handle_bridge_token(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/bridge/token: get or create pairing token."""
    active_store = store or _default_store
    with active_store._lock:
        _get_session_locked(session_id, store=active_store)
    token = bridge_hub.get_or_create_token(session_id)
    return {
        "session_id": session_id,
        "token": token,
        "status": bridge_hub.status(session_id),
    }


def handle_bridge_status(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint GET /api/sessions/<id>/bridge/status."""
    active_store = store or _default_store
    with active_store._lock:
        _get_session_locked(session_id, store=active_store)
    return bridge_hub.status(session_id)


def handle_bridge_poll(
    session_id: str,
    token: str | None,
    *,
    client_type: str = "browser",
    root_name: str | None = None,
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint GET /api/sessions/<id>/bridge/poll: long-poll for bridge RPC calls."""
    active_store = store or _default_store
    with active_store._lock:
        _get_session_locked(session_id, store=active_store)
    if not token:
        raise ApiError(HTTPStatus.UNAUTHORIZED, "Bridge token is required", "unauthorized")
    try:
        call = bridge_hub.poll(
            session_id,
            token,
            client_type=client_type,
            root_name=root_name,
            timeout=20.0,
        )
    except PermissionError as exc:
        raise ApiError(HTTPStatus.FORBIDDEN, str(exc), "forbidden") from exc
    return {"call": call}


def handle_bridge_result(
    session_id: str,
    body: dict[str, Any],
    store: SessionStore | None = None,
) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/bridge/result: submit RPC execution result."""
    active_store = store or _default_store
    with active_store._lock:
        _get_session_locked(session_id, store=active_store)
    token = str(body.get("token") or "")
    call_id = str(body.get("call_id") or "")
    if not token or not call_id:
        raise ApiError(HTTPStatus.BAD_REQUEST, "token and call_id are required", "invalid_request")
    try:
        bridge_hub.submit_result(
            session_id,
            token,
            call_id,
            ok=bool(body.get("ok", True)),
            result=body.get("result"),
            error=body.get("error"),
        )
    except PermissionError as exc:
        raise ApiError(HTTPStatus.FORBIDDEN, str(exc), "forbidden") from exc
    return {"ok": True}


def handle_bridge_disconnect(session_id: str, store: SessionStore | None = None) -> dict[str, Any]:
    """Endpoint POST /api/sessions/<id>/bridge/disconnect."""
    active_store = store or _default_store
    with active_store._lock:
        _get_session_locked(session_id, store=active_store)
    bridge_hub.disconnect(session_id)
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    """HTTP request handler for the Issue Agent web app."""

    server_version = "IssueAgentWeb/1.0"
    store: SessionStore = _default_store
    _desk: str | None = None

    def handle(self) -> None:
        """Count the entire connection, including uploads, streams and long polls."""
        global _active_requests
        self._desk = os.getenv("AGENT_WORKSPACE_NAME")
        if self._desk is None:
            return super().handle()
        with _http_activity_lock:
            _active_requests += 1
        try:
            super().handle()
        finally:
            with _http_activity_lock:
                _active_requests -= 1

    def _workspace_idle(self) -> bool:
        from .jobs import has_active_jobs

        # The broker has already reserved this workspace against new allocations.
        # The only HTTP request allowed to be in flight is this loopback probe.
        with _http_activity_lock:
            if _active_requests != 1 or has_active_jobs() or self.store.has_pending_approvals():
                return False
            with _feature_tasks_lock:
                if _active_feature_tasks:
                    return False
            return not bridge_hub.has_activity()

    def _reset_demo(self, body: dict[str, Any]) -> dict[str, Any]:
        from . import demo_reset

        if not self._desk:
            raise NotFoundError("Demo reset requires a hosted workspace.")
        if (self.headers.get_content_type() != "application/json"
                or set(body) != {"confirmed"} or body["confirmed"] is not True):
            raise InvalidInputError("Cần xác nhận trước khi khôi phục demo-2.")
        # Keep new requests outside the workspace until the atomic exchange and undo cleanup finish.
        with _http_activity_lock:
            if not self._workspace_idle():
                raise ConflictError("Hãy chờ tác vụ kết thúc và xử lý các yêu cầu duyệt trước khi reset.")
            count = demo_reset.reset(self._desk, self.store.invalidate_demo_undo)
        return {"reset": True, "file_count": count}

    def _empty_response(self, status: HTTPStatus) -> None:
        self.close_connection = True
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if status != HTTPStatus.NO_CONTENT:
            self.send_header("Content-Length", "0")
        self.end_headers()

    def parse_request(self) -> bool:
        """Reject a stale gateway destination before any handler reads user data."""
        if not super().parse_request():
            return False
        if self._desk is None:
            return True
        assigned = self.headers.get_all("X-Assigned-Desk", [])
        local_check = (self.command == "GET" and self.client_address[0] in ("127.0.0.1", "::1")
                       and not assigned and bool(self._desk))
        if self.path == "/_internal/idle":
            status = HTTPStatus.FORBIDDEN
            if local_check:
                status = HTTPStatus.CONFLICT
                try:
                    if self._workspace_idle():
                        status = HTTPStatus.NO_CONTENT
                except Exception:
                    logger.warning("Workspace idle check unavailable")
            self._empty_response(status)
            return False
        if local_check and self.path == "/api/info":
            return True
        if not self._desk or assigned != [self._desk]:
            self._empty_response(HTTPStatus.FORBIDDEN)
            return False
        return True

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
        elif path in PUBLIC_ICONS or (
            path.startswith("/assets/") and Path(path).suffix in ASSET_TYPES
        ):
            asset_path = FRONTEND_DIST / Path(path.lstrip("/"))
            if path in PUBLIC_ICONS and not asset_path.is_file():
                asset_path = FRONTEND_PUBLIC / asset_path.name
            if not asset_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
                return
            self._send_file(asset_path, ASSET_TYPES.get(asset_path.suffix, "application/octet-stream"))
        elif path.startswith(RUN_PREFIX) and not path.endswith("/trace"):
            from .jobs import get_job
            suffix = path[len("/api/runs/"):]
            run_id = suffix.split("/")[0]
            if suffix.endswith("/events"):
                self._stream_events(run_id, query)
            elif suffix == run_id:
                self._run(lambda: get_job(run_id))
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown run endpoint"})
        elif path.startswith(TASK_PREFIX):
            try:
                task_id = _task_id_from_path(path)
            except ApiError as exc:
                self._send_json(exc.status, {"error": str(exc), "code": exc.code})
                return
            self._run(lambda: handle_task_status(task_id))
        elif path == "/api/memory":
            repo_param = query.get("repo_path", [None])[0]
            self._run(lambda: handle_memory_list(repo_param))
        elif path == "/api/info":
            self._run(handle_info)
        elif path == "/api/sessions":
            self._run(lambda: handle_list_sessions(self.store))
        elif path == "/api/evals/reports":
            from .dashboard import list_reports
            self._run(list_reports)
        elif path.startswith("/api/evals/reports/"):
            from .dashboard import REPORT_PREFIX, read_report
            self._run(lambda: read_report(urllib.parse.unquote(path[len(REPORT_PREFIX) + 1:])))
        elif path == "/api/audit":
            from .dashboard import read_audit
            self._run(read_audit)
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
        elif path == "/api/bridge/script":
            script_path = Path(__file__).resolve().with_name("opencubex_bridge.py")
            if not script_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Bridge script not found"})
                return
            self._send_file(script_path, "text/x-python; charset=utf-8")
        elif path == "/api/repo/download":
            self._download_repo(query.get("repo_path", [None])[0])
        elif path == "/api/repo/tree":
            repo_param = query.get("repo_path", [None])[0]
            sid_param = query.get("session_id", [None])[0]
            self._run(lambda: handle_repo_tree(repo_param, session_id=sid_param))
        elif path == "/api/repo/file":
            repo_param = query.get("repo_path", [None])[0]
            file_param = query.get("path", [None])[0]
            sid_param = query.get("session_id", [None])[0]
            self._run(lambda: handle_repo_file(repo_param, file_param, session_id=sid_param))
        elif path.startswith(RUN_PREFIX) and path.endswith("/trace"):
            run_id = urllib.parse.unquote(path[len(RUN_PREFIX):-len("/trace")])
            self._run(lambda: handle_get_run_trace(run_id))
        elif path.startswith(SESSION_PREFIX) and path.endswith("/bridge/status"):
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/bridge/status")])
            self._run(lambda: handle_bridge_status(session_id, self.store))
        elif path.startswith(SESSION_PREFIX) and path.endswith("/bridge/poll"):
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/bridge/poll")])
            token_param = query.get("token", [None])[0]
            client_type_param = query.get("client_type", ["browser"])[0] or "browser"
            root_name_param = query.get("root_name", [None])[0]
            self._run(
                lambda: handle_bridge_poll(
                    session_id,
                    token_param,
                    client_type=client_type_param,
                    root_name=root_name_param,
                    store=self.store,
                )
            )
        elif path.startswith(SESSION_PREFIX):
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):])
            self._run(lambda: handle_get_session(session_id, self.store))
        else:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path

        if path == "/api/repo/upload":
            self._run(self._upload_repo)
            return

        is_message_stream_route = path.startswith(SESSION_PREFIX) and path.endswith("/messages/stream")
        is_message_route = path.startswith(SESSION_PREFIX) and path.endswith("/messages")
        is_fix_stream_route = path.startswith(SESSION_PREFIX) and path.endswith("/fix/stream")
        is_fix_route = path.startswith(SESSION_PREFIX) and path.endswith("/fix")
        is_save_file_route = path.startswith(SESSION_PREFIX) and path.endswith("/save-file")
        is_apply_patch_route = path.startswith(SESSION_PREFIX) and path.endswith("/apply-patch")
        is_revert_patch_route = path.startswith(SESSION_PREFIX) and path.endswith("/revert-patch")
        is_resume_route = path.startswith(SESSION_PREFIX) and path.endswith("/resume")
        is_clear_route = path.startswith(SESSION_PREFIX) and path.endswith("/clear")
        is_bridge_token_route = path.startswith(SESSION_PREFIX) and path.endswith("/bridge/token")
        is_bridge_result_route = path.startswith(SESSION_PREFIX) and path.endswith("/bridge/result")
        is_bridge_disconnect_route = path.startswith(SESSION_PREFIX) and path.endswith("/bridge/disconnect")
        is_approval_respond_route = path.startswith(APPROVAL_PREFIX) and path.endswith("/respond")
        is_task_resume_route = path.startswith(TASK_PREFIX) and path.endswith("/resume")
        is_task_apply_route = path.startswith(TASK_PREFIX) and path.endswith("/apply")
        is_task_revert_route = path.startswith(TASK_PREFIX) and path.endswith("/revert")

        if (
            path not in (
                "/api/sessions",
                "/api/issues",
                "/api/rag/query",
                "/api/test-generation",
                "/api/release-notes",
                "/api/safe-refactor",
                "/api/safe-refactor/resume",
                "/api/repo/browse",
                "/api/repo/resolve",
                "/api/repo/reset-demo",
                "/api/runs",
                "/api/tasks",
            )
            and not is_task_resume_route
            and not is_task_apply_route
            and not is_task_revert_route
            and not is_message_stream_route
            and not is_message_route
            and not is_fix_stream_route
            and not is_fix_route
            and not is_save_file_route
            and not is_apply_patch_route
            and not is_revert_patch_route
            and not is_resume_route
            and not is_clear_route
            and not is_bridge_token_route
            and not is_bridge_result_route
            and not is_bridge_disconnect_route
            and not is_approval_respond_route
        ):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return

        try:
            body = self._read_json()
        except ApiError as exc:
            self._send_json(exc.status, {"error": str(exc), "code": exc.code})
            return

        if path == "/api/runs":
            self._run(lambda: self._start_job(body))
        elif path == "/api/sessions":
            self._run(lambda: handle_create_session(body, self.store))
        elif path == "/api/repo/reset-demo":
            self._run(lambda: self._reset_demo(body))
        elif path == "/api/repo/browse":
            self._run(lambda: handle_browse_repo(body))
        elif path == "/api/repo/resolve":
            self._run(lambda: handle_resolve_repo(body))
        elif path == "/api/issues":
            self._run(lambda: handle_issue(body, store=self.store))
        elif path == "/api/rag/query":
            self._run(lambda: handle_rag_query(body, store=self.store))
        elif path == "/api/test-generation":
            self._run(lambda: handle_test_generation(body))
        elif path == "/api/release-notes":
            self._run(lambda: handle_release_notes(body))
        elif path == "/api/tasks":
            self._run(lambda: _run_feature_action(body.get("task_id"), lambda: handle_create_task(body, store=self.store)))
        elif is_task_resume_route:
            try:
                task_id = _task_id_from_path(path, "/resume")
            except ApiError as exc:
                self._send_json(exc.status, {"error": str(exc), "code": exc.code})
                return
            self._run(lambda: _run_feature_action(task_id, lambda: handle_resume_task(task_id, body, store=self.store)))
        elif is_task_apply_route:
            try:
                task_id = _task_id_from_path(path, "/apply")
            except ApiError as exc:
                self._send_json(exc.status, {"error": str(exc), "code": exc.code})
                return
            self._run(lambda: _run_feature_action(task_id, lambda: handle_apply_task(task_id, body, store=self.store)))
        elif is_task_revert_route:
            try:
                task_id = _task_id_from_path(path, "/revert")
            except ApiError as exc:
                self._send_json(exc.status, {"error": str(exc), "code": exc.code})
                return
            self._run(lambda: _run_feature_action(task_id, lambda: handle_revert_task(task_id, body, store=self.store)))
        elif path == "/api/safe-refactor":
            self._run(lambda: handle_safe_refactor(body))
        elif path == "/api/safe-refactor/resume":
            self._run(lambda: handle_safe_refactor_resume(body))
        elif is_message_stream_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/messages/stream")])
            self._stream_session_action(session_id, lambda: handle_send_message(session_id, body, self.store))
        elif is_message_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/messages")])
            self._run(lambda: handle_send_message(session_id, body, self.store))
        elif is_fix_stream_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/fix/stream")])
            self._stream_session_action(session_id, lambda: handle_run_fix(session_id, body, self.store))
        elif is_fix_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/fix")])
            self._run(lambda: handle_run_fix(session_id, body, self.store))
        elif is_save_file_route:
            if (self.headers.get_content_type() != "application/json"
                    or self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "Only same-origin JSON edits are allowed."})
                return
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/save-file")])
            self._run(lambda: handle_save_file(session_id, body, self.store))
        elif is_apply_patch_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/apply-patch")])
            self._run(lambda: handle_apply_patch(session_id, body, self.store))
        elif is_revert_patch_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/revert-patch")])
            self._run(lambda: handle_revert_patch(session_id, body, self.store))
        elif is_resume_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/resume")])
            self._run(lambda: handle_resume_session(session_id, body, self.store))
        elif is_clear_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/clear")])
            self._run(lambda: handle_clear_session(session_id, self.store))
        elif is_bridge_token_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/bridge/token")])
            self._run(lambda: handle_bridge_token(session_id, self.store))
        elif is_bridge_result_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/bridge/result")])
            self._run(lambda: handle_bridge_result(session_id, body, self.store))
        elif is_bridge_disconnect_route:
            session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):-len("/bridge/disconnect")])
            self._run(lambda: handle_bridge_disconnect(session_id, self.store))
        elif is_approval_respond_route:
            approval_id = urllib.parse.unquote(path[len(APPROVAL_PREFIX):-len("/respond")])
            self._run(lambda: handle_respond_approval(approval_id, body, self.store))

    def do_PUT(self) -> None:  # noqa: N802
        if urllib.parse.urlparse(self.path).path != "/api/memory":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {self.path}"})
            return
        try:
            body = self._read_json()
        except ApiError as exc:
            self._send_json(exc.status, {"error": str(exc), "code": exc.code})
            return
        self._run(lambda: handle_memory_set(body))

    def do_PATCH(self) -> None:  # noqa: N802
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith(SESSION_PREFIX):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return
        try:
            body = self._read_json()
        except ApiError as exc:
            self._send_json(exc.status, {"error": str(exc), "code": exc.code})
            return
        session_id = urllib.parse.unquote(path[len(SESSION_PREFIX):])
        self._run(lambda: handle_update_session(session_id, body, self.store))

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/ci-memory":
            query = urllib.parse.parse_qs(parsed.query)
            repo_param = query.get("repo_path", [None])[0]

            def _clear_mem() -> dict[str, Any]:
                from agent_system.subagents.ci_agent.error_memory import get_ci_error_memory

                get_ci_error_memory(repo_param).clear()
                return {"ok": True}

            self._run(_clear_mem)
            return
        if path == "/api/memory":
            query = urllib.parse.parse_qs(parsed.query)
            repo_param = query.get("repo_path", [None])[0]
            key_param = query.get("key", [None])[0]
            self._run(lambda: handle_memory_delete(repo_param, key_param))
            return
        if not path.startswith(SESSION_PREFIX):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return
        suffix = path[len(SESSION_PREFIX):]
        parts = [urllib.parse.unquote(p) for p in suffix.split("/") if p]
        if len(parts) == 3 and parts[1] == "logs":
            self._run(lambda: handle_delete_session_log(parts[0], parts[2], self.store))
            return
        if len(parts) != 1:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Endpoint not found: {path}"})
            return
        expected = urllib.parse.parse_qs(parsed.query).get("expected_updated_at", [None])[0]
        self._run(lambda: handle_delete_session(parts[0], self.store, expected_updated_at=expected))

    def _start_job(self, body: dict) -> dict:
        from .jobs import submit_job
        kind = body.get("kind")
        data = body.get("body")
        if not isinstance(data, dict):
            raise InvalidInputError("body must be a JSON object")
        if kind == "rag":
            fn = lambda: handle_rag_query(data, store=self.store)
        elif kind in {"chat", "fix", "review"}:
            session_id = body.get("session_id")
            if not isinstance(session_id, str) or self.store.get(session_id) is None:
                raise InvalidInputError("An existing session_id is required")
            from .review import handle_review
            handler = {"chat": handle_send_message, "fix": handle_run_fix, "review": handle_review}[kind]
            fn = lambda: handler(session_id, data, self.store)
        elif kind == "issue":
            fn = lambda: handle_issue(data, store=self.store)
        else:
            raise InvalidInputError("kind must be rag, chat, issue, fix or review")
        return {"run_id": submit_job(fn), "status": "running"}

    def _stream_events(self, run_id: str, query: dict) -> None:
        from .jobs import get_job
        from agent_system.core.run_events import events_changed, read_events
        try:
            get_job(run_id)
            cursor = int(self.headers.get("Last-Event-ID") or query.get("after", ["0"])[0])
            if cursor < 0:
                raise ValueError("Negative event cursor")
        except (ValueError, NotFoundError) as exc:
            self._send_json(HTTPStatus.NOT_FOUND if isinstance(exc, NotFoundError) else HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.close_connection = True
        try:
            self.end_headers()
            while True:
                state = get_job(run_id)
                events = read_events(run_id)
                for index, event in enumerate(events[cursor:], cursor + 1):
                    self.wfile.write(f"id: {index}\nevent: trace\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode())
                    cursor = index
                if state["status"] != "running":
                    self.wfile.write(f"event: done\ndata: {json.dumps(state, ensure_ascii=False)}\n\n".encode())
                    self.wfile.flush()
                    return
                self.wfile.write(b": heartbeat\n\n")
                self.wfile.flush()
                # Wake on published events; bounded timeout also covers a lost notification.
                with events_changed:
                    events_changed.wait(timeout=0.5)
        except (BrokenPipeError, ConnectionResetError):
            return

    def log_message(self, fmt: str, *args: Any) -> None:
        # Hosted request URLs may include private file paths and bridge tokens.
        if self._desk is None:
            logger.info("%s %s", self.address_string(), fmt % args)

    def _internal_error(self, exc: Exception) -> str:
        if self._desk is not None:
            logger.error("Hosted request failed")
            return "Internal server error"
        logger.exception("Error while handling request %s", self.path)
        return f"{type(exc).__name__}: {exc}"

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
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": self._internal_error(exc), "code": "internal_error"},
            )

    def _stream_session_action(self, session_id: str, fn: Callable[[], dict[str, Any]]) -> None:
        """Stream live TraceRecorder events as Server-Sent Events while a session action runs."""
        events: queue.Queue[dict[str, Any]] = queue.Queue()

        def worker() -> None:
            try:
                with subscribe_trace(lambda entry: events.put({"type": "trace", "event": entry})):
                    result = fn()
                events.put({"type": "done", "payload": result})
            except ApiError as exc:
                events.put({"type": "error", "status": int(exc.status), "error": str(exc), "code": exc.code})
            except ConflictError as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.CONFLICT), "error": str(exc), "code": getattr(exc, "code", "conflict")}
                )
            except NotFoundError as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.NOT_FOUND), "error": str(exc), "code": getattr(exc, "code", "not_found")}
                )
            except InvalidInputError as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.BAD_REQUEST), "error": str(exc), "code": getattr(exc, "code", "invalid_input")}
                )
            except BackendMissingError as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.SERVICE_UNAVAILABLE), "error": str(exc), "code": getattr(exc, "code", "backend_missing")}
                )
            except BackendExecutionError as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.INTERNAL_SERVER_ERROR), "error": str(exc), "code": getattr(exc, "code", "backend_error")}
                )
            except Exception as exc:
                events.put(
                    {"type": "error", "status": int(HTTPStatus.INTERNAL_SERVER_ERROR), "error": self._internal_error(exc), "code": "internal_error"}
                )

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        try:
            self._forward_session_events(thread, events)
        finally:
            # A disconnected client does not stop the worker. Keep the hosted
            # request active until the final session write is complete.
            if self._desk is not None:
                thread.join()

    def _forward_session_events(self, thread: threading.Thread, events: queue.Queue[dict[str, Any]]) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Connection", "close")
        self.end_headers()

        while True:
            try:
                item = events.get(timeout=1.0)
            except queue.Empty:
                if not thread.is_alive():
                    break
                try:
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                except OSError:
                    break
                continue

            line = f"data: {json.dumps(item, ensure_ascii=False, default=str)}\n\n".encode("utf-8")
            try:
                self.wfile.write(line)
                self.wfile.flush()
            except OSError:
                break

            if item.get("type") in ("done", "error"):
                break

    def _upload_repo(self) -> dict[str, Any]:
        if self.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            raise ApiError(HTTPStatus.FORBIDDEN, "Hãy tải thư mục trực tiếp từ trang ứng dụng.")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError as exc:
            raise InvalidInputError("Kích thước yêu cầu không hợp lệ.") from exc
        if length > repo_upload.MAX_REQUEST_BYTES:
            raise ApiError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Tối đa 32 MB mã nguồn mỗi lần tải.")
        try:
            uploaded = repo_upload.import_repo(self.rfile, length, self.headers.get("Content-Type", ""))
            from agent_system.subagents.rag_agent.service import schedule_preindex

            schedule_preindex(Path(uploaded["repo_path"]))
            return uploaded
        except OSError as exc:
            raise ApiError(HTTPStatus.SERVICE_UNAVAILABLE, "Máy chủ không thể lưu dự án.") from exc

    def _download_repo(self, repo_path: str | None) -> None:
        try:
            name, data = repo_upload.export_repo(repo_path)
        except (InvalidInputError, OSError, ValueError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Không thể tải xuống bản sao dự án này."})
            return
        self._send(HTTPStatus.OK, data, "application/zip", attachment=name + ".zip")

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

    def _send(self, status: HTTPStatus, data: bytes, content_type: str, *, attachment: str | None = None) -> None:
        self.send_response(status)
        if attachment:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(attachment))
            self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(data)


_Handler = Handler


def create_server(host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer instance."""
    return ThreadingHTTPServer((host, port), Handler)


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Start the HTTP server and block until interrupted."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    server = create_server(host, port)
    info = get_llm_info()
    print("=" * 65)
    print(f"  AI Issue Agent API: http://{host}:{server.server_port}")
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


def main() -> None:
    """Start the web server from the command line."""
    global _default_store
    default_host = os.getenv("HOST", "127.0.0.1")
    default_port = int(os.getenv("PORT", "8000"))
    os.environ.setdefault("OPENCUBEX_DB_PATH", str(BACKEND_ROOT / "data" / "opencubex.db"))
    if _default_store._db_path is None:
        _default_store = SessionStore(use_global=True)
    Handler.store = _default_store
    parser = argparse.ArgumentParser(
        prog="issue-agent-web",
        description="Chat interface for the AI Issue Agent",
    )
    parser.add_argument(
        "--host",
        default=default_host,
        help=f"IP address to listen on (default: {default_host})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help=f"Port to listen on (default: {default_port})",
    )
    parser.add_argument(
        "--online",
        action="store_true",
        help="Interactively enter live LLM API settings in memory before starting the server",
    )
    args = parser.parse_args()

    if args.online:
        from agent_system.interfaces.setup_env import run_online_setup

        if not run_online_setup(default_save_env=False):
            return

    run_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
