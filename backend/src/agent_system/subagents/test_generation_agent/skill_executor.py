"""Skill-scoped read-only inspection and context collection for UC-07."""

from __future__ import annotations

import os
import re
import stat
import time
from pathlib import Path, PureWindowsPath
from typing import Any

from langgraph.errors import GraphBubbleUp

from agent_system.core.contracts import (
    ListFilesInput,
    ReadFileInput,
    SearchCodeInput,
)
from agent_system.core.security.policy import denied_path_reason
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.skills import (
    LoadedSkill,
    SkillError,
    SkillLoader,
    SkillScopedRegistry,
    neutralize_skill_delimiters,
    render_skill_prompt_block,
)
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.issue_agent.tracing import TracingRegistry
from agent_system.subagents.test_generation_agent.contracts import (
    ModuleASTAnalysis,
    TestGenerationError,
    TestGenerationRequest,
)
from agent_system.subagents.test_generation_agent.prompts import (
    UC07_PROTECTED_TAGS,
    redact_canary_and_secrets,
)

SKILL_NAME = "unit-test-generation"
AGENT_ROLE = "test_generation_agent"

_SPEC_EXTENSIONS = (".md", ".txt", ".rst", ".yaml", ".yml", ".json", ".toml", ".spec")
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _is_reparse_or_link(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if callable(is_junction):
        try:
            if is_junction(path):
                return True
        except OSError:
            return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag):
        return True
    return False


def _has_escape_in_chain(ws: Workspace, rel_norm: str) -> bool:
    candidate = ws.root / rel_norm
    current = candidate
    while True:
        if _is_reparse_or_link(current):
            try:
                resolved = current.resolve()
                resolved.relative_to(ws.root)
            except (OSError, ValueError, RuntimeError):
                return True
            if denied_path_reason(resolved):
                return True
        if current == ws.root:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    return False


def _resolve_specification_context(
    ws: Workspace,
    scoped_registry: SkillScopedRegistry,
    raw_spec: str | None,
) -> tuple[str, str, str | None]:
    """Resolve `request.specification` safely as either a confined file or inline text."""
    if raw_spec is None or not raw_spec.strip():
        return "", "none", None

    if "\n" in raw_spec or "\r" in raw_spec:
        return raw_spec.strip(), "request_specification", None

    candidate = raw_spec.strip()
    norm = candidate.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]

    # Reject obvious traversal, home/absolute paths, or Windows drive qualifiers.
    if (
        ".." in parts
        or norm.startswith(("/", "~"))
        or bool(PureWindowsPath(candidate).drive)
        or bool(_WINDOWS_DRIVE_RE.match(candidate))
    ):
        raise TestGenerationError(
            f"Specification path '{redact_canary_and_secrets(candidate)}' escapes workspace root.",
            code="invalid_specification_path",
            status="blocked",
        )

    looks_like_path = (" " not in candidate) or candidate.lower().endswith(_SPEC_EXTENSIONS)
    if looks_like_path:
        if _has_escape_in_chain(ws, norm):
            raise TestGenerationError(
                f"Specification path '{redact_canary_and_secrets(candidate)}' escapes workspace via symlink or junction.",
                code="invalid_specification_path",
                status="blocked",
            )
        try:
            resolved = ws.resolve(norm)
        except WorkspaceError as exc:
            raise TestGenerationError(
                f"Specification path '{redact_canary_and_secrets(candidate)}' is blocked: {exc}",
                code="invalid_specification_path",
                status="blocked",
            ) from exc

        if denied_path_reason(resolved):
            raise TestGenerationError(
                f"Specification path '{redact_canary_and_secrets(candidate)}' references a denylisted file.",
                code="invalid_specification_path",
                status="blocked",
            )

        if resolved.exists():
            if not resolved.is_file():
                raise TestGenerationError(
                    f"Specification path '{redact_canary_and_secrets(candidate)}' is not a file.",
                    code="invalid_specification_path",
                    status="blocked",
                )
            rel_spec = resolved.relative_to(ws.root).as_posix()
            read_out = scoped_registry.call(
                "read_file",
                ReadFileInput(
                    repo_path=str(ws.root),
                    file_path=rel_spec,
                    max_chars=25_000,
                ),
            )
            if not read_out.success:
                raise TestGenerationError(
                    read_out.error or f"Failed to read specification file '{rel_spec}'.",
                    code="invalid_specification_path",
                    status="blocked",
                )
            return read_out.content, f"spec_file:{rel_spec}", rel_spec

    return candidate, "request_specification", None


def execute_unit_test_generation_skill(
    *,
    ws: Workspace,
    analysis: ModuleASTAnalysis,
    request: TestGenerationRequest,
    bound_registry: Any,
    trace: TraceRecorder,
    skills_root: str | Path | None = None,
) -> tuple[LoadedSkill, SkillScopedRegistry, str, dict[str, Any]]:
    """Load `unit-test-generation` skill, wrap registry, and gather read-only workspace context."""
    started = time.perf_counter()
    traced_registry = TracingRegistry(bound_registry, trace)

    try:
        loader = SkillLoader(
            skills_root,
            registry=bound_registry,
            agent_role=AGENT_ROLE,
        )
        loaded_skill = loader.load(
            SKILL_NAME,
            registry=bound_registry,
            agent_role=AGENT_ROLE,
        )
        scoped_registry = SkillScopedRegistry.from_skill(
            traced_registry,
            loaded_skill,
            agent_role=AGENT_ROLE,
        )
    except SkillError as exc:
        err_msg = neutralize_skill_delimiters(
            redact_canary_and_secrets(f"{type(exc).__name__}: {exc}")
        )
        trace.add(
            "skill_start",
            skill=SKILL_NAME,
            version="unverified",
            run_id=trace.run_id,
        )
        trace.add(
            "skill_error",
            skill=SKILL_NAME,
            version="unverified",
            run_id=trace.run_id,
            status="failed",
            error=err_msg,
            tools=[],
            duration_ms=ms_since(started),
        )
        trace.add(
            "skill_end",
            skill=SKILL_NAME,
            version="unverified",
            run_id=trace.run_id,
            status="failed",
            success=False,
            error=err_msg,
            tools=[],
            duration_ms=ms_since(started),
        )
        raise

    rendered_skill_block = render_skill_prompt_block(
        loaded_skill,
        extra_tags=UC07_PROTECTED_TAGS,
    )
    trace.add(
        "skill_start",
        skill=loaded_skill.name,
        version=loaded_skill.version,
        run_id=trace.run_id,
    )

    try:
        list_out = scoped_registry.call(
            "list_files",
            ListFilesInput(
                repo_path=str(ws.root),
                extensions=[".py", ".md", ".txt", ".toml", ".yaml", ".yml"],
                max_results=150,
            ),
        )
        workspace_files = list(list_out.files) if list_out.success else []

        target_read = scoped_registry.call(
            "read_file",
            ReadFileInput(
                repo_path=str(ws.root),
                file_path=analysis.target_file,
                max_chars=50_000,
            ),
        )
        if not target_read.success:
            raise TestGenerationError(
                target_read.error or f"Unable to read target source '{analysis.target_file}'.",
                code="target_unreadable",
                status="failed",
            )
        target_source = target_read.content

        resolved_spec, spec_source, spec_file = _resolve_specification_context(
            ws, scoped_registry, request.specification
        )

        # Search existing tests/conftest for symbol & convention grounding.
        search_hits: list[dict[str, Any]] = []
        search_query = analysis.import_module.split(".")[-1]
        if search_query:
            search_out = scoped_registry.call(
                "search_code",
                SearchCodeInput(
                    repo_path=str(ws.root),
                    query=search_query,
                    file_extensions=[".py"],
                    case_sensitive=False,
                    max_results=20,
                    context_lines=1,
                ),
            )
            if search_out.success:
                for m in search_out.matches[:10]:
                    search_hits.append(
                        {
                            "file_path": m.file_path,
                            "line_number": m.line_number,
                            "line_content": m.line_content,
                        }
                    )

        conftest_snippets: list[dict[str, str]] = []
        for cf in analysis.existing_conventions.conftest_files[:2]:
            cf_out = scoped_registry.call(
                "read_file",
                ReadFileInput(repo_path=str(ws.root), file_path=cf, max_chars=4_000),
            )
            if cf_out.success:
                conftest_snippets.append({"file_path": cf, "content": cf_out.content})

        existing_tests_snippets: list[dict[str, str]] = []
        for tf in analysis.existing_conventions.existing_test_files[:2]:
            tf_out = scoped_registry.call(
                "read_file",
                ReadFileInput(repo_path=str(ws.root), file_path=tf, max_chars=4_000),
            )
            if tf_out.success:
                existing_tests_snippets.append({"file_path": tf, "content": tf_out.content})

        collected_context: dict[str, Any] = {
            "target_source": target_source,
            "resolved_specification": resolved_spec,
            "specification_source": spec_source,
            "specification_file": spec_file,
            "workspace_files": workspace_files,
            "search_hits": search_hits,
            "conftest_snippets": conftest_snippets,
            "existing_tests_snippets": existing_tests_snippets,
            "tools_called": list(traced_registry.tools_called),
        }
    except GraphBubbleUp:
        raise
    except (SkillError, TestGenerationError, Exception) as exc:
        err_msg = neutralize_skill_delimiters(
            redact_canary_and_secrets(f"{type(exc).__name__}: {exc}")
        )
        trace.add(
            "skill_error",
            skill=loaded_skill.name,
            version=loaded_skill.version,
            run_id=trace.run_id,
            status="failed",
            error=err_msg,
            tools=list(traced_registry.tools_called),
            duration_ms=ms_since(started),
        )
        trace.add(
            "skill_end",
            skill=loaded_skill.name,
            version=loaded_skill.version,
            run_id=trace.run_id,
            status="failed",
            success=False,
            error=err_msg,
            tools=list(traced_registry.tools_called),
            duration_ms=ms_since(started),
        )
        raise

    trace.add(
        "skill_end",
        skill=loaded_skill.name,
        version=loaded_skill.version,
        run_id=trace.run_id,
        status="completed",
        success=True,
        tools=list(traced_registry.tools_called),
        duration_ms=ms_since(started),
    )
    return loaded_skill, scoped_registry, rendered_skill_block, collected_context
