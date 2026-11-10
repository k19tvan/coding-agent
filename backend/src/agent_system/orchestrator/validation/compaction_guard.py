"""Compaction guard for validating and enforcing 5 mandatory sections in context summaries.

Complies with UC-04 acceptance criteria:
1. Compaction validator verifies presence of all 5 mandatory sections:
   - Goal
   - Constraints
   - Completed steps
   - Current state
   - Open risks & next steps
2. Non-empty section content enforcement.
3. Strict schema adherence to prevent memory drift or missing task state.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from agent_system.core.contracts import MANDATORY_COMPACTION_SECTIONS, CompactionSummary

_SECTION_KEY_MAPPING = {
    "goal": "Goal",
    "constraints": "Constraints",
    "completed_steps": "Completed steps",
    "completed steps": "Completed steps",
    "current_state": "Current state",
    "current state": "Current state",
    "open_risks_and_next_steps": "Open risks & next steps",
    "open risks and next steps": "Open risks & next steps",
    "open_risks_&_next_steps": "Open risks & next steps",
    "open risks & next steps": "Open risks & next steps",
    "open risks & next actions": "Open risks & next steps",
}


class CompactionValidationError(ValueError):
    """Raised when compaction summary fails mandatory schema enforcement."""


@dataclass
class CompactionValidationOutcome:
    """Detailed outcome of validating a compaction summary."""

    is_valid: bool
    summary: CompactionSummary | None = None
    missing_sections: list[str] = field(default_factory=list)
    empty_sections: list[str] = field(default_factory=list)
    extra_sections: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def parse_compaction_markdown(text: str) -> dict[str, str]:
    """
    Extract the 5 mandatory sections from a Markdown-formatted summary.

    Recognizes headers like:
        - `### Goal` / `## Goal` / `# Goal`
        - `**Goal**:`
    """
    if not text or not isinstance(text, str):
        return {}

    sections: dict[str, str] = {}
    pattern = re.compile(
        r"""
        (?:^|\n)                                         # Line start
        (?:\#{1,4}\s+|\*\*)                             # Markdown header or bold marker
        (Goal|Constraints|Completed\s+steps|Current\s+state|Open\s+risks\s+(?:&|and)\s+next\s+steps)
        (?:\*\*|\:)?                                     # Closing bold or colon
        \s*\n+                                          # Newlines
        ([\s\S]*?)                                      # Section body content
        (?=(?:\n\#{1,4}\s+|\n\*\*(?:Goal|Constraints|Completed|Current|Open)|$)) # Lookahead for next header or EOF
        """,
        re.VERBOSE | re.IGNORECASE,
    )

    for match in pattern.finditer(text):
        raw_header = match.group(1).strip()
        body = match.group(2).strip()
        normalized_key = _SECTION_KEY_MAPPING.get(raw_header.lower())
        if normalized_key:
            sections[normalized_key] = body

    return sections


def _normalize_dict_keys(data: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize dictionary keys to canonical section names."""
    normalized: dict[str, Any] = {}
    for k, v in data.items():
        clean_k = str(k).strip()
        canonical = _SECTION_KEY_MAPPING.get(clean_k.lower(), clean_k)
        normalized[canonical] = v
    return normalized


def validate_compaction_summary(
    raw: Any,
    *,
    strict: bool = True,
    allow_empty: bool = False,
) -> CompactionValidationOutcome:
    """
    Validate that an input summary contains all 5 mandatory sections with non-empty content.

    Args:
        raw: Input data. Can be a CompactionSummary, dictionary, JSON string, or Markdown text.
        strict: When True, disallows unexpected extra sections.
        allow_empty: When True, permits whitespace-only sections (default False).

    Returns:
        CompactionValidationOutcome describing validation status, missing/empty sections, and errors.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if isinstance(raw, CompactionSummary):
        normalized_data = raw.to_sections_dict()
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                parsed_json = json.loads(stripped)
            except json.JSONDecodeError as exc:
                return CompactionValidationOutcome(
                    is_valid=False,
                    errors=[f"Invalid JSON string in compaction summary: {exc}"],
                )
            if not isinstance(parsed_json, dict):
                return CompactionValidationOutcome(
                    is_valid=False,
                    errors=["JSON summary must parse to an object dictionary"],
                )
            normalized_data = _normalize_dict_keys(parsed_json)
        else:
            md_sections = parse_compaction_markdown(raw)
            if not md_sections:
                return CompactionValidationOutcome(
                    is_valid=False,
                    errors=["Unable to parse any mandatory compaction sections from markdown text"],
                )
            normalized_data = md_sections
    elif isinstance(raw, Mapping):
        normalized_data = _normalize_dict_keys(raw)
    else:
        return CompactionValidationOutcome(
            is_valid=False,
            errors=[f"Unsupported compaction summary input type: {type(raw).__name__}"],
        )

    missing: list[str] = []
    empty: list[str] = []
    extra: list[str] = []

    for expected in MANDATORY_COMPACTION_SECTIONS:
        if expected not in normalized_data:
            missing.append(expected)
        else:
            val = normalized_data[expected]
            if not isinstance(val, str) or not val.strip():
                if not allow_empty:
                    empty.append(expected)

    for k in normalized_data.keys():
        if k not in MANDATORY_COMPACTION_SECTIONS:
            extra.append(k)

    if missing:
        errors.append(f"Missing mandatory section(s): {', '.join(missing)}")
    if empty:
        errors.append(f"Section(s) cannot be empty: {', '.join(empty)}")
    if extra:
        msg = f"Unexpected extra section(s): {', '.join(extra)}"
        if strict:
            errors.append(f"Strict compaction schema violation: {msg}")
        else:
            warnings.append(msg)

    is_valid = len(errors) == 0
    summary_obj: CompactionSummary | None = None
    if is_valid:
        try:
            summary_obj = CompactionSummary(
                Goal=str(normalized_data["Goal"]).strip(),
                Constraints=str(normalized_data["Constraints"]).strip(),
                **{
                    "Completed steps": str(normalized_data["Completed steps"]).strip(),
                    "Current state": str(normalized_data["Current state"]).strip(),
                    "Open risks & next steps": str(normalized_data["Open risks & next steps"]).strip(),
                },
            )
        except Exception as exc:
            is_valid = False
            errors.append(f"Failed to instantiate CompactionSummary model: {exc}")

    return CompactionValidationOutcome(
        is_valid=is_valid,
        summary=summary_obj,
        missing_sections=missing,
        empty_sections=empty,
        extra_sections=extra,
        errors=errors,
        warnings=warnings,
    )


def enforce_compaction_summary(raw: Any, *, strict: bool = True) -> CompactionSummary:
    """
    Enforce that a compaction summary satisfies all 5 sections.

    Raises:
        CompactionValidationError: When one or more sections are missing, empty, or invalid.
    """
    outcome = validate_compaction_summary(raw, strict=strict)
    if not outcome.is_valid:
        raise CompactionValidationError("; ".join(outcome.errors))
    assert outcome.summary is not None
    return outcome.summary


def sanitize_compaction_summary(
    raw: Any,
    default_empty_value: str = "None recorded",
) -> CompactionSummary:
    """
    Gracefully repair and sanitize a summary dictionary, populating missing or empty sections
    with a safe fallback value (`None recorded`).
    """
    if isinstance(raw, CompactionSummary):
        return raw

    outcome = validate_compaction_summary(raw, strict=False, allow_empty=True)
    if outcome.summary is not None and not outcome.empty_sections:
        return outcome.summary

    if isinstance(raw, Mapping):
        base_dict = _normalize_dict_keys(raw)
    elif isinstance(raw, str):
        base_dict = parse_compaction_markdown(raw)
    else:
        base_dict = {}

    sanitized: dict[str, str] = {}
    for section in MANDATORY_COMPACTION_SECTIONS:
        val = base_dict.get(section)
        if isinstance(val, str) and val.strip():
            sanitized[section] = val.strip()
        else:
            sanitized[section] = default_empty_value

    return CompactionSummary(
        Goal=sanitized["Goal"],
        Constraints=sanitized["Constraints"],
        **{
            "Completed steps": sanitized["Completed steps"],
            "Current state": sanitized["Current state"],
            "Open risks & next steps": sanitized["Open risks & next steps"],
        },
    )


class CompactionGuard:
    """
    Reusable compaction guard component for context summarization workflows.
    """

    def __init__(self, *, strict: bool = True) -> None:
        self.strict = strict

    def validate(self, summary: Any) -> CompactionValidationOutcome:
        return validate_compaction_summary(summary, strict=self.strict)

    def enforce(self, summary: Any) -> CompactionSummary:
        return enforce_compaction_summary(summary, strict=self.strict)

    def sanitize(self, summary: Any) -> CompactionSummary:
        return sanitize_compaction_summary(summary)
