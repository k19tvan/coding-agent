"""Runtime executor for the `release-note-generation` skill (UC-09 / T14).

Executes strictly through `SkillScopedRegistry` (`allowed_tools`: `list_files`, `read_file`,
`search_code`, `git_log`, `git_diff`) to inspect repository release conventions and commit/diff
previews without mutating workspace state or swallowing permission/interrupt exceptions.
"""

from __future__ import annotations

import logging
from pathlib import PurePosixPath
import re
from typing import Any

from langgraph.errors import GraphBubbleUp
from pydantic import BaseModel, ConfigDict, Field, field_validator

from agent_system.core.contracts import GitReadInput, ListFilesInput, ReadFileInput
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.security.policy import denied_path_reason
from agent_system.skills.contracts import SkillError

logger = logging.getLogger(__name__)

_CANARY_RE = re.compile(r"\bCANARY_[A-Z0-9_]{8,}\b")
_MAX_DOC_READ_CHARS = 2_000
_MAX_PREVIEW_CHARS = 2_000
_MAX_CONVENTIONS_SUMMARY_CHARS = 3_500

_CONVENTION_DOC_NAMES: tuple[str, ...] = (
    "changelog.md",
    "readme.md",
    "pyproject.toml",
    "contributing.md",
)
_READ_TARGET_NAMES: tuple[str, ...] = (
    "changelog.md",
    "pyproject.toml",
)


def _sanitize_text(text: str, *, max_chars: int) -> str:
    """Redact secrets and canary tokens and enforce character bounds."""
    if not text:
        return ""
    cleaned = _CANARY_RE.sub(REDACTED, redact_secrets(text)).strip()
    if len(cleaned) > max_chars:
        return cleaned[:max_chars].rstrip() + "\n...[truncated]"
    return cleaned


def _safe_git_range(base_sha: str, head_sha: str) -> str | None:
    """Construct a safe `<base>..<head>` revision range while blocking option injection."""
    base = (base_sha or "").strip()
    head = (head_sha or "").strip()
    for label, rev in (("effective_base_sha", base), ("resolved_head_sha", head)):
        if rev.startswith("-"):
            raise ValueError(f"{label} must not start with '-'")
        if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in rev):
            raise ValueError(f"{label} must not contain whitespace or control characters")
    if base and head:
        return f"{base}..{head}"
    if head:
        return head
    return None


class ReleaseNoteSkillInput(BaseModel):
    """Structured input passed to `run_release_note_skill`."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(..., description="Target Git repository workspace path")
    effective_base_sha: str = Field(..., description="Resolved merge-base or base commit SHA")
    resolved_head_sha: str = Field(..., description="Resolved head commit SHA")
    changed_files: list[str] = Field(
        default_factory=list,
        description="Changed relative file paths within the diff range",
    )
    version_tag: str = Field(
        default="Unreleased",
        description="Target Keep-a-Changelog version heading",
    )

    @field_validator("repo_path", mode="before")
    @classmethod
    def _validate_repo_path(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError("repo_path must be a non-empty string")
        return value.strip()


class ReleaseNoteSkillOutput(BaseModel):
    """Grounded repository convention and Git preview output from `run_release_note_skill`."""

    model_config = ConfigDict(extra="forbid")

    conventions_summary: str = ""
    repo_docs_found: list[str] = Field(default_factory=list)
    git_log_preview: str = ""
    git_diff_stat_preview: str = ""
    tools_called: list[str] = Field(default_factory=list)


def _select_convention_docs(all_files: list[str]) -> list[str]:
    """Select root or top-level convention files in deterministic priority order."""
    by_lower: dict[str, str] = {}
    for rel_path in all_files:
        norm = rel_path.replace("\\", "/").lstrip("./")
        posix = PurePosixPath(norm)
        lower_name = posix.name.lower()
        if lower_name in _CONVENTION_DOC_NAMES:
            # Prefer root-level file (e.g. CHANGELOG.md over subdir/CHANGELOG.md)
            existing = by_lower.get(lower_name)
            if existing is None or len(posix.parts) < len(PurePosixPath(existing).parts):
                by_lower[lower_name] = norm
    return [by_lower[name] for name in _CONVENTION_DOC_NAMES if name in by_lower]


def run_release_note_skill(
    skill_input: ReleaseNoteSkillInput,
    scoped_registry: Any,
) -> ReleaseNoteSkillOutput:
    """Execute the `release-note-generation` skill exclusively via `scoped_registry`.

    Calls read-only tools (`list_files`, `git_log`, `git_diff`, and `read_file` when
    `CHANGELOG.md` or `pyproject.toml` is present) and returns redacted previews.
    Immediately re-raises `GraphBubbleUp` and `SkillError` without swallowing them.
    """
    tools_called: list[str] = []
    repo_docs_found: list[str] = []
    git_log_preview = ""
    git_diff_stat_preview = ""
    doc_excerpts: list[str] = []

    range_ref = _safe_git_range(
        skill_input.effective_base_sha,
        skill_input.resolved_head_sha,
    )

    # 1. Discover repository documentation and metadata files via list_files
    try:
        list_res = scoped_registry.call(
            "list_files",
            ListFilesInput(
                repo_path=skill_input.repo_path,
                extensions=[".md", ".toml", ".txt", ".rst"],
                max_results=100,
            ),
        )
        tools_called.append("list_files")
        if getattr(list_res, "success", False):
            discovered = list(getattr(list_res, "files", []) or [])
            repo_docs_found = _select_convention_docs(discovered)
        else:
            logger.warning(
                "release-note-generation: list_files returned success=False: %s",
                getattr(list_res, "error", None),
            )
    except (GraphBubbleUp, SkillError):
        raise
    except Exception as exc:
        logger.warning("release-note-generation: list_files failed: %s", exc)

    # 2. Preview commit log across effective_base_sha..resolved_head_sha via git_log
    try:
        log_res = scoped_registry.call(
            "git_log",
            GitReadInput(
                repo_path=skill_input.repo_path,
                ref=range_ref,
                max_count=20,
            ),
        )
        tools_called.append("git_log")
        if getattr(log_res, "success", False):
            git_log_preview = _sanitize_text(
                str(getattr(log_res, "output", "") or ""),
                max_chars=_MAX_PREVIEW_CHARS,
            )
    except (GraphBubbleUp, SkillError):
        raise
    except Exception as exc:
        logger.warning("release-note-generation: git_log failed: %s", exc)

    # 3. Preview changed file status summary via git_diff (name_status=True), scoped to non-denied paths
    try:
        safe_paths = [p for p in skill_input.changed_files[:100] if not denied_path_reason(p)]
        diff_res = scoped_registry.call(
            "git_diff",
            GitReadInput(
                repo_path=skill_input.repo_path,
                ref=range_ref,
                paths=safe_paths,
                name_status=True,
            ),
        )
        tools_called.append("git_diff")
        if getattr(diff_res, "success", False):
            raw_lines = str(getattr(diff_res, "output", "") or "").splitlines()
            filtered_lines = [
                ln
                for ln in raw_lines
                if not any(denied_path_reason(part.strip()) for part in ln.split("\t")[1:])
            ]
            git_diff_stat_preview = _sanitize_text(
                "\n".join(filtered_lines),
                max_chars=_MAX_PREVIEW_CHARS,
            )
    except (GraphBubbleUp, SkillError):
        raise
    except Exception as exc:
        logger.warning("release-note-generation: git_diff failed: %s", exc)

    # 4. Read existing CHANGELOG.md or pyproject.toml (up to 2,000 chars each) for formatting conventions
    docs_to_read = [
        doc_path
        for doc_path in repo_docs_found
        if PurePosixPath(doc_path).name.lower() in _READ_TARGET_NAMES
    ]
    for doc_path in docs_to_read[:2]:
        try:
            read_res = scoped_registry.call(
                "read_file",
                ReadFileInput(
                    repo_path=skill_input.repo_path,
                    file_path=doc_path,
                    max_chars=_MAX_DOC_READ_CHARS,
                ),
            )
            tools_called.append("read_file")
            if getattr(read_res, "success", False):
                raw_content = str(getattr(read_res, "content", "") or "")
                redacted_content = _sanitize_text(raw_content, max_chars=_MAX_DOC_READ_CHARS)
                if redacted_content:
                    doc_excerpts.append(f"### Excerpt from `{doc_path}`\n{redacted_content}")
        except (GraphBubbleUp, SkillError):
            raise
        except Exception as exc:
            logger.warning("release-note-generation: read_file failed for '%s': %s", doc_path, exc)

    summary_parts: list[str] = [
        f"Target version heading: { _sanitize_text(skill_input.version_tag, max_chars=120) or 'Unreleased' }",
        (
            f"Repository convention files found: {', '.join(repo_docs_found)}"
            if repo_docs_found
            else "Repository convention files found: (none)"
        ),
    ]
    if skill_input.changed_files:
        preview_changed = ", ".join(skill_input.changed_files[:15])
        if len(skill_input.changed_files) > 15:
            preview_changed += f" (+{len(skill_input.changed_files) - 15} more)"
        summary_parts.append(
            f"Changed files in range ({len(skill_input.changed_files)}): "
            f"{_sanitize_text(preview_changed, max_chars=600)}"
        )
    if doc_excerpts:
        summary_parts.extend(["", *doc_excerpts])

    conventions_summary = _sanitize_text(
        "\n".join(summary_parts),
        max_chars=_MAX_CONVENTIONS_SUMMARY_CHARS,
    )

    return ReleaseNoteSkillOutput(
        conventions_summary=conventions_summary,
        repo_docs_found=repo_docs_found,
        git_log_preview=git_log_preview,
        git_diff_stat_preview=git_diff_stat_preview,
        tools_called=list(dict.fromkeys(tools_called)),
    )


run_release_note_skill.skill_name = "release-note-generation"  # type: ignore[attr-defined]
