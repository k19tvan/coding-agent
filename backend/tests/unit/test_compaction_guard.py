"""Unit tests for the compaction guard and 5-section schema enforcement (UC-04)."""

import pytest

from agent_system.core.contracts import MANDATORY_COMPACTION_SECTIONS, CompactionSummary
from agent_system.orchestrator.validation.compaction_guard import (
    CompactionGuard,
    CompactionValidationError,
    enforce_compaction_summary,
    parse_compaction_markdown,
    sanitize_compaction_summary,
    validate_compaction_summary,
)


@pytest.fixture
def valid_sections_dict() -> dict[str, str]:
    return {
        "Goal": "Fix price calculation bug in calculator.py",
        "Constraints": "Do not modify public API signatures; maintain Python 3.11 compatibility",
        "Completed steps": "Gathered context from calculator.py; wrote reproduction test",
        "Current state": "Test reproduces division by zero error; ready to apply patch",
        "Open risks & next steps": "Need review from user before committing; next step is apply_patch",
    }


@pytest.fixture
def valid_snake_case_dict() -> dict[str, str]:
    return {
        "goal": "Refactor UserService",
        "constraints": "Keep pytest pass",
        "completed_steps": "Analyzed methods",
        "current_state": "Planning refactor",
        "open_risks_and_next_steps": "Verify backward compatibility",
    }


class TestCompactionValidation:
    """Tests for validating summaries across dict, JSON, and Markdown formats."""

    def test_valid_dict_canonical_keys(self, valid_sections_dict: dict[str, str]):
        outcome = validate_compaction_summary(valid_sections_dict)
        assert outcome.is_valid is True
        assert outcome.summary is not None
        assert outcome.summary.goal == valid_sections_dict["Goal"]
        assert len(outcome.errors) == 0

    def test_valid_dict_snake_case_keys(self, valid_snake_case_dict: dict[str, str]):
        outcome = validate_compaction_summary(valid_snake_case_dict)
        assert outcome.is_valid is True
        assert outcome.summary is not None
        assert outcome.summary.goal == "Refactor UserService"
        assert outcome.summary.completed_steps == "Analyzed methods"

    def test_missing_single_mandatory_section(self, valid_sections_dict: dict[str, str]):
        del valid_sections_dict["Goal"]
        outcome = validate_compaction_summary(valid_sections_dict)
        assert outcome.is_valid is False
        assert "Goal" in outcome.missing_sections
        assert "Missing mandatory section(s): Goal" in outcome.errors[0]

    def test_missing_multiple_mandatory_sections(self):
        partial = {"Goal": "Fix bug", "Constraints": "None"}
        outcome = validate_compaction_summary(partial)
        assert outcome.is_valid is False
        assert len(outcome.missing_sections) == 3
        assert "Completed steps" in outcome.missing_sections
        assert "Current state" in outcome.missing_sections
        assert "Open risks & next steps" in outcome.missing_sections

    def test_empty_section_content_rejected(self, valid_sections_dict: dict[str, str]):
        valid_sections_dict["Current state"] = "   \n\t  "
        outcome = validate_compaction_summary(valid_sections_dict)
        assert outcome.is_valid is False
        assert "Current state" in outcome.empty_sections
        assert "Section(s) cannot be empty" in outcome.errors[0]

    def test_strict_mode_rejects_extra_keys(self, valid_sections_dict: dict[str, str]):
        valid_sections_dict["Unexpected_Key"] = "Extra data"
        outcome = validate_compaction_summary(valid_sections_dict, strict=True)
        assert outcome.is_valid is False
        assert "Unexpected_Key" in outcome.extra_sections
        assert any("strict compaction schema violation" in err.lower() for err in outcome.errors)

    def test_non_strict_mode_allows_extra_keys_with_warning(self, valid_sections_dict: dict[str, str]):
        valid_sections_dict["Extra_Key"] = "Extra note"
        outcome = validate_compaction_summary(valid_sections_dict, strict=False)
        assert outcome.is_valid is True
        assert len(outcome.warnings) == 1
        assert "Extra_Key" in outcome.warnings[0]

    def test_valid_json_string_input(self, valid_sections_dict: dict[str, str]):
        import json

        json_str = json.dumps(valid_sections_dict)
        outcome = validate_compaction_summary(json_str)
        assert outcome.is_valid is True
        assert outcome.summary is not None
        assert outcome.summary.goal == valid_sections_dict["Goal"]

    def test_invalid_json_string(self):
        bad_json = '{"Goal": "unclosed json'
        outcome = validate_compaction_summary(bad_json)
        assert outcome.is_valid is False
        assert any("invalid json" in err.lower() for err in outcome.errors)

    def test_non_object_json(self):
        outcome = validate_compaction_summary('["not", "an", "object"]')
        assert outcome.is_valid is False
        assert "must parse to an object dictionary" in outcome.errors[0]

    def test_unsupported_input_type(self):
        outcome = validate_compaction_summary(12345)
        assert outcome.is_valid is False
        assert "unsupported compaction summary input type" in outcome.errors[0].lower()

    def test_input_is_already_compaction_summary(self, valid_sections_dict: dict[str, str]):
        summary = CompactionSummary(
            Goal=valid_sections_dict["Goal"],
            Constraints=valid_sections_dict["Constraints"],
            **{
                "Completed steps": valid_sections_dict["Completed steps"],
                "Current state": valid_sections_dict["Current state"],
                "Open risks & next steps": valid_sections_dict["Open risks & next steps"],
            },
        )
        outcome = validate_compaction_summary(summary)
        assert outcome.is_valid is True
        assert outcome.summary is not None


class TestCompactionMarkdownParsing:
    """Tests for extracting sections from Markdown text."""

    def test_parse_markdown_headers(self):
        md = """\
# Session Compaction

### Goal
Implement HITL security gate

### Constraints
Zero regression on existing test suite

### Completed steps
1. Defined policies
2. Added unit tests

### Current state
Running eval suite

### Open risks & next steps
Verify merge with PR #28
"""
        sections = parse_compaction_markdown(md)
        assert len(sections) == 5
        assert sections["Goal"] == "Implement HITL security gate"
        assert sections["Constraints"] == "Zero regression on existing test suite"
        assert "Defined policies" in sections["Completed steps"]
        assert sections["Current state"] == "Running eval suite"
        assert "Verify merge" in sections["Open risks & next steps"]

    def test_validate_markdown_string_directly(self):
        md = """\
### Goal
Direct markdown validation

### Constraints
None

### Completed steps
Initialized repo

### Current state
Testing

### Open risks & next steps
No open risks
"""
        outcome = validate_compaction_summary(md)
        assert outcome.is_valid is True
        assert outcome.summary is not None
        assert outcome.summary.goal == "Direct markdown validation"

    def test_empty_or_invalid_markdown(self):
        assert parse_compaction_markdown("") == {}
        assert parse_compaction_markdown(None) == {}  # type: ignore[arg-type]
        assert parse_compaction_markdown("Random text without headers") == {}


class TestEnforcementAndSanitization:
    """Tests for enforce_compaction_summary and sanitize_compaction_summary."""

    def test_enforce_valid_returns_summary(self, valid_sections_dict: dict[str, str]):
        summary = enforce_compaction_summary(valid_sections_dict)
        assert isinstance(summary, CompactionSummary)
        assert summary.goal == valid_sections_dict["Goal"]

    def test_enforce_invalid_raises_exception(self):
        with pytest.raises(CompactionValidationError, match="Missing mandatory section"):
            enforce_compaction_summary({"Goal": "Missing others"})

    def test_sanitize_repairs_missing_and_empty_sections(self):
        broken = {"Goal": "My goal", "Constraints": "   "}
        repaired = sanitize_compaction_summary(broken)
        assert isinstance(repaired, CompactionSummary)
        assert repaired.goal == "My goal"
        assert repaired.constraints == "None recorded"
        assert repaired.completed_steps == "None recorded"
        assert repaired.current_state == "None recorded"
        assert repaired.open_risks_and_next_steps == "None recorded"

    def test_sanitize_passes_through_complete_summary(self, valid_sections_dict: dict[str, str]):
        repaired = sanitize_compaction_summary(valid_sections_dict)
        assert repaired.goal == valid_sections_dict["Goal"]


class TestCompactionGuardComponent:
    """Tests for the CompactionGuard wrapper class."""

    def test_guard_validate_and_enforce(self, valid_sections_dict: dict[str, str]):
        guard = CompactionGuard(strict=True)
        outcome = guard.validate(valid_sections_dict)
        assert outcome.is_valid is True
        summary = guard.enforce(valid_sections_dict)
        assert summary.goal == valid_sections_dict["Goal"]

    def test_guard_sanitize(self):
        guard = CompactionGuard()
        sanitized = guard.sanitize({"goal": "Only goal"})
        assert sanitized.goal == "Only goal"
        assert sanitized.current_state == "None recorded"


class TestCompactionSummaryModel:
    """Tests for CompactionSummary model methods."""

    def test_to_sections_dict_and_to_markdown(self, valid_sections_dict: dict[str, str]):
        summary = CompactionSummary(
            Goal=valid_sections_dict["Goal"],
            Constraints=valid_sections_dict["Constraints"],
            **{
                "Completed steps": valid_sections_dict["Completed steps"],
                "Current state": valid_sections_dict["Current state"],
                "Open risks & next steps": valid_sections_dict["Open risks & next steps"],
            },
        )
        sec_dict = summary.to_sections_dict()
        assert tuple(sec_dict.keys()) == MANDATORY_COMPACTION_SECTIONS

        md = summary.to_markdown()
        assert "### Goal" in md
        assert "### Constraints" in md
        assert "### Completed steps" in md
        assert "### Current state" in md
        assert "### Open risks & next steps" in md
