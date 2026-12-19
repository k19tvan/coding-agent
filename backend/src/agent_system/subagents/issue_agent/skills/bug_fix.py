"""Bug-fix localization and reproduction context skill (`bug-fix`).

Specializes repository context gathering for software defects:
1. Extracts exception types, traceback line numbers, file references, and symbol names.
2. Inventories both suspect source modules and existing unit test files (`test_*.py`, `*_test.py`, `tests/`).
3. Searches Python files for failure signals and symbols to collect `file:line` citations.
4. Reads top suspect source files AND matching test files so the agent can localize the root cause
   and produce concrete reproduction steps and verification criteria.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

from langgraph.errors import GraphBubbleUp

from agent_system.core.contracts import (
    ContextSource,
    GatherContextInput,
    GatherContextOutput,
    ListFilesInput,
    ReadFileInput,
    SearchCodeInput,
)
from agent_system.core.redaction import redact_secrets
from agent_system.skills.contracts import SkillError
from agent_system.subagents.issue_agent.skills.gather_context import (
    _MAX_FILES,
    _MAX_FILES_TO_READ,
    _MAX_READ_CHARS,
    _MAX_SEARCH_RESULTS,
    _extract_keywords,
    _find_relevant_files,
)

logger = logging.getLogger(__name__)

_EXCEPTION_PATTERN = re.compile(
    r"\b([A-Z][a-zA-Z0-9]*(?:Error|Exception|Warning|Fault))\b"
)
_LINE_NUMBER_PATTERN = re.compile(
    r"(?:\bline\s+|\bL|:)(\d{1,5})\b", re.IGNORECASE
)


def _extract_bug_signals(
    title: str,
    description: str,
    clarified_text: str | None,
    conversation_context: str | None = None,
) -> tuple[list[str], list[str], list[int]]:
    """Extract prioritized search keywords, exception names, and line numbers from a bug report."""
    full_text = f"{title} {description}"
    if clarified_text:
        full_text += f" {clarified_text}"
    if conversation_context:
        full_text += f" {conversation_context}"
    sanitized = redact_secrets(full_text, placeholder=" ")

    exceptions: list[str] = []
    seen_exc: set[str] = set()
    for match in _EXCEPTION_PATTERN.finditer(sanitized):
        exc_name = match.group(1)
        lower = exc_name.lower()
        if lower not in seen_exc:
            exceptions.append(exc_name)
            seen_exc.add(lower)

    line_numbers: list[int] = []
    for match in _LINE_NUMBER_PATTERN.finditer(sanitized):
        line_no = int(match.group(1))
        if line_no > 0 and line_no not in line_numbers:
            line_numbers.append(line_no)

    base_keywords = _extract_keywords(
        title, description, clarified_text, conversation_context
    )

    merged_keywords: list[str] = []
    seen_kw: set[str] = set()
    for candidate in [*base_keywords, *exceptions]:
        lower = candidate.lower()
        if lower not in seen_kw:
            merged_keywords.append(candidate)
            seen_kw.add(lower)

    if not merged_keywords:
        words = redact_secrets(title, placeholder=" ").split()[:3]
        merged_keywords = [w for w in words if len(w) >= 3 and not w.isupper()]

    return merged_keywords[:10], exceptions, line_numbers[:5]


def _is_test_file(file_path: str) -> bool:
    """Return True if `file_path` follows standard Python pytest naming conventions."""
    norm = file_path.replace("\\", "/").lower()
    name = Path(norm).name
    parts = Path(norm).parts
    return (
        name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
        or "tests" in parts
        or "test" in parts
    )


def _find_matching_test_files(
    all_files: list[str],
    suspect_source_files: list[str],
    keywords: list[str],
) -> list[str]:
    """Identify test files in `all_files` that correspond to suspect modules or issue keywords."""
    all_test_files = [f for f in all_files if _is_test_file(f)]
    if not all_test_files:
        return []

    suspect_stems = {
        Path(f).stem.lower()
        for f in suspect_source_files
        if not _is_test_file(f) and len(Path(f).stem) >= 3
    }
    kw_tokens = {
        part.lower()
        for kw in keywords
        for part in re.split(r"[_\-./]", kw)
        if len(part) >= 3
    }

    ranked: list[str] = []
    for tf in all_test_files:
        stem = Path(tf).stem.lower()
        if any(s in stem for s in suspect_stems):
            ranked.append(tf)
        elif any(tok in stem for tok in kw_tokens):
            ranked.append(tf)

    for tf in all_test_files:
        if tf not in ranked:
            ranked.append(tf)

    return ranked[:5]


def bug_fix_context(
    skill_input: GatherContextInput,
    registry: Any,
) -> GatherContextOutput:
    """
    Gather defect-localization and test-reproduction context for the `bug-fix` skill.

    Invokes `list_files`, `search_code`, and `read_file` via `registry`, pairing suspect source
    files with existing unit test files and building a structured localization summary.
    """
    logger.info(
        "bug_fix_context: starting defect localization for issue '%s'",
        skill_input.title,
    )

    sources: list[ContextSource] = []
    files_found: set[str] = set()
    tools_called: list[str] = []

    keywords, exceptions, line_numbers = _extract_bug_signals(
        skill_input.title,
        skill_input.description,
        skill_input.clarified_text,
        skill_input.conversation_context,
    )
    logger.debug(
        "bug_fix_context: keywords=%s exceptions=%s line_numbers=%s",
        keywords,
        exceptions,
        line_numbers,
    )

    all_files: list[str] = []
    suspect_source_files: list[str] = []
    candidate_test_files: list[str] = []

    logger.info("bug_fix_context: calling tool list_files")
    tools_called.append("list_files")

    try:
        list_result = registry.call(
            "list_files",
            ListFilesInput(
                repo_path=skill_input.repo_path,
                extensions=[".py", ".md", ".yaml", ".yml", ".toml"],
                max_results=_MAX_FILES,
            ),
        )

        if list_result.success:
            all_files = list_result.files
            files_found.update(all_files)

            file_list_preview = all_files[:20]
            sources.append(
                ContextSource(
                    tool_name="list_files",
                    content=(
                        f"Repo structure ({len(all_files)} files found"
                        + (" - truncated" if list_result.truncated else "")
                        + "):\n"
                        + "\n".join(f"  {f}" for f in file_list_preview)
                        + ("\n  ..." if len(all_files) > 20 else "")
                    ),
                    relevance_note="Overall repository file inventory for defect localization",
                )
            )

            relevant_all = _find_relevant_files(all_files, keywords)
            suspect_source_files = [f for f in relevant_all if not _is_test_file(f)]
            candidate_test_files = _find_matching_test_files(
                all_files, suspect_source_files, keywords
            )

            if suspect_source_files or candidate_test_files:
                detail_lines: list[str] = []
                if suspect_source_files:
                    detail_lines.append("Suspect source files matching bug keywords:")
                    detail_lines.extend(f"  {f}" for f in suspect_source_files)
                if candidate_test_files:
                    detail_lines.append("Existing test files discovered for reproduction:")
                    detail_lines.extend(f"  {f}" for f in candidate_test_files)
                sources.append(
                    ContextSource(
                        tool_name="list_files",
                        content="\n".join(detail_lines),
                        relevance_note="Suspect source modules and test files matched by name",
                    )
                )
        else:
            logger.warning("bug_fix_context: list_files failed: %s", list_result.error)
            sources.append(
                ContextSource(
                    tool_name="list_files",
                    content=f"Could not list files: {list_result.error}",
                    relevance_note="Tool error",
                )
            )
    except (GraphBubbleUp, SkillError):
        raise
    except Exception as exc:
        logger.error("bug_fix_context: error calling list_files: %s", exc, exc_info=True)

    logger.info("bug_fix_context: calling tool search_code with %d keywords", len(keywords))
    tools_called.append("search_code")

    search_hits_by_file: dict[str, list[str]] = {}
    hit_locations: list[str] = []

    for keyword in keywords[:5]:
        try:
            search_result = registry.call(
                "search_code",
                SearchCodeInput(
                    repo_path=skill_input.repo_path,
                    query=keyword,
                    is_regex=False,
                    file_extensions=[".py"],
                    case_sensitive=False,
                    max_results=_MAX_SEARCH_RESULTS,
                    context_lines=2,
                ),
            )

            if search_result.success and search_result.matches:
                for match in search_result.matches[:5]:
                    fp = match.file_path
                    files_found.add(fp)
                    search_hits_by_file.setdefault(fp, [])

                    loc = f"{fp}:{match.line_number}"
                    if loc not in hit_locations:
                        hit_locations.append(loc)

                    snippet_lines = (
                        match.context_before
                        + [f">>> {match.line_number}: {match.line_content}"]
                        + match.context_after
                    )
                    search_hits_by_file[fp].append(
                        f"  [line {match.line_number}] " + "\n  ".join(snippet_lines)
                    )

                    if not _is_test_file(fp) and fp not in suspect_source_files:
                        suspect_source_files.append(fp)
                    elif _is_test_file(fp) and fp not in candidate_test_files:
                        candidate_test_files.insert(0, fp)

                    sources.append(
                        ContextSource(
                            tool_name="search_code",
                            file_path=fp,
                            line_number=match.line_number,
                            content=(
                                f"Bug signal '{keyword}' matched in {fp}:{match.line_number}\n"
                                + "\n".join(snippet_lines)
                            ),
                            relevance_note=f"Defect localization match for '{keyword}'",
                        )
                    )
        except (GraphBubbleUp, SkillError):
            raise
        except Exception as exc:
            logger.error(
                "bug_fix_context: search_code error for '%s': %s", keyword, exc, exc_info=True
            )

    # Refresh candidate test files now that search_code may have discovered additional suspect modules
    if all_files:
        for tf in _find_matching_test_files(all_files, suspect_source_files, keywords):
            if tf not in candidate_test_files:
                candidate_test_files.append(tf)

    # Prioritize reading top suspect source files AND at least one matching test file (up to 3 total)
    ranked_source_hits = sorted(
        [f for f in search_hits_by_file if not _is_test_file(f)],
        key=lambda f: len(search_hits_by_file[f]),
        reverse=True,
    )
    for sf in suspect_source_files:
        if sf not in ranked_source_hits:
            ranked_source_hits.append(sf)

    files_to_read: list[str] = []
    max_source_slots = _MAX_FILES_TO_READ - (1 if candidate_test_files else 0)
    for sf in ranked_source_hits:
        if sf not in files_to_read and len(files_to_read) < max_source_slots:
            files_to_read.append(sf)

    for tf in candidate_test_files:
        if tf not in files_to_read and len(files_to_read) < _MAX_FILES_TO_READ:
            files_to_read.append(tf)

    for fallback_file in _find_relevant_files(list(files_found), keywords):
        if fallback_file not in files_to_read and len(files_to_read) < _MAX_FILES_TO_READ:
            files_to_read.append(fallback_file)

    if files_to_read:
        logger.info(
            "bug_fix_context: calling tool read_file for %d file(s): %s",
            len(files_to_read),
            files_to_read,
        )
        tools_called.append("read_file")

        for file_path in files_to_read:
            try:
                read_result = registry.call(
                    "read_file",
                    ReadFileInput(
                        repo_path=skill_input.repo_path,
                        file_path=file_path,
                        max_chars=_MAX_READ_CHARS,
                    ),
                )

                if read_result.success:
                    role_note = (
                        "Existing unit test file for bug reproduction"
                        if _is_test_file(file_path)
                        else "Suspect source module for root-cause analysis"
                    )
                    sources.append(
                        ContextSource(
                            tool_name="read_file",
                            file_path=file_path,
                            content=(
                                f"Contents of {file_path} "
                                f"(lines {read_result.start_line}-{read_result.end_line}"
                                f"/{read_result.total_lines}"
                                + (" - truncated" if read_result.truncated else "")
                                + "):\n"
                                + read_result.content
                            ),
                            relevance_note=role_note,
                        )
                    )
                else:
                    logger.warning(
                        "bug_fix_context: read_file '%s' failed: %s",
                        file_path,
                        read_result.error,
                    )
            except (GraphBubbleUp, SkillError):
                raise
            except Exception as exc:
                logger.error(
                    "bug_fix_context: read_file error for '%s': %s",
                    file_path,
                    exc,
                    exc_info=True,
                )

    summary = _build_bug_fix_summary(
        title=skill_input.title,
        keywords=keywords,
        exceptions=exceptions,
        line_numbers=line_numbers,
        suspect_source_files=suspect_source_files,
        candidate_test_files=candidate_test_files,
        hit_locations=hit_locations,
        sources=sources,
    )

    return GatherContextOutput(
        sources=sources,
        files_found=sorted(files_found),
        keywords_used=keywords,
        tools_called=list(dict.fromkeys(tools_called)),
        summary=summary,
    )


bug_fix_context.skill_name = "bug-fix"  # type: ignore[attr-defined]
bug_fix_skill = bug_fix_context


def _build_bug_fix_summary(
    *,
    title: str,
    keywords: list[str],
    exceptions: list[str],
    line_numbers: list[int],
    suspect_source_files: list[str],
    candidate_test_files: list[str],
    hit_locations: list[str],
    sources: list[ContextSource],
) -> str:
    """Build the structured bug-fix localization & reproduction summary."""
    lines = [
        f"# Bug-Fix Localization & Reproduction Context for: \"{title}\"",
        "",
        f"**Keywords & failure signals searched:** {', '.join(keywords) if keywords else '(none)'}",
    ]

    if exceptions or line_numbers:
        signal_parts: list[str] = []
        if exceptions:
            signal_parts.append(f"exceptions={', '.join(exceptions)}")
        if line_numbers:
            signal_parts.append(
                f"referenced_lines={', '.join(str(n) for n in line_numbers)}"
            )
        lines.append(f"**Detected exception / traceback signals:** {'; '.join(signal_parts)}")

    lines.append("")
    lines.append(
        f"**Suspect source files ({len(suspect_source_files)}):** "
        + (", ".join(suspect_source_files[:5]) if suspect_source_files else "(none identified)")
    )
    lines.append(
        f"**Test files discovered for reproduction ({len(candidate_test_files)}):** "
        + (", ".join(candidate_test_files[:5]) if candidate_test_files else "(none found in repo)")
    )

    if hit_locations:
        lines.append(
            f"**Matched code locations (file:line):** {', '.join(hit_locations[:10])}"
        )

    lines.extend(
        [
            "",
            "**Bug-Fix Verification Checklist (skill: bug-fix):**",
            "  - Cite only verified suspect files from <evidence_files> in affected_files.",
            "  - Include concrete reproduction_steps referencing the defective symbol and input.",
            "  - Define testable acceptance_criteria verifying the defect is resolved without regressions.",
            "",
            f"**Total:** {len(sources)} context sources collected.",
        ]
    )
    return "\n".join(lines)
