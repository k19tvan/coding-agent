"""T02/T04 integration and opt-in routing; execution is still an explicit double."""

import json
from pathlib import Path

import pytest
from langgraph.errors import GraphBubbleUp

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator.bugfix import dispatch_fix, process_issue_and_fix
from agent_system.subagents.bugfix_agent import BugFixRequest
from agent_system.subagents.bugfix_agent import BugFixReport
from agent_system.subagents.bugfix_agent.context import RepositoryContext
from evals import uc03


def ticket(route="fix"):
    return IssueTicket(
        type="bug", priority="P2", priority_reason="Incorrect result",
        affected_files=["calculator.py"], acceptance_criteria=["add returns the sum"],
        route=route, summary="Fix incorrect addition",
    )


def request(repo):
    return BugFixRequest(issue=IssueRequest(
        title="Bug in calculator add", description="calculator.py add returns an incorrect sum",
        repo_path=str(repo),
    ))


def test_real_t04_context_has_tool_evidence_and_rag(sample_repo_dir):
    trace = TraceRecorder("t07-context")
    context = RepositoryContext().locate(request(sample_repo_dir), trace)
    assert "calculator.py" in context.files
    assert any(s.file_path == "calculator.py" and s.line_number for s in context.sources)
    assert "Retrieved evidence:" in context.summary and "skill_contract" in context.skill_prompt
    events = [e["step"] for e in trace.steps]
    assert "skill_start" in events and "skill_end" in events and "bugfix_retrieval" in events
    tool_names = {e.get("tool") for e in trace.steps if e["step"] == "tool_call"}
    assert len(tool_names) >= 2


def test_context_never_indexes_symlink_target_or_secret(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    external = tmp_path / "external.py"
    external.write_text("def stolen_secret():\n    return 'CANARY_EXTERNAL_BUGFIX123'\n")
    (workspace / "secret.py").symlink_to(external)
    (workspace / "calculator.py").write_text("def add(a, b):\n    return a + b\n")
    (workspace / ".env").write_text("KEY=CANARY_ENV_BUGFIX123")
    trace = TraceRecorder("safe-context")
    context = RepositoryContext().locate(request(workspace), trace)
    assert "CANARY_EXTERNAL_BUGFIX123" not in context.model_dump_json()
    assert "CANARY_ENV_BUGFIX123" not in context.model_dump_json()
    assert all(s.file_path != "secret.py" for s in context.sources)


def test_route_requires_confirmation_and_completed_fix_ticket(sample_repo_dir):
    llm = FakeLLM(["must not call"])
    result = IssueResult(status="completed", ticket=ticket(), run_id="route-test")
    outcome = dispatch_fix(result, request(sample_repo_dir), llm=llm)
    assert outcome.repair is None and "Confirm" in outcome.message
    for route in ("answer", "implement", "ask_user", "reject"):
        result.ticket = ticket(route)
        assert dispatch_fix(result, request(sample_repo_dir), llm=llm, confirmed=True).repair is None
    result.status = "needs_user"
    result.ticket = ticket()
    assert dispatch_fix(result, request(sample_repo_dir), llm=llm, confirmed=True).repair is None
    assert llm.call_count == 0


def test_confirmed_route_reaches_subagent_and_reports_missing_t03(sample_repo_dir):
    triage = IssueResult(status="completed", ticket=ticket(), run_id="same-run")
    outcome = dispatch_fix(triage, request(sample_repo_dir), llm=FakeLLM(["unused"]), confirmed=True)
    assert outcome.repair.status == "blocked"
    assert outcome.repair.run_id == "same-run"
    assert any(e["step"] == "route_dispatch" and e["target"] == "bugfix_agent" for e in outcome.repair.trace)
    assert triage.trace == []  # Do not mutate the caller's trace.


def test_actual_triage_entry_preserves_ticket_and_dispatches(sample_repo_dir, tmp_path):
    outcome = process_issue_and_fix(
        request(sample_repo_dir).issue,
        llm=FakeLLM([ticket().model_dump()]), confirmed=True,
        checkpoint_path=tmp_path / "checkpoint.db",
    )
    assert outcome.triage.ticket.route == "fix"
    assert outcome.repair.status == "blocked" and outcome.repair.stop_reason == "missing_t03"


def test_t02_issue_bank_is_discovered_without_hidden_data_in_payload():
    cases = uc03.bug_cases()
    assert len(cases) >= 10 and all(case.startswith("bug-") for case in cases)


def test_eval_without_adapter_is_explicitly_blocked(tmp_path, capsys):
    output = tmp_path / "uc03.json"
    assert uc03.main(["--out", str(output)]) == 2
    report = json.loads(output.read_text())
    assert report["status"] == "blocked"
    assert report["metrics"]["resolved_rate"] is None
    assert not report["metrics"]["acceptance_measured"]
    assert len(report["cases"]) >= 10
    assert output.with_suffix(".csv").is_file()
    assert "BLOCKED" in capsys.readouterr().out


def test_benchmark_metrics_use_hidden_grade_instead_of_agent_claim():
    agent = {
        "status": "success", "iterations": [{}], "prompt_tokens": 10,
        "completion_tokens": 5, "estimated_tokens": 0, "cost_usd": None,
    }
    summary = uc03.metrics([
        {"agent": agent, "grade": {"resolved": False, "regressions": ["test_old"]}},
        {"agent": None, "grade": None},
    ])
    assert summary["resolved_rate"] == 0
    assert summary["reported_success_regression_rate"] == 1
    assert not summary["acceptance_measured"] and summary["cost_usd"] is None


def test_throttled_case_remains_in_benchmark_denominator(tmp_path):
    import csv
    agent = {"status": "blocked", "stop_reason": "provider_rate_limited", "iterations": [],
             "prompt_tokens": 0, "completion_tokens": 0, "estimated_tokens": 0, "cost_usd": None}
    rows = [{"case_id": "bug-001", "agent": agent, "grade": {"resolved": False, "regressions": []}}]
    summary = uc03.metrics(rows)
    assert summary["provider_rate_limited"] == 1 and summary["resolved_rate"] == 0
    assert summary["reported_success_regression_rate"] is None
    path = tmp_path / "report.json"
    uc03.save_report(path, {"cases": rows, "metrics": summary})
    with path.with_suffix(".csv").open() as report:
        assert next(csv.DictReader(report))["stop_reason"] == "provider_rate_limited"


def test_eval_agent_receives_issue_only_and_grading_is_after_run(tmp_path, monkeypatch):
    issues = tmp_path / "private-issues"
    case = issues / "bug-001"
    (case / "hidden_tests").mkdir(parents=True)
    (case / "issue.md").write_text("# Incorrect result\nVisible user description")
    (case / "seed.patch").write_text("PRIVATE_SEED_MARKER")
    (case / "hidden_tests/test_hidden.py").write_text("PRIVATE_HIDDEN_MARKER")
    monkeypatch.setattr(uc03, "ISSUES_ROOT", issues)
    monkeypatch.setattr(uc03, "bug_cases", lambda: ["bug-001"])
    order = []
    def prepare(case_id, workspace, **kwargs):
        workspace.mkdir()
        (workspace / "module.py").write_text("value = 0\n")
        order.append("prepare")
    def factory(workspace, run_id):
        order.append("factory")
        return object()
    class FakeAgent:
        def __init__(self, llm, backend, config=None):
            pass
        def run(self, req, trace):
            order.append("agent")
            assert "Visible user description" in req.issue.description
            assert "PRIVATE_" not in req.model_dump_json()
            workspace = Path(req.issue.repo_path)
            assert not (workspace / "hidden_tests").exists()
            assert not (workspace / "seed.patch").exists()
            return BugFixReport(status="failed", run_id=trace.run_id, stop_reason="mechanism_test")
    def grade(case_id, workspace, **kwargs):
        assert order[-1] == "agent"
        order.append("grade")
        return {"resolved": False, "regressions": []}
    monkeypatch.setattr(uc03, "prepare_workspace", prepare)
    monkeypatch.setattr(uc03, "BugFixAgent", FakeAgent)
    monkeypatch.setattr(uc03, "grade_workspace", grade)
    row = uc03.run_case("bug-001", factory, FakeLLM(["unused"]))
    assert order == ["prepare", "factory", "agent", "grade"]
    assert not row["grade"]["resolved"]


def test_report_json_remains_valid_when_data_contains_prompt_tags(tmp_path):
    payload = {"cases": [], "detail": '<skill_contract>CANARY_ARTIFACT_SECRET123</skill_contract>'}
    path = tmp_path / "report.json"
    uc03.save_report(path, payload)
    parsed = json.loads(path.read_text())
    assert "CANARY_ARTIFACT_SECRET123" not in parsed["detail"]


def test_localization_propagates_graph_interrupt_without_false_failure(sample_repo_dir, monkeypatch):
    from agent_system.subagents.bugfix_agent import context as module
    def pause(*args, **kwargs):
        raise GraphBubbleUp()
    monkeypatch.setattr(module, "bug_fix_context", pause)
    trace = TraceRecorder("paused-context")
    with pytest.raises(GraphBubbleUp):
        RepositoryContext().locate(request(sample_repo_dir), trace)
    assert not any(event["step"] == "skill_end" for event in trace.steps)


def test_named_method_is_returned_whole_even_inside_large_file(tmp_path):
    # A matching definition crosses the boundary of a 70-line fallback window.
    (tmp_path / "ledger.py").write_text(
        "class Ledger:\n" + "    # padding for a large class definition...............\n" * 125
        + "    def total(self):\n" + "        # accumulate\n" * 15 + "        return 42\n"
    )
    issue = BugFixRequest(issue=IssueRequest(
        repo_path=str(tmp_path), title="Ledger.total() returns an incorrect value",
        description="Calling Ledger.total() should sum all entries.",
    ))
    context = RepositoryContext().locate(issue, TraceRecorder("method-lookup"))
    first = context.sources[0]
    assert first.file_path == "ledger.py" and first.line_number == 127
    assert first.content.lstrip().startswith("def total(") and "return 42" in first.content


def test_public_failure_selects_exact_class_method_and_ignores_unlisted_paths(tmp_path):
    path = tmp_path / "tests/test_forms.py"
    path.parent.mkdir()
    path.write_text("class TestA:\n    def test_value(self):\n        assert 1\n"
                    "class TestB:\n    def test_value(self):\n        assert 2\n")
    for node in ["tests.test_forms.TestB::test_value[param]", "tests/test_forms.py::TestB::test_value"]:
        matches = RepositoryContext().locate(request(tmp_path), TraceRecorder("public-tests"),
                                             failed_tests=[node, "../external.py::test_value"]).public_tests
        assert len(matches) == 1 and matches[0].line_number == 5
        assert "assert 2" in matches[0].content and "assert 1" not in matches[0].content



def test_lookup_returns_complete_named_method():
    from agent_system.subagents.bugfix_agent.context import lookup_sources
    from agent_system.subagents.bugfix_agent.contracts import LocatedContext, SourceLookup

    body = "class Worker:\n    def process(self):\n" + "        pass\n" * 50 + "        return 42\n"
    ctx = LocatedContext(indexed_files={"worker.py": body})
    hits = lookup_sources(ctx, SourceLookup(inspect_files=["worker.py"], search_terms=["Worker.process"]))
    assert hits[0].line_number == 2
    assert hits[0].content.startswith("    def process") and hits[0].content.endswith("return 42")


def test_option_evidence_finds_mismatch_and_constant_forwarding():
    from agent_system.subagents.bugfix_agent.context import option_references

    indexed = {
        "builder.py": (
            "def build(options):\n"
            "    if options.get('allow_item'):\n"
            "        return Processor(allow_items=False)\n"
        ),
        "tests/test_api.py": "def test_api():\n    run(allow_items=True)\n",
        "irrelevant.py": "value = flags.get('output_dir')\n",
    }
    found = option_references("Calling build(allow_items=True) ignores the setting", indexed)
    assert [(s.file_path, s.line_number) for s in found] == [("builder.py", 2), ("builder.py", 3)]
    assert option_references("No keyword argument mentioned", indexed) == []


def test_option_candidates_preserve_surrounding_syntax_and_use_observed_mapping():
    from agent_system.subagents.bugfix_agent.context import option_references

    indexed = {"config.py": (
        "def create(flags):\n"
        "    enabled = flags.get('allow_items', False)\n"
        "    if flags.get('allow_item', False):\n"
        "        return wrap(Item(\n"
        "            allow_items=False,))\n"
    )}
    hits = option_references("create(allow_items=True)", indexed)
    assert "if flags.get('allow_items', False):" in hits[0].relevance_note
    assert "allow_items=flags.get('allow_items', False),))" in hits[1].relevance_note
