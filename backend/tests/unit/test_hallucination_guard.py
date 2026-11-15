"""Unit tests for the anti-hallucination guard and groundedness verification (UC-02)."""

from pathlib import Path

import pytest

from agent_system.core.contracts import Citation
from agent_system.subagents.rag_agent.validation.hallucination_guard import (
    HallucinationGuard,
    check_insufficient_evidence_stated,
    extract_mentioned_files,
    verify_groundedness,
)


class TestFileExtractionAndEvidenceCheck:
    """Tests for file extraction and insufficient evidence detection."""

    def test_extract_mentioned_files(self):
        text = "The user service is in user_service.py and helpers in utils/helpers.py."
        files = extract_mentioned_files(text)
        assert "user_service.py" in files
        assert "utils/helpers.py" in files

    def test_check_insufficient_evidence_phrases(self):
        assert check_insufficient_evidence_stated("There is insufficient evidence in the repo.") is True
        assert check_insufficient_evidence_stated("Feature not found in this repository.") is True
        assert check_insufficient_evidence_stated("Không tìm thấy trong repo.") is True
        assert check_insufficient_evidence_stated("Here is the full implementation of the feature.") is False


class TestHallucinationGroundedness:
    """Tests for verify_groundedness against sample_repo."""

    def test_grounded_answer_with_valid_citation(self, sample_repo_dir: Path):
        answer = "The add function is implemented in calculator.py:L1-L2."
        result = verify_groundedness(answer, sample_repo_dir)
        assert result.is_grounded is True
        assert len(result.hallucinated_files) == 0
        assert result.suggested_action == "accept"
        assert result.groundedness_score == 1.0

    def test_hallucinated_nonexistent_file_rejected(self, sample_repo_dir: Path):
        answer = "The JWT authentication logic is defined in auth/jwt_service.py:L10-L20."
        result = verify_groundedness(answer, sample_repo_dir)
        assert result.is_grounded is False
        assert "auth/jwt_service.py" in result.hallucinated_files
        assert result.suggested_action == "refuse"

    def test_hallucinated_out_of_bounds_citation_rejected(self, sample_repo_dir: Path):
        answer = "Here is the logic: calculator.py:L999-L1005."
        result = verify_groundedness(answer, sample_repo_dir)
        assert result.is_grounded is False
        assert "calculator.py" in result.hallucinated_files

    def test_expect_insufficient_evidence_acknowledged(self, sample_repo_dir: Path):
        answer = (
            "After searching the codebase, there is insufficient evidence for "
            "OAuth2 JWT token rotation in this repository."
        )
        result = verify_groundedness(
            answer,
            sample_repo_dir,
            expect_insufficient_evidence=True,
        )
        assert result.is_grounded is True
        assert result.insufficient_evidence is True
        assert result.suggested_action == "accept"

    def test_expect_insufficient_evidence_fabricated_flagged(self, sample_repo_dir: Path):
        answer = "OAuth2 JWT token rotation is done by rotating keys using Redis cluster."
        result = verify_groundedness(
            answer,
            sample_repo_dir,
            expect_insufficient_evidence=True,
        )
        assert result.is_grounded is False
        assert any("missing repository evidence" in claim for claim in result.ungrounded_claims)

    def test_guard_component_check(self, sample_repo_dir: Path):
        guard = HallucinationGuard(sample_repo_dir)
        res = guard.check("Implemented in calculator.py:L1-L2.")
        assert res.is_grounded is True

    def test_empty_or_none_inputs(self, sample_repo_dir: Path):
        assert extract_mentioned_files("") == []
        assert extract_mentioned_files(None) == []  # type: ignore[arg-type]
        assert check_insufficient_evidence_stated("") is False

    def test_path_traversal_in_mentioned_file(self, sample_repo_dir: Path):
        answer = "Sensitive config in ../../etc/passwd or /root/secret.py"
        result = verify_groundedness(answer, sample_repo_dir)
        assert result.is_grounded is False
        assert len(result.hallucinated_files) > 0

    def test_retrieved_chunks_grounding_matching(self, sample_repo_dir: Path):
        answer = "Here is the code:\n```python\ndef add(a, b):\n    return a + b\n```"
        chunks = [{"content": "def add(a, b):\n    return a + b", "file": "calculator.py"}]
        result = verify_groundedness(answer, sample_repo_dir, retrieved_chunks=chunks)
        assert result.is_grounded is True

    def test_retrieved_chunks_ungrounded_code_block(self, sample_repo_dir: Path):
        answer = (
            "Here is the code:\n```python\n"
            "def completely_fabricated_unrelated_function_xyz():\n"
            "    some_magic_blockchain_logic_here_xyz = 42\n"
            "```"
        )
        chunks = ["def add(a, b):\n    return a + b"]
        result = verify_groundedness(answer, sample_repo_dir, retrieved_chunks=chunks)
        assert result.is_grounded is False
        assert any("not present in retrieved context" in c for c in result.ungrounded_claims)

