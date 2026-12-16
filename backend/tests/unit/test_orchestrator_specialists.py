"""Specialist adapters retain user parameters and machine-readable outcomes."""

import json
from types import SimpleNamespace

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator.specialists import _extract_params, run_specialist


@pytest.mark.parametrize(("route", "module", "function", "params", "report_fields"), [
    ("test_generation_agent", "test_generation_agent", "generate_unit_tests", {
        "target_file": "pricing.py", "specification": "SPEC.md",
        "requirements": [{"requirement_id": "R1", "description": "Reject negative prices."}],
        "min_coverage_delta": 25, "max_retries": 0,
    }, {
        "status": "bug_detected", "target_file": "pricing.py", "message": "A source bug was found.",
        "summary_markdown": "Coverage evidence", "generated_test_path": "tests/test_pricing.py",
        "generated_test_diff": "",
    }),
    ("release_notes_agent", "release_notes_agent", "generate_release_notes", {
        "base_ref": "HEAD~2", "head_ref": "HEAD", "release_date": "2026-11-27",
        "comparison_mode": "two_dot",
        "issues": [{"issue_id": "#101", "title": "Handle empty input", "body": "Details"}],
    }, {
        "status": "completed", "pr_markdown": "Verified PR", "changelog_markdown": "Fixed",
    }),
    ("safe_refactor_agent", "safe_refactor_agent", "run_safe_refactor", {
        "goal": "Add an optional keyword argument", "scope_paths": ["pricing.py"],
        "allow_api_change": True, "strict_api_invariance": True, "max_steps": 4,
    }, {
        "status": "awaiting_approval", "reason": "Public API needs approval", "final_diff": "",
        "thread_id": "pending-api-change", "pending_approval": None,
    }),
])
def test_explicit_parameters_and_full_reports_survive_chat_adapter(
    tmp_path, monkeypatch, route, module, function, params, report_fields,
):
    import importlib

    seen = []
    report_data = {"run_id": "specialist-run", **report_fields, "verification": {"source_untouched": True}}
    report = SimpleNamespace(**report_fields, model_dump=lambda **kwargs: report_data)

    def execute(request, **kwargs):
        seen.append(request.model_dump(mode="json"))
        return report

    monkeypatch.setattr(importlib.import_module(f"agent_system.subagents.{module}"), function, execute)
    llm = FakeLLM(["must not be called"])
    supplied = {**params, "repo_path": "/untrusted/override"}
    outcome = run_specialist(
        route, "Execute this request:\n" + json.dumps(supplied), str(tmp_path), llm, TraceRecorder("adapter"),
    )

    assert len(seen) == 1
    assert seen[0]["repo_path"] == str(tmp_path)
    for key, value in params.items():
        if key != "requirements":
            assert seen[0][key] == value
    if "requirements" in params:
        assert seen[0]["requirements"][0]["requirement_id"] == "R1"
    assert llm.call_count == 0
    assert outcome.result.specialist_report == report_data
    assert outcome.result.status == ("needs_user" if route == "safe_refactor_agent" else "completed")


def test_free_form_parameter_failure_is_explicit():
    with pytest.raises(ValueError, match="provide an explicit JSON"):
        _extract_params(FakeLLM(["not JSON"]), TraceRecorder("params"), "Write tests", {"target_file": "path"})


def test_unrelated_json_does_not_override_free_form_parameters():
    llm = FakeLLM([{"target_file": "pricing.py"}])
    params = _extract_params(
        llm, TraceRecorder("params"), 'Write tests for pricing.py; sample output:\n{"price": 12}',
        {"target_file": "path"},
    )
    assert params == {"target_file": "pricing.py"} and llm.call_count == 1
