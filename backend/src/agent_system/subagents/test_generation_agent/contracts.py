"""Strict Pydantic contracts and error types for UC-07 (Unit Test Generation)."""

from __future__ import annotations

import math
import re
from pathlib import PureWindowsPath
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_system.core.contracts import FailedTest
from agent_system.core.security.policy import denied_path_reason

TestGenerationStatus = Literal[
    "completed",
    "bug_detected",
    "invalid_tests",
    "inconclusive",
    "blocked",
    "failed",
]

SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RESERVED_WINDOWS_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


class TestGenerationError(RuntimeError):
    """Typed UC-07 pipeline error carrying a machine-readable error code and report status."""

    __test__ = False

    def __init__(
        self,
        message: str,
        *,
        code: str = "test_generation_error",
        status: TestGenerationStatus = "failed",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details or {}


def validate_request_id(raw: str | None) -> str:
    """Validate an optional caller-supplied request_id, or generate a safe UUID-based ID.

    Rejects path separators, traversal sequences, colons/drive prefixes, whitespace,
    control characters, and Windows reserved device names so correlation IDs are never
    unsafe even in logs or trace metadata. Audit filenames themselves are generated
    independently via server-owned UUIDs.
    """
    if raw is None:
        return f"uc07-{uuid4().hex[:12]}"
    if not isinstance(raw, str):
        raise TestGenerationError(
            "Field 'request_id' must be a string",
            code="invalid_request_id",
            status="failed",
        )
    stripped = raw.strip()
    if not stripped or stripped != raw:
        raise TestGenerationError(
            "Field 'request_id' must be a non-empty string without leading/trailing whitespace",
            code="invalid_request_id",
            status="failed",
        )
    if (
        len(stripped) > 128
        or ".." in stripped
        or "/" in stripped
        or "\\" in stripped
        or ":" in stripped
        or any(ord(ch) < 32 or ord(ch) == 127 for ch in stripped)
        or not SAFE_REQUEST_ID_RE.fullmatch(stripped)
    ):
        raise TestGenerationError(
            "Field 'request_id' contains prohibited characters or exceeds 128 characters",
            code="invalid_request_id",
            status="failed",
        )
    stem = stripped.split(".", 1)[0].upper()
    if stem in _RESERVED_WINDOWS_NAMES:
        raise TestGenerationError(
            f"Field 'request_id' uses a reserved device name '{stem}'",
            code="invalid_request_id",
            status="failed",
        )
    return stripped


_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _validate_safe_module_arg(raw: str | None, field_name: str) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"{field_name} must be a string")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty or whitespace-only")
    if "\x00" in cleaned or cleaned.startswith("-"):
        raise ValueError(f"{field_name} contains prohibited characters or option prefix")
    return cleaned


def _validate_safe_rel_py_path(raw: str | None, field_name: str) -> str | None:
    cleaned = _validate_safe_module_arg(raw, field_name)
    if cleaned is None:
        return None
    normalized = cleaned.replace("\\", "/")
    if (
        normalized.startswith(("/", "~"))
        or ".." in normalized.split("/")
        or PureWindowsPath(cleaned).drive
    ):
        raise ValueError(f"{field_name} must be a workspace-relative path without traversal or drive prefixes")
    if denied_path_reason(normalized):
        raise ValueError(f"{field_name} references a denylisted path")
    if not normalized.endswith(".py"):
        raise ValueError(f"{field_name} must point to a Python (.py) file")
    return normalized


class RequirementSpec(BaseModel):
    """Explicit requirement / oracle entry supplied by the caller or extracted from a spec doc."""

    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(..., min_length=1, max_length=64)
    symbol: str | None = Field(default=None, max_length=128)
    description: str = Field(..., min_length=1, max_length=2000)
    source: str = Field(default="request_input", min_length=1, max_length=256)


class TestGenerationRequest(BaseModel):
    """Validated request for UC-07 unit test generation."""

    __test__ = False

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(default=".", min_length=1, description="Host-verified root path of target Python repository")
    target_file: str | None = Field(default=None, description="Relative path to target Python module")
    dotted_module: str | None = Field(default=None, description="Dotted Python module path, e.g. pkg.mod")
    target_symbols: list[str] | None = Field(
        default=None,
        max_length=100,
        description="Optional subset of public function/class names in the target module",
    )
    specification: str | None = Field(
        default=None,
        max_length=50_000,
        description="Optional expected-behavior specification text or workspace-relative spec file path",
    )
    requirements: list[RequirementSpec] = Field(
        default_factory=list,
        max_length=100,
        description="Optional structured oracle requirements used to distinguish bugs from bad tests",
    )
    min_coverage_delta: float = Field(
        default=20.0,
        ge=0.0,
        le=100.0,
        description="Minimum required module line-coverage increase in percentage points",
    )
    max_retries: int = Field(
        default=2,
        ge=0,
        le=5,
        description="Maximum bounded repair retries for invalid/failing generated tests",
    )
    timeout: int = Field(
        default=120,
        ge=5,
        le=600,
        description="Timeout in seconds for each sandboxed pytest run",
    )
    max_symbols_per_group: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum public symbols per AST chunk when splitting large modules",
    )
    request_id: str | None = Field(
        default=None,
        description="Optional correlation ID (validated strictly; never used directly in audit paths)",
    )
    enable_mutation_check: bool = Field(
        default=False,
        description="Opt-in lightweight pure-AST mutation check executed in an isolated workspace copy",
    )
    max_mutants: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of AST mutants evaluated when enable_mutation_check is True",
    )
    mutant_timeout_seconds: int = Field(
        default=15,
        ge=2,
        le=120,
        description="Per-mutant pytest timeout in seconds",
    )
    mutation_total_timeout_seconds: int = Field(
        default=90,
        ge=5,
        le=300,
        description="Total wall-clock time budget in seconds for optional mutation checking",
    )

    @field_validator("repo_path", mode="before")
    @classmethod
    def _clean_repo_path(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError("repo_path must be a non-empty string without null bytes")
        return value.strip()

    @field_validator("target_file", mode="before")
    @classmethod
    def _clean_target_file(cls, value: Any) -> str | None:
        return _validate_safe_rel_py_path(value, "target_file")

    @field_validator("dotted_module", mode="before")
    @classmethod
    def _clean_dotted_module(cls, value: Any) -> str | None:
        cleaned = _validate_safe_module_arg(value, "dotted_module")
        if cleaned is not None and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", cleaned):
            raise ValueError("dotted_module must be a valid dotted Python module identifier")
        return cleaned

    @field_validator("specification", mode="before")
    @classmethod
    def _clean_specification(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("specification must be a string")
        if "\x00" in value:
            raise ValueError("specification must not contain null bytes")
        if len(value) > 50_000:
            raise ValueError("specification exceeds 50000 character limit")
        return value

    @field_validator("target_symbols", mode="before")
    @classmethod
    def _clean_target_symbols(cls, value: Any) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("target_symbols must be a list of symbol names")
        if len(value) > 100:
            raise ValueError("target_symbols cannot exceed 100 symbols")
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item.strip()):
                raise ValueError(f"Invalid symbol identifier in target_symbols: {item!r}")
            s = item.strip()
            if s not in cleaned:
                cleaned.append(s)
        return cleaned or None

    @field_validator("request_id", mode="before")
    @classmethod
    def _validate_req_id(cls, value: Any) -> str | None:
        if value is None:
            return None
        try:
            validate_request_id(value)
        except TestGenerationError as exc:
            raise ValueError(str(exc)) from exc
        return value

    @model_validator(mode="after")
    def _require_target(self) -> TestGenerationRequest:
        if not self.target_file and not self.dotted_module:
            raise ValueError("Either 'target_file' or 'dotted_module' must be provided")
        return self


class ParameterInfo(BaseModel):
    """AST-extracted parameter metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str
    kind: Literal[
        "positional_only",
        "positional_or_keyword",
        "var_positional",
        "keyword_only",
        "var_keyword",
    ]
    annotation: str | None = None
    has_default: bool = False
    default_repr: str | None = None


class FunctionSymbolInfo(BaseModel):
    """AST-extracted function or method metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str
    qualname: str
    lineno: int = Field(ge=1)
    end_lineno: int = Field(ge=1)
    is_async: bool = False
    is_method: bool = False
    class_name: str | None = None
    decorators: list[str] = Field(default_factory=list)
    parameters: list[ParameterInfo] = Field(default_factory=list)
    return_annotation: str | None = None
    docstring: str | None = None
    branches_count: int = Field(default=0, ge=0)
    raised_exceptions: list[str] = Field(default_factory=list)
    io_dependencies: list[str] = Field(default_factory=list)
    complexity_score: int = Field(default=1, ge=1)


class ClassSymbolInfo(BaseModel):
    """AST-extracted public class metadata."""

    model_config = ConfigDict(extra="forbid")

    name: str
    lineno: int = Field(ge=1)
    end_lineno: int = Field(ge=1)
    bases: list[str] = Field(default_factory=list)
    docstring: str | None = None
    methods: list[FunctionSymbolInfo] = Field(default_factory=list)


class BranchInfo(BaseModel):
    """AST-extracted control-flow branch inside the target module."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    kind: Literal["if", "elif", "match", "for", "while", "try", "except", "ternary", "bool_op"]
    lineno: int = Field(ge=1)
    condition_summary: str = ""


class ExceptionSpec(BaseModel):
    """AST-extracted exception raise site."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    exception_type: str
    lineno: int = Field(ge=1)
    condition_hint: str = ""


class IODependencyInfo(BaseModel):
    """AST-detected I/O or external collaborator dependency candidate for mocking."""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    kind: Literal["network", "subprocess", "filesystem", "database", "env", "time", "collaborator"]
    target: str
    lineno: int = Field(ge=1)
    suggested_mock_target: str = ""


class FixtureEvidence(BaseModel):
    """Existing pytest fixture discovered via static AST inspection."""

    model_config = ConfigDict(extra="forbid")

    name: str
    file_path: str
    lineno: int = Field(ge=1)
    scope: str = "function"


class ExistingTestConventions(BaseModel):
    """Existing pytest structure, imports, and fixtures discovered in the workspace."""

    model_config = ConfigDict(extra="forbid")

    test_framework: str = "pytest"
    test_directories: list[str] = Field(default_factory=list)
    existing_test_files: list[str] = Field(default_factory=list)
    conftest_files: list[str] = Field(default_factory=list)
    fixtures: list[FixtureEvidence] = Field(default_factory=list)
    import_style: str = "module_import"
    sample_test_snippet: str = ""


class SymbolGroup(BaseModel):
    """Bounded batch of target symbols for chunked analysis and generation on large modules."""

    model_config = ConfigDict(extra="forbid")

    group_id: str
    symbols: list[str] = Field(min_length=1)
    total_branches: int = Field(default=0, ge=0)
    rationale: str = ""


class ModuleASTAnalysis(BaseModel):
    """Complete pure-AST analysis of the target Python module and test conventions."""

    model_config = ConfigDict(extra="forbid")

    target_file: str
    import_module: str
    cov_target: str
    pythonpath_entries: list[str] = Field(default_factory=list)
    generated_test_path: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    total_lines: int = Field(ge=1)
    statement_lines: int = Field(ge=0)
    exports: list[str] = Field(default_factory=list)
    public_functions: list[FunctionSymbolInfo] = Field(default_factory=list)
    public_classes: list[ClassSymbolInfo] = Field(default_factory=list)
    branches: list[BranchInfo] = Field(default_factory=list)
    raised_exceptions: list[ExceptionSpec] = Field(default_factory=list)
    io_dependencies: list[IODependencyInfo] = Field(default_factory=list)
    existing_conventions: ExistingTestConventions = Field(default_factory=ExistingTestConventions)
    symbol_groups: list[SymbolGroup] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AssertionFinding(BaseModel):
    """Static AST assertion or anti-cheating finding on generated test code."""

    model_config = ConfigDict(extra="forbid")

    code: str
    severity: Literal["error", "warning"]
    test_name: str | None = None
    lineno: int | None = Field(default=None, ge=1)
    message: str


class FunctionAssertionReport(BaseModel):
    """Per-test-function assertion and target-call verification result."""

    model_config = ConfigDict(extra="forbid")

    test_name: str
    lineno: int = Field(ge=1)
    target_calls: list[str] = Field(default_factory=list)
    assert_count: int = Field(default=0, ge=0)
    raises_checked: list[str] = Field(default_factory=list)
    passed: bool
    findings: list[AssertionFinding] = Field(default_factory=list)


class AssertionCheckResult(BaseModel):
    """Aggregate static AST assertion quality result for a generated test file."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    test_count: int = Field(default=0, ge=0)
    valid_test_count: int = Field(default=0, ge=0)
    function_reports: list[FunctionAssertionReport] = Field(default_factory=list)
    findings: list[AssertionFinding] = Field(default_factory=list)


class CoverageSnapshot(BaseModel):
    """Verified module-level line coverage measurement."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    measured_file: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    num_statements: int = Field(ge=1)
    covered_statements: int = Field(ge=0)
    missing_lines: list[int] = Field(default_factory=list)
    excluded_lines: list[int] = Field(default_factory=list)
    percent_covered: float = Field(ge=0.0, le=100.0)
    measurement_mode: Literal["pytest_cov_json", "zero_tests_static_coverage"]
    pytest_exit_code: int
    command: list[str] = Field(default_factory=list)
    report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _validate_counts(self) -> CoverageSnapshot:
        if self.covered_statements > self.num_statements:
            raise ValueError("covered_statements cannot exceed num_statements")
        if any(line < 1 for line in self.missing_lines) or any(line < 1 for line in self.excluded_lines):
            raise ValueError("line numbers in missing_lines/excluded_lines must be >= 1")
        return self


class CoverageComparison(BaseModel):
    """Before/after module coverage comparison in percentage points."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    before: CoverageSnapshot
    after: CoverageSnapshot
    delta_percentage_points: float
    min_required_delta: float = Field(ge=0.0, le=100.0)
    threshold_attainable: bool
    threshold_met: bool

    @model_validator(mode="after")
    def _validate_comparison(self) -> CoverageComparison:
        if not math.isfinite(self.delta_percentage_points):
            raise ValueError("delta_percentage_points must be finite")
        if self.before.measured_file != self.after.measured_file:
            raise ValueError("CoverageComparison before/after measured_file mismatch")
        if self.before.source_sha256 != self.after.source_sha256:
            raise ValueError("CoverageComparison before/after source_sha256 mismatch")
        if self.before.num_statements != self.after.num_statements:
            raise ValueError("CoverageComparison before/after num_statements mismatch")
        expected_delta = round(self.after.percent_covered - self.before.percent_covered, 2)
        if abs(self.delta_percentage_points - expected_delta) > 0.02:
            raise ValueError("delta_percentage_points must match after.percent_covered - before.percent_covered")
        expected_attainable = (100.0 - self.before.percent_covered) >= (self.min_required_delta - 1e-9)
        if self.threshold_attainable != expected_attainable:
            raise ValueError("threshold_attainable is inconsistent with baseline headroom")
        expected_met = expected_attainable and (self.delta_percentage_points >= (self.min_required_delta - 1e-9))
        if self.threshold_met != expected_met:
            raise ValueError("threshold_met is inconsistent with delta and threshold_attainable")
        return self


class TestRunSummary(BaseModel):
    """Structured pytest execution summary."""

    __test__ = False

    model_config = ConfigDict(extra="forbid")

    status: Literal["passed", "failed", "timeout", "error"]
    exit_code: int | None = None
    collected: int = Field(default=0, ge=0)
    executed: int = Field(default=0, ge=0)
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    test_ids: list[str] = Field(default_factory=list)
    failures: list[FailedTest] = Field(default_factory=list)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    command: list[str] = Field(default_factory=list)


class BugReport(BaseModel):
    """Structured report for a genuine source defect exposed by spec-grounded tests."""

    model_config = ConfigDict(extra="forbid")

    bug_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    source_file: str = Field(min_length=1)
    source_line: int = Field(ge=1)
    target_symbol: str = Field(min_length=1)
    requirement_source: str = Field(min_length=1)
    requirement_excerpt: str = Field(min_length=1)
    expected_behavior: str = Field(min_length=1)
    actual_behavior: str = Field(min_length=1)
    reproduction_test_file: str = Field(min_length=1)
    reproduction_test_name: str = Field(min_length=1)
    reproduction_test_code: str = Field(min_length=1)
    traceback_excerpt: str = Field(min_length=1)
    evidence_refs: list[str] = Field(..., min_length=1)

    @field_validator(
        "bug_id",
        "run_id",
        "source_file",
        "target_symbol",
        "requirement_source",
        "requirement_excerpt",
        "expected_behavior",
        "actual_behavior",
        "reproduction_test_file",
        "reproduction_test_name",
        "reproduction_test_code",
        "traceback_excerpt",
        mode="before",
    )
    @classmethod
    def _require_non_blank(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("BugReport text fields must be non-empty strings")
        return value.strip()


class GeneratedTestFileDraft(BaseModel):
    """Structured LLM output for generating or repairing a pytest module."""

    model_config = ConfigDict(extra="forbid")

    test_file_content: str = Field(..., min_length=1)
    target_symbols_covered: list[str] = Field(default_factory=list)
    mocked_dependencies: list[str] = Field(default_factory=list)
    rationale: str = Field(default="")


class FailureTriageDecision(BaseModel):
    """Structured LLM output classifying a test failure against oracle evidence."""

    model_config = ConfigDict(extra="forbid")

    classification: Literal["wrong_test", "genuine_source_bug", "inconclusive"]
    failing_test_name: str = Field(..., min_length=1)
    target_symbol: str = Field(default="")
    source_line: int | None = Field(default=None, ge=1)
    requirement_source: str = Field(default="")
    requirement_excerpt: str = Field(default="")
    expected_behavior: str = Field(default="")
    actual_behavior: str = Field(default="")
    reasoning: str = Field(default="")


class RepairAttempt(BaseModel):
    """Record of one bounded repair iteration."""

    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=1)
    trigger: Literal["assertion_quality", "test_failure", "insufficient_coverage", "schema_error"]
    reason: str
    failing_tests: list[str] = Field(default_factory=list)
    action_taken: str


class WorkspaceInvarianceProof(BaseModel):
    """Cryptographic proof that preexisting source and test files remained untouched."""

    model_config = ConfigDict(extra="forbid")

    verified: bool
    target_source_sha256_before: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_source_sha256_after: str = Field(pattern=r"^[0-9a-f]{64}$")
    preexisting_file_count: int = Field(ge=0)
    modified_preexisting_files: list[str] = Field(default_factory=list)
    deleted_preexisting_files: list[str] = Field(default_factory=list)
    unexpected_new_files: list[str] = Field(default_factory=list)
    run_created_test_file: str | None = None

    @model_validator(mode="after")
    def _validate_verified(self) -> WorkspaceInvarianceProof:
        is_clean = (
            self.target_source_sha256_before == self.target_source_sha256_after
            and not self.modified_preexisting_files
            and not self.deleted_preexisting_files
            and not self.unexpected_new_files
        )
        if self.verified and not is_clean:
            raise ValueError("WorkspaceInvarianceProof.verified cannot be True when workspace mutations exist")
        return self


MutantOutcome = Literal["killed", "survived", "invalid", "timeout", "error"]


class MutantRecord(BaseModel):
    """Execution outcome for a single pure-AST source mutant."""

    model_config = ConfigDict(extra="forbid")

    mutant_id: str = Field(min_length=1)
    lineno: int = Field(ge=1)
    operator: str = Field(min_length=1)
    description: str = Field(min_length=1)
    outcome: MutantOutcome
    exit_code: int | None = None
    duration_seconds: float = Field(default=0.0, ge=0.0)


class MutationSummary(BaseModel):
    """Aggregate result of an opt-in, bounded pure-AST mutation check."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    status: Literal[
        "completed",
        "budget_exhausted",
        "skipped_invalid_baseline",
        "skipped_no_mutants",
        "disabled",
    ]
    target_file: str
    total_generated: int = Field(default=0, ge=0)
    killed: int = Field(default=0, ge=0)
    survived: int = Field(default=0, ge=0)
    invalid: int = Field(default=0, ge=0)
    timeout: int = Field(default=0, ge=0)
    error: int = Field(default=0, ge=0)
    evaluated_denominator: int = Field(default=0, ge=0)
    score_formula: str = Field(default="killed / (killed + survived)")
    mutation_score: float | None = Field(default=None, ge=0.0, le=1.0)
    duration_seconds: float = Field(default=0.0, ge=0.0)
    notes: list[str] = Field(default_factory=list)
    mutants: list[MutantRecord] = Field(default_factory=list)


class TestGenerationReport(BaseModel):
    """Final structured output returned by TestGenerationAgent and entry points."""

    __test__ = False

    model_config = ConfigDict(extra="forbid")

    status: TestGenerationStatus
    error_code: str | None = None
    message: str
    run_id: str
    target_file: str
    import_module: str = ""
    generated_test_path: str | None = None
    generated_test_source: str = ""
    generated_test_diff: str = ""
    ast_analysis: ModuleASTAnalysis | None = None
    assertion_check: AssertionCheckResult | None = None
    baseline_tests: TestRunSummary | None = None
    generated_tests_run: TestRunSummary | None = None
    full_suite_run: TestRunSummary | None = None
    coverage: CoverageComparison | None = None
    bug_reports: list[BugReport] = Field(default_factory=list)
    repair_history: list[RepairAttempt] = Field(default_factory=list)
    invariance: WorkspaceInvarianceProof | None = None
    mutation: MutationSummary | None = None
    summary_markdown: str = ""
    warnings: list[str] = Field(default_factory=list)
    trace: list[dict[str, Any]] = Field(default_factory=list)
