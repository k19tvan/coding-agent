"""Unit tests for UC-07 low-coverage module advisor."""

from __future__ import annotations

import json
from pathlib import Path

from agent_system.subagents.test_generation_agent import suggest_low_coverage_modules


def _build_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "cov_repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "vendor").mkdir()
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "pkg" / "alpha.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    (repo / "src" / "pkg" / "beta.py").write_text("def b():\n    return 2\n", encoding="utf-8")
    (repo / "src" / "pkg" / "gamma.py").write_text("def c():\n    return 3\n", encoding="utf-8")
    (repo / "src" / "pkg" / "delta.py").write_text("def d():\n    return 4\n", encoding="utf-8")
    (repo / "src" / "pkg" / "unmeasured.py").write_text("def u():\n    return 5\n", encoding="utf-8")
    (repo / "src" / "pkg" / "service_pb2.py").write_text("X = 1\n", encoding="utf-8")
    (repo / "tests" / "test_alpha.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    (repo / "vendor" / "lib.py").write_text("def v():\n    return 0\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    return repo


def test_returns_no_coverage_data_when_missing_instead_of_fake_zero(tmp_path: Path) -> None:
    repo = _build_repo(tmp_path)
    report = suggest_low_coverage_modules(repo)
    assert report.status == "no_coverage_data"
    assert report.suggestions == []
    assert "No pre-computed coverage JSON" in report.message


def test_distinguishes_measured_zero_percent_from_unmeasured_and_filters_noise(tmp_path: Path) -> None:
    repo = _build_repo(tmp_path)
    outside = tmp_path / "outside.py"
    outside.write_text("def out():\n    return 9\n", encoding="utf-8")

    cov_payload = {
        "files": {
            # Measured 0% (0/12 statements) -> MUST appear first!
            "src/pkg/alpha.py": {"summary": {"num_statements": 12, "covered_lines": 0, "percent_covered": 0.0}},
            # Same 25% tie -> higher missing_statements (15 vs 3) comes first!
            "src/pkg/beta.py": {"summary": {"num_statements": 4, "covered_lines": 1, "percent_covered": 25.0}},
            "src/pkg/gamma.py": {"summary": {"num_statements": 20, "covered_lines": 5, "percent_covered": 25.0}},
            "src/pkg/delta.py": {"summary": {"num_statements": 10, "covered_lines": 9, "percent_covered": 90.0}},
            # Should be filtered out:
            "src/pkg/__init__.py": {"summary": {"num_statements": 0, "covered_lines": 0, "percent_covered": 100.0}},
            "tests/test_alpha.py": {"summary": {"num_statements": 5, "covered_lines": 0, "percent_covered": 0.0}},
            "vendor/lib.py": {"summary": {"num_statements": 10, "covered_lines": 0, "percent_covered": 0.0}},
            "src/pkg/service_pb2.py": {"summary": {"num_statements": 10, "covered_lines": 0, "percent_covered": 0.0}},
            str(outside): {"summary": {"num_statements": 10, "covered_lines": 0, "percent_covered": 0.0}},
            "src/pkg/does_not_exist.py": {"summary": {"num_statements": 10, "covered_lines": 0, "percent_covered": 0.0}},
        }
    }
    (repo / "coverage.json").write_text(json.dumps(cov_payload), encoding="utf-8")

    report = suggest_low_coverage_modules(repo, max_suggestions=3)
    assert report.status == "ok"
    assert report.source == "coverage.json"
    assert [s.target_file for s in report.suggestions] == [
        "src/pkg/alpha.py",
        "src/pkg/gamma.py",
        "src/pkg/beta.py",
    ]
    assert report.suggestions[0].percent_covered == 0.0
    assert report.suggestions[0].num_statements == 12
    assert report.unmeasured_module_count == 2  # unmeasured.py and empty __init__.py


def test_handles_malformed_or_traversal_coverage_json_path(tmp_path: Path) -> None:
    repo = _build_repo(tmp_path)
    (repo / "bad.json").write_text("{corrupt", encoding="utf-8")
    bad = suggest_low_coverage_modules(repo, coverage_json_path="bad.json")
    assert bad.status == "no_coverage_data"
    assert "Could not read coverage JSON" in bad.message

    trav = suggest_low_coverage_modules(repo, coverage_json_path="../outside.json")
    assert trav.status == "no_coverage_data"
    assert "traversal" in trav.message
