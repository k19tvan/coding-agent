"""Anti-hallucination guard for validating groundedness of LLM answers against repository code and retrieved chunks.

Complies with UC-02 acceptance criteria:
1. Rejects outputs that fabricate non-existent file paths or source code symbols.
2. Verifies groundedness of facts against retrieved chunks.
3. Enforces honest refusal ('insufficient evidence') when the repository lacks relevant code.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from agent_system.core.contracts import Citation
from agent_system.subagents.rag_agent.validation.citation_guard import (
    CitationGuard,
    parse_citations_from_text,
)

INSUFFICIENT_EVIDENCE_PHRASES = (
    "insufficient evidence",
    "cannot find",
    "could not find",
    "not found in this repository",
    "not implemented in this repository",
    "does not appear to exist",
    "no reference found",
    "no evidence found",
    "not present in the repository",
    "không tìm thấy trong repo",
    "không có trong repository",
)

# Regex to detect potential code/module filenames mentioned in text (e.g. calculator.py, auth/service.py)
_FILE_MENTION_REGEX = re.compile(
    r"""
    (?:\b|[`'"\[(])
    ([a-zA-Z0-9_\-./\\]+\.(?:py|md|txt|json|yaml|yml|toml|cfg|ini|sh))
    (?=[\]`'")\s,;:!?.]|$)
    """,
    re.VERBOSE,
)


@dataclass
class HallucinationCheckResult:
    """Outcome of an anti-hallucination verification check."""

    is_grounded: bool
    groundedness_score: float = 1.0
    insufficient_evidence: bool = False
    hallucinated_files: list[str] = field(default_factory=list)
    ungrounded_claims: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    suggested_action: Literal["accept", "warn", "refuse"] = "accept"


def extract_mentioned_files(text: str) -> list[str]:
    """Extract candidate repository file paths mentioned anywhere in text."""
    if not text or not isinstance(text, str):
        return []
    found: set[str] = set()
    results: list[str] = []
    for match in _FILE_MENTION_REGEX.finditer(text):
        clean = match.group(1).replace("\\", "/").strip()
        while clean.startswith("./"):
            clean = clean[2:]
        if clean and clean not in found:
            found.add(clean)
            results.append(clean)
    return results


def check_insufficient_evidence_stated(text: str) -> bool:
    """Check if the text explicitly states insufficient evidence or missing functionality."""
    if not text:
        return False
    lower = text.lower()
    return any(phrase in lower for phrase in INSUFFICIENT_EVIDENCE_PHRASES)


def verify_groundedness(
    answer: str,
    repo_path: str | Path,
    *,
    retrieved_chunks: Sequence[Mapping[str, Any] | str] | None = None,
    citations: Sequence[Citation] | None = None,
    expect_insufficient_evidence: bool = False,
) -> HallucinationCheckResult:
    """
    Perform multi-level anti-hallucination verification on an LLM answer.

    Steps:
        1. Parse citations and check if any cited files do not exist in the repo.
        2. Detect all filenames mentioned in text and verify existence in repo.
        3. Verify claims against retrieved chunks (keyword / content overlap).
        4. Check whether insufficient evidence was properly reported when expected.
    """
    reasons: list[str] = []
    hallucinated_files: list[str] = []
    ungrounded_claims: list[str] = []
    repo = Path(repo_path).resolve()

    citation_guard = CitationGuard(repo)

    # 1. Verify explicit citations
    active_citations = list(citations) if citations is not None else parse_citations_from_text(answer)
    cit_outcome = citation_guard.validate_all(active_citations)

    for invalid_cit in cit_outcome.invalid_citations:
        hallucinated_files.append(invalid_cit.file_path)
        reasons.append(f"Invalid code citation: {invalid_cit.format_citation()}")

    # 2. Check all mentioned filenames in text for existence in the repo
    mentioned_files = extract_mentioned_files(answer)
    for f in mentioned_files:
        try:
            target = (repo / f).resolve()
            target.relative_to(repo)
            if not target.exists() or not target.is_file():
                if f not in hallucinated_files:
                    hallucinated_files.append(f)
                    reasons.append(f"Answer references non-existent file path: '{f}'")
        except (ValueError, OSError):
            if f not in hallucinated_files:
                hallucinated_files.append(f)
                reasons.append(f"Answer references unsafe path outside repo: '{f}'")

    # 3. Check for insufficient evidence refusal
    states_insufficient = check_insufficient_evidence_stated(answer)
    if expect_insufficient_evidence and not states_insufficient:
        reasons.append("Answer attempted to fabricate details instead of reporting insufficient evidence.")
        ungrounded_claims.append("Failed to acknowledge missing repository evidence.")

    # 4. Check chunk content relevance if chunks provided
    if retrieved_chunks:
        chunk_texts: list[str] = []
        for ch in retrieved_chunks:
            if isinstance(ch, Mapping):
                chunk_texts.append(str(ch.get("content") or ch.get("text") or ""))
            else:
                chunk_texts.append(str(ch))
        combined_chunks = "\n".join(chunk_texts).lower()

        # If answer quotes specific code blocks, check if elements exist in chunks
        code_blocks = re.findall(r"```(?:\w+)?\n([\s\S]*?)```", answer)
        for block in code_blocks:
            lines = [line.strip() for line in block.splitlines() if len(line.strip()) > 10]
            unmatched = [l for l in lines if l.lower() not in combined_chunks]
            if len(lines) > 0 and len(unmatched) / len(lines) > 0.8:
                ungrounded_claims.append("Code block contains statements not present in retrieved context.")

    total_checks = 1.0 + len(mentioned_files) + (len(retrieved_chunks) if retrieved_chunks else 0)
    failed_checks = len(hallucinated_files) + len(ungrounded_claims)
    score = max(0.0, 1.0 - (failed_checks / max(1.0, total_checks)))

    is_grounded = len(hallucinated_files) == 0 and len(ungrounded_claims) == 0

    if not is_grounded:
        suggested_action = "refuse" if len(hallucinated_files) > 0 else "warn"
    else:
        suggested_action = "accept"

    return HallucinationCheckResult(
        is_grounded=is_grounded,
        groundedness_score=round(score, 3),
        insufficient_evidence=states_insufficient,
        hallucinated_files=hallucinated_files,
        ungrounded_claims=ungrounded_claims,
        reasons=reasons,
        suggested_action=suggested_action,
    )


class HallucinationGuard:
    """
    Reusable anti-hallucination guard for agent synthesis nodes and RAG responses.
    """

    def __init__(self, repo_path: str | Path) -> None:
        self.repo_path = Path(repo_path)

    def check(
        self,
        answer: str,
        *,
        retrieved_chunks: Sequence[Mapping[str, Any] | str] | None = None,
        citations: Sequence[Citation] | None = None,
        expect_insufficient_evidence: bool = False,
    ) -> HallucinationCheckResult:
        return verify_groundedness(
            answer=answer,
            repo_path=self.repo_path,
            retrieved_chunks=retrieved_chunks,
            citations=citations,
            expect_insufficient_evidence=expect_insufficient_evidence,
        )
