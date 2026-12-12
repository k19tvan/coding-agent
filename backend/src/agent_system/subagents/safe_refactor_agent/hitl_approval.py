"""Cryptographically bound HITL `api_change` approval gate for UC-10 Safe Refactor."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from langgraph.types import interrupt
from pydantic import ValidationError
from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ApplyPatchInput
from agent_system.core.security.audit_logger import AuditLogError, AuditLogger, validate_audit_path
from agent_system.core.security.fingerprint import compute_action_fingerprint
from agent_system.core.security.hitl_gate import HITLGate
from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch
from agent_system.subagents.safe_refactor_agent.api_guard import (
    discover_api_surface_paths,
    evaluate_api_invariant,
    snapshot_workspace_api,
)
from agent_system.subagents.safe_refactor_agent.contracts import (
    APIChangeSummary,
    APICheckResult,
    ApprovalBinding,
    ApprovalResumeRequest,
)
from agent_system.subagents.safe_refactor_agent.transaction import (
    OwnedRefactorWorkspace,
    StepSnapshot,
    safe_rmtree,
)
from agent_system.subagents.safe_refactor_agent.verification import check_refactor_test_integrity


DEFAULT_UC10_AUDIT_SUBDIR = "se373-uc10-audit"


def resolve_default_audit_path(*, audit_root: str | Path | None = None) -> Path:
    """Resolve a host-controlled default audit log path that survives workspace cleanup."""
    if audit_root is not None:
        raw_root: str | Path = audit_root
    else:
        env_root = os.getenv("UC10_AUDIT_ROOT")
        if env_root is not None and env_root.strip():
            raw_root = env_root
        else:
            raw_root = Path(tempfile.gettempdir()) / DEFAULT_UC10_AUDIT_SUBDIR

    raw_str = str(raw_root)
    if not raw_str.strip() or "\x00" in raw_str:
        raise AuditLogError("Audit root path is empty or contains null bytes")
    if ".." in raw_str.replace("\\", "/").split("/"):
        raise AuditLogError("Audit root path must not contain traversal segments ('..')")

    validated_root = validate_audit_path(raw_str)
    if validated_root.exists() and not validated_root.is_dir():
        raise AuditLogError(f"Audit root path must be a directory: {validated_root}")
    validated_root.mkdir(parents=True, exist_ok=True)
    resolved_root = validate_audit_path(validated_root)
    if not resolved_root.is_dir():
        raise AuditLogError(f"Audit root path is not a directory: {resolved_root}")

    filename = f"audit-{uuid4().hex}.jsonl"
    return validate_audit_path(resolved_root / filename, allowed_root=resolved_root)


def resolve_audit_logger(
    audit_log_path: str | Path,
    *,
    allowed_root: str | Path | None = None,
) -> AuditLogger:
    """Validate audit log path (no traversal/symlink/junction) and return an `AuditLogger`."""
    validated = validate_audit_path(audit_log_path, allowed_root=allowed_root)
    return AuditLogger(validated)


def compute_diff_sha256(unified_diff: str) -> str:
    return hashlib.sha256((unified_diff or "").encode("utf-8")).hexdigest()


def get_workspace_head_sha(workspace_root: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(workspace_root), "-c", "core.hooksPath=/dev/null", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def _diff_target_paths(unified_diff: str) -> list[str]:
    patch = PatchSet(unified_diff)
    paths: list[str] = []
    for pf in patch:
        norm = pf.path.replace("\\", "/").strip()
        if norm.startswith(("a/", "b/")):
            norm = norm[2:]
        if norm and norm not in paths:
            paths.append(norm)
    return sorted(paths)


def format_api_changes_summary(changes: list[APIChangeSummary]) -> str:
    if not changes:
        return "none"
    parts: list[str] = []
    for ch in changes[:20]:
        parts.append(f"{ch.classification}:{ch.change_type}:{ch.file_path}:{ch.symbol}")
    if len(changes) > 20:
        parts.append(f"(+{len(changes) - 20} more)")
    return "; ".join(parts)


def _api_change_signature_set(changes: list[APIChangeSummary]) -> set[tuple[str, str, str, str, str | None]]:
    return {
        (c.change_type, c.classification, c.symbol, c.file_path, c.after_signature)
        for c in changes
    }


def compute_api_and_patch_fingerprints(
    *,
    paths: list[str],
    unified_diff: str,
    diff_sha256: str,
    api_changes: list[APIChangeSummary],
    workspace_root: Path,
) -> tuple[str, str]:
    """Return `(api_change_fingerprint, apply_patch_fingerprint)` for bypass prevention."""
    api_action = Action(
        action_type="api_change",
        tool_name="api_change",
        payload={
            "paths": list(paths),
            "unified_diff": unified_diff,
            "diff_sha256": diff_sha256,
            "api_changes": [c.model_dump(mode="json") for c in api_changes],
        },
    )
    patch_action = Action(
        action_type="apply_patch",
        tool_name="apply_patch",
        payload={
            "paths": list(paths),
            "diff": unified_diff,
        },
    )
    return (
        compute_action_fingerprint(api_action, workspace_root),
        compute_action_fingerprint(patch_action, workspace_root),
    )


def get_all_rejected_fingerprints(
    gate: HITLGate,
    audit: AuditLogger,
    run_id: str,
    workspace_root: Path,
) -> set[str]:
    """Collect rejected fingerprints across both `api_change` and equivalent `apply_patch` forms."""
    fps = set(gate.get_rejected_fingerprints(run_id))
    for rec in audit.get_rejected_records(run_id):
        action_type = rec.get("action_type", "")
        payload = rec.get("payload", {})
        if action_type == "api_change" and isinstance(payload, dict):
            diff_text = str(payload.get("unified_diff") or payload.get("diff") or "")
            paths = list(payload.get("paths") or [])
            if diff_text:
                patch_fp = compute_action_fingerprint(
                    Action(action_type="apply_patch", payload={"diff": diff_text, "paths": paths}),
                    workspace_root,
                )
                if patch_fp:
                    fps.add(patch_fp)
    return fps


def build_approval_binding(
    *,
    run_id: str,
    thread_id: str,
    step_id: str,
    paths: list[str],
    unified_diff: str,
    pre_snapshot: StepSnapshot,
    workspace_root: Path,
    api_check: APICheckResult,
    api_before_summary: str,
    api_after_summary: str,
    reason: str,
    request_id: str | None = None,
) -> ApprovalBinding:
    """Build a cryptographically bound `ApprovalBinding` for `action_type='api_change'`."""
    diff_sha = compute_diff_sha256(unified_diff)
    api_changes = [*api_check.breaking_changes, *api_check.non_breaking_changes]
    file_hashes = {p: pre_snapshot.inventory.get(p, "") for p in sorted(paths)}
    api_fp, _ = compute_api_and_patch_fingerprints(
        paths=sorted(paths),
        unified_diff=unified_diff,
        diff_sha256=diff_sha,
        api_changes=api_changes,
        workspace_root=workspace_root,
    )
    return ApprovalBinding(
        request_id=request_id or f"req-{uuid4().hex[:12]}",
        run_id=run_id,
        thread_id=thread_id,
        step_id=step_id,
        action_type="api_change",
        paths=sorted(paths),
        unified_diff=unified_diff,
        diff_sha256=diff_sha,
        source_tree_sha256=pre_snapshot.tree_sha256,
        file_hashes=file_hashes,
        checkpoint_sha=pre_snapshot.checkpoint_sha,
        api_before_summary=api_before_summary,
        api_after_summary=api_after_summary,
        api_changes=api_changes,
        payload_fingerprint=api_fp,
        reason=reason,
        risk="requires_approval",
        allowed_decisions=["approve", "reject", "edit"],
        decision="pending",
    )


def _record_audit_safe(
    audit: AuditLogger,
    *,
    run_id: str,
    thread_id: str,
    action_type: str,
    payload: dict[str, Any],
    user_decision: str,
    executed_status: str,
    event_id: str,
    approver: str | None = None,
    user_modifications: dict[str, Any] | None = None,
) -> str:
    rec = audit.append(
        run_id=run_id,
        thread_id=thread_id,
        action_type=action_type,
        payload=payload,
        user_decision=user_decision,
        user_modifications=user_modifications,
        executed_status=executed_status,
        event_id=event_id,
        approver=approver,
    )
    return str(rec["event_id"])


def _has_decision_event(audit: AuditLogger, request_id: str) -> bool:
    target_id = f"{request_id}:decision"
    return any(r.get("event_id") == target_id for r in audit.records())


def _extract_edited_diff(edited_payload: dict[str, Any]) -> str:
    for key in ("unified_diff", "diff", "patch"):
        val = edited_payload.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _stage_and_check_edited_diff(
    workspace: OwnedRefactorWorkspace,
    *,
    edited_diff: str,
    scope_paths: list[str],
    strict_api_invariance: bool,
) -> tuple[bool, str | None, list[str], APICheckResult | None]:
    """Validate `edited_diff` against `SecurityPolicy`, test integrity, and AST API diff."""
    try:
        edited_paths = _diff_target_paths(edited_diff)
    except UnidiffParseError as exc:
        return False, f"Edited diff is not a valid unified diff: {exc}", [], None
    if not edited_paths:
        return False, "Edited diff contains no file changes.", [], None

    policy = SecurityPolicy(workspace.root)
    policy_decision = policy.classify(
        Action(
            action_type="apply_patch",
            tool_name="apply_patch",
            payload={"diff": edited_diff, "paths": edited_paths},
        )
    )
    if policy_decision.risk == RiskLevel.PROHIBITED:
        return False, policy_decision.reason, edited_paths, None

    if test_err := check_refactor_test_integrity(edited_diff):
        return False, test_err, edited_paths, None

    staging_root = workspace.create_staging_clone()
    try:
        patch_res = apply_patch(ApplyPatchInput(repo_path=str(staging_root), diff=edited_diff))
        if not patch_res.success:
            return False, patch_res.error or "Edited diff failed to apply in staging.", edited_paths, None

        api_paths_before = discover_api_surface_paths(workspace.root, scope_paths or None)
        api_paths_after = discover_api_surface_paths(staging_root, scope_paths or None)
        snap_before = snapshot_workspace_api(workspace.root, api_paths_before)
        snap_after = snapshot_workspace_api(staging_root, api_paths_after)
        api_check = evaluate_api_invariant(
            snap_before,
            snap_after,
            workspace_before=workspace.root,
            workspace_after=staging_root,
            strict_no_new_public_symbols=strict_api_invariance,
        )
        return True, None, edited_paths, api_check
    finally:
        safe_rmtree(staging_root.parent)


def make_api_approval_node(
    get_session: Any,
):
    """Build the dedicated LangGraph `api_approval_gate` node using `HITLGate`, `SecurityPolicy`, and `AuditLogger`."""

    def api_approval_node(state: dict[str, Any]) -> dict[str, Any]:
        thread_id = str(state["thread_id"])
        run_id = str(state["run_id"])
        session = get_session(thread_id)
        workspace: OwnedRefactorWorkspace = session["workspace"]
        audit: AuditLogger = session["audit_logger"]
        gate: HITLGate = session["hitl_gate"]
        policy = SecurityPolicy(workspace.root)

        binding = ApprovalBinding.model_validate(state["pending_approval"])
        consumed_ids = set(state.get("consumed_request_ids") or [])
        approvals = list(state.get("approvals") or [])
        audit_event_ids = list(state.get("audit_event_ids") or [])

        # 1. Replay guard: reject already-consumed request_id before interrupting or executing
        if binding.request_id in consumed_ids or _has_decision_event(audit, binding.request_id):
            binding.decision = "replayed"
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload={
                    "request_id": binding.request_id,
                    "step_id": binding.step_id,
                    "payload_fingerprint": binding.payload_fingerprint,
                },
                user_decision="replayed",
                executed_status="replayed",
                event_id=f"{binding.request_id}:replay:{uuid4().hex[:8]}",
                approver=binding.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": f"Approval request '{binding.request_id}' was already consumed (replay rejected).",
                "audit_event_ids": audit_event_ids,
            }

        # 2. Bypass / read-only latch / SecurityPolicy check before interrupting
        fp_api, fp_patch = compute_api_and_patch_fingerprints(
            paths=binding.paths,
            unified_diff=binding.unified_diff,
            diff_sha256=binding.diff_sha256,
            api_changes=binding.api_changes,
            workspace_root=workspace.root,
        )
        rejected_fps = get_all_rejected_fingerprints(gate, audit, run_id, workspace.root)
        if fp_api in rejected_fps or fp_patch in rejected_fps or audit.has_rejection(run_id):
            binding.decision = "prohibited"
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload={
                    "request_id": binding.request_id,
                    "step_id": binding.step_id,
                    "paths": binding.paths,
                    "diff_sha256": binding.diff_sha256,
                    "payload_fingerprint": binding.payload_fingerprint,
                },
                user_decision="prohibited",
                executed_status="prohibited",
                event_id=f"{binding.request_id}:decision",
                approver=binding.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": "Run is latched read-only after prior rejection or attempted bypass.",
                "audit_event_ids": audit_event_ids,
            }

        api_action = Action(
            action_type="api_change",
            tool_name="api_change",
            payload={
                "request_id": binding.request_id,
                "step_id": binding.step_id,
                "paths": binding.paths,
                "unified_diff": binding.unified_diff,
                "diff_sha256": binding.diff_sha256,
                "source_tree_sha256": binding.source_tree_sha256,
                "checkpoint_sha": binding.checkpoint_sha,
                "api_changes": [c.model_dump(mode="json") for c in binding.api_changes],
                "payload_fingerprint": binding.payload_fingerprint,
            },
        )
        policy_decision = policy.classify(api_action)
        if policy_decision.risk == RiskLevel.PROHIBITED:
            binding.decision = "prohibited"
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="prohibited",
                executed_status="prohibited",
                event_id=f"{binding.request_id}:decision",
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "blocked",
                "terminal_reason": policy_decision.reason,
                "audit_event_ids": audit_event_ids,
            }

        # 3. Record pending request idempotently and invoke LangGraph interrupt
        req_ev = _record_audit_safe(
            audit,
            run_id=run_id,
            thread_id=thread_id,
            action_type="api_change",
            payload=api_action.payload,
            user_decision="pending",
            executed_status="pending",
            event_id=f"{binding.request_id}:requested",
        )
        if req_ev not in audit_event_ids:
            audit_event_ids.append(req_ev)
        if req_ev not in binding.audit_event_ids:
            binding.audit_event_ids.append(req_ev)

        raw_resume = interrupt(binding.model_dump(mode="json"))

        # 4. Validate resume decision payload
        if not isinstance(raw_resume, dict):
            binding.decision = "invalid"
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="invalid",
                executed_status="skipped",
                event_id=f"{binding.request_id}:decision",
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": "Invalid approval resume payload type; mutation blocked.",
                "audit_event_ids": audit_event_ids,
            }

        try:
            resume_req = ApprovalResumeRequest.model_validate(raw_resume)
        except ValidationError as exc:
            binding.decision = "invalid"
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="invalid",
                executed_status="skipped",
                event_id=f"{binding.request_id}:decision",
                approver=str(raw_resume.get("approver") or "") or None,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": f"Invalid approval decision: {exc}",
                "audit_event_ids": audit_event_ids,
            }

        # Verify binding identity fields: thread_id, run_id (if supplied), request_id (if supplied), approver
        if (
            (resume_req.payload_fingerprint is not None and resume_req.payload_fingerprint != binding.payload_fingerprint)
            or resume_req.thread_id != binding.thread_id
            or (resume_req.run_id is not None and resume_req.run_id != binding.run_id)
            or (resume_req.request_id is not None and resume_req.request_id != binding.request_id)
        ):
            binding.decision = "invalid"
            binding.approver = resume_req.approver
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="invalid",
                executed_status="skipped",
                event_id=f"{binding.request_id}:decision",
                approver=resume_req.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": "Approval binding mismatch (request_id, run_id, or thread_id); mutation blocked.",
                "audit_event_ids": audit_event_ids,
            }

        # Replay check after resume as well
        if binding.request_id in consumed_ids or _has_decision_event(audit, binding.request_id):
            binding.decision = "replayed"
            binding.approver = resume_req.approver
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": f"Approval request '{binding.request_id}' cannot be replayed.",
                "audit_event_ids": audit_event_ids,
            }

        # 5. Handle rejection
        if resume_req.decision == "reject":
            binding.decision = "reject"
            binding.approver = resume_req.approver
            gate.record_rejected_fingerprint(run_id, fp_api)
            gate.record_rejected_fingerprint(run_id, fp_patch)
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="reject",
                executed_status="skipped",
                event_id=f"{binding.request_id}:decision",
                approver=resume_req.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "rejected",
                "terminal_reason": f"Public API change rejected by '{resume_req.approver}'. Workspace unchanged.",
                "audit_event_ids": audit_event_ids,
            }

        # 6. Verify workspace freshness & SecurityPolicy BEFORE authorizing approve/edit
        _, _, current_tree_sha256 = workspace.snapshot_inventory()
        current_head = get_workspace_head_sha(workspace.root)
        if (
            current_tree_sha256 != binding.source_tree_sha256
            or current_head != binding.checkpoint_sha
        ):
            binding.decision = "stale"
            binding.approver = resume_req.approver
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload={
                    **api_action.payload,
                    "actual_tree_sha256": current_tree_sha256,
                    "actual_checkpoint_sha": current_head,
                },
                user_decision="stale",
                executed_status="stale",
                event_id=f"{binding.request_id}:decision",
                approver=resume_req.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "blocked",
                "terminal_reason": (
                    "Stale approval rejected: workspace tree or HEAD changed since approval request was issued."
                ),
                "audit_event_ids": audit_event_ids,
            }

        rechecked = policy.classify(api_action)
        if rechecked.risk == RiskLevel.PROHIBITED:
            binding.decision = "prohibited"
            binding.approver = resume_req.approver
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="prohibited",
                executed_status="prohibited",
                event_id=f"{binding.request_id}:decision",
                approver=resume_req.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            return {
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": False,
                "needs_reapproval": False,
                "terminal_status": "blocked",
                "terminal_reason": rechecked.reason,
                "audit_event_ids": audit_event_ids,
            }

        # 7. Handle edit
        if resume_req.decision == "edit":
            edited_payload = dict(resume_req.edited_payload or {})
            edited_diff = _extract_edited_diff(edited_payload)
            if not edited_diff:
                binding.decision = "invalid"
                binding.approver = resume_req.approver
                ev = _record_audit_safe(
                    audit,
                    run_id=run_id,
                    thread_id=thread_id,
                    action_type="api_change",
                    payload=api_action.payload,
                    user_decision="edit",
                    user_modifications=edited_payload,
                    executed_status="invalid",
                    event_id=f"{binding.request_id}:decision",
                    approver=resume_req.approver,
                )
                audit_event_ids.append(ev)
                binding.audit_event_ids.append(ev)
                return {
                    "pending_approval": binding.model_dump(mode="json"),
                    "approvals": [*approvals, binding.model_dump(mode="json")],
                    "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                    "approval_authorized": False,
                    "needs_reapproval": False,
                    "terminal_status": "rejected",
                    "terminal_reason": "Edited payload must include a non-empty 'unified_diff' (or 'diff').",
                    "audit_event_ids": audit_event_ids,
                }

            req_dict = state.get("request") or {}
            scope_paths = list(req_dict.get("scope_paths") or [])
            strict_api = bool(req_dict.get("strict_api_invariance", True))
            allow_api_change = bool(req_dict.get("allow_api_change", False))
            ok, err_reason, edited_paths, edited_api_check = _stage_and_check_edited_diff(
                workspace,
                edited_diff=edited_diff,
                scope_paths=scope_paths,
                strict_api_invariance=strict_api,
            )
            if not ok or edited_api_check is None:
                binding.decision = "prohibited"
                binding.approver = resume_req.approver
                ev = _record_audit_safe(
                    audit,
                    run_id=run_id,
                    thread_id=thread_id,
                    action_type="api_change",
                    payload=api_action.payload,
                    user_decision="edit",
                    user_modifications=edited_payload,
                    executed_status="prohibited",
                    event_id=f"{binding.request_id}:decision",
                    approver=resume_req.approver,
                )
                audit_event_ids.append(ev)
                binding.audit_event_ids.append(ev)
                return {
                    "pending_approval": binding.model_dump(mode="json"),
                    "approvals": [*approvals, binding.model_dump(mode="json")],
                    "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                    "approval_authorized": False,
                    "needs_reapproval": False,
                    "terminal_status": "blocked",
                    "terminal_reason": err_reason or "Edited diff failed security or staging checks.",
                    "audit_event_ids": audit_event_ids,
                }

            if edited_api_check.invariant_status == "unknown":
                binding.decision = "invalid"
                binding.approver = resume_req.approver
                ev = _record_audit_safe(
                    audit,
                    run_id=run_id,
                    thread_id=thread_id,
                    action_type="api_change",
                    payload=api_action.payload,
                    user_decision="edit",
                    user_modifications=edited_payload,
                    executed_status="inconclusive",
                    event_id=f"{binding.request_id}:decision",
                    approver=resume_req.approver,
                )
                audit_event_ids.append(ev)
                binding.audit_event_ids.append(ev)
                return {
                    "pending_approval": binding.model_dump(mode="json"),
                    "approvals": [*approvals, binding.model_dump(mode="json")],
                    "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                    "approval_authorized": False,
                    "needs_reapproval": False,
                    "terminal_status": "inconclusive",
                    "terminal_reason": "Edited diff produced unknown public API invariant status; blocked.",
                    "audit_event_ids": audit_event_ids,
                }

            if edited_api_check.requires_approval and not allow_api_change:
                binding.decision = "prohibited"
                binding.approver = resume_req.approver
                ev = _record_audit_safe(
                    audit,
                    run_id=run_id,
                    thread_id=thread_id,
                    action_type="api_change",
                    payload=api_action.payload,
                    user_decision="edit",
                    user_modifications=edited_payload,
                    executed_status="prohibited",
                    event_id=f"{binding.request_id}:decision",
                    approver=resume_req.approver,
                )
                audit_event_ids.append(ev)
                binding.audit_event_ids.append(ev)
                return {
                    "pending_approval": binding.model_dump(mode="json"),
                    "approvals": [*approvals, binding.model_dump(mode="json")],
                    "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                    "approval_authorized": False,
                    "needs_reapproval": False,
                    "terminal_status": "blocked",
                    "terminal_reason": "Edited diff introduces public API changes while allow_api_change=False; blocked.",
                    "audit_event_ids": audit_event_ids,
                }

            edited_api_changes = [
                *edited_api_check.breaking_changes,
                *edited_api_check.non_breaking_changes,
            ]
            touches_new_files = not set(edited_paths).issubset(set(binding.paths))
            wider_or_different_api = (
                _api_change_signature_set(edited_api_changes)
                != _api_change_signature_set(binding.api_changes)
            )
            if touches_new_files or wider_or_different_api:
                binding.decision = "edit"
                binding.approver = resume_req.approver
                ev = _record_audit_safe(
                    audit,
                    run_id=run_id,
                    thread_id=thread_id,
                    action_type="api_change",
                    payload=api_action.payload,
                    user_decision="edit",
                    user_modifications=edited_payload,
                    executed_status="reapproval_required",
                    event_id=f"{binding.request_id}:decision",
                    approver=resume_req.approver,
                )
                audit_event_ids.append(ev)
                binding.audit_event_ids.append(ev)

                inventory, _, tree_sha = workspace.snapshot_inventory()
                from agent_system.subagents.safe_refactor_agent.transaction import StepSnapshot

                current_snap = StepSnapshot(
                    checkpoint_sha=current_head,
                    tree_sha256=tree_sha,
                    inventory=inventory,
                    dirs=set(),
                )
                new_binding = build_approval_binding(
                    run_id=run_id,
                    thread_id=thread_id,
                    step_id=binding.step_id,
                    paths=edited_paths,
                    unified_diff=edited_diff,
                    pre_snapshot=current_snap,
                    workspace_root=workspace.root,
                    api_check=edited_api_check,
                    api_before_summary=binding.api_before_summary,
                    api_after_summary=format_api_changes_summary(edited_api_changes),
                    reason=(
                        "Edited payload modifies new files or widens/changes public API surface; "
                        "fresh approval required before applying."
                    ),
                )
                candidate = dict(state.get("candidate") or {})
                candidate["unified_diff"] = edited_diff
                candidate["diff_sha256"] = new_binding.diff_sha256
                candidate["target_files"] = edited_paths
                return {
                    "candidate": candidate,
                    "candidate_api_check": edited_api_check.model_dump(mode="json"),
                    "pending_approval": new_binding.model_dump(mode="json"),
                    "approvals": [*approvals, binding.model_dump(mode="json")],
                    "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                    "approval_authorized": False,
                    "needs_reapproval": True,
                    "audit_event_ids": audit_event_ids,
                }

            # Same files and same API scope: authorize edited diff for single execution
            edited_sha = compute_diff_sha256(edited_diff)
            binding.decision = "edit"
            binding.approver = resume_req.approver
            ev = _record_audit_safe(
                audit,
                run_id=run_id,
                thread_id=thread_id,
                action_type="api_change",
                payload=api_action.payload,
                user_decision="edit",
                user_modifications=edited_payload,
                executed_status="authorized",
                event_id=f"{binding.request_id}:decision",
                approver=resume_req.approver,
            )
            audit_event_ids.append(ev)
            binding.audit_event_ids.append(ev)
            candidate = dict(state.get("candidate") or {})
            candidate["unified_diff"] = edited_diff
            candidate["diff_sha256"] = edited_sha
            candidate["target_files"] = edited_paths
            return {
                "candidate": candidate,
                "candidate_api_check": edited_api_check.model_dump(mode="json"),
                "pending_approval": binding.model_dump(mode="json"),
                "approvals": [*approvals, binding.model_dump(mode="json")],
                "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
                "approval_authorized": True,
                "authorized_diff": edited_diff,
                "authorized_diff_sha256": edited_sha,
                "authorized_request_id": binding.request_id,
                "needs_reapproval": False,
                "audit_event_ids": audit_event_ids,
            }

        # 8. Handle approve: authorize EXACT diff for ONE execution
        binding.decision = "approve"
        binding.approver = resume_req.approver
        ev = _record_audit_safe(
            audit,
            run_id=run_id,
            thread_id=thread_id,
            action_type="api_change",
            payload=api_action.payload,
            user_decision="approve",
            executed_status="authorized",
            event_id=f"{binding.request_id}:decision",
            approver=resume_req.approver,
        )
        audit_event_ids.append(ev)
        binding.audit_event_ids.append(ev)
        return {
            "pending_approval": binding.model_dump(mode="json"),
            "approvals": [*approvals, binding.model_dump(mode="json")],
            "consumed_request_ids": sorted(consumed_ids | {binding.request_id}),
            "approval_authorized": True,
            "authorized_diff": binding.unified_diff,
            "authorized_diff_sha256": binding.diff_sha256,
            "authorized_request_id": binding.request_id,
            "needs_reapproval": False,
            "audit_event_ids": audit_event_ids,
        }

    return api_approval_node
