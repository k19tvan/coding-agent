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


def resolve_git_worktree_root(
    repo_path: str | Path, *, boundary_root: Path | None = None,
) -> Path:
    """Resolve a Git worktree without widening a preconfigured workspace boundary."""
    try:
        candidate = Path(repo_path).expanduser().resolve()
        if not candidate.is_dir():
            raise ValueError("Repository path is not an existing directory.")
        proc = subprocess.run(
            ["git", "-C", str(candidate), "-c", "core.hooksPath=/dev/null",
             "--no-pager", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=15, check=False, shell=False,
        )
        if proc.returncode or not proc.stdout.strip():
            raise ValueError("Repository path is not inside a Git worktree.")
        git_root = Path(proc.stdout.strip()).resolve()
        if candidate != git_root and git_root not in candidate.parents:
            raise ValueError("Resolved Git root does not contain repository path.")
        if boundary_root is not None and not git_root.is_relative_to(boundary_root.resolve()):
            raise ValueError("Resolved Git root escapes configured workspace boundary.")
        return git_root
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        raise ReleaseNotesError(str(exc), code="invalid_request") from exc


def _redact_evidence_text(text: str) -> str:
    if not text:
        return ""
    scrubbed = _PRIVATE_KEY_RE.sub(REDACTED, text)
    scrubbed = _AUTH_HEADER_RE.sub(REDACTED, scrubbed)
    scrubbed = _CANARY_RE.sub(REDACTED, scrubbed)
    return redact_secrets(scrubbed)


def _unquote_git_path(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned.startswith('"') and cleaned.endswith('"'):
        inner = cleaned[1:-1]
        try:
            cleaned = bytes(inner, "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except UnicodeError:
            cleaned = inner.replace('\\"', '"').replace("\\\\", "\\")
    cleaned = cleaned.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.strip("/")


def _is_python_path(posix_path: str) -> bool:
    return posix_path.lower().endswith((".py", ".pyi"))


def _is_test_path(posix_path: str) -> bool:
    parts = [p for p in posix_path.lower().split("/") if p]
    if not parts:
        return False
    name = parts[-1]
    if any(seg in _TEST_DIRS for seg in parts[:-1]):
        return True
    if name == "conftest.py":
        return True
    if name.endswith((".py", ".pyi")) and (
        name.startswith("test_") or name.endswith(("_test.py", "_test.pyi"))
    ):
        return True
    return False


def _is_doc_path(posix_path: str) -> bool:
    parts = [p for p in posix_path.split("/") if p]
    if not parts:
        return False
    lower_parts = [p.lower() for p in parts]
    name_lower = lower_parts[-1]
    if name_lower.startswith("requirements") or name_lower in {"cmakelists.txt", "constraints.txt"}:
        return False
    if any(seg in _DOC_DIRS for seg in lower_parts[:-1]):
        return True
    stem_upper = Path(parts[-1]).stem.upper()
    if stem_upper.startswith(_DOC_STEM_PREFIXES):
        return True
    suffix = Path(name_lower).suffix
    return suffix in {".md", ".rst", ".txt", ".adoc"}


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


def _parse_structured_git_log(
    raw_output: str,
    *,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[CommitRecord]:
    """Parse `%x1e%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%b%x1d` + `--name-only` records."""
    if not raw_output.strip():
        return []

    records: list[CommitRecord] = []
    chunks = raw_output.split("\x1e")
    for chunk in chunks:
        if not chunk.strip():
            continue
        meta_part, sep, files_part = chunk.partition("\x1d")
        if not sep:
            continue
        fields = meta_part.split("\x1f", 5)
        if len(fields) < 6:
            continue
        sha_raw, short_raw, author_raw, date_raw, subject_raw, body_raw = fields
        sha = sha_raw.strip().lower()
        short_sha = short_raw.strip().lower()
        if len(sha) != 40 or len(short_sha) < 7:
            continue

        touched: list[str] = []
        for raw_line in files_part.splitlines():
            if not raw_line.strip():
                continue
            norm_file = _unquote_git_path(raw_line)
            if not norm_file:
                continue
            if reason := (denied_path_reason(norm_file) or policy.check_path(norm_file)):
                warn_msg = f"Excluded security-sensitive path '{norm_file}' from commit {short_sha}: {reason}"
                if warn_msg not in warnings:
                    warnings.append(warn_msg)
                continue
            if norm_file not in touched:
                touched.append(norm_file)

        records.append(
            CommitRecord(
                sha=sha,
                short_sha=short_sha,
                subject=_redact_evidence_text(subject_raw.strip()),
                body=_redact_evidence_text(body_raw.strip()),
                author_name=author_raw.strip(),
                authored_date=date_raw.strip(),
                files_touched=touched,
            )
        )
    return records


def _paginate_commits(
    registry: Any,
    *,
    repo_str: str,
    commit_range: str,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[CommitRecord]:
    """Paginate `git_log` in structured mode up to `MAX_COMMITS`, failing explicitly on overflow."""
    commits: list[CommitRecord] = []
    seen_shas: set[str] = set()
    skip = 0
    page_size = COMMIT_PAGE_SIZE

    while True:
        log_out = registry.call(
            "git_log",
            GitReadInput(
                repo_path=repo_str,
                ref=commit_range,
                format="structured",
                max_count=page_size,
                skip=skip,
                max_chars=MAX_LOG_CHARS,
            ),
        )
        if not log_out.success:
            raise ReleaseNotesError(
                log_out.error or f"Failed to read commit log for range '{commit_range}'.",
                code="invalid_git_ref",
            )

        if log_out.truncated:
            if page_size > 1:
                page_size = max(1, page_size // 10)
                continue
            raise ReleaseNotesError(
                f"Single commit log entry at offset {skip} exceeded {MAX_LOG_CHARS} characters.",
                code="evidence_limit_exceeded",
            )

        page_records = _parse_structured_git_log(
            log_out.output,
            policy=policy,
            warnings=warnings,
        )
        if not page_records:
            break

        for rec in page_records:
            if rec.sha not in seen_shas:
                seen_shas.add(rec.sha)
                commits.append(rec)

        if len(commits) > MAX_COMMITS:
            raise ReleaseNotesError(
                f"Commit range '{commit_range}' contains more than {MAX_COMMITS} commits; "
                "narrow base_ref..head_ref before generating release notes.",
                code="evidence_limit_exceeded",
            )

        if len(page_records) < page_size:
            break

        skip += len(page_records)
        if page_size < COMMIT_PAGE_SIZE:
            page_size = COMMIT_PAGE_SIZE

    return commits


def _map_status_code(raw_code: str) -> ChangedFileStatus:
    code = raw_code.strip().upper()
    if code.startswith("A"):
        return "added"
    if code.startswith("M"):
        return "modified"
    if code.startswith("D"):
        return "deleted"
    if code.startswith("R"):
        return "renamed"
    if code.startswith("C"):
        return "copied"
    if code.startswith("T"):
        return "type_changed"
    return "unparseable"


def _parse_name_status_output(
    raw_output: str,
    *,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[ChangedFileRecord]:
    changed: list[ChangedFileRecord] = []
    seen_paths: set[str] = set()

    for line in raw_output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = _map_status_code(parts[0])
        if status in {"renamed", "copied"} and len(parts) >= 3:
            old_path: str | None = _unquote_git_path(parts[1])
            new_path = _unquote_git_path(parts[2])
        else:
            old_path = None
            new_path = _unquote_git_path(parts[1])

        if not new_path:
            continue

        deny_new = denied_path_reason(new_path) or policy.check_path(new_path)
        deny_old = (denied_path_reason(old_path) or policy.check_path(old_path)) if old_path else None
        if deny_new or deny_old:
            reason = deny_new or deny_old
            warn_msg = f"Excluded security-sensitive path '{new_path}' from diff evidence: {reason}"
            if warn_msg not in warnings:
                warnings.append(warn_msg)
            continue

        if new_path in seen_paths:
            continue
        seen_paths.add(new_path)

        changed.append(
            ChangedFileRecord(
                path=new_path,
                old_path=old_path if old_path and old_path != new_path else None,
                status=status,
                is_doc=_is_doc_path(new_path),
                is_test=_is_test_path(new_path),
                is_python=_is_python_path(new_path),
            )
        )
    return changed


def _extract_python_context_from_raw_hunk(
    *,
    section_header: str,
    ordered_lines: list[tuple[str, str]],
) -> list[str]:
    """Extract enclosing Python `def`/`class` context headers before snippet truncation."""
    symbols: list[str] = []

    def _add(sym: str) -> None:
        cleaned = _redact_evidence_text(sym).strip()
        if cleaned and cleaned not in symbols:
            symbols.append(cleaned)

    redacted_header = strip_python_comment(_redact_evidence_text(section_header))
    for match in _PY_DEF_OR_CLASS_RE.finditer(redacted_header):
        _add(match.group(1))

    last_change_idx = -1
    for idx, (kind, _) in enumerate(ordered_lines):
        if kind in {"+", "-"}:
            last_change_idx = idx

    if last_change_idx >= 0:
        for kind, text in ordered_lines[: last_change_idx + 1]:
            if kind == " ":
                redacted_line = strip_python_comment(_redact_evidence_text(text))
                if m_ctx := _PY_LINE_DEF_RE.match(redacted_line):
                    _add(m_ctx.group(1))

    return symbols


def _build_chunked_hunks(
    *,
    section_header: str,
    old_start: int,
    new_start: int,
    ordered_lines: list[tuple[str, str]],
) -> list[DiffHunkEvidence]:
    """Split a hunk into lossless chunks of at most `_MAX_HUNK_LINES` added/removed lines."""
    clean_old_start = max(0, int(old_start))
    clean_new_start = max(0, int(new_start))
    sec_clean = section_header.strip() if section_header else ""
    sec = f" {sec_clean}" if sec_clean else ""

    if not ordered_lines:
        return [
            DiffHunkEvidence(
                header=_redact_evidence_text(f"@@ -{clean_old_start},0 +{clean_new_start},0 @@{sec}"),
                old_start=clean_old_start,
                old_count=0,
                new_start=clean_new_start,
                new_count=0,
            )
        ]

    raw_chunks: list[tuple[int, int, int, int, list[tuple[str, str]]]] = []
    cur_old_start = clean_old_start
    cur_new_start = clean_new_start
    chunk_lines: list[tuple[str, str]] = []
    chunk_added = 0
    chunk_removed = 0
    chunk_old_count = 0
    chunk_new_count = 0

    def _flush() -> None:
        nonlocal cur_old_start, cur_new_start, chunk_lines
        nonlocal chunk_added, chunk_removed, chunk_old_count, chunk_new_count
        if not chunk_lines:
            return
        raw_chunks.append(
            (cur_old_start, chunk_old_count, cur_new_start, chunk_new_count, chunk_lines)
        )
        cur_old_start += chunk_old_count
        cur_new_start += chunk_new_count
        chunk_lines = []
        chunk_added = 0
        chunk_removed = 0
        chunk_old_count = 0
        chunk_new_count = 0

    for kind, text in ordered_lines:
        if kind == "+" and chunk_added >= _MAX_HUNK_LINES:
            _flush()
        elif kind == "-" and chunk_removed >= _MAX_HUNK_LINES:
            _flush()

        chunk_lines.append((kind, text))
        if kind == "+":
            chunk_added += 1
            chunk_new_count += 1
        elif kind == "-":
            chunk_removed += 1
            chunk_old_count += 1
        elif kind == " ":
            chunk_old_count += 1
            chunk_new_count += 1

    _flush()

    total_chunks = len(raw_chunks)
    built: list[DiffHunkEvidence] = []
    for idx, (os_, oc_, ns_, nc_, c_lines) in enumerate(raw_chunks, start=1):
        chunk_suffix = f" [chunk {idx}/{total_chunks}]" if total_chunks > 1 else ""
        header = _redact_evidence_text(f"@@ -{os_},{oc_} +{ns_},{nc_} @@{sec}{chunk_suffix}")
        added_lines = [_redact_evidence_text(text) for kind, text in c_lines if kind == "+"]
        removed_lines = [_redact_evidence_text(text) for kind, text in c_lines if kind == "-"]
        raw_snippet = "\n".join(f"{kind}{text}" for kind, text in c_lines)
        redacted_snippet = _redact_evidence_text(raw_snippet)
        snippet_truncated = (
            len(raw_snippet) > _MAX_SNIPPET_CHARS
            or len(redacted_snippet) > _MAX_SNIPPET_CHARS
        )
        snippet = redacted_snippet[:_MAX_SNIPPET_CHARS].rstrip("\r\n")
        built.append(
            DiffHunkEvidence(
                header=header,
                old_start=os_,
                old_count=oc_,
                new_start=ns_,
                new_count=nc_,
                added_lines=added_lines,
                removed_lines=removed_lines,
                snippet=snippet,
                snippet_truncated=snippet_truncated,
            )
        )
    return built


def _apply_hunk_chunks_to_record(
    rec: ChangedFileRecord,
    all_chunks: list[DiffHunkEvidence],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Attach chunked hunks to `rec`, enforcing `_MAX_HUNKS_PER_FILE` and preview-truncation notes."""
    truncated = False
    if len(all_chunks) > _MAX_HUNKS_PER_FILE:
        rec.hunks = all_chunks[:_MAX_HUNKS_PER_FILE]
        rec.truncated |= True
        truncated = True
        dropped_count = len(all_chunks) - _MAX_HUNKS_PER_FILE
        truncation_notes.append(
            f"Diff for '{rec.path}' produced {len(all_chunks)} hunk chunks, exceeding "
            f"limit of {_MAX_HUNKS_PER_FILE} ({dropped_count} chunk(s) dropped)."
        )
    else:
        rec.hunks = all_chunks

    has_preview_truncation = any(c.snippet_truncated for c in rec.hunks)
    rec.preview_truncated = rec.preview_truncated or has_preview_truncation
    if has_preview_truncation:
        truncated_count = sum(1 for c in rec.hunks if c.snippet_truncated)
        note = (
            f"Preview snippet(s) for '{rec.path}' ({truncated_count}/{len(rec.hunks)} chunk(s)) "
            f"exceeded {_MAX_SNIPPET_CHARS} characters and were truncated; full added/removed lines preserved."
        )
        if note not in preview_truncation_notes:
            preview_truncation_notes.append(note)
    return truncated


def _extract_symbols_from_hunks(rec: ChangedFileRecord) -> list[str]:
    symbols: list[str] = []

    def _add(sym: str) -> None:
        cleaned = sym.strip()
        if cleaned and cleaned not in symbols:
            symbols.append(cleaned)

    for existing in rec.symbols_touched:
        _add(existing)

    for hunk in rec.hunks:
        if rec.is_python:
            for match in _PY_DEF_OR_CLASS_RE.finditer(strip_python_comment(hunk.header)):
                _add(match.group(1))
            # Also inspect enclosing `def`/`class` context lines preceding or between +/- edits
            snip_lines = hunk.snippet.splitlines()
            last_change_idx = -1
            for idx, raw_ln in enumerate(snip_lines):
                if raw_ln.startswith(("+", "-")) and not raw_ln.startswith(("+++", "---")):
                    last_change_idx = idx
            for raw_ln in snip_lines[: last_change_idx + 1] if last_change_idx >= 0 else ():
                if raw_ln.startswith(" ") and (m_ctx := _PY_LINE_DEF_RE.match(strip_python_comment(raw_ln[1:]))):
                    _add(m_ctx.group(1))
            for line in (*hunk.added_lines, *hunk.removed_lines):
                code_line = strip_python_comment(line)
                if m_def := _PY_LINE_DEF_RE.match(code_line):
                    _add(m_def.group(1))
                elif m_const := _PY_CONST_ASSIGN_RE.match(code_line):
                    _add(m_const.group(1))
        elif rec.is_doc:
            for line in (*hunk.added_lines, *hunk.removed_lines):
                if m_head := _MD_HEADING_RE.match(line):
                    heading = m_head.group(1).strip()[:80]
                    if heading:
                        _add(heading)
    return symbols


def _populate_from_patch_text(
    patch_text: str,
    records_by_path: dict[str, ChangedFileRecord],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Populate diff line stats and lossless hunk chunks using `unidiff.PatchSet`, with fail-closed fallback."""
    if not patch_text.strip():
        return False

    try:
        patch_set = PatchSet(patch_text)
    except Exception:
        return _populate_from_patch_fallback(
            patch_text,
            records_by_path,
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        )

    any_truncated = False
    for pf in patch_set:
        norm_target = _unquote_git_path(pf.path)
        rec = records_by_path.get(norm_target)
        if rec is None and pf.source_file:
            src_clean = pf.source_file[2:] if pf.source_file.startswith("a/") else pf.source_file
            rec = records_by_path.get(_unquote_git_path(src_clean))
        if rec is None:
            continue

        rec.is_binary = bool(pf.is_binary_file)
        rec.lines_added = max(0, int(pf.added))
        rec.lines_removed = max(0, int(pf.removed))

        all_chunks: list[DiffHunkEvidence] = []
        for hunk in pf:
            ordered_lines: list[tuple[str, str]] = []
            for line in hunk:
                val = line.value.rstrip("\r\n")
                if line.is_added:
                    ordered_lines.append(("+", val))
                elif line.is_removed:
                    ordered_lines.append(("-", val))
                elif line.is_context:
                    ordered_lines.append((" ", val))

            sec_header = hunk.section_header or ""
            if rec.is_python:
                for sym in _extract_python_context_from_raw_hunk(
                    section_header=sec_header,
                    ordered_lines=ordered_lines,
                ):
                    if sym not in rec.symbols_touched:
                        rec.symbols_touched.append(sym)

            all_chunks.extend(
                _build_chunked_hunks(
                    section_header=sec_header,
                    old_start=hunk.source_start,
                    new_start=hunk.target_start,
                    ordered_lines=ordered_lines,
                )
            )

        if _apply_hunk_chunks_to_record(
            rec,
            all_chunks,
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        ):
            any_truncated = True

        if not rec.is_binary and not rec.truncated:
            kept_added = sum(len(c.added_lines) for c in rec.hunks)
            kept_removed = sum(len(c.removed_lines) for c in rec.hunks)
            if kept_added != rec.lines_added or kept_removed != rec.lines_removed:
                rec.truncated |= True
                any_truncated = True
                truncation_notes.append(
                    f"Parsed hunk lines for '{rec.path}' (+{kept_added}/-{kept_removed}) "
                    f"did not match diff stats (+{rec.lines_added}/-{rec.lines_removed})."
                )
    return any_truncated


def _populate_from_patch_fallback(
    patch_text: str,
    records_by_path: dict[str, ChangedFileRecord],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Line-by-line fallback parser for malformed or mid-hunk truncated patches (always marks incomplete)."""
    if not patch_text.strip():
        return False

    current_rec: ChangedFileRecord | None = None
    affected_records: list[ChangedFileRecord] = []
    chunks_by_path: dict[str, list[DiffHunkEvidence]] = defaultdict(list)

    in_hunk = False
    cur_old_start = 0
    cur_new_start = 0
    cur_section_header = ""
    cur_ordered_lines: list[tuple[str, str]] = []

    def _mark_affected(rec: ChangedFileRecord) -> None:
        if rec not in affected_records:
            affected_records.append(rec)

    def _flush_hunk() -> None:
        nonlocal in_hunk, cur_old_start, cur_new_start, cur_section_header, cur_ordered_lines
        if current_rec is not None and in_hunk:
            if current_rec.is_python:
                for sym in _extract_python_context_from_raw_hunk(
                    section_header=cur_section_header,
                    ordered_lines=cur_ordered_lines,
                ):
                    if sym not in current_rec.symbols_touched:
                        current_rec.symbols_touched.append(sym)
            chunks_by_path[current_rec.path].extend(
                _build_chunked_hunks(
                    section_header=cur_section_header,
                    old_start=cur_old_start,
                    new_start=cur_new_start,
                    ordered_lines=cur_ordered_lines,
                )
            )
        in_hunk = False
        cur_old_start = 0
        cur_new_start = 0
        cur_section_header = ""
        cur_ordered_lines = []

    for raw_line in patch_text.splitlines():
        if raw_line.startswith("diff --git "):
            _flush_hunk()
            current_rec = None
            parts = raw_line.split(" ")
            if len(parts) >= 4:
                b_raw = parts[-1]
                cand = b_raw[2:] if b_raw.startswith("b/") else b_raw
                current_rec = records_by_path.get(_unquote_git_path(cand))
                if current_rec is not None:
                    _mark_affected(current_rec)
        elif raw_line.startswith("Binary files ") and current_rec is not None:
            current_rec.is_binary = True
            _mark_affected(current_rec)
        elif raw_line.startswith("+++ ") and current_rec is None:
            cand_raw = raw_line[4:].split("\t", 1)[0].strip()
            if cand_raw != "/dev/null":
                cand = cand_raw[2:] if cand_raw.startswith("b/") else cand_raw
                current_rec = records_by_path.get(_unquote_git_path(cand))
                if current_rec is not None:
                    _mark_affected(current_rec)
        elif raw_line.startswith("@@ ") and current_rec is not None:
            _flush_hunk()
            m = _HUNK_HEADER_RE.match(raw_line)
            if m:
                cur_old_start = int(m.group(1))
                cur_new_start = int(m.group(3))
                cur_section_header = (m.group(5) or "").strip()
            else:
                cur_old_start = 0
                cur_new_start = 0
                cur_section_header = ""
            in_hunk = True
            cur_ordered_lines = []
        elif in_hunk and current_rec is not None:
            if raw_line.startswith("+") and not raw_line.startswith("+++"):
                current_rec.lines_added += 1
                cur_ordered_lines.append(("+", raw_line[1:]))
            elif raw_line.startswith("-") and not raw_line.startswith("---"):
                current_rec.lines_removed += 1
                cur_ordered_lines.append(("-", raw_line[1:]))
            elif raw_line.startswith(" "):
                cur_ordered_lines.append((" ", raw_line[1:]))

    _flush_hunk()

    for rec in affected_records:
        rec.truncated |= True
        _apply_hunk_chunks_to_record(
            rec,
            chunks_by_path.get(rec.path, []),
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        )

    affected_desc = ", ".join(r.path for r in affected_records[:5])
    if len(affected_records) > 5:
        affected_desc += f", ... ({len(affected_records)} file(s) total)"
    suffix = f" (affected: {affected_desc})" if affected_desc else ""
    truncation_notes.append(
        f"Fallback parser was used for a malformed or partial unified patch{suffix}; "
        "diff evidence completeness cannot be guaranteed."
    )
    return True


def _collect_python_api_diff(
    registry: Any,
    *,
    repo_root: Path,
    repo_str: str,
    effective_base_sha: str,
    resolved_head_sha: str,
    include_uncommitted: str,
    changed_files: list[ChangedFileRecord],
    truncation_notes: list[str],
    warnings: list[str],
) -> tuple[PublicAPIDiff, bool]:
    """Read historical Python blobs via `git_show_file` and compute AST-based `PublicAPIDiff`."""
    before_blobs: dict[str, str | None] = {}
    after_blobs: dict[str, str | None] = {}
    file_renames: dict[str, str] = {}
    file_commits: dict[str, list[str]] = {}
    any_blob_truncated = False

    py_candidates = [f for f in changed_files if f.is_python and not f.is_test]
    non_py_code_candidates = [
        f
        for f in changed_files
        if not f.is_python
        and not f.is_test
        and not f.is_doc
        and not f.is_binary
        and Path(f.path).suffix.lower() in _NON_PYTHON_CODE_EXTENSIONS
    ]
    if not py_candidates and not non_py_code_candidates:
        return PublicAPIDiff(summary="No non-test Python files modified."), False

    for rec in non_py_code_candidates:
        file_commits[rec.path] = list(rec.commit_shas)
        if rec.old_path:
            file_commits[rec.old_path] = list(rec.commit_shas)
        if rec.status == "renamed" and rec.old_path:
            file_renames[rec.path] = rec.old_path
        if rec.status not in {"added", "copied"}:
            before_path = rec.old_path if (rec.status == "renamed" and rec.old_path) else rec.path
            before_blobs[before_path] = ""
        if rec.status != "deleted":
            after_blobs[rec.path] = ""

    for rec in py_candidates:
        file_commits[rec.path] = list(rec.commit_shas)
        if rec.old_path:
            file_commits[rec.old_path] = list(rec.commit_shas)

        if rec.status == "renamed" and rec.old_path:
            file_renames[rec.path] = rec.old_path

        # Read `before` blob at effective_base_sha (except newly added or copied files)
        if rec.status not in {"added", "copied"}:
            before_path = rec.old_path if (rec.status == "renamed" and rec.old_path) else rec.path
            b_out: GitShowFileOutput = registry.call(
                "git_show_file",
                GitShowFileInput(
                    repo_path=repo_str,
                    commit_sha=effective_base_sha,
                    file_path=before_path,
                    max_bytes=MAX_BLOB_BYTES,
                ),
            )
            if not b_out.success:
                before_blobs[before_path] = None
                any_blob_truncated = True
                rec.truncated |= True
                msg = f"Could not read base blob '{effective_base_sha[:7]}:{before_path}': {b_out.error}"
                warnings.append(msg)
                truncation_notes.append(msg)
            elif b_out.too_large:
                before_blobs[before_path] = None
                any_blob_truncated = True
                rec.truncated |= True
                truncation_notes.append(
                    f"Base blob '{effective_base_sha[:7]}:{before_path}' ({b_out.size_bytes} bytes) "
                    f"exceeded {MAX_BLOB_BYTES} bytes."
                )
            elif b_out.is_binary:
                before_blobs[before_path] = "\x00"
            elif b_out.exists:
                before_blobs[before_path] = b_out.content

        # Read `after` blob at resolved_head_sha, staged index, or working tree
        if rec.status != "deleted":
            if include_uncommitted == "working_tree" and (repo_root / rec.path).is_file():
                max_read_chars = min(MAX_BLOB_BYTES, 100_000)
                disk_file = repo_root / rec.path
                try:
                    disk_size = disk_file.stat().st_size
                except OSError:
                    disk_size = max_read_chars + 1

                if disk_size > max_read_chars:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    truncation_notes.append(
                        f"Working-tree file '{rec.path}' ({disk_size} bytes) exceeded {max_read_chars} bytes."
                    )
                else:
                    rf_out = registry.call(
                        "read_file",
                        ReadFileInput(
                            repo_path=repo_str,
                            file_path=rec.path,
                            max_chars=max_read_chars,
                        ),
                    )
                    if not rf_out.success or rf_out.truncated:
                        after_blobs[rec.path] = None
                        any_blob_truncated = True
                        rec.truncated |= True
                        if rf_out.truncated:
                            truncation_notes.append(
                                f"Working-tree file '{rec.path}' exceeded {max_read_chars} characters."
                            )
                        else:
                            msg = f"Could not read working-tree file '{rec.path}': {rf_out.error}"
                            warnings.append(msg)
                            truncation_notes.append(msg)
                    else:
                        after_blobs[rec.path] = rf_out.content
            else:
                target_blob_rev = "INDEX" if include_uncommitted == "staged" else resolved_head_sha
                a_out: GitShowFileOutput = registry.call(
                    "git_show_file",
                    GitShowFileInput(
                        repo_path=repo_str,
                        commit_sha=target_blob_rev,
                        file_path=rec.path,
                        max_bytes=MAX_BLOB_BYTES,
                    ),
                )
                if not a_out.success:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    msg = f"Could not read head blob '{resolved_head_sha[:7]}:{rec.path}': {a_out.error}"
                    warnings.append(msg)
                    truncation_notes.append(msg)
                elif a_out.too_large:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    truncation_notes.append(
                        f"Head blob '{resolved_head_sha[:7]}:{rec.path}' ({a_out.size_bytes} bytes) "
                        f"exceeded {MAX_BLOB_BYTES} bytes."
                    )
                elif a_out.is_binary:
                    after_blobs[rec.path] = "\x00"
                elif a_out.exists:
                    after_blobs[rec.path] = a_out.content
                else:
                    after_blobs[rec.path] = None

    before_snap = public_api_snapshot(before_blobs)
    after_snap = public_api_snapshot(after_blobs)
    for w in (*before_snap.warnings, *after_snap.warnings):
        if w not in warnings:
            warnings.append(w)

    diff = public_api_diff(
        before_snap,
        after_snap,
        file_renames=file_renames,
        file_commits=file_commits,
    )
    return diff, any_blob_truncated


def _merge_api_symbols_into_files(
    changed_files: list[ChangedFileRecord],
    api_diff: PublicAPIDiff,
) -> None:
    by_path: dict[str, ChangedFileRecord] = {}
    for rec in changed_files:
        by_path[rec.path] = rec
        if rec.old_path and rec.old_path not in by_path:
            by_path[rec.old_path] = rec

    all_api_items = (
        *api_diff.breaking_changes,
        *api_diff.non_breaking_changes,
        *api_diff.unknown_changes,
    )
    for item in all_api_items:
        rec = by_path.get(item.file_path) or (
            by_path.get(item.old_file_path) if item.old_file_path else None
        )
        if rec is None:
            continue
        candidates = [item.symbol]
        if " -> " in item.symbol:
            candidates.extend(part.strip() for part in item.symbol.split(" -> "))
        for raw_sym in list(candidates):
            if "." in raw_sym and " -> " not in raw_sym:
                candidates.extend(seg for seg in raw_sym.split(".") if seg)
        for cand in candidates:
            if cand and cand not in rec.symbols_touched:
                rec.symbols_touched.append(cand)


def _build_evidence_items(
    *,
    commits: list[CommitRecord],
    changed_files: list[ChangedFileRecord],
    api_diff: PublicAPIDiff,
    issues: list[LinkedIssueInput],
    test_evidence: TestExecutionEvidence | None,
) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []

    for idx, commit in enumerate(commits, start=1):
        items.append(
            EvidenceItem(
                evidence_id=f"EV-COMMIT-{idx}",
                kind="commit",
                refs=[commit.sha],
                files=list(commit.files_touched),
                summary=f"{commit.short_sha}: {commit.subject}",
            )
        )

    for idx, f_rec in enumerate(changed_files, start=1):
        file_paths = [f_rec.path]
        if f_rec.old_path and f_rec.old_path != f_rec.path:
            file_paths.append(f_rec.old_path)
        sym_suffix = (
            f" [symbols: {', '.join(f_rec.symbols_touched[:8])}]"
            if f_rec.symbols_touched
            else ""
        )
        items.append(
            EvidenceItem(
                evidence_id=f"EV-DIFF-{idx}",
                kind="file_diff",
                refs=list(f_rec.commit_shas),
                files=file_paths,
                summary=f"{f_rec.status} {f_rec.path} (+{f_rec.lines_added}/-{f_rec.lines_removed}){sym_suffix}",
            )
        )

    api_items = [
        *api_diff.breaking_changes,
        *api_diff.non_breaking_changes,
        *api_diff.unknown_changes,
    ]
    for idx, api_item in enumerate(api_items, start=1):
        api_files = [api_item.file_path]
        if api_item.old_file_path and api_item.old_file_path != api_item.file_path:
            api_files.append(api_item.old_file_path)
        items.append(
            EvidenceItem(
                evidence_id=f"EV-API-{idx}",
                kind="api_change",
                refs=list(api_item.evidence_refs),
                files=api_files,
                summary=(
                    f"[{api_item.classification}] {api_item.change_type} "
                    f"'{api_item.symbol}' in {api_item.file_path}: {api_item.reason}"
                ),
            )
        )

    for idx, issue in enumerate(issues, start=1):
        items.append(
            EvidenceItem(
                evidence_id=f"EV-ISSUE-{idx}",
                kind="issue",
                refs=[issue.issue_id],
                files=[],
                summary=f"{issue.issue_id}: {issue.title}",
            )
        )

    if test_evidence is not None:
        default_refs = (
            [commits[0].sha]
            if commits
            else ([issues[0].issue_id] if issues else [])
        )
        items.append(
            EvidenceItem(
                evidence_id="EV-TEST-1",
                kind="test_run",
                refs=default_refs,
                files=[],
                summary=(
                    f"Command '{test_evidence.command}' -> {test_evidence.status} "
                    f"(passed={test_evidence.passed}, failed={test_evidence.failed})"
                ),
            )
        )

    return items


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
    sanitized_issues = [
        LinkedIssueInput(
            issue_id=issue.issue_id,
            title=_redact_evidence_text(issue.title),
            body=_redact_evidence_text(issue.body),
        )
        for issue in request.issues
    ]
    sanitized_test_evidence: TestExecutionEvidence | None = None
    if request.test_evidence is not None:
        sanitized_test_evidence = TestExecutionEvidence(
            command=_redact_evidence_text(request.test_evidence.command),
            status=request.test_evidence.status,
            passed=request.test_evidence.passed,
            failed=request.test_evidence.failed,
            summary=_redact_evidence_text(request.test_evidence.summary),
        )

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
