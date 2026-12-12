"""LangGraph UC-10 Safe Refactor subagent (`SafeRefactorAgent`, `run_safe_refactor`, `resume_safe_refactor`)."""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import ValidationError

from agent_system.analysis import PublicAPISnapshot
from agent_system.core.config import config
from agent_system.core.contracts import ApplyPatchInput, ApplyPatchOutput
from agent_system.core.llm.client import (
    FakeLLM,
    LLMClient,
    LLMError,
    LLMMessage,
    create_llm_client,
)
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.security.audit_logger import AuditLogError, AuditLogger, validate_audit_path
from agent_system.core.security.hitl_gate import HITLGate
from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.skills import SkillError, SkillScopedRegistry, neutralize_skill_delimiters
from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch as apply_patch_fn
from agent_system.subagents.issue_agent.tools.execution import ExecutionService
from agent_system.subagents.issue_agent.tools.registry import default_registry
from agent_system.subagents.issue_agent.tracing import TracingRegistry
from agent_system.subagents.safe_refactor_agent.api_guard import (
    discover_api_surface_paths,
    evaluate_api_invariant,
    extract_package_reexports,
    snapshot_workspace_api,
)
from agent_system.subagents.safe_refactor_agent.contracts import (
    APICheckResult,
    ApprovalBinding,
    ApprovalResumeRequest,
    CandidateChange,
    RefactorPlan,
    RefactorReport,
    RefactorRequest,
    RefactorStatus,
    RefactorStepPlan,
    ReferenceCheckReport,
    RollbackRecord,
    StepRecord,
    TestRunRecord,
)
from agent_system.subagents.safe_refactor_agent.hitl_approval import (
    build_approval_binding,
    compute_diff_sha256,
    format_api_changes_summary,
    make_api_approval_node,
    resolve_default_audit_path,
)
from agent_system.subagents.safe_refactor_agent.offline_llm import OfflineRefactorLLM
from agent_system.subagents.safe_refactor_agent.prompts import (
    SAFE_REFACTOR_DATA_TAGS,
    CandidatePatchOutput,
    build_patch_messages,
    build_plan_messages,
    build_retry_messages,
    candidate_patch_json_schema,
    refactor_plan_json_schema,
)
from agent_system.subagents.safe_refactor_agent.semantic_rename import (
    RenamePlanError,
    compute_semantic_rename_diff,
    verify_old_references,
)
from agent_system.subagents.safe_refactor_agent.skill_executor import (
    SKILL_NAME,
    SafeRefactorSkillInput,
    emit_skill_end,
    load_safe_refactor_skill,
    run_safe_refactor_skill,
)
from agent_system.subagents.safe_refactor_agent.transaction import (
    CheckpointIdentityError,
    OwnedRefactorWorkspace,
    StepSnapshot,
    WorkspaceBoundaryError,
    safe_rmtree,
)
from agent_system.subagents.safe_refactor_agent.verification import (
    check_refactor_test_integrity,
    is_refactor_test_file,
    is_test_config_file,
    run_baseline_verification,
    run_final_verification,
    run_step_verification,
)

from .session_store import connect_checkpoint_db, resolve_default_checkpoint_db_path

logger = logging.getLogger(__name__)

__all__ = [
    "SafeRefactorAgent",
    "run_safe_refactor",
    "resume_safe_refactor",
]

_CLEAN_FENCE_RE = re.compile(r"^```(?:json)?\s*(\{.*\})\s*```$", re.DOTALL | re.IGNORECASE)
_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)
_OFFLINE_PROVIDER_NAMES = frozenset({
    "fake",
    "offline",
    "none",
    "mock",
    "offline_safe_refactor",
})

_SESSION_LOCK = threading.RLock()
_ACTIVE_SESSIONS: dict[str, dict[str, Any]] = {}


def _scrub_text(raw: str) -> str:
    if not raw:
        return ""
    cleaned = _CANARY_RE.sub(REDACTED, redact_secrets(raw))
    return neutralize_skill_delimiters(cleaned, extra_tags=SAFE_REFACTOR_DATA_TAGS)


def _parse_strict_json(raw_text: str) -> dict[str, Any]:
    stripped = (raw_text or "").strip()
    if not stripped:
        raise ValueError("LLM returned empty output; expected a JSON object.")
    fenced = _CLEAN_FENCE_RE.fullmatch(stripped)
    if fenced:
        stripped = fenced.group(1).strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        raise ValueError("LLM output must be a single JSON object without surrounding prose.")
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON syntax ({exc.msg} at line {exc.lineno}, col {exc.colno}).") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object, got {type(parsed).__name__}.")
    return parsed


def build_llm_client(llm: LLMClient | None = None) -> tuple[LLMClient, bool]:
    """Resolve `OfflineRefactorLLM` when `LLM_PROVIDER=fake`, else live `create_llm_client()`."""
    if llm is not None:
        provider = str(getattr(llm, "name", "") or "").lower()
        is_off = isinstance(llm, (FakeLLM, OfflineRefactorLLM)) or provider in _OFFLINE_PROVIDER_NAMES
        return llm, is_off
    configured = (config.LLM_PROVIDER or os.getenv("LLM_PROVIDER", "fake")).strip().lower()
    if configured in _OFFLINE_PROVIDER_NAMES:
        return OfflineRefactorLLM(), True
    return create_llm_client(provider=configured), False


def _get_session(thread_id: str) -> dict[str, Any]:
    with _SESSION_LOCK:
        if thread_id not in _ACTIVE_SESSIONS:
            raise KeyError(f"No active UC-10 session found for thread_id='{thread_id}'.")
        return _ACTIVE_SESSIONS[thread_id]


def _set_session(thread_id: str, session: dict[str, Any]) -> None:
    with _SESSION_LOCK:
        _ACTIVE_SESSIONS[thread_id] = session


def _pop_session(thread_id: str) -> dict[str, Any] | None:
    with _SESSION_LOCK:
        return _ACTIVE_SESSIONS.pop(thread_id, None)


def _invoke_step_proposer(
    proposer: Callable[..., Any],
    *,
    step: RefactorStepPlan,
    workspace: OwnedRefactorWorkspace,
    staging_root: Path,
    request: RefactorRequest,
) -> CandidateChange:
    """Invoke custom `step_proposer` hook cleanly and normalize to `CandidateChange`."""
    sig = inspect.signature(proposer)
    params = sig.parameters
    kwargs: dict[str, Any] = {}
    if "step" in params:
        kwargs["step"] = step
    if "workspace" in params:
        kwargs["workspace"] = workspace
    if "workspace_root" in params:
        kwargs["workspace_root"] = workspace.root
    if "staging_root" in params:
        kwargs["staging_root"] = staging_root
    if "request" in params:
        kwargs["request"] = request

    if kwargs:
        raw = proposer(**kwargs)
    else:
        positional_count = sum(
            1
            for p in params.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        )
        if positional_count >= 3:
            raw = proposer(step, workspace.root, staging_root)
        elif positional_count == 2:
            raw = proposer(step, staging_root)
        else:
            raw = proposer(step)

    if isinstance(raw, CandidateChange):
        return raw
    if isinstance(raw, dict):
        data = dict(raw)
        data.setdefault("step_id", step.step_id)
        data.setdefault("operation_kind", step.operation_kind)
        if data.get("unified_diff") and not data.get("diff_sha256"):
            data["diff_sha256"] = compute_diff_sha256(str(data["unified_diff"]))
        return CandidateChange.model_validate(data)
    if isinstance(raw, str):
        return CandidateChange(
            step_id=step.step_id,
            operation_kind=step.operation_kind,
            target_files=list(step.target_files),
            unified_diff=raw,
            diff_sha256=compute_diff_sha256(raw),
            rationale=step.rationale or step.objective,
        )
    raise TypeError(f"Unsupported step_proposer return type: {type(raw).__name__}")


def _read_repo_files_for_prompt(root: Path, rel_paths: list[str]) -> dict[str, str]:
    contents: dict[str, str] = {}
    for rel in rel_paths:
        target = (root / rel).resolve()
        try:
            target.relative_to(root.resolve())
        except ValueError:
            continue
        if target.is_file():
            try:
                contents[rel] = target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
    return contents


def _execute_approved_patch_via_tool(
    scoped_registry: SkillScopedRegistry,
    *,
    workspace_root: Path,
    diff_text: str,
    run_id: str,
    step_id: str,
    approver: str | None,
    issue_says_test_is_wrong: bool = False,
    explicitly_approved: bool = False,
) -> ApplyPatchOutput:
    """Apply patch through `SkillScopedRegistry` (`apply_patch`), handling policy-gated multi-file/rename diffs."""
    tool_input = ApplyPatchInput(
        repo_path=str(workspace_root),
        diff=diff_text,
        issue_says_test_is_wrong=issue_says_test_is_wrong,
    )
    action = scoped_registry.action("apply_patch", tool_input)
    decision = SecurityPolicy(workspace_root).classify(action)
    if not issue_says_test_is_wrong and decision.risk == RiskLevel.SAFE:
        return ExecutionService(workspace_root, scoped_registry).apply_patch(diff_text)

    if decision.risk == RiskLevel.PROHIBITED:
        return ApplyPatchOutput(success=False, error=decision.reason)
    if not explicitly_approved:
        return ApplyPatchOutput(
            success=False,
            error=f"SecurityPolicy requires explicit human approval before applying patch: {decision.reason}",
        )

    # For UC-10-authorized patches (>5 files, CI/dependency, deletions, or approved semantic-rename test updates),
    # execute through SkillScopedRegistry.build_tool_graph with the verified human approval.
    tool_graph = scoped_registry.build_tool_graph("apply_patch", checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": f"{run_id}:apply:{step_id}:{uuid4().hex[:6]}"}}
    state = tool_graph.invoke(
        {"action": action.model_dump(mode="json"), "run_id": f"{run_id}:tool:{step_id}", "approver": approver},
        cfg,
    )
    if state.get("__interrupt__"):
        req_id = state["__interrupt__"][0].value.get("request_id")
        state = tool_graph.invoke(
            Command(resume={"decision": "approve", "request_id": req_id, "approver": approver or "uc10-host"}),
            cfg,
        )
    res = state.get("result")
    return res if isinstance(res, ApplyPatchOutput) else ApplyPatchOutput.model_validate(res)


class SafeRefactorState(TypedDict, total=False):
    request: dict[str, Any]
    run_id: str
    thread_id: str
    started_mono: float
    audit_log_path: str
    workspace_root: str
    skill_name: str
    skill_version: str
    skill_prompt_block: str
    all_files: list[str]
    repo_docs: dict[str, str]
    baseline_sha: str
    known_checkpoints: list[str]
    initial_untracked: list[str]
    initial_links: list[str]
    checkpoint_db_path: str | None
    source_repo_identity: str
    baseline_tests: dict[str, Any]
    baseline_no_tests: bool
    baseline_api_paths: list[str]
    baseline_api_snapshot: dict[str, Any]
    baseline_reexports: dict[str, list[str]]
    plan: dict[str, Any]
    current_step_index: int
    current_pre_snapshot: dict[str, Any]
    current_pre_api_paths: list[str]
    current_pre_api_snapshot: dict[str, Any]
    current_pre_reexports: dict[str, list[str]]
    candidate: dict[str, Any]
    candidate_api_check: dict[str, Any]
    needs_approval: bool
    needs_reapproval: bool
    pending_approval: dict[str, Any] | None
    approvals: list[dict[str, Any]]
    consumed_request_ids: list[str]
    approval_authorized: bool
    authorized_diff: str
    authorized_diff_sha256: str
    authorized_request_id: str
    apply_ok: bool
    apply_error: str | None
    post_test_runs: list[dict[str, Any]]
    post_api_check: dict[str, Any] | None
    post_reference_check: dict[str, Any] | None
    post_tree_sha256: str
    step_records: list[dict[str, Any]]
    audit_event_ids: list[str]
    trace_steps: list[dict[str, Any]]
    llm_calls: int
    limitations: list[str]
    terminal_status: str | None
    terminal_reason: str | None
    report: dict[str, Any] | None


class SafeRefactorAgent:
    """LangGraph subagent executing UC-10 Safe Refactor with isolated checkpoints, AST API guard, and HITL."""

    def __init__(
        self,
        *,
        llm_client: LLMClient | None = None,
        step_proposer: Callable[..., Any] | None = None,
        skills_root: str | Path | None = None,
        registry: Any | None = None,
        audit_root: str | Path | None = None,
    ) -> None:
        self._explicit_llm = llm_client
        self._step_proposer = step_proposer
        self.skills_root = Path(skills_root) if skills_root is not None else None
        self._explicit_registry = registry or default_registry
        self._audit_root = audit_root
        self.node_call_counts: dict[str, int] = {
            "init_and_baseline": 0,
            "plan_steps": 0,
        }

    def _build_graph(
        self,
        *,
        checkpointer: BaseCheckpointSaver,
    ):
        from .nodes_init_plan import build_init_plan_nodes
        from .nodes_step_tx import build_step_tx_nodes

        init_nodes = build_init_plan_nodes(self)
        step_nodes = build_step_tx_nodes(self)
        init_and_baseline = init_nodes["init_and_baseline"]
        plan_steps = init_nodes["plan_steps"]
        prepare_step = step_nodes["prepare_step"]
        stage_candidate = step_nodes["stage_candidate"]
        apply_and_verify = step_nodes["apply_and_verify"]
        decide_or_rollback = step_nodes["decide_or_rollback"]
        finalize = step_nodes["finalize"]
        api_approval_node = step_nodes["api_approval_gate"]


        def _after_init(state: SafeRefactorState) -> str:
            return "finalize" if state.get("terminal_status") else "plan_steps"

        def _after_plan(state: SafeRefactorState) -> str:
            return "finalize" if state.get("terminal_status") else "prepare_step"

        def _after_prepare(state: SafeRefactorState) -> str:
            return "finalize" if state.get("terminal_status") else "stage_candidate"

        def _after_stage(state: SafeRefactorState) -> str:
            if state.get("terminal_status"):
                return "finalize"
            if state.get("needs_approval"):
                return "api_approval_gate"
            return "apply_and_verify"

        def _after_approval(state: SafeRefactorState) -> str:
            if state.get("needs_reapproval"):
                return "api_approval_gate"
            if state.get("approval_authorized"):
                return "apply_and_verify"
            return "finalize"

        def _after_decide(state: SafeRefactorState) -> str:
            if state.get("terminal_status"):
                return "finalize"
            plan = RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            if idx < len(plan.steps):
                return "prepare_step"
            return "finalize"

        graph = StateGraph(SafeRefactorState)
        graph.add_node("init_and_baseline", init_and_baseline)
        graph.add_node("plan_steps", plan_steps)
        graph.add_node("prepare_step", prepare_step)
        graph.add_node("stage_candidate", stage_candidate)
        graph.add_node("api_approval_gate", api_approval_node)
        graph.add_node("apply_and_verify", apply_and_verify)
        graph.add_node("decide_or_rollback", decide_or_rollback)
        graph.add_node("finalize", finalize)

        graph.add_edge(START, "init_and_baseline")
        graph.add_conditional_edges("init_and_baseline", _after_init, ["plan_steps", "finalize"])
        graph.add_conditional_edges("plan_steps", _after_plan, ["prepare_step", "finalize"])
        graph.add_conditional_edges("prepare_step", _after_prepare, ["stage_candidate", "finalize"])
        graph.add_conditional_edges(
            "stage_candidate",
            _after_stage,
            ["api_approval_gate", "apply_and_verify", "finalize"],
        )
        graph.add_conditional_edges(
            "api_approval_gate",
            _after_approval,
            ["api_approval_gate", "apply_and_verify", "finalize"],
        )
        graph.add_edge("apply_and_verify", "decide_or_rollback")
        graph.add_conditional_edges("decide_or_rollback", _after_decide, ["prepare_step", "finalize"])
        graph.add_edge("finalize", END)
        return graph.compile(checkpointer=checkpointer)

    def _build_paused_report(
        self,
        *,
        graph_state: dict[str, Any],
        interrupt_val: dict[str, Any],
        session: dict[str, Any],
        req: RefactorRequest,
    ) -> RefactorReport:
        binding = ApprovalBinding.model_validate(interrupt_val)
        trace: TraceRecorder = session["trace"]
        workspace: OwnedRefactorWorkspace | None = session.get("workspace")
        audit: AuditLogger | None = session.get("audit_logger")
        audit_event_ids: list[str] = []
        if audit is not None:
            try:
                audit_event_ids = [str(r["event_id"]) for r in audit.records()]
            except AuditLogError:
                pass
        started_mono = float(graph_state.get("started_mono") or time.monotonic())
        return RefactorReport(
            run_id=str(graph_state["run_id"]),
            thread_id=str(graph_state["thread_id"]),
            status="awaiting_approval",
            reason=binding.reason or "Public API change awaiting human approval.",
            source_repo_path=req.repo_path,
            owned_workspace_path=str(workspace.root) if workspace is not None else None,
            baseline_checkpoint_sha=workspace.baseline_sha if workspace is not None else None,
            baseline_tests=(
                TestRunRecord.model_validate(graph_state["baseline_tests"])
                if graph_state.get("baseline_tests")
                else None
            ),
            plan=RefactorPlan.model_validate(graph_state["plan"]) if graph_state.get("plan") else None,
            steps=[StepRecord.model_validate(s) for s in (graph_state.get("step_records") or [])],
            api_invariants=(
                APICheckResult.model_validate(graph_state["candidate_api_check"])
                if graph_state.get("candidate_api_check")
                else None
            ),
            pending_approval=binding,
            limitations=list(graph_state.get("limitations") or []),
            approvals=[ApprovalBinding.model_validate(a) for a in (graph_state.get("approvals") or [])],
            audit_log_path=str(audit.path) if audit is not None else graph_state.get("audit_log_path"),
            audit_event_ids=audit_event_ids,
            skill_name=graph_state.get("skill_name"),
            skill_version=graph_state.get("skill_version"),
            llm_calls=int(graph_state.get("llm_calls") or 0),
            trace=list(trace.steps),
            duration_ms=int((time.monotonic() - started_mono) * 1000),
        )

    def run(
        self,
        request: RefactorRequest | dict[str, Any],
        *,
        checkpointer: BaseCheckpointSaver | None = None,
    ) -> RefactorReport:
        req = request if isinstance(request, RefactorRequest) else RefactorRequest.model_validate(request)
        run_id = req.run_id or f"uc10-{uuid4().hex[:12]}"
        thread_id = req.thread_id or f"thread-{uuid4().hex[:12]}"
        trace = TraceRecorder(run_id=run_id)
        llm_client, _ = build_llm_client(self._explicit_llm)

        sqlite_conn: sqlite3.Connection | None = None
        owns_checkpointer = False
        if checkpointer is not None:
            active_cp = checkpointer
        else:
            db_path = resolve_default_checkpoint_db_path(req.checkpoint_db_path)
            req = req.model_copy(update={"checkpoint_db_path": str(db_path)})
            sqlite_conn = connect_checkpoint_db(db_path)
            active_cp = SqliteSaver(sqlite_conn)
            owns_checkpointer = True

        try:
            compiled = self._build_graph(checkpointer=active_cp)
            if owns_checkpointer:
                existing = compiled.get_state({"configurable": {"thread_id": thread_id}})
                if existing and existing.values:
                    raise ValueError("UC-10 thread_id already exists; resume it or choose a new thread_id for a new run.")
        except Exception:
            if sqlite_conn is not None:
                sqlite_conn.close()
            raise
        session: dict[str, Any] = {
            "agent": self,
            "request": req,
            "trace": trace,
            "llm_client": llm_client,
            "step_proposer": self._step_proposer,
            "checkpointer": active_cp,
            "compiled": compiled,
            "sqlite_conn": sqlite_conn,
            "owns_checkpointer": owns_checkpointer,
            "node_call_counts": {"init_and_baseline": 0, "plan_steps": 0},
        }
        _set_session(thread_id, session)

        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": max(40, req.max_steps * 8 + 16)}
        initial_state: SafeRefactorState = {
            "request": req.model_dump(mode="json"),
            "run_id": run_id,
            "thread_id": thread_id,
            "started_mono": time.monotonic(),
            "llm_calls": 0,
            "step_records": [],
            "approvals": [],
            "consumed_request_ids": [],
            "audit_event_ids": [],
            "limitations": [],
            "checkpoint_db_path": req.checkpoint_db_path,
            "source_repo_identity": hashlib.sha256(str(Path(req.repo_path).resolve()).encode("utf-8")).hexdigest(),
        }

        try:
            result_state = compiled.invoke(initial_state, cfg)
            if result_state.get("__interrupt__"):
                interrupt_val = result_state["__interrupt__"][0].value
                snapshot = compiled.get_state(cfg)
                snap_vals = snapshot.values if snapshot else result_state
                paused_report = self._build_paused_report(
                    graph_state=snap_vals,
                    interrupt_val=interrupt_val,
                    session=session,
                    req=req,
                )
                if owns_checkpointer and sqlite_conn is not None:
                    try:
                        sqlite_conn.close()
                    except Exception:
                        pass
                    session["sqlite_conn"] = None
                    session["checkpoint_db_path"] = str(Path(req.checkpoint_db_path).expanduser().resolve()) if req.checkpoint_db_path else None
                return paused_report

            report_dict = result_state.get("report")
            report = RefactorReport.model_validate(report_dict)
            self._cleanup_session(thread_id)
            return report
        except Exception:
            self._cleanup_session(thread_id, force_workspace=not req.keep_workspace)
            raise

    def _rehydrate_session(
        self,
        *,
        thread_id: str,
        graph_state: dict[str, Any],
        checkpointer: BaseCheckpointSaver,
        compiled: Any,
        sqlite_conn: sqlite3.Connection | None,
        owns_checkpointer: bool,
        checkpoint_db_path: str | None = None,
        llm_client: LLMClient | None = None,
    ) -> dict[str, Any]:
        req = RefactorRequest.model_validate(graph_state["request"])
        run_id = str(graph_state["run_id"])
        trace = TraceRecorder(run_id=run_id)
        if graph_state.get("trace_steps"):
            trace.steps = list(graph_state["trace_steps"])

        ws_root = graph_state.get("workspace_root")
        baseline_sha = str(graph_state.get("baseline_sha") or "")
        if not ws_root or not baseline_sha:
            raise KeyError(f"Checkpoint for thread_id='{thread_id}' has no reattachable workspace.")

        workspace = OwnedRefactorWorkspace.reattach(
            ws_root,
            baseline_sha=baseline_sha,
            known_checkpoints=list(graph_state.get("known_checkpoints") or []),
            initial_untracked=list(graph_state.get("initial_untracked") or []),
            initial_links=list(graph_state.get("initial_links") or []),
            source_repo=req.repo_path,
        )
        source_identity = hashlib.sha256(str(Path(req.repo_path).resolve()).encode("utf-8")).hexdigest()
        if graph_state.get("source_repo_identity", source_identity) != source_identity:
            raise WorkspaceBoundaryError("Checkpoint source repository identity mismatch.")
        pending = graph_state.get("pending_approval")
        if pending:
            binding = ApprovalBinding.model_validate(pending)
            _, _, tree_sha = workspace.snapshot_inventory()
            head_sha = workspace._git(["rev-parse", "HEAD"]).strip()
            if tree_sha != binding.source_tree_sha256 or head_sha != binding.checkpoint_sha:
                raise WorkspaceBoundaryError("Paused workspace changed after approval was requested.")
        audit_path = validate_audit_path(str(graph_state["audit_log_path"]))
        audit_logger = AuditLogger(audit_path)
        hitl_gate = HITLGate(SecurityPolicy(workspace.root), audit_logger)

        base_reg = self._explicit_registry.for_workspace(workspace.root, run_id=run_id)
        if self._explicit_registry is default_registry and hasattr(base_reg, "audit_logger"):
            base_reg.audit_logger = audit_logger
        tracing_reg = TracingRegistry(base_reg, trace)
        loaded_skill, scoped_reg, _ = load_safe_refactor_skill(
            tracing_reg,
            skills_root=self.skills_root,
        )
        resolved_llm, _ = build_llm_client(llm_client or self._explicit_llm)
        return {
            "agent": self,
            "request": req,
            "trace": trace,
            "llm_client": resolved_llm,
            "step_proposer": self._step_proposer,
            "checkpointer": checkpointer,
            "compiled": compiled,
            "sqlite_conn": sqlite_conn,
            "owns_checkpointer": owns_checkpointer,
            "checkpoint_db_path": checkpoint_db_path or req.checkpoint_db_path,
            "workspace": workspace,
            "audit_logger": audit_logger,
            "hitl_gate": hitl_gate,
            "base_registry": base_reg,
            "tracing_registry": tracing_reg,
            "scoped_registry": scoped_reg,
            "loaded_skill": loaded_skill,
            "node_call_counts": {"init_and_baseline": 0, "plan_steps": 0},
        }

    def resume(
        self,
        thread_id: str,
        resume_decision: ApprovalResumeRequest | dict[str, Any],
        *,
        checkpointer: BaseCheckpointSaver | None = None,
        checkpoint_db_path: str | Path | None = None,
        llm_client: LLMClient | None = None,
    ) -> RefactorReport:
        with _SESSION_LOCK:
            existing = _ACTIVE_SESSIONS.get(thread_id)

        cfg = {"configurable": {"thread_id": thread_id}}
        sqlite_conn: sqlite3.Connection | None = None
        owns_checkpointer = False

        if existing is not None:
            session = existing
            req: RefactorRequest = session["request"]
            if llm_client is not None:
                resolved_llm, _ = build_llm_client(llm_client)
                session["llm_client"] = resolved_llm
            compiled = session["compiled"]
            if checkpointer is not None and checkpointer is not session["checkpointer"]:
                compiled = self._build_graph(checkpointer=checkpointer)
                session["checkpointer"] = checkpointer
                session["compiled"] = compiled
            elif session.get("sqlite_conn") is None and (
                checkpoint_db_path is not None or session.get("checkpoint_db_path")
            ):
                raw_db = checkpoint_db_path or session.get("checkpoint_db_path")
                db_path = resolve_default_checkpoint_db_path(str(raw_db))
                sqlite_conn = connect_checkpoint_db(db_path)
                try:
                    active_cp = SqliteSaver(sqlite_conn)
                    compiled = self._build_graph(checkpointer=active_cp)
                except Exception:
                    sqlite_conn.close()
                    raise
                session["checkpointer"] = active_cp
                session["compiled"] = compiled
                session["sqlite_conn"] = sqlite_conn
                session["owns_checkpointer"] = True
        else:
            if checkpointer is not None:
                active_cp = checkpointer
                resolved_db: str | None = str(checkpoint_db_path) if checkpoint_db_path else None
            else:
                db_path = resolve_default_checkpoint_db_path(checkpoint_db_path)
                if not db_path.exists():
                    raise KeyError(f"Checkpoint DB does not exist for thread_id='{thread_id}': {db_path}")
                sqlite_conn = connect_checkpoint_db(db_path)
                active_cp = SqliteSaver(sqlite_conn)
                owns_checkpointer = True
                resolved_db = str(db_path)

            try:
                compiled = self._build_graph(checkpointer=active_cp)
                snapshot = compiled.get_state(cfg)
            except Exception:
                if sqlite_conn is not None:
                    sqlite_conn.close()
                raise
            if not snapshot or not snapshot.values or not snapshot.values.get("request") or not snapshot.next:
                if owns_checkpointer and sqlite_conn is not None:
                    sqlite_conn.close()
                raise KeyError(f"No paused UC-10 checkpoint found for thread_id='{thread_id}'.")

            try:
                session = self._rehydrate_session(
                    thread_id=thread_id,
                    graph_state=dict(snapshot.values),
                    checkpointer=active_cp,
                    compiled=compiled,
                    sqlite_conn=sqlite_conn,
                    owns_checkpointer=owns_checkpointer,
                    checkpoint_db_path=resolved_db,
                    llm_client=llm_client,
                )
            except (WorkspaceBoundaryError, CheckpointIdentityError, OSError, ValueError, RuntimeError) as exc:
                if sqlite_conn is not None:
                    sqlite_conn.close()
                values = dict(snapshot.values)
                return RefactorReport(
                    run_id=str(values["run_id"]), thread_id=thread_id,
                    source_repo_path=str(values["request"]["repo_path"]),
                    owned_workspace_path=values.get("workspace_root"),
                    status="blocked", reason=f"Cannot safely restore paused workspace: {_scrub_text(str(exc))}",
                    limitations=list(values.get("limitations") or []),
                )
            except Exception:
                if sqlite_conn is not None:
                    sqlite_conn.close()
                raise
            _set_session(thread_id, session)
            req = session["request"]

        try:
            snapshot = compiled.get_state(cfg)
            if not snapshot or not snapshot.values or not snapshot.next:
                raise KeyError(f"No pending UC-10 approval for thread_id='{thread_id}'.")
        except Exception:
            self._cleanup_session(thread_id)
            raise

        try:
            payload = (
                resume_decision.model_dump(mode="json")
                if isinstance(resume_decision, ApprovalResumeRequest)
                else dict(resume_decision)
            )
            cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": max(40, req.max_steps * 8 + 16)}
            result_state = compiled.invoke(Command(resume=payload), cfg)
            if result_state.get("__interrupt__"):
                interrupt_val = result_state["__interrupt__"][0].value
                snapshot = compiled.get_state(cfg)
                snap_vals = snapshot.values if snapshot else result_state
                paused_report = self._build_paused_report(
                    graph_state=snap_vals,
                    interrupt_val=interrupt_val,
                    session=session,
                    req=req,
                )
                if session.get("owns_checkpointer") and session.get("sqlite_conn") is not None:
                    try:
                        session["sqlite_conn"].close()
                    except Exception:
                        pass
                    session["sqlite_conn"] = None
                return paused_report

            report_dict = result_state.get("report")
            report = RefactorReport.model_validate(report_dict)
            self._cleanup_session(thread_id)
            return report
        except Exception:
            self._cleanup_session(thread_id, force_workspace=not req.keep_workspace)
            raise

    @staticmethod
    def _cleanup_session(
        thread_id: str,
        *,
        force_workspace: bool = False,
    ) -> None:
        session = _pop_session(thread_id)
        if not session:
            return
        if force_workspace and session.get("workspace") is not None:
            try:
                session["workspace"].cleanup()
            except Exception:
                pass
        conn = session.get("sqlite_conn")
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def run_safe_refactor(
    request: RefactorRequest | dict[str, Any],
    *,
    llm_client: LLMClient | None = None,
    step_proposer: Callable[..., Any] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    skills_root: str | Path | None = None,
    audit_root: str | Path | None = None,
) -> RefactorReport:
    """Convenience entrypoint for running UC-10 Safe Refactor."""
    agent = SafeRefactorAgent(
        llm_client=llm_client,
        step_proposer=step_proposer,
        skills_root=skills_root,
        audit_root=audit_root,
    )
    return agent.run(request, checkpointer=checkpointer)


def resume_safe_refactor(
    thread_id: str,
    resume_decision: ApprovalResumeRequest | dict[str, Any],
    *,
    checkpointer: BaseCheckpointSaver | None = None,
    checkpoint_db_path: str | Path | None = None,
    llm_client: LLMClient | None = None,
) -> RefactorReport:
    """Resume a paused UC-10 Safe Refactor run on `thread_id` (supports cross-process SQLite resume)."""
    with _SESSION_LOCK:
        session = _ACTIVE_SESSIONS.get(thread_id)
    if session is not None:
        agent: SafeRefactorAgent = session["agent"]
    else:
        agent = SafeRefactorAgent(llm_client=llm_client)
    return agent.resume(
        thread_id,
        resume_decision,
        checkpointer=checkpointer,
        checkpoint_db_path=checkpoint_db_path,
        llm_client=llm_client,
    )
