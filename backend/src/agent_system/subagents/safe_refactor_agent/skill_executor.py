"""Skill loader, permission scope enforcement, and discovery executor for `safe-refactor` (UC-10)."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path, PurePosixPath
from typing import Any

from langgraph.errors import GraphBubbleUp
from pydantic import BaseModel, ConfigDict, Field

from agent_system.core.contracts import (
    GitReadInput,
    ListFilesInput,
    ReadFileInput,
    SearchCodeInput,
)
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.security.policy import denied_path_reason
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.skills import (
    LoadedSkill,
    SkillError,
    SkillLoader,
    SkillScopedRegistry,
    neutralize_skill_delimiters,
    render_skill_prompt_block,
    validate_skill_permissions,
)
from agent_system.subagents.safe_refactor_agent.prompts import SAFE_REFACTOR_DATA_TAGS

logger = logging.getLogger(__name__)

SKILL_NAME = "safe-refactor"
AGENT_ROLE = "safe_refactor_agent"

_CANARY_RE = re.compile(r"\bCANARY_[A-Z0-9_]{6,}\b", re.IGNORECASE)
_MAX_READ_FILE_CHARS = 12_000
_MAX_DOC_CHARS = 3_000
_CONVENTION_DOC_NAMES = frozenset({"readme.md", "pyproject.toml", "contributing.md"})
_TEST_FILE_RE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")


def _sanitize_for_prompt(text: str) -> str:
    if not text:
        return ""
    scrubbed = _CANARY_RE.sub(REDACTED, redact_secrets(text))
    return neutralize_skill_delimiters(scrubbed, extra_tags=SAFE_REFACTOR_DATA_TAGS)


class SafeRefactorSkillInput(BaseModel):
    """Input for `run_safe_refactor_skill`."""

    model_config = ConfigDict(extra="forbid")

    repo_path: str = Field(..., min_length=1)
    goal: str = Field(..., min_length=1)
    scope_paths: list[str] = Field(default_factory=list)
    target_symbol: str | None = None
    max_source_files: int = Field(default=12, ge=1, le=50)


class SafeRefactorSkillOutput(BaseModel):
    """Loaded skill metadata, scoped registry handle, and sanitized workspace discovery."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    skill_name: str
    skill_version: str
    content_hash: str
    allowed_tools: list[str] = Field(default_factory=list)
    skill_prompt_block: str = ""
    all_files: list[str] = Field(default_factory=list)
    file_contents: dict[str, str] = Field(default_factory=dict)
    raw_file_contents: dict[str, str] = Field(default_factory=dict)
    repo_docs: dict[str, str] = Field(default_factory=dict)
    symbol_matches: list[str] = Field(default_factory=list)
    tools_called: list[str] = Field(default_factory=list)
    git_status_output: str = ""


def load_safe_refactor_skill(
    registry: Any,
    *,
    skills_root: str | Path | None = None,
) -> tuple[LoadedSkill, SkillScopedRegistry, str]:
    """Load `skills/safe-refactor/SKILL.md`, validate permissions, and return scoped registry."""
    loader = SkillLoader(
        skills_root=skills_root,
        registry=registry,
        agent_role=AGENT_ROLE,
    )
    loaded = loader.load(
        SKILL_NAME,
        registry=registry,
        agent_role=AGENT_ROLE,
    )
    validate_skill_permissions(
        loaded,
        registry=registry,
        agent_role=AGENT_ROLE,
    )
    scoped_registry = SkillScopedRegistry.from_skill(
        registry,
        loaded,
        agent_role=AGENT_ROLE,
    )
    prompt_block = neutralize_skill_delimiters(
        render_skill_prompt_block(loaded, extra_tags=SAFE_REFACTOR_DATA_TAGS),
        extra_tags=(),
    )
    # Keep actual `<skill_contract ...>...</skill_contract>` wrapper rendered by render_skill_prompt_block;
    # inner fields and notes are already neutralized by render_skill_prompt_block.
    prompt_block = render_skill_prompt_block(loaded, extra_tags=SAFE_REFACTOR_DATA_TAGS)
    return loaded, scoped_registry, prompt_block


def emit_skill_end(
    trace: TraceRecorder,
    *,
    skill_name: str,
    skill_version: str,
    status: str = "completed",
    success: bool = True,
    duration_ms: int = 0,
    **extra: Any,
) -> dict[str, Any]:
    """Emit a `skill_end` trace record with consistent `skill` and `version` fields."""
    return trace.add(
        "skill_end",
        skill=skill_name,
        version=skill_version,
        skill_version=skill_version,
        run_id=trace.run_id,
        status=status,
        success=success,
        duration_ms=duration_ms,
        **extra,
    )


def run_safe_refactor_skill(
    skill_input: SafeRefactorSkillInput,
    registry: Any,
    trace: TraceRecorder | None = None,
    *,
    skills_root: str | Path | None = None,
    emit_end: bool = True,
) -> tuple[SafeRefactorSkillOutput, SkillScopedRegistry, LoadedSkill]:
    """Load `safe-refactor` skill, enforce `SkillScopedRegistry`, and discover scoped repo context."""
    t0 = time.perf_counter()
    recorder = trace if trace is not None else TraceRecorder(run_id="safe-refactor-skill")
    loaded: LoadedSkill | None = None
    skill_started = False
    tools_called: list[str] = []

    try:
        loaded, scoped_registry, prompt_block = load_safe_refactor_skill(
            registry,
            skills_root=skills_root,
        )
        recorder.add(
            "skill_start",
            skill=loaded.name,
            version=loaded.version,
            skill_version=loaded.version,
            run_id=recorder.run_id,
            allowed_tools=list(loaded.allowed_tools),
        )
        skill_started = True

        # 1. List workspace files via SkillScopedRegistry
        all_files: list[str] = []
        list_res = scoped_registry.call(
            "list_files",
            ListFilesInput(
                repo_path=skill_input.repo_path,
                extensions=[".py", ".md", ".toml"],
                max_results=300,
            ),
        )
        tools_called.append("list_files")
        if getattr(list_res, "success", False):
            all_files = [
                p.replace("\\", "/").lstrip("./")
                for p in (getattr(list_res, "files", []) or [])
                if not denied_path_reason(p)
            ]

        # 2. Check clean workspace status via git_status
        git_status_output = ""
        try:
            status_res = scoped_registry.call(
                "git_status",
                GitReadInput(repo_path=skill_input.repo_path),
            )
            tools_called.append("git_status")
            if getattr(status_res, "success", False):
                git_status_output = _sanitize_for_prompt(str(getattr(status_res, "output", "") or ""))
        except (GraphBubbleUp, SkillError):
            raise
        except Exception as exc:
            logger.warning("safe-refactor: git_status check skipped: %s", exc)

        # 3. Search for target_symbol if provided
        symbol_matches: list[str] = []
        if skill_input.target_symbol:
            search_res = scoped_registry.call(
                "search_code",
                SearchCodeInput(
                    repo_path=skill_input.repo_path,
                    query=skill_input.target_symbol,
                    file_extensions=[".py"],
                    case_sensitive=True,
                    max_results=100,
                ),
            )
            tools_called.append("search_code")
            if getattr(search_res, "success", False):
                for m in getattr(search_res, "matches", []) or []:
                    fp = str(getattr(m, "file_path", "") or "").replace("\\", "/")
                    if fp and not denied_path_reason(fp) and fp not in symbol_matches:
                        symbol_matches.append(fp)

        # 4. Select Python files to read (prioritize scope_paths + symbol matches, excluding tests unless scoped)
        scope = [s.replace("\\", "/").strip("/") for s in skill_input.scope_paths]
        py_files = [f for f in all_files if f.endswith(".py")]
        prioritized: list[str] = []
        for f in symbol_matches:
            if f in py_files and f not in prioritized:
                prioritized.append(f)
        if scope:
            for f in py_files:
                if any(f == s or f.startswith(f"{s}/") for s in scope) and f not in prioritized:
                    prioritized.append(f)
        for f in py_files:
            if f not in prioritized and not _TEST_FILE_RE.search(f):
                prioritized.append(f)
        for f in py_files:
            if f not in prioritized:
                prioritized.append(f)

        raw_file_contents: dict[str, str] = {}
        sanitized_file_contents: dict[str, str] = {}
        for rel_path in prioritized[: skill_input.max_source_files]:
            read_res = scoped_registry.call(
                "read_file",
                ReadFileInput(
                    repo_path=skill_input.repo_path,
                    file_path=rel_path,
                    max_chars=_MAX_READ_FILE_CHARS,
                ),
            )
            tools_called.append("read_file")
            if getattr(read_res, "success", False):
                raw_text = str(getattr(read_res, "content", "") or "")
                raw_file_contents[rel_path] = raw_text
                sanitized_file_contents[rel_path] = _sanitize_for_prompt(raw_text)

        # 5. Read convention docs (README.md / pyproject.toml) with strict sanitization
        repo_docs: dict[str, str] = {}
        doc_candidates = [
            f
            for f in all_files
            if PurePosixPath(f).name.lower() in _CONVENTION_DOC_NAMES
        ]
        for doc_path in doc_candidates[:2]:
            read_res = scoped_registry.call(
                "read_file",
                ReadFileInput(
                    repo_path=skill_input.repo_path,
                    file_path=doc_path,
                    max_chars=_MAX_DOC_CHARS,
                ),
            )
            tools_called.append("read_file")
            if getattr(read_res, "success", False):
                repo_docs[doc_path] = _sanitize_for_prompt(str(getattr(read_res, "content", "") or ""))

        output = SafeRefactorSkillOutput(
            skill_name=loaded.name,
            skill_version=loaded.version,
            content_hash=loaded.content_hash,
            allowed_tools=list(loaded.allowed_tools),
            skill_prompt_block=prompt_block,
            all_files=all_files,
            file_contents=sanitized_file_contents,
            raw_file_contents=raw_file_contents,
            repo_docs=repo_docs,
            symbol_matches=symbol_matches,
            tools_called=list(dict.fromkeys(tools_called)),
            git_status_output=git_status_output,
        )
        if emit_end:
            emit_skill_end(
                recorder,
                skill_name=loaded.name,
                skill_version=loaded.version,
                status="completed",
                success=True,
                duration_ms=ms_since(t0),
                tools_called=output.tools_called,
            )
        return output, scoped_registry, loaded

    except GraphBubbleUp:
        raise
    except Exception as exc:
        safe_err = _sanitize_for_prompt(f"{type(exc).__name__}: {exc}")
        skill_ver = loaded.version if loaded is not None else "unverified"
        if not skill_started:
            recorder.add(
                "skill_start",
                skill=SKILL_NAME,
                version=skill_ver,
                skill_version=skill_ver,
                run_id=recorder.run_id,
            )
        recorder.add(
            "skill_error",
            skill=SKILL_NAME,
            version=skill_ver,
            skill_version=skill_ver,
            run_id=recorder.run_id,
            error_type=type(exc).__name__,
            error=safe_err,
        )
        emit_skill_end(
            recorder,
            skill_name=SKILL_NAME,
            skill_version=skill_ver,
            status="failed",
            success=False,
            duration_ms=ms_since(t0),
        )
        raise


run_safe_refactor_skill.skill_name = SKILL_NAME  # type: ignore[attr-defined]
