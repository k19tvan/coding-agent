"""Pydantic contracts and input validation for UC-10 Safe Refactor (T15)."""

from __future__ import annotations

from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RefactorStatus = Literal[
    "completed",
    "awaiting_approval",
    "rejected",
    "reverted",
    "blocked",
    "inconclusive",
    "failed",
    "recovery_failed",
]

StepStatus = Literal[
    "planned",
    "applied",
    "verified",
    "awaiting_approval",
    "rejected",
    "reverted",
    "blocked",
    "inconclusive",
    "failed",
    "recovery_failed",
]

OperationKind = Literal["patch", "semantic_rename"]
APIInvariantStatus = Literal["preserved", "changed", "unknown"]


def validate_relative_scope_path(raw: str) -> str:
    """Validate and normalize a repository-relative POSIX path without traversal."""
    if not isinstance(raw, str):
        raise ValueError("Path must be a string")
    if "\x00" in raw:
        raise ValueError("Path must not contain null bytes")
    cleaned = raw.strip().replace("\\", "/")
    if not cleaned:
        raise ValueError("Path must not be empty")
    if cleaned.startswith("/") or PureWindowsPath(raw.strip()).drive or Path(cleaned).is_absolute():
        raise ValueError(f"Absolute path or drive prefix is not allowed in scope: {raw!r}")
    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ValueError(f"Path traversal is not allowed in scope: {raw!r}")
    return "/".join(parts)


def _validate_non_empty_text(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str) or "\x00" in value or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string without null bytes")
    return value.strip()


def _validate_optional_host_path(value: Any, *, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{field_name} must be a string without null bytes")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty when provided")
    norm = cleaned.replace("\\", "/")
    if ".." in norm.split("/"):
        raise ValueError(f"{field_name} must not contain traversal segments ('..')")
    candidate = Path(cleaned).expanduser()
    for p in (candidate, *candidate.parents):
        if p.is_symlink() or (callable(getattr(p, "is_junction", None)) and p.is_junction()):
            raise ValueError(f"{field_name} must not traverse symlinks or junctions")
    return cleaned


def _validate_optional_identifier(value: Any, *, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError(f"{field_name} must be a string without null bytes")
    stripped = value.strip()
    if not stripped:
        return None
    return stripped


class RefactorRequest(BaseModel):
    """Host-validated request to execute a safe, behavior-preserving refactor."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(..., description="Host-supplied source repository path")
    goal: str = Field(..., description="Refactor objective")
    scope_paths: list[str] = Field(
        default_factory=list,
        description="Optional relative file or directory paths limiting refactor scope",
    )
    target_symbol: str | None = Field(
        default=None,
        description="Optional target symbol name (e.g. for semantic rename)",
    )
    new_symbol_name: str | None = Field(
        default=None,
        description="Optional replacement symbol name (for semantic rename)",
    )
    allow_api_change: bool = Field(
        default=False,
        description="Whether public API changes may be proposed for HITL approval",
    )
    strict_api_invariance: bool = Field(
        default=True,
        description="When True, any breaking or new public symbol requires HITL approval",
    )
    max_steps: int = Field(default=6, ge=1, le=15)
    max_retries_per_step: int = Field(default=2, ge=0, le=5)
    test_timeout_seconds: int = Field(default=120, ge=5, le=600)
    total_timeout_seconds: int = Field(default=600, ge=10, le=1800)
    thread_id: str | None = Field(default=None)
    run_id: str | None = Field(default=None)
    approver: str | None = Field(default=None)
    checkpoint_db_path: str | None = Field(default=None)
    audit_log_path: str | None = Field(default=None)
    keep_workspace: bool = Field(
        default=False,
        description="Retain owned workspace copy after completion for inspection/grading",
    )

    @field_validator("repo_path", mode="before")
    @classmethod
    def _val_repo_path(cls, value: Any) -> str:
        return _validate_non_empty_text(value, field_name="repo_path")

    @field_validator("goal", mode="before")
    @classmethod
    def _val_goal(cls, value: Any) -> str:
        return _validate_non_empty_text(value, field_name="goal")

    @field_validator("scope_paths", mode="before")
    @classmethod
    def _val_scope_paths(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("scope_paths must be a list of relative paths")
        return [validate_relative_scope_path(item) for item in value]

    @field_validator("target_symbol", "new_symbol_name", "thread_id", "run_id", "approver", mode="before")
    @classmethod
    def _val_opt_strings(cls, value: Any, info) -> str | None:
        return _validate_optional_identifier(value, field_name=info.field_name)

    @field_validator("checkpoint_db_path", "audit_log_path", mode="before")
    @classmethod
    def _val_opt_host_paths(cls, value: Any, info) -> str | None:
        return _validate_optional_host_path(value, field_name=info.field_name)

    @model_validator(mode="after")
    def _val_rename_pair(self) -> RefactorRequest:
        if self.new_symbol_name and not self.target_symbol:
            raise ValueError("new_symbol_name requires target_symbol")
        return self


class RefactorStepPlan(BaseModel):
    """One small, verifiable step in a refactor plan."""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=1)
    operation_kind: OperationKind = "patch"
    target_files: list[str] = Field(default_factory=list)
    target_symbol: str | None = None
    new_symbol_name: str | None = None
    preconditions: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    test_selector: str | None = None
    expected_api_change: bool = False
    rationale: str = ""

    @field_validator("target_files", mode="before")
    @classmethod
    def _val_target_files(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("target_files must be a list")
        return [validate_relative_scope_path(item) for item in value]

    @field_validator("test_selector", mode="before")
    @classmethod
    def _val_selector(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or "\x00" in value:
            raise ValueError("test_selector must be a safe string")
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.startswith("-"):
            raise ValueError("test_selector must not start with '-'")
        file_part = cleaned.split("::", 1)[0]
        validate_relative_scope_path(file_part)
        return cleaned


class RefactorPlan(BaseModel):
    """Structured small-step refactor plan."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    steps: list[RefactorStepPlan] = Field(..., min_length=1, max_length=15)
    risks: list[str] = Field(default_factory=list)


class CandidateChange(BaseModel):
    """Proposed diff/rename produced in isolated staging before active mutation."""

    model_config = ConfigDict(extra="forbid")

    step_id: str = Field(..., min_length=1)
    operation_kind: OperationKind
    target_files: list[str] = Field(default_factory=list)
    unified_diff: str = ""
    diff_sha256: str = ""
    rationale: str = ""
    rename_symbol: str | None = None
    new_symbol_name: str | None = None
    dynamic_warnings: list[str] = Field(default_factory=list)
    unsupported_reasons: list[str] = Field(default_factory=list)
    allow_rename_test_updates: bool = False
    analysis_truncated: bool = False
    truncation_notes: list[str] = Field(default_factory=list)


class TestRunRecord(BaseModel):
    """Structured pytest execution result via T03 run_tests."""

    model_config = ConfigDict(extra="forbid")

    phase: Literal["baseline", "step_selector", "step_full", "rollback_verify", "final_full"]
    selector: str | None = None
    status: Literal["passed", "failed", "timeout", "error", "blocked", "no_tests"]
    no_tests_collected: bool = False
    exit_code: int | None = None
    success: bool = False
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    failures: list[str] = Field(default_factory=list)
    error: str | None = None
    output_tail: str = ""


class ReferenceMatch(BaseModel):
    """Classified occurrence of a symbol string in code or text."""

    model_config = ConfigDict(extra="forbid")

    file_path: str
    line: int = Field(..., ge=1)
    kind: Literal[
        "symbol_reference",
        "string_literal",
        "comment_or_docstring",
        "shadowed_local",
        "dynamic_reference",
    ]
    snippet: str = ""
    reason: str = ""


class ReferenceCheckReport(BaseModel):
    """Post-rename reference verification report."""

    model_config = ConfigDict(extra="forbid")

    old_symbol: str
    new_symbol: str
    remaining_symbol_references: list[ReferenceMatch] = Field(default_factory=list)
    non_symbol_candidates: list[ReferenceMatch] = Field(default_factory=list)
    dynamic_warnings: list[str] = Field(default_factory=list)
    unsupported_reasons: list[str] = Field(default_factory=list)
    zero_old_symbol_references: bool = False
    truncated: bool = False
    total_matches: int | None = None
    truncation_notes: list[str] = Field(default_factory=list)


class APIChangeSummary(BaseModel):
    """Serializable summary of an APIChangeItem from T14 public_api_diff."""

    model_config = ConfigDict(extra="forbid")

    change_type: str
    classification: Literal["breaking", "non_breaking", "unknown"]
    symbol: str
    symbol_kind: str
    file_path: str
    before_signature: str | None = None
    after_signature: str | None = None
    reason: str


class APICheckResult(BaseModel):
    """Evaluation of public API invariance using T14 AST snapshot/diff."""

    model_config = ConfigDict(extra="forbid")

    invariant_status: APIInvariantStatus
    analysis_truncated: bool = False
    truncation_notes: list[str] = Field(default_factory=list)
    requires_approval: bool = False
    has_breaking_changes: bool = False
    has_unknown_changes: bool = False
    breaking_changes: list[APIChangeSummary] = Field(default_factory=list)
    non_breaking_changes: list[APIChangeSummary] = Field(default_factory=list)
    unknown_changes: list[APIChangeSummary] = Field(default_factory=list)
    reexport_warnings: list[str] = Field(default_factory=list)
    summary: str = ""


class ApprovalBinding(BaseModel):
    """Cryptographically bound approval payload for action `api_change`."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    thread_id: str = Field(..., min_length=1)
    step_id: str = Field(..., min_length=1)
    action_type: Literal["api_change"] = "api_change"
    paths: list[str] = Field(default_factory=list)
    unified_diff: str = ""
    diff_sha256: str = ""
    source_tree_sha256: str = ""
    file_hashes: dict[str, str] = Field(default_factory=dict)
    checkpoint_sha: str = ""
    api_before_summary: str = ""
    api_after_summary: str = ""
    api_changes: list[APIChangeSummary] = Field(default_factory=list)
    payload_fingerprint: str = ""
    reason: str = ""
    risk: Literal["requires_approval"] = "requires_approval"
    allowed_decisions: list[str] = Field(default_factory=lambda: ["approve", "reject", "edit"])
    decision: Literal[
        "pending",
        "approve",
        "reject",
        "edit",
        "stale",
        "replayed",
        "invalid",
        "prohibited",
    ] = "pending"
    approver: str | None = None
    audit_event_ids: list[str] = Field(default_factory=list)


class RollbackRecord(BaseModel):
    """Evidence recorded when rolling back a step to its checkpoint."""

    model_config = ConfigDict(extra="forbid")

    step_id: str
    checkpoint_sha: str
    before_tree_sha256: str
    after_tree_sha256: str
    removed_untracked_files: list[str] = Field(default_factory=list)
    restored_tracked_files: list[str] = Field(default_factory=list)
    preserved_initial_untracked: list[str] = Field(default_factory=list)
    inventory_verified: bool = False
    api_verified: bool = False
    tests_verified: bool = False
    recovery_status: Literal["reverted", "recovery_failed"]
    reason: str
    error: str | None = None


class StepRecord(BaseModel):
    """Execution record for a single refactor step."""

    model_config = ConfigDict(extra="forbid")

    step_id: str
    title: str
    operation_kind: OperationKind
    checkpoint_sha: str
    pre_tree_sha256: str
    post_tree_sha256: str | None = None
    diff_sha256: str | None = None
    unified_diff: str = ""
    api_check: APICheckResult | None = None
    reference_check: ReferenceCheckReport | None = None
    test_runs: list[TestRunRecord] = Field(default_factory=list)
    approval: ApprovalBinding | None = None
    rollback: RollbackRecord | None = None
    status: StepStatus
    attempts: int = Field(default=1, ge=1)
    error: str | None = None


class ApprovalResumeRequest(BaseModel):
    """Host-validated decision submitted to resume a paused UC-10 run."""

    model_config = ConfigDict(extra="forbid")

    thread_id: str = Field(..., min_length=1)
    run_id: str | None = None
    request_id: str | None = None
    payload_fingerprint: str | None = None
    decision: Literal["approve", "reject", "edit"]
    approver: str = Field(..., min_length=1)
    edited_payload: dict[str, Any] | None = None
    checkpoint_db_path: str | None = None

    @field_validator("checkpoint_db_path", mode="before")
    @classmethod
    def _val_cp_db(cls, value: Any) -> str | None:
        return _validate_optional_host_path(value, field_name="checkpoint_db_path")

    @field_validator("thread_id", "approver", mode="before")
    @classmethod
    def _val_req_str(cls, value: Any, info) -> str:
        return _validate_non_empty_text(value, field_name=info.field_name)

    @model_validator(mode="after")
    def _val_edit_payload(self) -> ApprovalResumeRequest:
        if self.decision == "edit" and not isinstance(self.edited_payload, dict):
            raise ValueError("edited_payload is required when decision == 'edit'")
        return self


class RefactorReport(BaseModel):
    """Structured final or paused report for a UC-10 Safe Refactor run."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    thread_id: str
    status: RefactorStatus
    reason: str
    source_repo_path: str
    owned_workspace_path: str | None = None
    baseline_checkpoint_sha: str | None = None
    final_checkpoint_sha: str | None = None
    baseline_tests: TestRunRecord | None = None
    final_tests: TestRunRecord | None = None
    plan: RefactorPlan | None = None
    steps: list[StepRecord] = Field(default_factory=list)
    api_invariants: APICheckResult | None = None
    remaining_references: list[ReferenceCheckReport] = Field(default_factory=list)
    pending_approval: ApprovalBinding | None = None
    approvals: list[ApprovalBinding] = Field(default_factory=list)
    audit_log_path: str | None = None
    audit_event_ids: list[str] = Field(default_factory=list)
    final_diff: str = ""
    skill_name: str | None = None
    skill_version: str | None = None
    llm_calls: int = Field(default=0, ge=0)
    trace: list[dict[str, Any]] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    duration_ms: int = Field(default=0, ge=0)
