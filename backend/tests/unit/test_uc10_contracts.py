"""Unit tests for UC-10 Safe Refactor contracts and validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_system.subagents.safe_refactor_agent.contracts import (
    ApprovalResumeRequest,
    RefactorPlan,
    RefactorReport,
    RefactorRequest,
    RefactorStepPlan,
    validate_relative_scope_path,
)


def test_validate_relative_scope_path_accepts_and_normalizes():
    assert validate_relative_scope_path("pkg\\mod.py") == "pkg/mod.py"
    assert validate_relative_scope_path("./pkg/sub/") == "pkg/sub"


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "../secret.py",
        "pkg/../../etc/passwd",
        "/abs/path.py",
        "C:\\Windows\\System32\\cmd.exe",
        "C:relative.py",
        "pkg/bad\x00.py",
    ],
)
def test_validate_relative_scope_path_rejects_traversal_and_absolute(bad_path):
    with pytest.raises(ValueError):
        validate_relative_scope_path(bad_path)


def test_refactor_request_validates_fields_and_forbids_extra():
    req = RefactorRequest(
        repo_path=".",
        goal="Extract helper function from process_items",
        scope_paths=["src/app.py"],
        target_symbol="old_fn",
        new_symbol_name="new_fn",
    )
    assert req.scope_paths == ["src/app.py"]
    assert req.strict_api_invariance is True

    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", unexpected="bad")

    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", new_symbol_name="only_new")

    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", scope_paths=["../escape.py"])


def test_refactor_step_plan_rejects_option_or_traversal_selector():
    step = RefactorStepPlan(
        step_id="step-1",
        title="Extract helper",
        objective="Split long validation",
        target_files=["pkg/core.py"],
        test_selector="tests/test_core.py::test_valid",
    )
    assert step.test_selector == "tests/test_core.py::test_valid"

    with pytest.raises(ValidationError):
        RefactorStepPlan(
            step_id="step-1",
            title="Bad",
            objective="Bad",
            test_selector="-k something",
        )

    with pytest.raises(ValidationError):
        RefactorStepPlan(
            step_id="step-1",
            title="Bad",
            objective="Bad",
            test_selector="../tests/test_x.py",
        )


def test_refactor_plan_bounds_and_report_status_distinctions():
    plan = RefactorPlan(
        summary="Small refactor",
        steps=[
            RefactorStepPlan(
                step_id="s1",
                title="Step 1",
                objective="Objective 1",
                target_files=["a.py"],
            )
        ],
    )
    assert len(plan.steps) == 1

    for status in (
        "completed",
        "awaiting_approval",
        "rejected",
        "reverted",
        "blocked",
        "inconclusive",
        "failed",
        "recovery_failed",
    ):
        report = RefactorReport(
            run_id="r1",
            thread_id="t1",
            status=status,
            reason=f"status={status}",
            source_repo_path="/tmp/repo",
        )
        assert report.status == status


def test_approval_resume_request_requires_payload_on_edit():
    with pytest.raises(ValidationError):
        ApprovalResumeRequest(thread_id="t1", decision="edit", approver="lead")

    req = ApprovalResumeRequest(
        thread_id="t1",
        decision="edit",
        approver="lead",
        edited_payload={"unified_diff": "--- a/x.py\n+++ b/x.py\n"},
    )
    assert req.decision == "edit"


def test_host_paths_reject_traversal_and_null_bytes():
    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", checkpoint_db_path="../../escape.db")
    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", checkpoint_db_path="bad\x00.db")
    with pytest.raises(ValidationError):
        RefactorRequest(repo_path=".", goal="x", audit_log_path="../audit.jsonl")
    with pytest.raises(ValidationError):
        ApprovalResumeRequest(
            thread_id="t1",
            decision="approve",
            approver="lead",
            checkpoint_db_path="../escape.db",
        )
