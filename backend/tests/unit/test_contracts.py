"""Unit tests for the Phase 2 data contracts (Issue #26)."""

import pytest
from pydantic import ValidationError

from agent_system.core.contracts import (
    ApprovalRequest,
    ApprovalResponse,
    Citation,
    CompactionSummary,
    IssueResult,
    MANDATORY_COMPACTION_SECTIONS,
    RAGQueryRequest,
    RAGQueryResult,
)


class TestCitationContract:
    def test_citation_valid_and_formatted(self):
        cit = Citation(file_path="src/main.py", start_line=10, end_line=20)
        assert cit.file_path == "src/main.py"
        assert cit.start_line == 10
        assert cit.end_line == 20
        assert cit.line_count == 11
        assert cit.format_citation() == "src/main.py:L10-L20"

    def test_citation_single_line_format(self):
        cit = Citation(file_path="src/main.py", start_line=15, end_line=15)
        assert cit.line_count == 1
        assert cit.format_citation() == "src/main.py:L15"

    def test_citation_start_exceeds_end_raises(self):
        with pytest.raises(ValidationError, match="cannot exceed end_line"):
            Citation(file_path="src/main.py", start_line=25, end_line=20)

    def test_citation_negative_start_raises(self):
        with pytest.raises(ValidationError):
            Citation(file_path="src/main.py", start_line=0, end_line=5)


class TestApprovalContracts:
    def test_approval_request_creation_and_ui_dict(self):
        req = ApprovalRequest(
            approval_id="app-123",
            request_id="req-456",
            action_type="delete_file",
            tool_name="delete_file",
            risk_level="requires_approval",
            reason="Deleting temporary test file",
            payload={"path": "temp.py"},
        )
        assert req.is_pending is True
        assert req.can_edit is True
        ui_dict = req.to_ui_dict()
        assert ui_dict["approval_id"] == "app-123"
        assert ui_dict["tool_name"] == "delete_file"
        assert ui_dict["payload"] == {"path": "temp.py"}

    def test_approval_response_approve_valid(self):
        resp = ApprovalResponse(approval_id="app-123", decision="approve")
        assert resp.decision == "approve"
        assert resp.payload is None

    def test_approval_response_reject_with_payload_raises(self):
        with pytest.raises(ValidationError, match="must be None when decision is 'reject'"):
            ApprovalResponse(
                approval_id="app-123",
                decision="reject",
                payload={"something": "not allowed"},
            )

    def test_approval_response_edit_valid(self):
        resp = ApprovalResponse(
            approval_id="app-123",
            decision="edit",
            payload={"command": "safe_command.sh"},
        )
        assert resp.decision == "edit"
        assert resp.payload == {"command": "safe_command.sh"}

    def test_approval_response_edit_without_payload_raises(self):
        with pytest.raises(ValidationError, match="must be a non-empty dictionary when decision is 'edit'"):
            ApprovalResponse(approval_id="app-123", decision="edit", payload=None)


class TestRAGContracts:
    def test_rag_query_request(self):
        req = RAGQueryRequest(query="How does auth work?", top_k=10)
        assert req.query == "How does auth work?"
        assert req.top_k == 10

    def test_rag_query_request_empty_query_raises(self):
        with pytest.raises(ValidationError):
            RAGQueryRequest(query="")

    def test_rag_query_result(self):
        cit = Citation(file_path="calculator.py", start_line=1, end_line=2)
        res = RAGQueryResult(
            query="test query",
            answer="test answer",
            citations=[cit],
            grounded=True,
            insufficient_evidence=False,
        )
        assert res.grounded is True
        assert len(res.citations) == 1
        assert res.citations[0].file_path == "calculator.py"


class TestCompactionContract:
    def test_compaction_summary_creation_and_markdown(self):
        summary = CompactionSummary(
            Goal="Triage issue",
            Constraints="Zero regression",
            **{
                "Completed steps": "Step 1",
                "Current state": "Step 2",
                "Open risks & next steps": "Step 3",
            },
        )
        assert summary.goal == "Triage issue"
        sec_dict = summary.to_sections_dict()
        assert set(sec_dict.keys()) == set(MANDATORY_COMPACTION_SECTIONS)
        md = summary.to_markdown()
        assert "### Goal\nTriage issue" in md


class TestIssueResultExtensions:
    def test_issue_result_has_phase2_fields(self):
        cit = Citation(file_path="calc.py", start_line=1, end_line=2)
        result = IssueResult(
            status="completed",
            message="Done",
            citations=[cit],
            approval_requests=[{"id": "1"}],
        )
        assert len(result.citations) == 1
        assert len(result.approval_requests) == 1
