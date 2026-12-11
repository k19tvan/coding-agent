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
        api_approval_node = make_api_approval_node(_get_session)

        def init_and_baseline(state: SafeRefactorState) -> dict[str, Any]:
            t0 = time.perf_counter()
            thread_id = str(state["thread_id"])
            run_id = str(state["run_id"])
            session = _get_session(thread_id)
            trace: TraceRecorder = session["trace"]
            session["node_call_counts"]["init_and_baseline"] += 1
            self.node_call_counts["init_and_baseline"] += 1

            try:
                req = RefactorRequest.model_validate(state["request"])
            except ValidationError as exc:
                msg = _scrub_text(f"Invalid RefactorRequest: {exc}")
                trace.add("init_and_baseline", status="failed", error=msg, duration_ms=ms_since(t0))
                return {"terminal_status": "failed", "terminal_reason": msg}

            # 1. Validate audit log path (no traversal / symlink / junction)
            try:
                if req.audit_log_path:
                    audit_path = validate_audit_path(req.audit_log_path)
                else:
                    audit_path = resolve_default_audit_path(audit_root=self._audit_root)
                audit_logger = AuditLogger(audit_path)
            except (AuditLogError, OSError) as exc:
                msg = _scrub_text(f"Audit log validation failed: {exc}")
                trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=ms_since(t0))
                return {"terminal_status": "blocked", "terminal_reason": msg}

            # 2. Create isolated OwnedRefactorWorkspace
            try:
                workspace = OwnedRefactorWorkspace.create(req.repo_path)
            except (WorkspaceBoundaryError, CheckpointIdentityError, OSError) as exc:
                msg = _scrub_text(f"Workspace isolation failed: {exc}")
                trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=ms_since(t0))
                return {
                    "audit_log_path": str(audit_logger.path),
                    "terminal_status": "blocked",
                    "terminal_reason": msg,
                }

            session["workspace"] = workspace
            session["audit_logger"] = audit_logger
            session["hitl_gate"] = HITLGate(SecurityPolicy(workspace.root), audit_logger)

            # 3. Bind ToolRegistry.for_workspace + TracingRegistry
            base_reg = self._explicit_registry.for_workspace(workspace.root, run_id=run_id)
            if self._explicit_registry is default_registry and hasattr(base_reg, "audit_logger"):
                base_reg.audit_logger = audit_logger
            tracing_reg = TracingRegistry(base_reg, trace)
            session["base_registry"] = base_reg
            session["tracing_registry"] = tracing_reg

            # 4. Load & validate `safe-refactor` skill via SkillLoader + SkillScopedRegistry
            try:
                skill_out, scoped_reg, loaded_skill = run_safe_refactor_skill(
                    SafeRefactorSkillInput(
                        repo_path=str(workspace.root),
                        goal=req.goal,
                        scope_paths=list(req.scope_paths),
                        target_symbol=req.target_symbol,
                    ),
                    tracing_reg,
                    trace=trace,
                    skills_root=self.skills_root,
                    emit_end=False,
                )
            except GraphBubbleUp:
                raise
            except (SkillError, Exception) as exc:
                msg = _scrub_text(f"Skill load/execution failed: {exc}")
                trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=ms_since(t0))
                return {
                    "audit_log_path": str(audit_logger.path),
                    "workspace_root": str(workspace.root),
                    "baseline_sha": workspace.baseline_sha,
                    "terminal_status": "blocked",
                    "terminal_reason": msg,
                }

            session["scoped_registry"] = scoped_reg
            session["loaded_skill"] = loaded_skill

            # 5. Run baseline verification before any mutation
            baseline_rec = run_baseline_verification(
                scoped_reg,
                workspace.root,
                timeout=req.test_timeout_seconds,
            )
            api_paths = discover_api_surface_paths(workspace.root, req.scope_paths or None)
            baseline_api_snap = snapshot_workspace_api(workspace.root, api_paths, scope_paths=req.scope_paths or None)
            baseline_reexports = extract_package_reexports(workspace.root, api_paths)

            if not baseline_rec.success and baseline_rec.status != "no_tests":
                term_status: RefactorStatus = "blocked" if baseline_rec.status == "blocked" else "failed"
                reason = (
                    f"Baseline verification {baseline_rec.status}: "
                    f"{baseline_rec.error or 'existing tests do not pass at baseline'}."
                )
                trace.add(
                    "init_and_baseline",
                    status=term_status,
                    baseline_sha=workspace.baseline_sha,
                    baseline_test_status=baseline_rec.status,
                    duration_ms=ms_since(t0),
                )
                return {
                    "audit_log_path": str(audit_logger.path),
                    "workspace_root": str(workspace.root),
                    "skill_name": skill_out.skill_name,
                    "skill_version": skill_out.skill_version,
                    "skill_prompt_block": skill_out.skill_prompt_block,
                    "all_files": list(skill_out.all_files),
                    "repo_docs": dict(skill_out.repo_docs),
                    "baseline_sha": workspace.baseline_sha,
                    "known_checkpoints": sorted(workspace.known_checkpoints),
                    "initial_untracked": sorted(workspace.initial_untracked),
                "initial_links": sorted(workspace._initial_links),
                    "baseline_tests": baseline_rec.model_dump(mode="json"),
                    "baseline_api_paths": api_paths,
                    "baseline_api_snapshot": baseline_api_snap.model_dump(mode="json"),
                    "baseline_reexports": baseline_reexports,
                    "trace_steps": list(trace.steps),
                    "terminal_status": term_status,
                    "terminal_reason": reason,
                }

            trace.add(
                "init_and_baseline",
                status="completed",
                baseline_sha=workspace.baseline_sha,
                baseline_passed=baseline_rec.passed,
                duration_ms=ms_since(t0),
            )
            return {
                "audit_log_path": str(audit_logger.path),
                "workspace_root": str(workspace.root),
                "skill_name": skill_out.skill_name,
                "skill_version": skill_out.skill_version,
                "skill_prompt_block": skill_out.skill_prompt_block,
                "all_files": list(skill_out.all_files),
                "repo_docs": dict(skill_out.repo_docs),
                "baseline_sha": workspace.baseline_sha,
                "known_checkpoints": sorted(workspace.known_checkpoints),
                "initial_untracked": sorted(workspace.initial_untracked),
                "initial_links": sorted(workspace._initial_links),
                "baseline_tests": baseline_rec.model_dump(mode="json"),
                "baseline_no_tests": baseline_rec.status == "no_tests",
                "limitations": [*(state.get("limitations") or []), *(
                    ["Baseline pytest collected 0 tests (exit code 5); refactoring is not verified by automated tests."]
                    if baseline_rec.status == "no_tests" else []
                )],
                "baseline_api_paths": api_paths,
                "baseline_api_snapshot": baseline_api_snap.model_dump(mode="json"),
                "baseline_reexports": baseline_reexports,
                "trace_steps": list(trace.steps),
            }

        def plan_steps(state: SafeRefactorState) -> dict[str, Any]:
            t0 = time.perf_counter()
            thread_id = str(state["thread_id"])
            session = _get_session(thread_id)
            trace: TraceRecorder = session["trace"]
            workspace: OwnedRefactorWorkspace = session["workspace"]
            llm_client: LLMClient = session["llm_client"]
            session["node_call_counts"]["plan_steps"] += 1
            self.node_call_counts["plan_steps"] += 1

            req = RefactorRequest.model_validate(state["request"])
            all_files = list(state.get("all_files") or [])
            py_files = [f for f in all_files if f.endswith(".py")]
            file_contents = _read_repo_files_for_prompt(workspace.root, py_files[:20])

            messages = build_plan_messages(
                goal=req.goal,
                scope_paths=req.scope_paths,
                target_symbol=req.target_symbol,
                new_symbol_name=req.new_symbol_name,
                allow_api_change=req.allow_api_change,
                strict_api_invariance=req.strict_api_invariance,
                max_steps=req.max_steps,
                all_files=all_files,
                file_contents=file_contents,
                repo_docs=state.get("repo_docs") or {},
                skill_prompt_block=str(state.get("skill_prompt_block") or ""),
            )
            schema = refactor_plan_json_schema()
            max_attempts = req.max_retries_per_step + 1
            llm_calls = int(state.get("llm_calls") or 0)

            plan: RefactorPlan | None = None
            last_errors: list[str] = []
            for attempt in range(1, max_attempts + 1):
                try:
                    resp = llm_client.complete(messages, response_schema=schema)
                    llm_calls += 1
                except GraphBubbleUp:
                    raise
                except LLMError as exc:
                    msg = _scrub_text(f"Planner LLM error: {exc}")
                    trace.add("plan_steps", status="failed", error=msg, duration_ms=ms_since(t0))
                    return {"llm_calls": llm_calls, "terminal_status": "failed", "terminal_reason": msg}

                try:
                    raw_obj = _parse_strict_json(resp.text)
                    candidate_plan = RefactorPlan.model_validate(raw_obj)
                    if len(candidate_plan.steps) > req.max_steps:
                        candidate_plan = RefactorPlan(
                            summary=candidate_plan.summary,
                            steps=candidate_plan.steps[: req.max_steps],
                            risks=candidate_plan.risks,
                        )
                    # Validate every target path is safe within workspace
                    policy = SecurityPolicy(workspace.root)
                    for st in candidate_plan.steps:
                        for tp in st.target_files:
                            if reason := policy.check_path(tp):
                                raise ValueError(f"Unsafe target path '{tp}' in plan: {reason}")
                    plan = candidate_plan
                    break
                except (ValidationError, ValueError) as exc:
                    last_errors = [str(exc)]
                    if attempt < max_attempts:
                        messages = [
                            *messages,
                            *build_retry_messages(
                                previous_output=resp.text,
                                errors=last_errors,
                                attempt=attempt,
                                max_attempts=max_attempts,
                                expected_kind="RefactorPlan",
                            ),
                        ]

            if plan is None:
                msg = _scrub_text(f"Planning failed validation: {'; '.join(last_errors)}")
                trace.add("plan_steps", status="failed", error=msg, duration_ms=ms_since(t0))
                return {"llm_calls": llm_calls, "terminal_status": "failed", "terminal_reason": msg}

            trace.add(
                "plan_steps",
                status="completed",
                step_count=len(plan.steps),
                step_ids=[s.step_id for s in plan.steps],
                duration_ms=ms_since(t0),
            )
            return {
                "plan": plan.model_dump(mode="json"),
                "current_step_index": 0,
                "step_records": [],
                "llm_calls": llm_calls,
                "trace_steps": list(trace.steps),
            }

        def prepare_step(state: SafeRefactorState) -> dict[str, Any]:
            thread_id = str(state["thread_id"])
            session = _get_session(thread_id)
            workspace: OwnedRefactorWorkspace = session["workspace"]
            trace: TraceRecorder = session["trace"]
            req = RefactorRequest.model_validate(state["request"])
            plan = RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            step = plan.steps[idx]

            elapsed = time.monotonic() - float(state.get("started_mono") or time.monotonic())
            if elapsed > req.total_timeout_seconds:
                return {
                    "terminal_status": "failed",
                    "terminal_reason": f"Total timeout ({req.total_timeout_seconds}s) exceeded before step '{step.step_id}'.",
                }

            pre_snap = workspace.create_checkpoint(
                step.step_id,
                f"UC-10 pre-step checkpoint {step.step_id}: {step.title}",
            )
            pre_api_paths = discover_api_surface_paths(workspace.root, req.scope_paths or None)
            pre_api_snap = snapshot_workspace_api(workspace.root, pre_api_paths, scope_paths=req.scope_paths or None)
            pre_reexports = extract_package_reexports(workspace.root, pre_api_paths)
            trace.add(
                "prepare_step",
                step_id=step.step_id,
                checkpoint_sha=pre_snap.checkpoint_sha,
                tree_sha256=pre_snap.tree_sha256,
            )
            return {
                "known_checkpoints": sorted(workspace.known_checkpoints),
                "current_pre_snapshot": {
                    "checkpoint_sha": pre_snap.checkpoint_sha,
                    "tree_sha256": pre_snap.tree_sha256,
                    "inventory": dict(pre_snap.inventory),
                    "dirs": sorted(pre_snap.dirs),
                    "initial_untracked": sorted(pre_snap.initial_untracked),
                },
                "current_pre_api_paths": pre_api_paths,
                "current_pre_api_snapshot": pre_api_snap.model_dump(mode="json"),
                "current_pre_reexports": pre_reexports,
                "trace_steps": list(trace.steps),
                "approval_authorized": False,
                "authorized_diff": "",
                "authorized_diff_sha256": "",
                "authorized_request_id": "",
                "pending_approval": None,
                "needs_approval": False,
                "needs_reapproval": False,
                "apply_ok": False,
                "apply_error": None,
                "post_test_runs": [],
                "post_api_check": None,
                "post_reference_check": None,
            }

        def stage_candidate(state: SafeRefactorState) -> dict[str, Any]:
            t0 = time.perf_counter()
            thread_id = str(state["thread_id"])
            run_id = str(state["run_id"])
            session = _get_session(thread_id)
            workspace: OwnedRefactorWorkspace = session["workspace"]
            trace: TraceRecorder = session["trace"]
            llm_client: LLMClient = session["llm_client"]
            step_proposer = session.get("step_proposer")

            req = RefactorRequest.model_validate(state["request"])
            plan = RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            step = plan.steps[idx]
            pre_snap_dict = state["current_pre_snapshot"]
            pre_snap = StepSnapshot(
                checkpoint_sha=str(pre_snap_dict["checkpoint_sha"]),
                tree_sha256=str(pre_snap_dict["tree_sha256"]),
                inventory=dict(pre_snap_dict["inventory"]),
                dirs=set(pre_snap_dict["dirs"]),
                initial_untracked=set(pre_snap_dict.get("initial_untracked") or ()),
            )
            step_records = list(state.get("step_records") or [])
            llm_calls = int(state.get("llm_calls") or 0)

            staging_root = workspace.create_staging_clone()
            try:
                candidate: CandidateChange | None = None
                staging_already_mutated = False

                if step_proposer is not None:
                    candidate = _invoke_step_proposer(
                        step_proposer,
                        step=step,
                        workspace=workspace,
                        staging_root=staging_root,
                        request=req,
                    )
                elif step.operation_kind == "semantic_rename":
                    old_sym = step.target_symbol or req.target_symbol or ""
                    new_sym = step.new_symbol_name or req.new_symbol_name or ""
                    try:
                        candidate = compute_semantic_rename_diff(
                            staging_root,
                            old_symbol=old_sym,
                            new_symbol=new_sym,
                            scope_paths=step.target_files or req.scope_paths or None,
                            step_id=step.step_id,
                        )
                        staging_already_mutated = True
                    except RenamePlanError as exc:
                        candidate = CandidateChange(
                            step_id=step.step_id,
                            operation_kind="semantic_rename",
                            rename_symbol=old_sym or None,
                            new_symbol_name=new_sym or None,
                            unsupported_reasons=[str(exc)],
                            rationale=f"Semantic rename failed validation: {exc}",
                        )
                else:
                    target_files = list(step.target_files) or [
                        f for f in (state.get("all_files") or []) if f.endswith(".py")
                    ][:5]
                    file_contents = _read_repo_files_for_prompt(staging_root, target_files)
                    messages = build_patch_messages(
                        step=step,
                        goal=req.goal,
                        allow_api_change=req.allow_api_change,
                        file_contents=file_contents,
                        skill_prompt_block=str(state.get("skill_prompt_block") or ""),
                    )
                    schema = candidate_patch_json_schema()
                    max_attempts = req.max_retries_per_step + 1
                    last_errors: list[str] = []

                    for attempt in range(1, max_attempts + 1):
                        try:
                            resp = llm_client.complete(messages, response_schema=schema)
                            llm_calls += 1
                        except GraphBubbleUp:
                            raise
                        except LLMError as exc:
                            msg = _scrub_text(f"Patch proposal LLM error: {exc}")
                            step_records.append(
                                StepRecord(
                                    step_id=step.step_id,
                                    title=step.title,
                                    operation_kind=step.operation_kind,
                                    checkpoint_sha=pre_snap.checkpoint_sha,
                                    pre_tree_sha256=pre_snap.tree_sha256,
                                    status="failed",
                                    error=msg,
                                ).model_dump(mode="json")
                            )
                            return {
                                "llm_calls": llm_calls,
                                "step_records": step_records,
                                "terminal_status": "failed",
                                "terminal_reason": msg,
                            }

                        try:
                            raw_obj = _parse_strict_json(resp.text)
                            patch_out = CandidatePatchOutput.model_validate(raw_obj)
                            # Test applying on a fresh check or staging_root
                            candidate = CandidateChange(
                                step_id=step.step_id,
                                operation_kind="patch",
                                target_files=list(patch_out.target_files or step.target_files),
                                unified_diff=patch_out.unified_diff,
                                diff_sha256=compute_diff_sha256(patch_out.unified_diff),
                                rationale=patch_out.rationale,
                                allow_rename_test_updates=patch_out.allow_rename_test_updates,
                            )
                            break
                        except (ValidationError, ValueError) as exc:
                            last_errors = [str(exc)]
                            if attempt < max_attempts:
                                messages = [
                                    *messages,
                                    *build_retry_messages(
                                        previous_output=resp.text,
                                        errors=last_errors,
                                        attempt=attempt,
                                        max_attempts=max_attempts,
                                        expected_kind="CandidatePatchOutput",
                                    ),
                                ]

                    if candidate is None:
                        msg = _scrub_text(f"Candidate patch synthesis failed: {'; '.join(last_errors)}")
                        step_records.append(
                            StepRecord(
                                step_id=step.step_id,
                                title=step.title,
                                operation_kind=step.operation_kind,
                                checkpoint_sha=pre_snap.checkpoint_sha,
                                pre_tree_sha256=pre_snap.tree_sha256,
                                status="failed",
                                error=msg,
                            ).model_dump(mode="json")
                        )
                        return {
                            "llm_calls": llm_calls,
                            "step_records": step_records,
                            "terminal_status": "failed",
                            "terminal_reason": msg,
                        }

                assert candidate is not None
                if candidate.unsupported_reasons or not candidate.unified_diff.strip():
                    reason = "; ".join(candidate.unsupported_reasons) or "Empty candidate diff."
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            status="blocked",
                            error=reason,
                        ).model_dump(mode="json")
                    )
                    trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=reason)
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "blocked",
                        "terminal_reason": reason,
                    }

                # Ensure candidate.target_files populated from diff if missing
                from unidiff import PatchSet
                from unidiff.errors import UnidiffParseError

                try:
                    patch_set = PatchSet(candidate.unified_diff)
                except UnidiffParseError as exc:
                    reason = f"Invalid unified diff in candidate: {exc}"
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            status="failed",
                            error=reason,
                        ).model_dump(mode="json")
                    )
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "failed",
                        "terminal_reason": reason,
                    }

                diff_paths = sorted(
                    {
                        (pf.path[2:] if pf.path.startswith(("a/", "b/")) else pf.path).replace("\\", "/")
                        for pf in patch_set
                    }
                )
                if diff_paths:
                    candidate.target_files = diff_paths
                if not candidate.diff_sha256:
                    candidate.diff_sha256 = compute_diff_sha256(candidate.unified_diff)

                # Enforce RefactorRequest.scope_paths on patch operations
                if step.operation_kind == "patch" and req.scope_paths:
                    out_of_scope = [
                        p
                        for p in candidate.target_files
                        if not any(p == s or p.startswith(s.rstrip("/") + "/") for s in req.scope_paths)
                    ]
                    if out_of_scope:
                        scope_reason = (
                            f"Candidate patch modifies file(s) outside RefactorRequest.scope_paths: {out_of_scope}"
                        )
                        step_records.append(
                            StepRecord(
                                step_id=step.step_id,
                                title=step.title,
                                operation_kind=step.operation_kind,
                                checkpoint_sha=pre_snap.checkpoint_sha,
                                pre_tree_sha256=pre_snap.tree_sha256,
                                diff_sha256=candidate.diff_sha256,
                                unified_diff=candidate.unified_diff,
                                status="blocked",
                                error=scope_reason,
                            ).model_dump(mode="json")
                        )
                        trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=scope_reason)
                        return {
                            "llm_calls": llm_calls,
                            "step_records": step_records,
                            "trace_steps": list(trace.steps),
                            "terminal_status": "blocked",
                            "terminal_reason": scope_reason,
                        }

                # SecurityPolicy check on candidate diff
                policy = SecurityPolicy(workspace.root)
                pol_dec = policy.classify(
                    Action(
                        action_type="apply_patch",
                        tool_name="apply_patch",
                        payload={"diff": candidate.unified_diff, "paths": candidate.target_files},
                    )
                )
                if pol_dec.risk == RiskLevel.PROHIBITED:
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            status="blocked",
                            error=pol_dec.reason,
                        ).model_dump(mode="json")
                    )
                    trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=pol_dec.reason)
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "blocked",
                        "terminal_reason": pol_dec.reason,
                    }

                # Test-integrity check
                allow_rename_pair = (
                    (candidate.rename_symbol, candidate.new_symbol_name)
                    if (
                        candidate.operation_kind == "semantic_rename"
                        and candidate.allow_rename_test_updates
                        and candidate.rename_symbol
                        and candidate.new_symbol_name
                    )
                    else None
                )
                if test_err := check_refactor_test_integrity(
                    candidate.unified_diff,
                    allow_rename=allow_rename_pair,
                ):
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            status="blocked",
                            error=test_err,
                        ).model_dump(mode="json")
                    )
                    trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=test_err)
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "blocked",
                        "terminal_reason": test_err,
                    }

                # Apply candidate inside staging clone (if not already mutated by compute_semantic_rename_diff)
                if not staging_already_mutated:
                    stage_apply = apply_patch_fn(
                        ApplyPatchInput(
                            repo_path=str(staging_root),
                            diff=candidate.unified_diff,
                            issue_says_test_is_wrong=bool(allow_rename_pair is not None),
                        )
                    )
                    if not stage_apply.success:
                        err_msg = stage_apply.error or "Candidate diff failed to apply in staging."
                        step_records.append(
                            StepRecord(
                                step_id=step.step_id,
                                title=step.title,
                                operation_kind=step.operation_kind,
                                checkpoint_sha=pre_snap.checkpoint_sha,
                                pre_tree_sha256=pre_snap.tree_sha256,
                                diff_sha256=candidate.diff_sha256,
                                unified_diff=candidate.unified_diff,
                                status="failed",
                                error=err_msg,
                            ).model_dump(mode="json")
                        )
                        return {
                            "llm_calls": llm_calls,
                            "step_records": step_records,
                            "terminal_status": "failed",
                            "terminal_reason": err_msg,
                        }

                # Evaluate AST public API invariant between pre-step active workspace and staging clone
                pre_api_snap = PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
                post_stage_api_paths = discover_api_surface_paths(staging_root, req.scope_paths or None)
                snap_after = snapshot_workspace_api(staging_root, post_stage_api_paths, scope_paths=req.scope_paths or None)
                api_check = evaluate_api_invariant(
                    pre_api_snap,
                    snap_after,
                    reexports_before=state.get("current_pre_reexports") or {},
                    workspace_after=staging_root,
                    strict_no_new_public_symbols=req.strict_api_invariance,
                )

                truncation_notes = list(dict.fromkeys([*candidate.truncation_notes, *api_check.truncation_notes]))
                analysis_truncated = candidate.analysis_truncated or api_check.analysis_truncated
                if api_check.invariant_status == "unknown" and not api_check.analysis_truncated:
                    reason = (
                        f"Public API invariant status is unknown for step '{step.step_id}'; "
                        "failing closed without mutating workspace."
                    )
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            api_check=api_check,
                            status="inconclusive",
                            error=reason,
                        ).model_dump(mode="json")
                    )
                    trace.add(
                        "stage_candidate",
                        step_id=step.step_id,
                        status="inconclusive",
                        api_invariant="unknown",
                        duration_ms=ms_since(t0),
                    )
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "candidate": candidate.model_dump(mode="json"),
                        "candidate_api_check": api_check.model_dump(mode="json"),
                        "terminal_status": "inconclusive",
                        "terminal_reason": reason,
                    }

                if api_check.requires_approval and not req.allow_api_change and not analysis_truncated:
                    api_block_reason = (
                        f"Public API change detected while allow_api_change=False: {api_check.summary} "
                        "Failing closed without mutating workspace."
                    )
                    step_records.append(
                        StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            api_check=api_check,
                            status="blocked",
                            error=api_block_reason,
                        ).model_dump(mode="json")
                    )
                    trace.add(
                        "stage_candidate",
                        step_id=step.step_id,
                        status="blocked",
                        api_invariant=api_check.invariant_status,
                        reason=api_block_reason,
                        duration_ms=ms_since(t0),
                    )
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "candidate": candidate.model_dump(mode="json"),
                        "candidate_api_check": api_check.model_dump(mode="json"),
                        "needs_approval": False,
                        "pending_approval": None,
                        "approval_authorized": False,
                        "authorized_diff": "",
                        "authorized_diff_sha256": "",
                        "trace_steps": list(trace.steps),
                        "terminal_status": "blocked",
                        "terminal_reason": api_block_reason,
                    }

                touches_many = len(candidate.target_files) > 5
                touches_test = any(
                    is_refactor_test_file(p) or is_test_config_file(p)
                    for p in candidate.target_files
                )
                policy_requires_approval = pol_dec.risk == RiskLevel.REQUIRES_APPROVAL
                needs_approval = bool(
                    api_check.requires_approval
                    or touches_many
                    or touches_test
                    or policy_requires_approval
                    or analysis_truncated
                    or state.get("baseline_no_tests")
                )

                pending_dict: dict[str, Any] | None = None
                if needs_approval:
                    all_changes = [*api_check.breaking_changes, *api_check.non_breaking_changes]
                    gate_reasons: list[str] = list(truncation_notes)
                    if state.get("baseline_no_tests"):
                        gate_reasons.append("Baseline pytest collected 0 tests (exit code 5); explicit approval is required without automated test verification.")
                    if api_check.requires_approval:
                        gate_reasons.append(api_check.summary)
                    if policy_requires_approval:
                        gate_reasons.append(pol_dec.reason)
                    if touches_many:
                        gate_reasons.append(f"edits {len(candidate.target_files)} files (>5)")
                    if touches_test:
                        gate_reasons.append("touches test file(s)")
                    binding = build_approval_binding(
                        run_id=run_id,
                        thread_id=thread_id,
                        step_id=step.step_id,
                        paths=candidate.target_files,
                        unified_diff=candidate.unified_diff,
                        pre_snapshot=pre_snap,
                        workspace_root=workspace.root,
                        api_check=api_check,
                        api_before_summary=f"{len(pre_api_snap.modules)} module(s) before step",
                        api_after_summary=format_api_changes_summary(all_changes),
                        reason="; ".join(dict.fromkeys(gate_reasons)) or "Public API change requires approval.",
                    )
                    pending_dict = binding.model_dump(mode="json")

                trace.add(
                    "stage_candidate",
                    step_id=step.step_id,
                    status="staged",
                    needs_approval=needs_approval,
                    api_invariant=api_check.invariant_status,
                    target_files=list(candidate.target_files),
                    duration_ms=ms_since(t0),
                )
                return {
                    "llm_calls": llm_calls,
                    "candidate": candidate.model_dump(mode="json"),
                    "candidate_api_check": api_check.model_dump(mode="json"),
                    "limitations": list(dict.fromkeys([*(state.get("limitations") or []), *truncation_notes])),
                    "needs_approval": needs_approval,
                    "pending_approval": pending_dict,
                    "approval_authorized": not needs_approval,
                    "authorized_diff": "" if needs_approval else candidate.unified_diff,
                    "authorized_diff_sha256": "" if needs_approval else candidate.diff_sha256,
                    "trace_steps": list(trace.steps),
                }
            finally:
                safe_rmtree(staging_root.parent)

        def apply_and_verify(state: SafeRefactorState) -> dict[str, Any]:
            t0 = time.perf_counter()
            thread_id = str(state["thread_id"])
            run_id = str(state["run_id"])
            session = _get_session(thread_id)
            workspace: OwnedRefactorWorkspace = session["workspace"]
            scoped_reg: SkillScopedRegistry = session["scoped_registry"]
            trace: TraceRecorder = session["trace"]
            audit: AuditLogger = session["audit_logger"]

            req = RefactorRequest.model_validate(state["request"])
            plan = RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            step = plan.steps[idx]
            candidate = CandidateChange.model_validate(state["candidate"])

            diff_to_apply = str(state.get("authorized_diff") or "")
            expected_sha = str(state.get("authorized_diff_sha256") or "")
            if not diff_to_apply or compute_diff_sha256(diff_to_apply) != expected_sha:
                return {
                    "apply_ok": False,
                    "apply_error": "Authorized diff missing or hash mismatch; execution blocked.",
                }

            # Re-verify audit latch before active mutation
            if state.get("needs_approval") and not state.get("approval_authorized"):
                return {
                    "apply_ok": False,
                    "apply_error": "Step requires approval but was not authorized.",
                }
            if audit.has_rejection(run_id):
                return {
                    "apply_ok": False,
                    "apply_error": "Run is latched read-only after rejection.",
                }

            approver = None
            if state.get("pending_approval"):
                approver = state["pending_approval"].get("approver")
            allow_test_rename = bool(
                candidate.operation_kind == "semantic_rename"
                and candidate.allow_rename_test_updates
                and state.get("approval_authorized")
            )

            try:
                patch_out = _execute_approved_patch_via_tool(
                    scoped_reg,
                    workspace_root=workspace.root,
                    diff_text=diff_to_apply,
                    run_id=run_id,
                    step_id=step.step_id,
                    approver=approver,
                    issue_says_test_is_wrong=allow_test_rename,
                    explicitly_approved=bool(state.get("needs_approval") and state.get("approval_authorized")),
                )
            except GraphBubbleUp:
                raise
            except Exception as exc:
                return {
                    "apply_ok": False,
                    "apply_error": f"apply_patch raised {type(exc).__name__}: {exc}",
                }

            if not patch_out.success:
                return {
                    "apply_ok": False,
                    "apply_error": patch_out.error or "apply_patch returned success=False.",
                }

            _, _, post_tree_sha = workspace.snapshot_inventory()

            # Run step tests (selector then full suite)
            test_recs = run_step_verification(
                scoped_reg,
                workspace.root,
                selector=step.test_selector,
                timeout=req.test_timeout_seconds,
            )

            # Re-evaluate AST public API invariant after real mutation
            post_api_paths = discover_api_surface_paths(workspace.root, req.scope_paths or None)
            pre_api_snap = PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
            post_api_snap = snapshot_workspace_api(workspace.root, post_api_paths, scope_paths=req.scope_paths or None)
            post_api_check = evaluate_api_invariant(
                pre_api_snap,
                post_api_snap,
                reexports_before=state.get("current_pre_reexports") or {},
                workspace_after=workspace.root,
                strict_no_new_public_symbols=req.strict_api_invariance,
            )

            # If semantic rename, verify zero remaining old references via search_code + AST
            ref_check: ReferenceCheckReport | None = None
            if step.operation_kind == "semantic_rename":
                old_sym = candidate.rename_symbol or step.target_symbol or req.target_symbol
                new_sym = candidate.new_symbol_name or step.new_symbol_name or req.new_symbol_name
                if old_sym and new_sym:
                    ref_check = verify_old_references(
                        scoped_reg,
                        workspace.root,
                        old_symbol=old_sym,
                        new_symbol=new_sym,
                        scope_paths=step.target_files or req.scope_paths or None,
                    )

            trace.add(
                "apply_and_verify",
                step_id=step.step_id,
                apply_ok=True,
                test_results=[{"phase": r.phase, "status": r.status, "passed": r.passed, "failed": r.failed} for r in test_recs],
                api_invariant=post_api_check.invariant_status,
                zero_old_refs=(ref_check.zero_old_symbol_references if ref_check else None),
                duration_ms=ms_since(t0),
            )
            return {
                "apply_ok": True,
                "apply_error": None,
                "post_tree_sha256": post_tree_sha,
                "post_test_runs": [r.model_dump(mode="json") for r in test_recs],
                "post_api_check": post_api_check.model_dump(mode="json"),
                "post_reference_check": ref_check.model_dump(mode="json") if ref_check else None,
                "trace_steps": list(trace.steps),
            }

        def decide_or_rollback(state: SafeRefactorState) -> dict[str, Any]:
            thread_id = str(state["thread_id"])
            session = _get_session(thread_id)
            workspace: OwnedRefactorWorkspace = session["workspace"]
            scoped_reg: SkillScopedRegistry = session["scoped_registry"]
            trace: TraceRecorder = session["trace"]

            req = RefactorRequest.model_validate(state["request"])
            plan = RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            step = plan.steps[idx]
            candidate = CandidateChange.model_validate(state["candidate"])
            pre_snap_dict = state["current_pre_snapshot"]
            pre_snap = StepSnapshot(
                checkpoint_sha=str(pre_snap_dict["checkpoint_sha"]),
                tree_sha256=str(pre_snap_dict["tree_sha256"]),
                inventory=dict(pre_snap_dict["inventory"]),
                dirs=set(pre_snap_dict["dirs"]),
                initial_untracked=set(pre_snap_dict.get("initial_untracked") or ()),
            )
            pre_api_paths = list(state.get("current_pre_api_paths") or [])
            pre_api_snap = PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
            step_records = list(state.get("step_records") or [])

            apply_ok = bool(state.get("apply_ok"))
            test_runs = [TestRunRecord.model_validate(r) for r in (state.get("post_test_runs") or [])]
            post_api_check = (
                APICheckResult.model_validate(state["post_api_check"])
                if state.get("post_api_check")
                else None
            )
            ref_check = (
                ReferenceCheckReport.model_validate(state["post_reference_check"])
                if state.get("post_reference_check")
                else None
            )
            staged_api_check = (
                APICheckResult.model_validate(state["candidate_api_check"])
                if state.get("candidate_api_check")
                else None
            )
            approval_binding = (
                ApprovalBinding.model_validate(state["pending_approval"])
                if state.get("pending_approval")
                else None
            )

            failure_reasons: list[str] = []
            if not apply_ok:
                failure_reasons.append(str(state.get("apply_error") or "apply_patch failed"))
            approved_no_tests = bool(state.get("baseline_no_tests") and state.get("needs_approval") and state.get("approval_authorized"))
            failed_tests = [tr for tr in test_runs if not tr.success and not (approved_no_tests and tr.status == "no_tests")]
            if failed_tests:
                failure_reasons.append(
                    f"Verification tests {failed_tests[0].status} in phase '{failed_tests[0].phase}'"
                    + (f": {failed_tests[0].error}" if failed_tests[0].error else "")
                )
            if post_api_check is not None:
                approved_truncation = bool(state.get("approval_authorized") and state.get("needs_approval") and
                                           (candidate.analysis_truncated or (staged_api_check and staged_api_check.analysis_truncated)))
                if post_api_check.invariant_status == "unknown" and not (approved_truncation and post_api_check.analysis_truncated):
                    failure_reasons.append("Post-apply public API invariant is unknown.")
                elif post_api_check.requires_approval and (
                    (not req.allow_api_change and not approved_truncation) or not state.get("needs_approval")
                ):
                    failure_reasons.append("Unexpected public API change introduced during apply.")
                elif (
                    staged_api_check is not None
                    and post_api_check.invariant_status != staged_api_check.invariant_status
                ):
                    failure_reasons.append("Post-apply public API diff diverged from staged approval.")
            approved_bounded_search = bool(
                ref_check is not None and ref_check.truncated and state.get("needs_approval")
                and state.get("approval_authorized") and candidate.analysis_truncated
                and not ref_check.remaining_symbol_references
                and ref_check.unsupported_reasons
                and all("truncated at max_results=200" in reason for reason in ref_check.unsupported_reasons)
            )
            if ref_check is not None and not ref_check.zero_old_symbol_references and not approved_bounded_search:
                failure_reasons.append(
                    f"Remaining references to '{ref_check.old_symbol}': "
                    f"{len(ref_check.remaining_symbol_references)} reference(s)."
                )

            if failure_reasons:
                reason = "; ".join(failure_reasons)

                def _verify_api_restored() -> bool:
                    cur_paths = discover_api_surface_paths(workspace.root, req.scope_paths or None)
                    cur_snap = snapshot_workspace_api(workspace.root, cur_paths, scope_paths=req.scope_paths or None)
                    res = evaluate_api_invariant(
                        pre_api_snap,
                        cur_snap,
                        reexports_before=state.get("current_pre_reexports") or {},
                        workspace_after=workspace.root,
                        strict_no_new_public_symbols=req.strict_api_invariance,
                    )
                    return res.invariant_status == "preserved"

                def _verify_tests_restored() -> bool:
                    rb_tests = run_step_verification(
                        scoped_reg,
                        workspace.root,
                        selector=step.test_selector,
                        timeout=req.test_timeout_seconds,
                    )
                    return bool(rb_tests) and all(tr.success or (state.get("baseline_no_tests") and tr.status == "no_tests") for tr in rb_tests)

                rollback_rec: RollbackRecord = workspace.rollback_to_checkpoint(
                    pre_snap.checkpoint_sha,
                    pre_snap,
                    reason,
                    step_id=step.step_id,
                    verify_api_fn=_verify_api_restored,
                    verify_tests_fn=_verify_tests_restored,
                )

                trace.add(
                    "step_reverted",
                    step_id=rollback_rec.step_id,
                    checkpoint_sha=rollback_rec.checkpoint_sha,
                    before_tree_sha256=rollback_rec.before_tree_sha256,
                    after_tree_sha256=rollback_rec.after_tree_sha256,
                    reason=rollback_rec.reason,
                    inventory_verified=rollback_rec.inventory_verified,
                    api_verified=rollback_rec.api_verified,
                    tests_verified=rollback_rec.tests_verified,
                    recovery_status=rollback_rec.recovery_status,
                )
                step_records.append(
                    StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        post_tree_sha256=rollback_rec.after_tree_sha256,
                        diff_sha256=candidate.diff_sha256,
                        unified_diff=str(state.get("authorized_diff") or candidate.unified_diff),
                        api_check=post_api_check or staged_api_check,
                        reference_check=ref_check,
                        test_runs=test_runs,
                        approval=approval_binding,
                        rollback=rollback_rec,
                        status=rollback_rec.recovery_status,
                        error=reason,
                    ).model_dump(mode="json")
                )
                return {
                    "step_records": step_records,
                    "trace_steps": list(trace.steps),
                    "terminal_status": rollback_rec.recovery_status,
                    "terminal_reason": reason,
                }

            # Step succeeded and verified!
            step_records.append(
                StepRecord(
                    step_id=step.step_id,
                    title=step.title,
                    operation_kind=step.operation_kind,
                    checkpoint_sha=pre_snap.checkpoint_sha,
                    pre_tree_sha256=pre_snap.tree_sha256,
                    post_tree_sha256=str(state.get("post_tree_sha256") or ""),
                    diff_sha256=compute_diff_sha256(str(state.get("authorized_diff") or candidate.unified_diff)),
                    unified_diff=str(state.get("authorized_diff") or candidate.unified_diff),
                    api_check=post_api_check or staged_api_check,
                    reference_check=ref_check,
                    test_runs=test_runs,
                    approval=approval_binding,
                    status="applied" if approved_no_tests and any(tr.status == "no_tests" for tr in test_runs) else "verified",
                ).model_dump(mode="json")
            )
            return {
                "step_records": step_records,
                "current_step_index": idx + 1,
                "trace_steps": list(trace.steps),
            }

        def finalize(state: SafeRefactorState) -> dict[str, Any]:
            thread_id = str(state["thread_id"])
            run_id = str(state["run_id"])
            session = _get_session(thread_id)
            trace: TraceRecorder = session["trace"]
            workspace: OwnedRefactorWorkspace | None = session.get("workspace")
            scoped_reg: SkillScopedRegistry | None = session.get("scoped_registry")
            audit: AuditLogger | None = session.get("audit_logger")
            req = RefactorRequest.model_validate(state["request"])

            step_records = [StepRecord.model_validate(s) for s in (state.get("step_records") or [])]
            terminal_status = state.get("terminal_status")
            terminal_reason = state.get("terminal_reason")

            # If stopped from approval gate without a StepRecord yet, record rejected/blocked StepRecord
            if (
                terminal_status in {"rejected", "blocked", "inconclusive"}
                and state.get("pending_approval")
                and state.get("plan")
            ):
                plan = RefactorPlan.model_validate(state["plan"])
                idx = int(state.get("current_step_index") or 0)
                if idx < len(plan.steps):
                    step = plan.steps[idx]
                    if not any(sr.step_id == step.step_id for sr in step_records):
                        binding = ApprovalBinding.model_validate(state["pending_approval"])
                        pre_snap_dict = state.get("current_pre_snapshot") or {}
                        step_status = "rejected" if terminal_status == "rejected" else terminal_status
                        step_records.append(
                            StepRecord(
                                step_id=step.step_id,
                                title=step.title,
                                operation_kind=step.operation_kind,
                                checkpoint_sha=str(pre_snap_dict.get("checkpoint_sha") or ""),
                                pre_tree_sha256=str(pre_snap_dict.get("tree_sha256") or ""),
                                diff_sha256=binding.diff_sha256,
                                unified_diff=binding.unified_diff,
                                api_check=(
                                    APICheckResult.model_validate(state["candidate_api_check"])
                                    if state.get("candidate_api_check")
                                    else None
                                ),
                                approval=binding,
                                status=step_status,  # type: ignore[arg-type]
                                error=terminal_reason,
                            )
                        )

            final_diff = ""
            final_tests: TestRunRecord | None = None
            final_checkpoint_sha: str | None = None
            api_invariants: APICheckResult | None = None

            status: RefactorStatus
            reason: str
            if terminal_status:
                status = terminal_status  # type: ignore[assignment]
                reason = str(terminal_reason or f"Refactor terminated with status '{status}'.")
            else:
                if workspace is not None and scoped_reg is not None:
                    final_tests = run_final_verification(
                        scoped_reg,
                        workspace.root,
                        timeout=req.test_timeout_seconds,
                    )
                    approved_no_tests = bool(state.get("baseline_no_tests") and final_tests.status == "no_tests"
                                             and any(a.get("decision") == "approve" for a in (state.get("approvals") or [])))
                    if final_tests.success or approved_no_tests:
                        final_snap = workspace.create_checkpoint("final", "UC-10 final reviewer-approved checkpoint" if approved_no_tests else "UC-10 final verified checkpoint")
                        final_checkpoint_sha = final_snap.checkpoint_sha
                        status = "completed"
                        reason = (
                            f"Applied {len(step_records)} refactor step(s) with reviewer approval without automated test verification (no tests collected: pytest exit code 5)."
                            if approved_no_tests else
                            f"Completed {len(step_records)} verified refactor step(s); final test suite passed ({final_tests.passed} passed)."
                        )
                    else:
                        status = "failed"
                        reason = f"Final verification failed: {final_tests.error or final_tests.status}."
                else:
                    status = "failed"
                    reason = "Workspace not initialized."

            if workspace is not None:
                try:
                    final_diff = workspace.diff_from_baseline()
                except Exception as exc:
                    logger.warning("diff_from_baseline failed: %s", exc)

                if state.get("baseline_api_snapshot"):
                    cur_api_paths = discover_api_surface_paths(workspace.root, req.scope_paths or None)
                    base_snap = PublicAPISnapshot.model_validate(state["baseline_api_snapshot"])
                    cur_snap = snapshot_workspace_api(workspace.root, cur_api_paths, scope_paths=req.scope_paths or None)
                    api_invariants = evaluate_api_invariant(
                        base_snap,
                        cur_snap,
                        reexports_before=state.get("baseline_reexports") or {},
                        workspace_after=workspace.root,
                        strict_no_new_public_symbols=req.strict_api_invariance,
                    )

            skill_name = str(state.get("skill_name") or SKILL_NAME)
            skill_version = str(state.get("skill_version") or "unverified")
            if state.get("skill_name"):
                emit_skill_end(
                    trace,
                    skill_name=skill_name,
                    skill_version=skill_version,
                    status="completed" if status == "completed" else status,
                    success=(status == "completed"),
                )

            ref_reports = [sr.reference_check for sr in step_records if sr.reference_check is not None]
            approvals = [ApprovalBinding.model_validate(a) for a in (state.get("approvals") or [])]
            audit_event_ids = list(dict.fromkeys(state.get("audit_event_ids") or []))
            if audit is not None:
                try:
                    audit_event_ids = [str(r["event_id"]) for r in audit.records()]
                except AuditLogError:
                    pass

            owned_ws_path = str(workspace.root) if workspace is not None else None
            baseline_sha = workspace.baseline_sha if workspace is not None else state.get("baseline_sha")
            started_mono = float(state.get("started_mono") or time.monotonic())
            duration_ms = int((time.monotonic() - started_mono) * 1000)

            report = RefactorReport(
                run_id=run_id,
                thread_id=thread_id,
                status=status,
                reason=reason,
                source_repo_path=req.repo_path,
                owned_workspace_path=owned_ws_path if req.keep_workspace else None,
                baseline_checkpoint_sha=baseline_sha,
                final_checkpoint_sha=final_checkpoint_sha,
                baseline_tests=(
                    TestRunRecord.model_validate(state["baseline_tests"])
                    if state.get("baseline_tests")
                    else None
                ),
                final_tests=final_tests,
                plan=RefactorPlan.model_validate(state["plan"]) if state.get("plan") else None,
                steps=step_records,
                api_invariants=api_invariants,
                remaining_references=ref_reports,
                pending_approval=None,
                approvals=approvals,
                audit_log_path=str(audit.path) if audit is not None else state.get("audit_log_path"),
                audit_event_ids=audit_event_ids,
                final_diff=final_diff,
                skill_name=skill_name if state.get("skill_name") else None,
                skill_version=skill_version if state.get("skill_version") else None,
                llm_calls=int(state.get("llm_calls") or 0),
                trace=list(trace.steps),
                limitations=list(state.get("limitations") or []),
                duration_ms=duration_ms,
            )

            if workspace is not None and not req.keep_workspace:
                workspace.cleanup()
            return {"report": report.model_dump(mode="json")}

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
