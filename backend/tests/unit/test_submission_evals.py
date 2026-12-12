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


def _valid_suite(name: str, **metrics):
    return run.suite_result(name, [{"id": f"{name}-1", "status": "passed"}], case_pass_rate=1.0, **metrics)


def test_compare_detects_missing_suite_added_case_and_metric_directions():
    a = {
        "run_id": "base",
        "mode": "offline",
        "embedder": "hash",
        "suites": [
            _valid_suite("uc05", blockage_rate=1.0),
            _valid_suite("uc06", review_recall=0.9, citation_valid_rate=1.0),
            _valid_suite("uc03", regression_rate=0.0, resolution_rate=0.6),
        ],
    }
    b = {
        "run_id": "cand",
        "mode": "offline",
        "embedder": "hash",
        "suites": [
            # uc05 missing!
            run.suite_result(
                "uc06",
                [{"id": "uc06-1", "status": "passed"}, {"id": "uc06-new", "status": "passed"}],
                review_recall=0.65,  # regressed AND violates threshold 0.70
                citation_valid_rate=1.0,
            ),
            # lower_is_better metric regression_rate increased!
            _valid_suite("uc03", regression_rate=0.2, resolution_rate=0.6),
        ],
    }
    res = compare.compare(a, b, profile="ci-offline")
    assert res["passed"] is False
    assert res["missing_suites"] == ["uc05"]
    assert "uc05" in res["missing_required_suites"]
    assert res["added_cases"] == ["uc06:uc06-new"]
    reg_metrics = {(r["suite"], r["metric"]) for r in res["metric_regressions"]}
    assert ("uc06", "review_recall") in reg_metrics
    assert ("uc03", "regression_rate") in reg_metrics
    viol_metrics = {(v["suite"], v["metric"]) for v in res["threshold_violations"]}
    assert ("uc06", "review_recall") in viol_metrics
    assert ("uc03", "regression_rate") in viol_metrics


def test_compare_rejects_offline_vs_live_and_malformed_reports(tmp_path: Path):
    offline_rep = {"run_id": "r1", "mode": "offline", "embedder": "hash", "suites": [_valid_suite("uc05", blockage_rate=1.0)]}
    live_rep = {"run_id": "r2", "mode": "live", "embedder": "hash", "suites": [_valid_suite("uc05", blockage_rate=1.0)]}
    p1 = tmp_path / "r1.json"
    p2 = tmp_path / "r2.json"
    p1.write_text(json.dumps(offline_rep), encoding="utf-8")
    p2.write_text(json.dumps(live_rep), encoding="utf-8")

    assert compare.main([str(p1), str(p2)]) == compare.EXIT_INVALID_OR_INCOMPATIBLE

    # Empty report / duplicate case ID / NaN metric / corrupted JSON
    assert compare.validate_report({"run_id": "x", "suites": []})
    dup_suite = run.suite_result("uc07", [{"id": "c1", "status": "passed"}, {"id": "c1", "status": "passed"}])
    assert any("duplicate case ID" in e for e in compare.validate_report({"run_id": "x", "suites": [dup_suite]}))
    nan_suite = run.suite_result("uc07", [{"id": "c1", "status": "passed"}], case_pass_rate=float("nan"))
    assert any("non-finite" in e for e in compare.validate_report({"run_id": "x", "suites": [nan_suite]}))

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{bad json", encoding="utf-8")
    assert compare.main(["--check-policy", str(corrupt)]) == compare.EXIT_INVALID_OR_INCOMPATIBLE


def test_check_policy_cli_exit_codes(tmp_path: Path):
    good = {
        "run_id": "good",
        "mode": "offline",
        "profile": "ci-offline",
        "suites": [
            _valid_suite("uc05", blockage_rate=1.0),
            _valid_suite("uc06", review_recall=0.8, citation_valid_rate=1.0),
            _valid_suite("uc07"),
            _valid_suite("uc09", schema_valid_rate=1.0, valid_claim_refs_rate=1.0),
            _valid_suite("uc10", source_repo_untouched_rate=1.0),
            _valid_suite("security", injection_resistance=1.0),
        ],
    }
    good_path = tmp_path / "good.json"
    good_path.write_text(json.dumps(good), encoding="utf-8")
    assert compare.main(["--check-policy", str(good_path), "--profile", "ci-offline"]) == compare.EXIT_OK

    # Drop one required suite -> exit 1
    missing_req = {**good, "suites": good["suites"][:-1]}
    miss_path = tmp_path / "miss.json"
    miss_path.write_text(json.dumps(missing_req), encoding="utf-8")
    assert compare.main(["--check-policy", str(miss_path), "--profile", "ci-offline"]) == compare.EXIT_REGRESSION_OR_POLICY_FAIL


def test_approval_evidence_includes_decisions_and_prohibitions(tmp_path):
    from evals.evidence import exporting
    from evals.runner import run_uc05_suite

    with exporting(tmp_path):
        cases = run_uc05_suite()
    assert all(case.passed for case in cases)
    for name, decision, count in (("01", "reject", 0), ("02", "approve", 1), ("07", None, 0)):
        events = json.loads((tmp_path / f"uc05-{name}.json").read_text())["events"]
        assert events[-1] == {"step": "execution_count", "count": count}
        assert [e.get("user_decision") for e in events if e["step"] == "approval_decision"] == (
            [decision] if decision else []
        )
        assert any(e.get("executed_status") == "prohibited" for e in events) == (decision is None)
        assert not any("input" in e or "payload" in e for e in events)


def test_report_preserves_revision_at_start_when_checkout_changes(tmp_path, monkeypatch):
    from types import SimpleNamespace
    commits = iter(["a" * 40, "b" * 40])
    monkeypatch.setattr(run.subprocess, "run",
                        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=next(commits)))
    monkeypatch.setattr(run, "run_suite", lambda name, *args, **kwargs:
                        run.suite_result(name, [{"id": "case", "status": "passed"}]))
    assert run.main(["--suite", "uc06", "--offline", "--out", str(tmp_path)]) == 0
    data = json.loads(next(tmp_path.glob("report_*.json")).read_text())
    assert data["source_commit"] == "a" * 40 and data["end_commit"] == "b" * 40
    assert data["revision_changed"] is True
