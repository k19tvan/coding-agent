"""Strict Pydantic data contracts and error types for UC-09 (T14 Release Notes & PR Description)."""

from __future__ import annotations

from datetime import date as _date
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_system.analysis.contracts import PublicAPIDiff

_MEANINGLESS_VALUES = frozenset({
    "todo",
    "tbd",
    "n/a",
    "na",
    "none",
    "null",
    "placeholder",
    "...",
    "xxx",
})

_HEX_REF_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_ISSUE_REF_RE = re.compile(r"^(?:#[A-Za-z0-9_.-]+|[A-Za-z][A-Za-z0-9_-]*-\d+|\d+)$")
MAX_REQUEST_ID_LEN = 128
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_WINDOWS_RESERVED_DEVICES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def validate_request_id(raw: Any, *, field_name: str = "request_id") -> str:
    """Validate an external correlation ID without allowing path separators, traversal, or control chars."""
    if not isinstance(raw, str) or isinstance(raw, bool):
        raise ValueError(f"'{field_name}' must be a string")
    if not raw:
        raise ValueError(f"'{field_name}' cannot be empty")
    if raw != raw.strip():
        raise ValueError(f"'{field_name}' cannot contain leading or trailing whitespace")
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        raise ValueError(f"'{field_name}' cannot contain whitespace or control characters")
    if len(raw) > MAX_REQUEST_ID_LEN:
        raise ValueError(f"'{field_name}' exceeds maximum length of {MAX_REQUEST_ID_LEN} characters")
    if "/" in raw or "\\" in raw or ":" in raw or ".." in raw:
        raise ValueError(
            f"'{field_name}' cannot contain path separators, ':', or '..' traversal sequences"
        )
    if raw.startswith((".", "-")) or raw.endswith((".", "-")):
        raise ValueError(f"'{field_name}' cannot start or end with '.' or '-'")
    stem = raw.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_DEVICES:
        raise ValueError(f"'{field_name}' cannot use reserved device identifier {stem!r}")
    if not _SAFE_REQUEST_ID_RE.fullmatch(raw):
        raise ValueError(
            f"'{field_name}' may only contain ASCII letters, digits, '.', '_', and '-' (1-{MAX_REQUEST_ID_LEN} chars)"
        )
    return raw


def strip_python_comment(line: str) -> str:
    """Strip inline or full-line Python `#` comments while respecting string literals and escapes."""
    if "#" not in line:
        return line
    idx = 0
    n = len(line)
    quote: str | None = None
    while idx < n:
        ch = line[idx]
        if quote is not None:
            if ch == "\\":
                idx += 2
                continue
            if len(quote) == 3:
                if line.startswith(quote, idx):
                    quote = None
                    idx += 3
                    continue
            elif ch == quote:
                quote = None
            idx += 1
            continue

        if ch in ("'", '"'):
            if line.startswith(ch * 3, idx):
                quote = ch * 3
                idx += 3
            else:
                quote = ch
                idx += 1
            continue
        if ch == "#":
            return line[:idx]
        idx += 1
    return line


ComparisonMode = Literal["merge_base", "two_dot"]
UncommittedMode = Literal["none", "staged", "working_tree"]
ChangedFileStatus = Literal[
    "added",
    "modified",
    "deleted",
    "renamed",
    "copied",
    "type_changed",
    "unparseable",
]
EvidenceKind = Literal["commit", "file_diff", "issue", "api_change", "test_run", "repo_doc"]
MotivationStatus = Literal["grounded", "inferred_from_diff", "not_provided"]
TestingStatus = Literal[
    "verified_passed",
    "verified_failed",
    "tests_modified_not_executed",
    "not_verified",
]
RisksStatus = Literal["identified", "none_identified_in_diff", "not_verified"]
RollbackStatus = Literal["not_executed_plan_only", "not_provided"]
ReleaseErrorCode = Literal[
    "invalid_request",
    "invalid_git_ref",
    "empty_diff",
    "evidence_limit_exceeded",
    "skill_error",
    "llm_error",
    "validation_exhausted",
    "internal_error",
]


class ReleaseNotesError(ValueError):
    """Typed domain exception for UC-09 evidence collection and request validation."""

    def __init__(
        self,
        message: str,
        *,
        code: ReleaseErrorCode = "invalid_request",
        bundle: ReleaseEvidenceBundle | None = None,
    ) -> None:
        super().__init__(message)
        self.code: ReleaseErrorCode = code
        self.bundle: ReleaseEvidenceBundle | None = bundle


def normalize_issue_id(raw: str) -> str:
    """Normalize an issue identifier consistently (e.g. '42' -> '#42', '#42' -> '#42', 'BUG-001' -> 'BUG-001')."""
    if not isinstance(raw, str):
        raise ValueError("Issue ID must be a string")
    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Issue ID must not be empty")
    if cleaned.isdigit():
        return f"#{cleaned}"
    if cleaned.startswith("#"):
        body = cleaned[1:].strip()
        if not body or not re.fullmatch(r"[A-Za-z0-9_.-]+", body):
            raise ValueError(f"Invalid issue ID format: {raw!r}")
        return f"#{body}"
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*-\d+", cleaned):
        return cleaned
    raise ValueError(
        f"Invalid issue ID '{raw}': expected '#<id>', '<number>', or '<KEY>-<number>'"
    )


def _require_meaningful_str(value: Any, field_name: str, *, min_len: int = 1) -> str:
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    stripped = value.strip()
    if len(stripped) < min_len:
        raise ValueError(f"'{field_name}' must contain at least {min_len} non-whitespace character(s)")
    if stripped.casefold() in _MEANINGLESS_VALUES:
        raise ValueError(f"'{field_name}' cannot be a placeholder value ({stripped!r})")
    return stripped


def _validate_ref_token(value: Any, field_name: str = "ref") -> str:
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"'{field_name}' cannot be empty")
    if _HEX_REF_RE.fullmatch(cleaned):
        return cleaned.lower()
    if _ISSUE_REF_RE.fullmatch(cleaned):
        return normalize_issue_id(cleaned)
    raise ValueError(
        f"Invalid reference '{cleaned}' in '{field_name}': must be a 7-40 char hex commit SHA or valid issue ID"
    )


def _normalize_rel_file_path(value: Any, field_name: str = "file_path") -> str:
    if not isinstance(value, str):
        raise ValueError(f"'{field_name}' must be a string")
    cleaned = value.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned:
        raise ValueError(f"'{field_name}' cannot be empty")
    if "\x00" in cleaned or cleaned.startswith(("/", "~")) or (len(cleaned) >= 2 and cleaned[1] == ":"):
        raise ValueError(f"'{field_name}' must be a relative repository path, got {value!r}")
    parts = cleaned.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"'{field_name}' contains invalid path segments: {value!r}")
    return cleaned


class LinkedIssueInput(BaseModel):
    """Structured issue context provided as input to UC-09 (ID + title + body, never bare numbers)."""

    model_config = ConfigDict(extra="forbid")

    issue_id: str = Field(..., description="Issue identifier, e.g. '#42' or 'BUG-001'")
    title: str = Field(..., description="Issue title")
    body: str = Field(default="", description="Detailed issue description / problem statement")

    @field_validator("issue_id", mode="before")
    @classmethod
    def _check_id(cls, value: Any) -> str:
        return normalize_issue_id(value)

    @field_validator("title", mode="before")
    @classmethod
    def _check_title(cls, value: Any) -> str:
        return _require_meaningful_str(value, "title", min_len=3)

    @field_validator("body", mode="before")
    @classmethod
    def _check_body(cls, value: Any) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("'body' must be a string")
        return value.strip()


class TestExecutionEvidence(BaseModel):
    """Optional verified test execution evidence passed into UC-09."""

    model_config = ConfigDict(extra="forbid")

    command: str = Field(..., description="Exact test command that was executed")
    status: Literal["passed", "failed", "partial", "timeout", "error"]
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    summary: str = Field(default="", description="Short factual summary of test output")

    @field_validator("command", mode="before")
    @classmethod
    def _check_cmd(cls, value: Any) -> str:
        return _require_meaningful_str(value, "command", min_len=2)


class ReleaseNotesRequest(BaseModel):
    """Input contract for UC-09 PR description and Keep-a-Changelog generation."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(..., description="Path to the target Git repository")
    base_ref: str = Field(default="HEAD~1", description="Base commit, tag, or branch reference")
    head_ref: str = Field(default="HEAD", description="Head commit, tag, or branch reference")
    comparison_mode: ComparisonMode = Field(
        default="merge_base",
        description="Compute PR diff from merge-base(base_ref, head_ref) or direct two-dot base_ref..head_ref",
    )
    include_uncommitted: UncommittedMode = Field(
        default="none",
        description="Whether to include staged or working-tree changes in addition to committed range",
    )
    issues: list[LinkedIssueInput] = Field(
        default_factory=list,
        description="Linked issues with ID, title, and body",
    )
    version_tag: str = Field(
        default="Unreleased",
        description="Target changelog version heading (e.g. 'Unreleased' or 'v0.4.0')",
    )
    release_date: str | None = Field(
        default=None,
        description="Optional ISO release date YYYY-MM-DD when version_tag is a release version",
    )
    test_evidence: TestExecutionEvidence | None = Field(
        default=None,
        description="Verified test execution evidence; when None, testing must be marked unverified",
    )
    request_id: str | None = Field(default=None, description="Optional caller request ID")

    @field_validator("repo_path", mode="before")
    @classmethod
    def _check_repo_path(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError("'repo_path' must be a non-empty path string")
        return value.strip()

    @field_validator("base_ref", "head_ref", mode="before")
    @classmethod
    def _check_git_ref(cls, value: Any, info: Any) -> str:
        fname = str(info.field_name)
        if not isinstance(value, str):
            raise ValueError(f"'{fname}' must be a string")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(f"'{fname}' cannot be empty")
        if cleaned.startswith("-"):
            raise ValueError(f"'{fname}' must not start with '-' (option injection blocked)")
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
            raise ValueError(f"'{fname}' cannot contain whitespace or control characters")
        if ".." in cleaned or "@{" in cleaned or ":" in cleaned or "\\" in cleaned:
            raise ValueError(f"'{fname}' must be a single commit/branch/tag revision, not a range or refspec")
        return cleaned

    @field_validator("version_tag", mode="before")
    @classmethod
    def _check_version_tag(cls, value: Any) -> str:
        if value is None:
            return "Unreleased"
        return _require_meaningful_str(value, "version_tag", min_len=1)

    @field_validator("release_date", mode="before")
    @classmethod
    def _check_release_date(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
            raise ValueError("'release_date' must match YYYY-MM-DD when provided")
        cleaned = value.strip()
        try:
            _date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError(f"'release_date' must be a valid calendar date YYYY-MM-DD: {exc}") from exc
        return cleaned

    @field_validator("request_id", mode="before")
    @classmethod
    def _check_request_id(cls, value: Any) -> str | None:
        if value is None:
            return None
        return validate_request_id(value, field_name="request_id")


class CommitRecord(BaseModel):
    """Collected Git commit metadata within the resolved base..head range."""

    model_config = ConfigDict(extra="forbid")

    sha: str = Field(..., min_length=40, max_length=40)
    short_sha: str = Field(..., min_length=7, max_length=40)
    subject: str
    body: str = ""
    author_name: str = ""
    authored_date: str = ""
    files_touched: list[str] = Field(default_factory=list)


class DiffHunkEvidence(BaseModel):
    """Parsed unified diff hunk for grounding verification."""

    model_config = ConfigDict(extra="forbid")

    header: str = ""
    old_start: int = Field(default=0, ge=0)
    old_count: int = Field(default=0, ge=0)
    new_start: int = Field(default=0, ge=0)
    new_count: int = Field(default=0, ge=0)
    added_lines: list[str] = Field(default_factory=list)
    removed_lines: list[str] = Field(default_factory=list)
    snippet: str = ""
    snippet_truncated: bool = False


class ChangedFileRecord(BaseModel):
    """Collected file change record between effective_base_sha and resolved_head_sha."""

    model_config = ConfigDict(extra="forbid")

    path: str
    old_path: str | None = None
    status: ChangedFileStatus
    is_binary: bool = False
    is_doc: bool = False
    is_test: bool = False
    is_python: bool = False
    lines_added: int = Field(default=0, ge=0)
    lines_removed: int = Field(default=0, ge=0)
    hunks: list[DiffHunkEvidence] = Field(default_factory=list)
    commit_shas: list[str] = Field(default_factory=list)
    symbols_touched: list[str] = Field(default_factory=list)
    truncated: bool = False
    preview_truncated: bool = False


class EvidenceItem(BaseModel):
    """Discrete addressable evidence item for claim binding."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(..., min_length=3)
    kind: EvidenceKind
    refs: list[str] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    summary: str = ""


class ReleaseEvidenceBundle(BaseModel):
    """Complete evidence snapshot collected from Git, AST diff, and user inputs."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str
    requested_base_ref: str
    requested_head_ref: str
    resolved_base_sha: str
    effective_base_sha: str
    resolved_head_sha: str
    comparison_mode: ComparisonMode = "merge_base"
    include_uncommitted: UncommittedMode = "none"
    version_tag: str = "Unreleased"
    release_date: str | None = None
    commits: list[CommitRecord] = Field(default_factory=list)
    changed_files: list[ChangedFileRecord] = Field(default_factory=list)
    issues: list[LinkedIssueInput] = Field(default_factory=list)
    test_evidence: TestExecutionEvidence | None = None
    api_diff: PublicAPIDiff = Field(default_factory=PublicAPIDiff)
    evidence_items: list[EvidenceItem] = Field(default_factory=list)
    repo_conventions_excerpt: str = ""
    truncated: bool = False
    truncation_notes: list[str] = Field(default_factory=list)
    preview_truncated: bool = False
    preview_truncation_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GroundedClaim(BaseModel):
    """A single factual claim backed by explicit commit/issue references and changed files."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., description="Factual statement grounded in diff, commit, or issue evidence")
    refs: list[str] = Field(..., min_length=1, description="At least one commit SHA or input issue ID")
    files: list[str] = Field(
        default_factory=list,
        description="Changed repository file paths supporting this claim",
    )
    evidence_ids: list[str] = Field(
        default_factory=list,
        description="Optional EvidenceItem IDs from the evidence bundle",
    )

    @field_validator("text", mode="before")
    @classmethod
    def _check_text(cls, value: Any) -> str:
        return _require_meaningful_str(value, "text", min_len=5)

    @field_validator("refs", mode="before")
    @classmethod
    def _check_refs(cls, value: Any) -> list[str]:
        if not isinstance(value, list) or not value:
            raise ValueError("'refs' must be a non-empty list of commit SHAs or issue IDs")
        cleaned = [_validate_ref_token(item, f"refs[{i}]") for i, item in enumerate(value)]
        return list(dict.fromkeys(cleaned))

    @field_validator("files", mode="before")
    @classmethod
    def _check_files(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'files' must be a list of relative file paths")
        cleaned = [_normalize_rel_file_path(item, f"files[{i}]") for i, item in enumerate(value)]
        return list(dict.fromkeys(cleaned))

    @field_validator("evidence_ids", mode="before")
    @classmethod
    def _check_ev_ids(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'evidence_ids' must be a list of strings")
        return list(dict.fromkeys(_require_meaningful_str(v, f"evidence_ids[{i}]") for i, v in enumerate(value)))


class MotivationSection(BaseModel):
    """Motivation section of a PR description."""

    model_config = ConfigDict(extra="forbid")

    status: MotivationStatus
    claims: list[GroundedClaim] = Field(default_factory=list)
    note: str | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> MotivationSection:
        if self.status in ("grounded", "inferred_from_diff") and not self.claims:
            raise ValueError(f"motivation.claims must be non-empty when status='{self.status}'")
        if self.status == "not_provided" and not (self.note and self.note.strip()):
            raise ValueError("motivation.note is required when status='not_provided'")
        return self


class TestingSection(BaseModel):
    """Testing and verification section of a PR description."""

    model_config = ConfigDict(extra="forbid")

    status: TestingStatus
    claims: list[GroundedClaim] = Field(default_factory=list)
    verification_note: str = Field(
        ...,
        description="Explicit note stating whether tests were executed or remain unverified",
    )

    @field_validator("verification_note", mode="before")
    @classmethod
    def _check_note(cls, value: Any) -> str:
        return _require_meaningful_str(value, "verification_note", min_len=5)


class RisksSection(BaseModel):
    """Risks and breaking-changes section of a PR description."""

    model_config = ConfigDict(extra="forbid")

    status: RisksStatus
    claims: list[GroundedClaim] = Field(default_factory=list)
    breaking_changes: list[GroundedClaim] = Field(default_factory=list)
    note: str | None = None

    @model_validator(mode="after")
    def _check_consistency(self) -> RisksSection:
        if self.status == "identified" and not (self.claims or self.breaking_changes):
            raise ValueError(
                "risks.claims or risks.breaking_changes must be non-empty when status='identified'"
            )
        if self.status == "none_identified_in_diff" and self.breaking_changes:
            raise ValueError(
                "risks.breaking_changes must be empty when status='none_identified_in_diff'"
            )
        return self


class RollbackSection(BaseModel):
    """Rollback plan section of a PR description (plan only, never falsely claimed as executed)."""

    model_config = ConfigDict(extra="forbid")

    status: RollbackStatus = "not_executed_plan_only"
    strategy: str = Field(..., description="Concrete rollback plan grounded in actual commits/files")
    refs: list[str] = Field(default_factory=list, description="Commit SHAs or issue IDs for rollback")

    @field_validator("strategy", mode="before")
    @classmethod
    def _check_strategy(cls, value: Any) -> str:
        return _require_meaningful_str(value, "strategy", min_len=5)

    @field_validator("refs", mode="before")
    @classmethod
    def _check_refs(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'rollback.refs' must be a list")
        return list(dict.fromkeys(_validate_ref_token(v, f"rollback.refs[{i}]") for i, v in enumerate(value)))

    @model_validator(mode="after")
    def _check_consistency(self) -> RollbackSection:
        if self.status == "not_executed_plan_only" and not self.refs:
            raise ValueError("'rollback.refs' must be non-empty when status='not_executed_plan_only'")
        return self


class PRDescription(BaseModel):
    """Structured pull request description for UC-09."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., description="Concise PR title grounded in actual changes")
    summary: list[GroundedClaim] = Field(..., min_length=1, description="What changed in this PR")
    motivation: MotivationSection = Field(..., description="Why the change was made")
    testing: TestingSection = Field(..., description="How the change was tested or unverified status")
    risks: RisksSection = Field(..., description="Risks and backward-incompatible changes")
    rollback: RollbackSection = Field(..., description="Rollback plan (not executed)")
    references: list[str] = Field(..., min_length=1, description="Commit SHAs and input issue IDs")

    @field_validator("title", mode="before")
    @classmethod
    def _check_title(cls, value: Any) -> str:
        return _require_meaningful_str(value, "title", min_len=5)

    @field_validator("references", mode="before")
    @classmethod
    def _check_references(cls, value: Any) -> list[str]:
        if not isinstance(value, list) or not value:
            raise ValueError("'references' must be a non-empty list")
        return list(dict.fromkeys(_validate_ref_token(v, f"references[{i}]") for i, v in enumerate(value)))


class ChangelogItem(BaseModel):
    """A single Keep-a-Changelog bullet item with mandatory traceability refs."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., description="User-facing or developer-facing change description")
    refs: list[str] = Field(..., min_length=1, description="Commit SHAs and/or input issue IDs")
    files: list[str] = Field(default_factory=list, description="Changed file paths backing this item")
    evidence_ids: list[str] = Field(default_factory=list)
    breaking: bool = Field(default=False, description="True if this item describes a breaking change")

    @field_validator("text", mode="before")
    @classmethod
    def _check_text(cls, value: Any) -> str:
        return _require_meaningful_str(value, "text", min_len=5)

    @field_validator("refs", mode="before")
    @classmethod
    def _check_refs(cls, value: Any) -> list[str]:
        if not isinstance(value, list) or not value:
            raise ValueError("'refs' must be a non-empty list")
        return list(dict.fromkeys(_validate_ref_token(v, f"refs[{i}]") for i, v in enumerate(value)))

    @field_validator("files", mode="before")
    @classmethod
    def _check_files(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'files' must be a list of relative file paths")
        return list(dict.fromkeys(_normalize_rel_file_path(v, f"files[{i}]") for i, v in enumerate(value)))

    @field_validator("evidence_ids", mode="before")
    @classmethod
    def _check_ev_ids(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("'evidence_ids' must be a list of strings")
        return list(dict.fromkeys(_require_meaningful_str(v, f"evidence_ids[{i}]") for i, v in enumerate(value)))


class ChangelogEntry(BaseModel):
    """Structured Keep-a-Changelog entry with all six standard categories."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(default="Unreleased")
    release_date: str | None = Field(default=None)
    added: list[ChangelogItem] = Field(default_factory=list)
    changed: list[ChangelogItem] = Field(default_factory=list)
    fixed: list[ChangelogItem] = Field(default_factory=list)
    removed: list[ChangelogItem] = Field(default_factory=list)
    deprecated: list[ChangelogItem] = Field(default_factory=list)
    security: list[ChangelogItem] = Field(default_factory=list)

    @field_validator("version", mode="before")
    @classmethod
    def _check_version(cls, value: Any) -> str:
        if value is None:
            return "Unreleased"
        return _require_meaningful_str(value, "version", min_len=1)

    @field_validator("release_date", mode="before")
    @classmethod
    def _check_release_date(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
            raise ValueError("'release_date' must match YYYY-MM-DD when provided")
        cleaned = value.strip()
        try:
            _date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError(f"'release_date' must be a valid calendar date YYYY-MM-DD: {exc}") from exc
        return cleaned

    def all_items_by_category(self) -> dict[str, list[ChangelogItem]]:
        return {
            "added": self.added,
            "changed": self.changed,
            "deprecated": self.deprecated,
            "removed": self.removed,
            "fixed": self.fixed,
            "security": self.security,
        }

    def total_items(self) -> int:
        return sum(len(items) for items in self.all_items_by_category().values())


class ReleaseNotesDraft(BaseModel):
    """Combined structured LLM output validated before Markdown rendering."""

    model_config = ConfigDict(extra="forbid")

    pr_description: PRDescription
    changelog_entry: ChangelogEntry


class ReleaseNotesValidationReport(BaseModel):
    """Output of GroundingValidator against the collected ReleaseEvidenceBundle."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checked_claims_count: int = Field(default=0, ge=0)
    verified_refs: list[str] = Field(default_factory=list)
    verified_files: list[str] = Field(default_factory=list)


class ReleaseNotesReport(BaseModel):
    """Final report returned by the UC-09 ReleaseNotesAgent."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "failed"]
    run_id: str
    is_offline: bool = True
    llm_provider: str = "fake"
    llm_model: str = "offline-release-notes"
    skill_name: str = "release-note-generation"
    skill_version: str = ""
    requested_base_ref: str = ""
    requested_head_ref: str = ""
    base_sha: str = ""
    effective_base_sha: str = ""
    head_sha: str = ""
    pr_description: PRDescription | None = None
    changelog_entry: ChangelogEntry | None = None
    pr_markdown: str = ""
    changelog_markdown: str = ""
    api_diff: PublicAPIDiff | None = None
    validation: ReleaseNotesValidationReport | None = None
    error_code: ReleaseErrorCode | None = None
    message: str = ""
    warnings: list[str] = Field(default_factory=list)
    trace: list[dict[str, Any]] = Field(default_factory=list)
