"""Exit codes and regressions for the unified evaluation commands."""

import json

from evals import compare, run


def test_all_runs_the_submission_suites_and_exports_a_blocked_result(tmp_path, monkeypatch):
    called = []

    def evaluate(name, target, *, live, evidence):
        called.append(name)
        assert not live
        return run.suite_result(name, [{"id": "case", "status": "blocked" if name == "uc04" else "passed"}])

    monkeypatch.setattr(run, "run_suite", evaluate)
    assert run.main(["--all", "--offline", "--out", str(tmp_path)]) == 1
    assert called == ["uc01", "uc02", "uc03", "uc04", "uc05", "uc06", "uc07", "security"]
    report_path, = tmp_path.glob("*.json")
    report = json.loads(report_path.read_text())
    assert report["suites"][3]["status"] == "blocked"
    assert report["suites"][3]["metrics"]["resolution_rate"] is None
    assert report_path.with_suffix(".csv").is_file()
    assert report_path.with_suffix(".md").is_file()


def test_comparison_preserves_missing_cases_and_failed_regressions():
    a = run.suite_result("uc01", [{"id": "missing", "status": "passed"}, {"id": "regressed", "status": "passed"}])
    b = run.suite_result("uc01", [{"id": "regressed", "status": "failed"}])
    report = compare.compare({"run_id": "a", "suites": [a]}, {"run_id": "b", "suites": [b]})
    assert report["missing_cases"] == ["uc01:missing"]
    assert report["regressions"] == ["uc01:regressed"]
