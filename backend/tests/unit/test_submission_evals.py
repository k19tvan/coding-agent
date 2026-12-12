"""Exit codes, suite orchestration, groundwork contracts, and regression policy tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.interfaces import dashboard
from evals import compare, policy, routing_eval, run, uc08_ci_eval


def test_all_runs_the_submission_suites_and_exports_a_blocked_result(tmp_path, monkeypatch):
    called = []

    def evaluate(name, target, *, live, evidence):
        called.append(name)
        assert not live
        return run.suite_result(
            name,
            [{"id": "case", "status": "blocked" if name == "uc04" else "passed"}],
        )

    monkeypatch.setattr(run, "run_suite", evaluate)
    assert run.main(["--all", "--offline", "--out", str(tmp_path)]) == 1
    assert called == list(policy.REGISTERED_SUITES)
    report_path, = tmp_path.glob("*.json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema_version"] == 2
    assert report["profile"] == "all"
    assert report["suites"][3]["suite"] == "uc04"
    assert report["suites"][3]["status"] == "blocked"
    assert report["suites"][3]["metrics"]["resolution_rate"] is None
    assert report["coverage_summary"]["blocked_suites"] == ["uc04"]
    assert report["coverage_summary"]["evaluated_count"] == len(policy.REGISTERED_SUITES) - 1
    assert "uc04=blocked" in report["exit_reason"]
    assert report_path.with_suffix(".csv").is_file()
    assert report_path.with_suffix(".md").is_file()

    # Dashboard consumer compatibility
    monkeypatch.setenv("EVAL_REPORT_DIR", str(tmp_path))
    listed = dashboard.list_reports()["reports"]
    assert len(listed) == 1
    assert listed[0]["id"] == report_path.name
    detail = dashboard.read_report(report_path.name)
    assert detail["run_id"] == report["run_id"]


def test_ci_offline_profile_runs_ready_suites_and_passes(tmp_path, monkeypatch):
    called = []

    def evaluate(name, target, *, live, evidence):
        called.append(name)
        return run.suite_result(name, [{"id": f"{name}-1", "status": "passed"}], case_pass_rate=1.0)

    monkeypatch.setattr(run, "run_suite", evaluate)
    rc = run.main(["--profile", "ci-offline", "--offline", "--out", str(tmp_path)])
    assert rc == 0
    assert called == list(policy.PROFILES["ci-offline"].suites)
    report_path, = tmp_path.glob("*.json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["coverage_summary"]["evaluated_count"] == len(called)
    assert report["coverage_summary"]["not_implemented_suites"] == []


def test_uc08_and_routing_report_not_implemented_when_official_dataset_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(routing_eval, "DEFAULT_ROUTING_CASES_PATH", tmp_path / "missing_routing.jsonl")
    monkeypatch.setattr(uc08_ci_eval, "DEFAULT_UC08_CASES_PATH", tmp_path / "missing_uc08.jsonl")

    rc = run.main(["--suite", "routing,uc08", "--offline", "--out", str(tmp_path)])
    assert rc == 1
    report_path, = tmp_path.glob("*.json")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert [s["readiness"] for s in report["suites"]] == ["not_implemented", "not_implemented"]
    assert [s["status"] for s in report["suites"]] == ["blocked", "blocked"]
    assert report["coverage_summary"]["evaluated_count"] == 0
    assert report["coverage_summary"]["not_implemented_suites"] == ["routing", "uc08"]


def test_routing_harness_synthetic_and_official_guards():
    lines = [
        json.dumps({"id": "r1", "message": "explain calculator.py", "expected_route": "rag", "language": "en", "synthetic": True}),
        json.dumps({"id": "r2", "message": "viết unit test cho auth.py", "expected_route": "test_generation", "language": "vi", "synthetic": True}),
    ]
    cases = routing_eval.parse_routing_cases(lines, source="synthetic")
    llm = FakeLLM(['{"route": "rag"}', '{"route": "test_generation"}'])
    with pytest.raises(routing_eval.RoutingDatasetError, match="Synthetic"):
        routing_eval.evaluate_routing_cases(cases, llm=llm, allow_synthetic=False)

    scored = routing_eval.evaluate_routing_cases(cases, llm=FakeLLM(['{"route": "rag"}', '{"route": "test_generation"}']), allow_synthetic=True)
    assert scored["route_accuracy"] == 1.0
    assert scored["synthetic_only"] is True
    assert scored["per_route"]["rag"]["recall"] == 1.0


def test_uc08_harness_synthetic_and_schema_validation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "billing.py").write_text("def bill():\n    return 1 / 0\n", encoding="utf-8")
    raw_log = (
        "FAILED tests/test_billing.py::test_bill - ZeroDivisionError: division by zero\n"
        '  File "billing.py", line 2, in bill\n'
        "ZeroDivisionError: division by zero\n"
    )
    cases = uc08_ci_eval.parse_uc08_cases(
        [
            json.dumps(
                {
                    "id": "ci-1",
                    "raw_log": raw_log,
                    "repo_path": str(repo),
                    "expected_category": "code_bug",
                    "expected_test_id": "tests/test_billing.py::test_bill",
                    "expected_suspect_files": ["billing.py"],
                    "synthetic": True,
                }
            )
        ],
        source="synthetic",
    )
    with pytest.raises(uc08_ci_eval.UC08DatasetError, match="Synthetic"):
        uc08_ci_eval.evaluate_uc08_cases(cases, allow_synthetic=False)

    scored = uc08_ci_eval.evaluate_uc08_cases(cases, allow_synthetic=True)
    assert scored["category_accuracy"] == 1.0
    assert scored["test_id_accuracy"] == 1.0
    assert scored["suspect_files_recall"] == 1.0


def test_comparison_preserves_missing_cases_and_failed_regressions():
    a = run.suite_result("uc01", [{"id": "missing", "status": "passed"}, {"id": "regressed", "status": "passed"}])
    b = run.suite_result("uc01", [{"id": "regressed", "status": "failed"}])
    report = compare.compare({"run_id": "a", "suites": [a]}, {"run_id": "b", "suites": [b]})
    assert report["missing_cases"] == ["uc01:missing"]
    assert report["regressions"] == ["uc01:regressed"]
