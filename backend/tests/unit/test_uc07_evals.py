"""Unit tests for UC-07 eval harness, oracle isolation, report export, and runner CLI."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Sequence

import pytest

from agent_system.core.llm.client import LLMMessage, LLMResponse
from agent_system.subagents.test_generation_agent.offline_llm import (
    OfflineTestGenerationLLM,
)
from evals import runner
from evals.uc07_evals import (
    DEFAULT_UC07_CASES_PATH,
    EXTENDED_UC07_CASES_PATH,
    UC07CaseResult,
    UC07DatasetError,
    UC07SuiteSummary,
    evaluate_uc07_case,
    export_uc07_reports,
    load_uc07_cases,
    materialize_uc07_repo,
    parse_uc07_cases,
    run_uc07_evals_cli,
)


class _SpyOfflineLLM:
    """Wraps OfflineTestGenerationLLM and records every prompt message sent by the agent."""

    name = "fake"
    model = "spy-offline"

    def __init__(self) -> None:
        self._inner = OfflineTestGenerationLLM()
        self.recorded_prompts: list[str] = []

    def complete(
        self,
        messages: Sequence[LLMMessage],
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.recorded_prompts.append("\n".join(m.content for m in messages))
        return self._inner.complete(messages, response_schema=response_schema)


class TestUC07DatasetLoading:
    def test_load_default_uc07_cases_succeeds(self) -> None:
        cases = load_uc07_cases(DEFAULT_UC07_CASES_PATH)
        assert len(cases) == 5
        assert [c.id for c in cases] == [
            "UC07-01",
            "UC07-02",
            "UC07-03",
            "UC07-04",
            "UC07-05",
        ]
        assert [c.scenario for c in cases] == [
            "pure_functions",
            "exception_handling",
            "io_mocking",
            "seeded_bug",
            "large_module",
        ]
        bug_case = next(c for c in cases if c.id == "UC07-04")
        assert bug_case.expected.expect_bug_detected is True
        assert bug_case.expected.expected_bug_symbol == "calculate_refund"
        assert bug_case.hidden_fix_files

        large_case = next(c for c in cases if c.id == "UC07-05")
        assert large_case.max_symbols_per_group == 4
        assert large_case.expected.min_symbol_groups >= 2

    def test_missing_file_raises_dataset_error(self, tmp_path: Path) -> None:
        with pytest.raises(UC07DatasetError):
            load_uc07_cases(tmp_path / "does_not_exist.jsonl")

    def test_malformed_json_reports_line_number(self) -> None:
        with pytest.raises(UC07DatasetError) as exc_info:
            parse_uc07_cases(['{"id": "UC07-01", BAD_JSON\n'])
        assert "line 1" in str(exc_info.value).lower()

    def test_duplicate_ids_raise_dataset_error(self) -> None:
        valid_case = {
            "id": "UC07-X",
            "scenario": "pure_functions",
            "title": "Sample",
            "target_file": "mod.py",
            "files": {"mod.py": "def f():\n    return 1\n"},
            "expected": {"expected_status": "completed"},
        }
        line = json.dumps(valid_case)
        with pytest.raises(UC07DatasetError) as exc_info:
            parse_uc07_cases([line, line])
        assert "duplicate" in str(exc_info.value).lower()

    def test_empty_dataset_raises_dataset_error(self) -> None:
        with pytest.raises(UC07DatasetError):
            parse_uc07_cases(["\n", "# comment only\n"])

    def test_missing_target_file_in_files_raises_dataset_error(self) -> None:
        bad_case = {
            "id": "UC07-BAD",
            "scenario": "pure_functions",
            "title": "Bad",
            "target_file": "missing.py",
            "files": {"other.py": "x = 1\n"},
            "expected": {"expected_status": "completed"},
        }
        with pytest.raises(UC07DatasetError):
            parse_uc07_cases([json.dumps(bad_case)])


class TestUC07OracleIsolation:
    def test_materialize_repo_excludes_expected_and_hidden_fix_files(self, tmp_path: Path) -> None:
        cases = load_uc07_cases(DEFAULT_UC07_CASES_PATH)
        bug_case = next(c for c in cases if c.id == "UC07-04")
        dest = tmp_path / "materialized_repo"
        materialize_uc07_repo(bug_case, dest)

        actual_files = {
            p.relative_to(dest).as_posix()
            for p in dest.rglob("*")
            if p.is_file()
        }
        assert actual_files == set(bug_case.files.keys())

        # Seeded bug must still be present in materialized target; hidden fix must NOT be applied.
        target_text = (dest / bug_case.target_file).read_text(encoding="utf-8")
        assert "1.0 + fee_rate" in target_text
        assert target_text != bug_case.hidden_fix_files[bug_case.target_file]

    def test_llm_never_receives_expected_oracle_metadata_or_hidden_fix(self) -> None:
        cases = load_uc07_cases(DEFAULT_UC07_CASES_PATH)
        bug_case = next(c for c in cases if c.id == "UC07-04")
        spy_llm = _SpyOfflineLLM()

        result = evaluate_uc07_case(bug_case, llm=spy_llm)
        assert result.passed is True
        assert result.actual_status == "bug_detected"
        assert result.oracle_fix_verified is True

        joined_prompts = "\n".join(spy_llm.recorded_prompts)
        assert "hidden_fix_files" not in joined_prompts
        assert "oracle_fix_verified" not in joined_prompts
        assert "expect_bug_detected" not in joined_prompts
        assert "require_zero_empty_or_tautology" not in joined_prompts


class TestUC07ReportExportAndRunner:
    def test_export_reports_writes_json_markdown_and_csv(self, tmp_path: Path) -> None:
        case_res = UC07CaseResult(
            suite_run_id="suite-123",
            case_run_id="case-123",
            case_id="UC07-01",
            scenario="pure_functions",
            title="Pricing discounts",
            target_file="pricing/discounts.py",
            expected_status="completed",
            actual_status="completed",
            passed=True,
            generated_test_count=6,
            collected=6,
            executed=6,
            passed_tests=6,
            failed_tests=0,
            skipped_tests=0,
            coverage_before=5.0,
            coverage_after=95.0,
            coverage_delta=90.0,
            bug_report_count=0,
            oracle_fix_verified=None,
            assertion_findings_count=0,
            invariance_verified=True,
            symbol_groups_count=1,
            duration_ms=42.5,
            failures=[],
        )
        summary = UC07SuiteSummary(
            suite_run_id="suite-123",
            generated_at="2026-11-28T12:00:00+00:00",
            source_head_sha="deadbeef1234",
            llm={"provider": "fake", "model": "offline-ast-spec-generator", "is_offline": True},
            total=1,
            passed=1,
            failed=0,
            all_passed=True,
            cases=[case_res],
        )

        paths = export_uc07_reports(summary, output_dir=tmp_path)
        assert paths["latest_json"].is_file()
        assert paths["latest_md"].is_file()
        assert paths["latest_csv"].is_file()
        assert paths["timestamped_json"].is_file()
        assert paths["timestamped_md"].is_file()
        assert paths["timestamped_csv"].is_file()

        payload = json.loads(paths["latest_json"].read_text(encoding="utf-8"))
        assert payload["suite_run_id"] == "suite-123"
        assert payload["source_head_sha"] == "deadbeef1234"
        assert payload["llm"]["is_offline"] is True
        assert payload["cases"][0]["case_id"] == "UC07-01"
        assert payload["cases"][0]["coverage_delta"] == 90.0

        md_text = paths["latest_md"].read_text(encoding="utf-8")
        assert "UC07-01" in md_text
        assert "+90.00" in md_text

        with open(paths["latest_csv"], "r", encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == 1
        assert rows[0]["case_id"] == "UC07-01"
        assert rows[0]["actual_status"] == "completed"
        assert rows[0]["invariance_verified"] == "True"

    def test_runner_uc07_cli_passes_all_five_cases(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from agent_system.core.config import config

        monkeypatch.setattr(config, "LLM_PROVIDER", "fake")
        exit_code = runner.main(["--uc07", "--output-dir", str(tmp_path)])
        assert exit_code == 0

        report_json = tmp_path / "uc07_latest_report.json"
        assert report_json.is_file()
        data = json.loads(report_json.read_text(encoding="utf-8"))
        assert data["total"] == 5
        assert data["passed"] == 5
        assert data["failed"] == 0
        assert data["all_passed"] is True
        for case_entry in data["cases"]:
            assert case_entry["case_passed"] is True
            assert float(case_entry["coverage_delta"]) >= 20.0
            assert case_entry["invariance_verified"] is True

    def test_runner_uc07_missing_dataset_returns_3(self, tmp_path: Path) -> None:
        exit_code = run_uc07_evals_cli(
            cases_path=tmp_path / "missing.jsonl",
            output_dir=tmp_path,
        )
        assert exit_code == 3


def test_offline_triage_distinguishes_wrong_test_from_oracle_match() -> None:
    import json as _json
    from agent_system.core.llm.client import LLMMessage
    from agent_system.subagents.test_generation_agent.offline_llm import OfflineTestGenerationLLM

    llm = OfflineTestGenerationLLM()
    oracle_payload = {
        "oracle_entries": [
            {
                "source": "SPEC.md",
                "symbol": "apply_discount",
                "text": "apply_discount(100.0, 10.0) == 90.0",
            }
        ]
    }
    ast_payload = {
        "public_functions": [{"name": "apply_discount", "qualname": "apply_discount", "lineno": 10}],
        "public_classes": [],
    }

    def _run_triage(test_src: str, test_name: str, msg: str) -> dict[str, Any]:
        failure_payload = {
            "test_source": test_src,
            "test_run": {"failures": [{"name": test_name, "message": msg, "details": msg}]},
        }
        user_msg = (
            "<task>\ntriage_failure\n</task>\n"
            f"<failure_data>\n{_json.dumps(failure_payload)}\n</failure_data>\n"
            f"<oracle_evidence>\n{_json.dumps(oracle_payload)}\n</oracle_evidence>\n"
            f"<ast_analysis>\n{_json.dumps(ast_payload)}\n</ast_analysis>"
        )
        return _json.loads(llm.complete([LLMMessage(role="user", content=user_msg)]).text)

    wrong_ungrounded = _run_triage(
        "def test_bad():\n    assert apply_discount(100.0, 10.0) == 999.0\n",
        "tests/test_billing_generated.py::test_bad",
        "assert 110.0 == 999.0",
    )
    assert wrong_ungrounded["classification"] == "wrong_test"

    wrong_input_collision = _run_triage(
        "def test_input_val():\n    assert apply_discount(100.0, 10.0) == 100.0\n",
        "tests/test_billing_generated.py::test_input_val",
        "assert 110.0 == 100.0",
    )
    assert wrong_input_collision["classification"] == "wrong_test"

    matched_oracle = _run_triage(
        "def test_spec():\n    result = apply_discount(100.0, 10.0)\n    assert result == 90\n",
        "tests/test_billing_generated.py::test_spec",
        "assert 110.0 == 90",
    )
    assert matched_oracle["classification"] == "genuine_source_bug"
    assert matched_oracle["target_symbol"] == "apply_discount"


class TestUC07ExtendedFixtures:
    def test_load_extended_fixtures_with_provenance_keeps_default_at_five(self) -> None:
        base_cases = load_uc07_cases(DEFAULT_UC07_CASES_PATH)
        assert len(base_cases) == 5

        ext_only = load_uc07_cases(EXTENDED_UC07_CASES_PATH)
        assert [c.id for c in ext_only] == ["UC07-EXT-01", "UC07-EXT-02"]
        for case in ext_only:
            assert case.provenance is not None
            assert case.provenance["repo"] == "andialbrecht/sqlparse"
            assert case.provenance["commit"] == "09dbe1eec31ed1b3cd05366748865f11ba427d32"
            assert case.provenance["license"] == "BSD-3-Clause"
            assert case.provenance["offline_only"] is True

        combined = load_uc07_cases(include_extended=True)
        assert len(combined) == 7

    def test_evaluate_extended_sqlparse_fixtures_offline(self) -> None:
        ext_cases = load_uc07_cases(EXTENDED_UC07_CASES_PATH)
        for case in ext_cases:
            res = evaluate_uc07_case(case, llm=OfflineTestGenerationLLM())
            assert res.passed is True, res.failures
            assert res.invariance_verified is True
            assert (res.coverage_delta or 0.0) >= case.expected.min_coverage_delta
