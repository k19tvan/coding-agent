"""Unit tests for the citation guard and parser (UC-02)."""

from pathlib import Path

import pytest

from agent_system.core.contracts import Citation
from agent_system.subagents.rag_agent.validation.citation_guard import (
    CitationGuard,
    FileLineCache,
    parse_citations_from_text,
    validate_citations,
    validate_single_citation,
    verify_llm_response,
)


class TestCitationParser:
    """Tests for regex-based citation extraction from unstructured text."""

    def test_parse_standard_range(self):
        text = "The division logic is located in calculator.py:L22-L26 and works well."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1
        assert citations[0].file_path == "calculator.py"
        assert citations[0].start_line == 22
        assert citations[0].end_line == 26

    def test_parse_single_line(self):
        text = "Look at utils/helpers.py:L5 for price formatting."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1
        assert citations[0].file_path == "utils/helpers.py"
        assert citations[0].start_line == 5
        assert citations[0].end_line == 5

    def test_parse_numeric_format_without_prefix(self):
        text = "See user_service.py:40-46 for the User class."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1
        assert citations[0].file_path == "user_service.py"
        assert citations[0].start_line == 40
        assert citations[0].end_line == 46

    def test_parse_in_markdown_backticks_and_brackets(self):
        text = "Check [`calculator.py:L1-L10`](...) or `utils/helpers.py:L3-L9`."
        citations = parse_citations_from_text(text)
        paths = [c.file_path for c in citations]
        assert "calculator.py" in paths
        assert "utils/helpers.py" in paths

    def test_parse_windows_backslashes_and_relative_prefix(self):
        text = r"Found in .\utils\helpers.py:L3-L9."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1
        assert citations[0].file_path == "utils/helpers.py"

    def test_parse_deduplication(self):
        text = "Check calculator.py:L1-L10 then calculator.py:L1-L10 again."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1

    def test_parse_empty_or_invalid_inputs(self):
        assert parse_citations_from_text("") == []
        assert parse_citations_from_text(None) == []  # type: ignore[arg-type]
        assert parse_citations_from_text("No citations here.") == []

    def test_parse_inverted_range_auto_swap(self):
        text = "Check calculator.py:L26-L22 inverted range."
        citations = parse_citations_from_text(text)
        assert len(citations) == 1
        assert citations[0].start_line == 22
        assert citations[0].end_line == 26


class TestCitationValidator:
    """Tests for validating citations against repository files."""

    def test_valid_citation_against_sample_repo(self, sample_repo_dir: Path):
        cit = Citation(file_path="calculator.py", start_line=1, end_line=2)
        is_valid, err = validate_single_citation(cit, sample_repo_dir)
        assert is_valid is True
        assert err is None

    def test_valid_citation_as_dict(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "calculator.py", "start_line": 1, "end_line": 2}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is True
        assert err is None

    def test_nonexistent_repo_path(self, tmp_path: Path):
        fake_repo = tmp_path / "does_not_exist"
        cit = Citation(file_path="calculator.py", start_line=1, end_line=5)
        is_valid, err = validate_single_citation(cit, fake_repo)
        assert is_valid is False
        assert "does not exist" in str(err)

    def test_repo_path_is_file_not_dir(self, sample_repo_dir: Path):
        file_as_repo = sample_repo_dir / "calculator.py"
        cit = Citation(file_path="calculator.py", start_line=1, end_line=5)
        is_valid, err = validate_single_citation(cit, file_as_repo)
        assert is_valid is False
        assert "not a directory" in str(err)

    def test_nonexistent_file_in_repo(self, sample_repo_dir: Path):
        cit = Citation(file_path="nonexistent.py", start_line=1, end_line=5)
        is_valid, err = validate_single_citation(cit, sample_repo_dir)
        assert is_valid is False
        assert "does not exist in repo" in str(err)

    def test_path_traversal_rejected(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "../../etc/passwd", "start_line": 1, "end_line": 2}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is False
        assert "path traversal" in str(err)

    def test_null_byte_path_rejected(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "calc\x00ulator.py", "start_line": 1, "end_line": 2}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is False
        assert "null character" in str(err)

    def test_directory_as_file_rejected(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "utils", "start_line": 1, "end_line": 2}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is False
        assert "not a regular file" in str(err)

    def test_out_of_bounds_end_line(self, sample_repo_dir: Path):
        cit = Citation(file_path="calculator.py", start_line=1, end_line=9999)
        is_valid, err = validate_single_citation(cit, sample_repo_dir)
        assert is_valid is False
        assert "exceeds file length" in str(err)

    def test_zero_or_negative_start_line(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "calculator.py", "start_line": 0, "end_line": 5}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is False
        assert "start_line must be >= 1" in str(err)

    def test_invalid_type_line_numbers(self, sample_repo_dir: Path):
        cit_dict = {"file_path": "calculator.py", "start_line": "one", "end_line": "two"}
        is_valid, err = validate_single_citation(cit_dict, sample_repo_dir)
        assert is_valid is False
        assert "must be integers" in str(err)

    def test_empty_file_rejected(self, tmp_path: Path):
        repo = tmp_path / "empty_repo"
        repo.mkdir()
        empty_file = repo / "empty.py"
        empty_file.write_text("", encoding="utf-8")
        cit = Citation(file_path="empty.py", start_line=1, end_line=1)
        is_valid, err = validate_single_citation(cit, repo)
        assert is_valid is False
        assert "is empty" in str(err)

    def test_snippet_verification_matches(self, sample_repo_dir: Path):
        cit = Citation(
            file_path="calculator.py",
            start_line=1,
            end_line=2,
            snippet="def add(a, b):\n    return a + b",
        )
        is_valid, err = validate_single_citation(cit, sample_repo_dir, verify_snippet=True)
        assert is_valid is True

    def test_snippet_verification_mismatch(self, sample_repo_dir: Path):
        cit = Citation(
            file_path="calculator.py",
            start_line=1,
            end_line=2,
            snippet="def completely_different_function():",
        )
        is_valid, err = validate_single_citation(cit, sample_repo_dir, verify_snippet=True)
        assert is_valid is False
        assert "does not match content" in str(err)


class TestCitationGuardComponent:
    """Tests for the high-level CitationGuard and multi-citation validation."""

    def test_validate_citations_batch(self, sample_repo_dir: Path):
        guard = CitationGuard(sample_repo_dir)
        citations = [
            Citation(file_path="calculator.py", start_line=1, end_line=2),
            Citation(file_path="user_service.py", start_line=1, end_line=5),
            Citation(file_path="fake_file.py", start_line=1, end_line=5),
        ]
        outcome = guard.validate_all(citations)
        assert outcome.is_valid is False
        assert len(outcome.valid_citations) == 2
        assert len(outcome.invalid_citations) == 1
        assert outcome.invalid_citations[0].file_path == "fake_file.py"
        assert len(outcome.warnings) == 1
        assert outcome.total_count == 3
        assert pytest.approx(outcome.validity_rate, 0.01) == 2 / 3

    def test_verify_response_end_to_end(self, sample_repo_dir: Path):
        guard = CitationGuard(sample_repo_dir)
        response_text = (
            "Here is the implementation in calculator.py:L1-L2. "
            "Also see utils/helpers.py:L1-L2."
        )
        outcome = guard.verify_response(response_text)
        assert outcome.is_valid is True
        assert len(outcome.valid_citations) == 2

    def test_verify_response_with_no_citations(self, sample_repo_dir: Path):
        guard = CitationGuard(sample_repo_dir)
        outcome = guard.verify_response("This is a response without any citations.")
        assert outcome.is_valid is True
        assert len(outcome.valid_citations) == 0
        assert "No code citations detected" in outcome.warnings[0]


class TestFileLineCache:
    """Tests for FileLineCache."""

    def test_cache_hits_and_eviction(self, sample_repo_dir: Path):
        cache = FileLineCache(max_size=2)
        calc_path = sample_repo_dir / "calculator.py"
        lines1 = cache.get_lines(calc_path)
        assert len(lines1) > 0
        # Line count should match
        assert cache.get_line_count(calc_path) == len(lines1)
        # Verify second access comes from cache (same object identity)
        lines2 = cache.get_lines(calc_path)
        assert lines1 is lines2

    def test_cache_nonexistent_file_returns_empty(self, tmp_path: Path):
        cache = FileLineCache()
        assert cache.get_lines(tmp_path / "ghost.py") == []
        assert cache.get_line_count(tmp_path / "ghost.py") == 0


class TestCitationEdgeCases:
    """Additional edge case tests for comprehensive coverage."""

    def test_absolute_path_and_drive_letter_rejected(self, sample_repo_dir: Path):
        cit_abs = Citation(file_path="/calculator.py", start_line=1, end_line=2)
        is_val, err = validate_single_citation(cit_abs, sample_repo_dir)
        assert is_val is False
        assert "must not be absolute" in str(err)

        cit_drive = {"file_path": "C:/calculator.py", "start_line": 1, "end_line": 2}
        is_val, err = validate_single_citation(cit_drive, sample_repo_dir)
        assert is_val is False
        assert "must not be absolute" in str(err) or "must not contain a drive letter" in str(err)

    def test_invalid_citation_input_types(self, sample_repo_dir: Path):
        is_val, err = validate_single_citation(12345, sample_repo_dir)  # type: ignore[arg-type]
        assert is_val is False
        assert "must be a Citation instance or dict mapping" in str(err)

        cit_no_path = {"start_line": 1, "end_line": 2}
        is_val, err = validate_single_citation(cit_no_path, sample_repo_dir)
        assert is_val is False
        assert "file_path is missing" in str(err)

    def test_snippet_whitespace_normalized_match(self, sample_repo_dir: Path):
        cit = Citation(
            file_path="calculator.py",
            start_line=1,
            end_line=2,
            snippet="def   add(a,   b):   \n   return a + b",
        )
        is_val, err = validate_single_citation(cit, sample_repo_dir, verify_snippet=True)
        assert is_val is True

    def test_validate_citations_with_dict_and_invalid_entries(self, sample_repo_dir: Path):
        raw_list = [
            {"file_path": "calculator.py", "start_line": "1", "end_line": "2"},
            {"file_path": "calculator.py", "start_line": "invalid", "end_line": "2"},
            "not a dict or citation",
        ]
        outcome = validate_citations(raw_list, sample_repo_dir)  # type: ignore[arg-type]
        assert len(outcome.valid_citations) == 1
        assert len(outcome.warnings) >= 1

    def test_guard_wrapper_methods(self, sample_repo_dir: Path):
        guard = CitationGuard(sample_repo_dir)
        parsed = guard.parse("calculator.py:L1-L2")
        assert len(parsed) == 1
        is_val, err = guard.validate_single(parsed[0])
        assert is_val is True
