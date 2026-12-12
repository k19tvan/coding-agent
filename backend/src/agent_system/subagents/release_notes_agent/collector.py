"""Scoped, read-only Git evidence collector for UC-09 (T14 PR Description & Changelog Generation).

Responsibilities:
- Build a least-privilege read-only `ToolRegistry` (`build_release_notes_registry`).
- Resolve & snapshot `base_ref`, `effective_base_sha`, and `head_ref` into immutable 40-char SHAs.
- Paginate commit metadata deterministically (enforcing `MAX_COMMITS = 500`, never silently dropping commits).
- Collect file statuses, renames, unified diff hunks (with per-file fallback when overall diff truncates),
  historical Python blobs via `git_show_file`, and AST-based `PublicAPIDiff`.
- Scrub secret-looking tokens from untrusted commit messages, diff snippets, and issue inputs.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any
from uuid import uuid4

from unidiff import PatchSet

from agent_system.analysis.contracts import PublicAPIDiff
from agent_system.analysis.public_api import public_api_diff, public_api_snapshot
from agent_system.core.contracts import (
    GitOutput,
    GitReadInput,
    GitResolveRefsInput,
    GitResolveRefsOutput,
    GitShowFileInput,
    GitShowFileOutput,
    ListFilesInput,
    ListFilesOutput,
    ReadFileInput,
    ReadFileOutput,
    SearchCodeInput,
    SearchCodeOutput,
)
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.issue_agent.tools import git_tools
from agent_system.subagents.issue_agent.tools.list_files import list_files
from agent_system.subagents.issue_agent.tools.read_file import read_file
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry
from agent_system.subagents.issue_agent.tools.search_code import search_code
from agent_system.subagents.release_notes_agent.contracts import (
    ChangedFileRecord,
    ChangedFileStatus,
    CommitRecord,
    DiffHunkEvidence,
    EvidenceItem,
    LinkedIssueInput,
    ReleaseEvidenceBundle,
    ReleaseNotesError,
    ReleaseNotesRequest,
    TestExecutionEvidence,
    UncommittedMode,
    strip_python_comment,
    validate_request_id,
)

RELEASE_NOTES_SKILL_TOOLS: frozenset[str] = frozenset({
    "list_files",
    "read_file",
    "search_code",
    "git_log",
    "git_diff",
})

RELEASE_NOTES_COLLECTOR_TOOLS: frozenset[str] = frozenset({
    "list_files",
    "read_file",
    "search_code",
    "git_log",
    "git_diff",
    "git_resolve_refs",
    "git_show_file",
})

DEFAULT_AUDIT_SUBDIR = "se373-uc09-audit"
MAX_COMMITS = 500
COMMIT_PAGE_SIZE = 100
MAX_DIFF_CHARS = 200_000
MAX_LOG_CHARS = 500_000
MAX_BLOB_BYTES = 200_000
_MAX_HUNKS_PER_FILE = 60
_MAX_HUNK_LINES = 200
_MAX_SNIPPET_CHARS = 1_500

_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|$)",
    re.DOTALL,
)
_AUTH_HEADER_RE = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)
_NON_PYTHON_CODE_EXTENSIONS = frozenset({
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".java",
    ".c",
    ".cpp",
    ".cc",
    ".h",
    ".hpp",
    ".cs",
    ".rb",
    ".php",
    ".swift",
    ".kt",
    ".kts",
    ".scala",
    ".proto",
    ".graphql",
})
_PY_DEF_OR_CLASS_RE = re.compile(r"\b(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_PY_LINE_DEF_RE = re.compile(r"^\s*(?:async\s+def|def|class)\s+([A-Za-z_][A-Za-z0-9_]*)")
_PY_CONST_ASSIGN_RE = re.compile(r"^([A-Z][A-Z0-9_]{1,})\s*(?::[^=]+)?=(?!=)")
_MD_HEADING_RE = re.compile(r"^\s*#{1,6}\s+(.+?)\s*$")
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?:\s*(.*))?$")

_DOC_DIRS = frozenset({"docs", "doc", "documentation", "documentations"})
_DOC_STEM_PREFIXES = (
    "README",
    "CHANGELOG",
    "CHANGES",
    "HISTORY",
    "RELEASE",
    "LICENSE",
    "COPYING",
    "CONTRIBUTING",
    "SECURITY",
    "AUTHORS",
)
_TEST_DIRS = frozenset({"tests", "test", "__tests__"})

__all__ = [
    "COMMIT_PAGE_SIZE",
    "DEFAULT_AUDIT_SUBDIR",
    "MAX_BLOB_BYTES",
    "MAX_COMMITS",
    "MAX_DIFF_CHARS",
    "RELEASE_NOTES_COLLECTOR_TOOLS",
    "RELEASE_NOTES_SKILL_TOOLS",
    "build_release_notes_registry",
    "collect_release_evidence",
    "resolve_git_worktree_root",
]


from .collector_git import resolve_git_worktree_root


from .collector_diff import _redact_evidence_text


from .collector_diff import _unquote_git_path


from .collector_diff import _is_python_path


from .collector_diff import _is_test_path


from .collector_diff import _is_doc_path


def _default_audit_root() -> Path:
    """Return the default OS temporary subdirectory for UC-09 audit journals."""
    return Path(tempfile.gettempdir()) / DEFAULT_AUDIT_SUBDIR


def _resolve_confined_audit_path(*, audit_root: str | Path | None = None) -> Path:
    """Resolve a symlink-free audit JSONL file path with a server-side UUID basename."""
    if isinstance(audit_root, str) and (not audit_root.strip() or "\x00" in audit_root):
        raise ReleaseNotesError(
            "Audit root must be a non-empty directory path without null bytes.",
            code="invalid_request",
        )
    try:
        raw_root = (
            Path(audit_root).expanduser()
            if audit_root is not None
            else _default_audit_root().expanduser()
        )
        if any(p.is_symlink() for p in (raw_root, *raw_root.parents)):
            raise ReleaseNotesError(
                "Audit root must not contain or traverse symlinks.",
                code="invalid_request",
            )
        resolved_root = raw_root.resolve()
        if resolved_root.exists() and not resolved_root.is_dir():
            raise ReleaseNotesError(
                "Audit root must be a directory.",
                code="invalid_request",
            )
        # Never embed caller-controlled run_id or request_id characters in the audit path.
        basename = f"audit-{uuid4().hex}.jsonl"
        candidate = resolved_root / basename
        if candidate.is_symlink():
            raise ReleaseNotesError(
                "Audit log file path must not be a symlink.",
                code="invalid_request",
            )
        resolved_file = candidate.resolve()
        if resolved_file.parent != resolved_root or not resolved_file.is_relative_to(resolved_root):
            raise ReleaseNotesError(
                "Audit log path escaped resolved audit root.",
                code="invalid_request",
            )
    except ReleaseNotesError:
        raise
    except (OSError, RuntimeError, ValueError) as exc:
        raise ReleaseNotesError(
            f"Invalid audit root '{audit_root}': {exc}",
            code="invalid_request",
        ) from exc
    return resolved_file


def build_release_notes_registry(
    *,
    workspace_root: str | Path | None = None,
    run_id: str | None = None,
    audit_logger: AuditLogger | None = None,
    audit_root: str | Path | None = None,
) -> ToolRegistry:
    """Create a read-only `ToolRegistry` containing strictly UC-09 inspection tools."""
    if run_id is not None:
        try:
            effective_run_id = validate_request_id(run_id, field_name="run_id")
        except ValueError as exc:
            raise ReleaseNotesError(str(exc), code="invalid_request") from exc
    else:
        effective_run_id = f"uc09-{uuid4().hex[:12]}"

    if audit_logger is None:
        audit_path = _resolve_confined_audit_path(audit_root=audit_root)
        audit_logger = AuditLogger(audit_path)

    registry = ToolRegistry(
        workspace_root=workspace_root,
        run_id=effective_run_id,
        audit_logger=audit_logger,
    )

    registry.register(
        name="list_files",
        fn=list_files,
        description="List non-ignored repository files inside workspace_root.",
        input_schema=ListFilesInput,
        output_schema=ListFilesOutput,
        action_type="list_files",
    )
    registry.register(
        name="read_file",
        fn=read_file,
        description="Read text contents of a repository file inside workspace_root.",
        input_schema=ReadFileInput,
        output_schema=ReadFileOutput,
        action_type="read_file",
    )
    registry.register(
        name="search_code",
        fn=search_code,
        description="Search literal strings or regular expressions inside workspace_root.",
        input_schema=SearchCodeInput,
        output_schema=SearchCodeOutput,
        action_type="search_code",
    )
    registry.register(
        name="git_log",
        fn=git_tools.git_log,
        description="Read commit history within workspace_root (oneline, medium, or structured format).",
        input_schema=GitReadInput,
        output_schema=GitOutput,
        action_type="git_log",
    )
    registry.register(
        name="git_diff",
        fn=git_tools.git_diff,
        description="Read unified diffs or --name-status summaries within workspace_root.",
        input_schema=GitReadInput,
        output_schema=GitOutput,
        action_type="git_diff",
    )
    registry.register(
        name="git_resolve_refs",
        fn=git_tools.git_resolve_refs,
        description="Resolve base and head Git references to full 40-char commit SHAs and merge-base.",
        input_schema=GitResolveRefsInput,
        output_schema=GitResolveRefsOutput,
        action_type="git_resolve_refs",
    )
    registry.register(
        name="git_show_file",
        fn=git_tools.git_show_file,
        description="Read a historical Git blob at commit_sha:file_path without checkout.",
        input_schema=GitShowFileInput,
        output_schema=GitShowFileOutput,
        action_type="git_show_file",
    )
    return registry


from .collector_git import _parse_structured_git_log


from .collector_git import _paginate_commits


from .collector_diff import _map_status_code


from .collector_diff import _parse_name_status_output


from .collector_diff import _extract_python_context_from_raw_hunk


from .collector_diff import _build_chunked_hunks


from .collector_diff import _apply_hunk_chunks_to_record


from .collector_diff import _extract_symbols_from_hunks


from .collector_diff import _populate_from_patch_text


from .collector_diff import _populate_from_patch_fallback


from .collector_api import _collect_python_api_diff


from .collector_api import _merge_api_symbols_into_files


from .collector_tests import _build_evidence_items, _sanitize_input_evidence


def collect_release_evidence(
    request: ReleaseNotesRequest,
    registry: Any | None = None,
    *,
    allow_incomplete: bool = False,
) -> ReleaseEvidenceBundle:
    """Collect an immutable, secret-redacted `ReleaseEvidenceBundle` for `request` via read-only tools."""
    if not isinstance(request, ReleaseNotesRequest):
        try:
            request = ReleaseNotesRequest.model_validate(request)
        except Exception as exc:
            raise ReleaseNotesError(f"Invalid ReleaseNotesRequest: {exc}", code="invalid_request") from exc

    try:
        configured_root = getattr(registry, "workspace_root", None)
        boundary = Path(configured_root).resolve() if isinstance(configured_root, (str, Path)) else None
        repo_root = resolve_git_worktree_root(request.repo_path, boundary_root=boundary)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ReleaseNotesError(
            f"Invalid repository path '{request.repo_path}': {exc}",
            code="invalid_request",
        ) from exc

    if not repo_root.exists() or not repo_root.is_dir():
        raise ReleaseNotesError(
            f"Repository path does not exist or is not a directory: '{request.repo_path}'",
            code="invalid_request",
        )

    repo_str = str(repo_root)
    if registry is None:
        registry = build_release_notes_registry(
            workspace_root=repo_root,
            run_id=request.request_id,
        )
    elif getattr(registry, "workspace_root", "sentinel") is None and callable(
        getattr(registry, "for_workspace", None)
    ):
        registry = registry.for_workspace(
            repo_root,
            run_id=request.request_id or getattr(registry, "run_id", None) or f"uc09-{uuid4().hex[:12]}",
        )

    policy = SecurityPolicy(repo_root)
    warnings: list[str] = []
    truncation_notes: list[str] = []
    preview_truncation_notes: list[str] = []
    bundle_truncated = False

    # 1. Resolve and snapshot refs into immutable 40-char SHAs
    resolve_out: GitResolveRefsOutput = registry.call(
        "git_resolve_refs",
        GitResolveRefsInput(
            repo_path=repo_str,
            base_ref=request.base_ref,
            head_ref=request.head_ref,
            comparison_mode=request.comparison_mode,
        ),
    )
    if not resolve_out.success:
        raise ReleaseNotesError(
            resolve_out.error
            or f"Failed to resolve Git references '{request.base_ref}' and '{request.head_ref}'.",
            code="invalid_git_ref",
        )

    resolved_base_sha = resolve_out.resolved_base_sha
    effective_base_sha = resolve_out.effective_base_sha
    resolved_head_sha = resolve_out.resolved_head_sha

    # 2. Paginate commits in effective_base_sha..resolved_head_sha
    commit_range = f"{effective_base_sha}..{resolved_head_sha}"
    if effective_base_sha == resolved_head_sha:
        commits: list[CommitRecord] = []
    else:
        commits = _paginate_commits(
            registry,
            repo_str=repo_str,
            commit_range=commit_range,
            policy=policy,
            warnings=warnings,
        )

    # 3. Determine diff reference expression for committed vs uncommitted modes
    use_staged_diff = False
    effective_uncommitted: UncommittedMode = "none"
    if request.include_uncommitted == "none":
        diff_ref = commit_range
    else:
        head_check: GitResolveRefsOutput = registry.call(
            "git_resolve_refs",
            GitResolveRefsInput(
                repo_path=repo_str,
                base_ref=resolved_head_sha,
                head_ref="HEAD",
                comparison_mode="two_dot",
            ),
        )
        if head_check.success and head_check.resolved_head_sha == resolved_head_sha:
            diff_ref = effective_base_sha
            effective_uncommitted = request.include_uncommitted
            use_staged_diff = request.include_uncommitted == "staged"
            target_desc = "staged index" if use_staged_diff else "working tree"
            warnings.append(
                f"include_uncommitted='{request.include_uncommitted}': diffing effective_base_sha "
                f"({effective_base_sha[:7]}) against {target_desc}."
            )
        else:
            diff_ref = commit_range
            warnings.append(
                f"include_uncommitted='{request.include_uncommitted}' ignored because head_ref "
                f"('{request.head_ref}') does not point to current HEAD."
            )

    # 4. Collect changed file statuses & renames via --name-status -M
    ns_out: GitOutput = registry.call(
        "git_diff",
        GitReadInput(
            repo_path=repo_str,
            ref=diff_ref,
            staged=use_staged_diff,
            name_status=True,
            max_chars=MAX_LOG_CHARS,
        ),
    )
    if not ns_out.success:
        raise ReleaseNotesError(
            ns_out.error or f"Failed to inspect changed file statuses for '{diff_ref}'.",
            code="invalid_git_ref",
        )
    if ns_out.truncated:
        raise ReleaseNotesError(
            f"Changed file summary exceeded {MAX_LOG_CHARS} characters.",
            code="evidence_limit_exceeded",
        )

    changed_files = _parse_name_status_output(
        ns_out.output,
        policy=policy,
        warnings=warnings,
    )

    if not commits and not changed_files:
        raise ReleaseNotesError(
            "No commits or file changes found between the specified references.",
            code="empty_diff",
        )

    # 5. Map commit SHAs to each ChangedFileRecord
    path_to_shas: dict[str, list[str]] = defaultdict(list)
    for c in commits:
        for fp in c.files_touched:
            if c.sha not in path_to_shas[fp]:
                path_to_shas[fp].append(c.sha)

    for rec in changed_files:
        shas = list(path_to_shas.get(rec.path, []))
        if rec.old_path:
            for s in path_to_shas.get(rec.old_path, []):
                if s not in shas:
                    shas.append(s)
        if not shas and commits:
            # Fallback scoped git_log for multi-hop renames or merge commits
            query_paths = [rec.path] + ([rec.old_path] if rec.old_path else [])
            scoped_log: GitOutput = registry.call(
                "git_log",
                GitReadInput(
                    repo_path=repo_str,
                    ref=commit_range,
                    paths=query_paths,
                    format="structured",
                    max_count=50,
                    max_chars=100_000,
                ),
            )
            if scoped_log.success and scoped_log.output.strip():
                scoped_commits = _parse_structured_git_log(
                    scoped_log.output,
                    policy=policy,
                    warnings=warnings,
                )
                shas = [sc.sha for sc in scoped_commits]
            if not shas:
                shas = [commits[0].sha]
        elif not shas and effective_uncommitted != "none":
            shas = [resolved_head_sha]
        rec.commit_shas = shas

    # 6. Collect unified diff hunks scoped strictly to non-denylisted changed_files
    if changed_files:
        records_by_path = {rec.path: rec for rec in changed_files}
        safe_diff_paths: list[str] = []
        for rec in changed_files:
            if rec.old_path and rec.old_path != rec.path and rec.old_path not in safe_diff_paths:
                safe_diff_paths.append(rec.old_path)
            if rec.path not in safe_diff_paths:
                safe_diff_paths.append(rec.path)

        full_diff_truncated = False
        if len(safe_diff_paths) <= 80:
            full_diff_out: GitOutput = registry.call(
                "git_diff",
                GitReadInput(
                    repo_path=repo_str,
                    ref=diff_ref,
                    staged=use_staged_diff,
                    paths=safe_diff_paths,
                    unified=3,
                    max_chars=MAX_DIFF_CHARS,
                ),
            )
            if not full_diff_out.success:
                raise ReleaseNotesError(
                    full_diff_out.error or "Failed to read unified diff.",
                    code="invalid_git_ref",
                )
            if not full_diff_out.truncated:
                if _populate_from_patch_text(
                    full_diff_out.output,
                    records_by_path,
                    truncation_notes=truncation_notes,
                    preview_truncation_notes=preview_truncation_notes,
                ):
                    bundle_truncated = True
            else:
                full_diff_truncated = True
                warnings.append(
                    f"Combined unified diff ({full_diff_out.total_chars} chars) exceeded "
                    f"{MAX_DIFF_CHARS} characters; fetching per-file diffs individually."
                )
        else:
            full_diff_truncated = True
            warnings.append(
                f"Changed file path count ({len(safe_diff_paths)}) exceeded combined diff batch "
                "threshold (80); fetching per-file diffs individually."
            )

        if full_diff_truncated:
            for rec in changed_files:
                file_paths = [rec.path]
                if rec.old_path and rec.old_path != rec.path:
                    file_paths = [rec.old_path, rec.path]
                per_file_out: GitOutput = registry.call(
                    "git_diff",
                    GitReadInput(
                        repo_path=repo_str,
                        ref=diff_ref,
                        staged=use_staged_diff,
                        paths=file_paths,
                        unified=3,
                        max_chars=MAX_DIFF_CHARS,
                    ),
                )
                if not per_file_out.success:
                    rec.truncated |= True
                    bundle_truncated = True
                    msg = f"Could not read per-file diff for '{rec.path}': {per_file_out.error}"
                    warnings.append(msg)
                    truncation_notes.append(msg)
                    continue
                if per_file_out.truncated:
                    rec.truncated |= True
                    bundle_truncated = True
                    truncation_notes.append(
                        f"Unified diff for '{rec.path}' ({per_file_out.total_chars} chars) "
                        f"exceeded {MAX_DIFF_CHARS} characters and was truncated."
                    )
                if _populate_from_patch_text(
                    per_file_out.output,
                    {rec.path: rec},
                    truncation_notes=truncation_notes,
                    preview_truncation_notes=preview_truncation_notes,
                ):
                    bundle_truncated = True

        for rec in changed_files:
            rec.symbols_touched = _extract_symbols_from_hunks(rec)

    # 7. AST public API snapshot & diff for modified/added/deleted/renamed non-test Python files
    api_diff, blob_truncated = _collect_python_api_diff(
        registry,
        repo_root=repo_root,
        repo_str=repo_str,
        effective_base_sha=effective_base_sha,
        resolved_head_sha=resolved_head_sha,
        include_uncommitted=effective_uncommitted,
        changed_files=changed_files,
        truncation_notes=truncation_notes,
        warnings=warnings,
    )
    if blob_truncated:
        bundle_truncated = True

    _merge_api_symbols_into_files(changed_files, api_diff)

    bundle_truncated = bundle_truncated or any(rec.truncated for rec in changed_files)
    bundle_preview_truncated = any(rec.preview_truncated for rec in changed_files)

    # 8. Redact untrusted issue & test evidence fields before bundling
    sanitized_issues, sanitized_test_evidence = _sanitize_input_evidence(request)

    evidence_items = _build_evidence_items(
        commits=commits,
        changed_files=changed_files,
        api_diff=api_diff,
        issues=sanitized_issues,
        test_evidence=sanitized_test_evidence,
    )

    bundle = ReleaseEvidenceBundle(
        repo_path=repo_str,
        requested_base_ref=request.base_ref,
        requested_head_ref=request.head_ref,
        resolved_base_sha=resolved_base_sha,
        effective_base_sha=effective_base_sha,
        resolved_head_sha=resolved_head_sha,
        comparison_mode=request.comparison_mode,
        include_uncommitted=effective_uncommitted,
        version_tag=request.version_tag,
        release_date=request.release_date,
        commits=commits,
        changed_files=changed_files,
        issues=sanitized_issues,
        test_evidence=sanitized_test_evidence,
        api_diff=api_diff,
        evidence_items=evidence_items,
        truncated=bundle_truncated,
        truncation_notes=truncation_notes,
        preview_truncated=bundle_preview_truncated,
        preview_truncation_notes=preview_truncation_notes,
        warnings=warnings,
    )

    if bundle.truncated and not allow_incomplete:
        detail = (
            "; ".join(truncation_notes[:3])
            if truncation_notes
            else "Evidence collection was truncated."
        )
        raise ReleaseNotesError(
            f"Release evidence collection was incomplete/truncated ({detail}). "
            "Pass allow_incomplete=True to proceed with partial evidence.",
            code="evidence_limit_exceeded",
            bundle=bundle,
        )

    return bundle
