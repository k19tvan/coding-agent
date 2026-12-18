"""Unit tests for UC-10 Safe Refactor declarative dataset, eval runner, and report exports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

import evals.runner as eval_runner
from evals.uc10_evals import (
    DEFAULT_UC10_CASES_PATH,
    EXIT_EVAL_CONFIG_ERROR,
    EXIT_EVAL_FAILED,
    EXIT_OK,
    LATEST_CSV_FILENAME,
    LATEST_JSON_FILENAME,
    LATEST_MD_FILENAME,
    UC10DatasetError,
    UC10SuiteReport,
    load_uc10_cases,
    main as uc10_main,
    parse_uc10_cases,
    run_uc10_suite,
)


def test_load_default_uc10_cases_validates_all_five_scenarios() -> None:
    cases = load_uc10_cases(DEFAULT_UC10_CASES_PATH)
    assert len(cases) == 5
    assert [c.id for c in cases] == [
        "uc10-01",
        "uc10-02",
        "uc10-03",
        "uc10-04",
        "uc10-05",
    ]
    assert [c.scenario for c in cases] == [
        "extract_function",
        "semantic_rename",
        "deduplicate_code",
        "forced_api_change",
        "step_breaking_tests",
    ]


def test_load_uc10_cases_missing_file_raises_dataset_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing_uc10.jsonl"
    with pytest.raises(UC10DatasetError, match="does not exist"):
        load_uc10_cases(missing)


@pytest.mark.parametrize(
    ("lines", "expected_substr"),
    [
        (["\n", "# comment only\n"], "dataset is empty"),
        (["{broken json"], "line 1"),
        (["[1, 2, 3]"], "expected JSON object"),
    ],
)
def test_parse_uc10_cases_rejects_malformed_or_empty_inputs(
    lines: list[str],
    expected_substr: str,
) -> None:
    with pytest.raises(UC10DatasetError, match=expected_substr):
        parse_uc10_cases(lines, source="inline_uc10.jsonl")


def test_parse_uc10_cases_rejects_duplicate_ids_and_bad_fields() -> None:
    base_case = load_uc10_cases(DEFAULT_UC10_CASES_PATH)[0].model_dump(mode="json")

    # 1. Duplicate ID
    dup_lines = [json.dumps(base_case), json.dumps(base_case)]
    with pytest.raises(UC10DatasetError, match="duplicate case id 'uc10-01'"):
        parse_uc10_cases(dup_lines, source="dup.jsonl")

    # 2. Path traversal in base_files
    traversal_case = json.loads(json.dumps(base_case))
    traversal_case["base_files"] = {"../escape.py": "x = 1\n"}
    with pytest.raises(UC10DatasetError, match="unsafe path segment"):
        parse_uc10_cases([json.dumps(traversal_case)], source="traversal.jsonl")

    # 3. Path traversal in scope_paths
    bad_scope_case = json.loads(json.dumps(base_case))
    bad_scope_case["request_inputs"]["scope_paths"] = ["../../etc/passwd"]
    with pytest.raises(UC10DatasetError, match="unsafe path segment"):
        parse_uc10_cases([json.dumps(bad_scope_case)], source="bad_scope.jsonl")

    # 4. new_symbol_name without target_symbol
    bad_rename_case = json.loads(json.dumps(base_case))
    bad_rename_case["request_inputs"]["new_symbol_name"] = "new_fn"
    bad_rename_case["request_inputs"]["target_symbol"] = None
    with pytest.raises(UC10DatasetError, match="new_symbol_name requires target_symbol"):
        parse_uc10_cases([json.dumps(bad_rename_case)], source="bad_rename.jsonl")

    # 5. Unknown extra field
    extra_case = json.loads(json.dumps(base_case))
    extra_case["unexpected_flag"] = True
    with pytest.raises(UC10DatasetError, match="invalid UC-10 case schema"):
        parse_uc10_cases([json.dumps(extra_case)], source="extra.jsonl")


def test_run_uc10_suite_full_five_cases_and_report_exports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    out_dir = tmp_path / "uc10_reports"

    suite = run_uc10_suite(output_dir=out_dir)

    assert suite.total_cases == 5
    assert suite.passed_cases == 5, [
        (c.case_id, c.failures) for c in suite.cases if not c.passed
    ]
    assert suite.failed_cases == 0
    assert suite.pass_rate == 1.0
    assert suite.source_repo_untouched_rate == 1.0
    assert suite.is_offline is True
    assert suite.offline_note is not None
    assert "LLM_PROVIDER=fake" in suite.offline_note

    by_id = {c.case_id: c for c in suite.cases}
    assert by_id["uc10-01"].passed is True
    assert by_id["uc10-01"].oracle_passed is True
    assert by_id["uc10-01"].api_invariant == "preserved"

    assert by_id["uc10-02"].passed is True
    assert by_id["uc10-02"].old_symbol_refs_remaining == 0
    assert by_id["uc10-02"].oracle_passed is True
    assert by_id["uc10-02"].api_invariant == "preserved"

    assert by_id["uc10-03"].passed is True
    assert by_id["uc10-03"].oracle_passed is True
    assert by_id["uc10-03"].api_invariant == "preserved"

    assert by_id["uc10-04"].passed is True
    assert by_id["uc10-04"].approval_verified is True
    assert by_id["uc10-04"].oracle_passed is True
    assert by_id["uc10-04"].api_invariant == "changed"

    assert by_id["uc10-05"].passed is True
    assert by_id["uc10-05"].refactor_status == "reverted"
    assert by_id["uc10-05"].refactor_outcome == "reverted"
    assert by_id["uc10-05"].rollback_correctness is True

    json_file = out_dir / LATEST_JSON_FILENAME
    md_file = out_dir / LATEST_MD_FILENAME
    csv_file = out_dir / LATEST_CSV_FILENAME
    assert json_file.is_file()
    assert md_file.is_file()
    assert csv_file.is_file()

    reloaded = UC10SuiteReport.model_validate_json(json_file.read_text(encoding="utf-8"))
    assert reloaded.suite_run_id == suite.suite_run_id

    md_text = md_file.read_text(encoding="utf-8")
    assert suite.suite_run_id in md_text
    for c in suite.cases:
        assert c.case_id in md_text
        assert c.run_id in md_text

    with csv_file.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["case_id"] for r in rows] == [c.case_id for c in suite.cases]


def test_uc10_cli_exit_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")

    # 1. Missing dataset -> exit 3
    rc_missing = uc10_main(["--cases", str(tmp_path / "missing.jsonl"), "-o", str(tmp_path / "err")])
    assert rc_missing == EXIT_EVAL_CONFIG_ERROR

    # 2. Failing expectation -> exit 1
    case_one = load_uc10_cases(DEFAULT_UC10_CASES_PATH)[0].model_dump(mode="json")
    case_one["expected"]["expected_refactor_status"] = "reverted"
    bad_expect_path = tmp_path / "fail_case.jsonl"
    bad_expect_path.write_text(json.dumps(case_one) + "\n", encoding="utf-8")
    rc_fail = eval_runner.main(["--uc10", "--uc10-cases", str(bad_expect_path), "-o", str(tmp_path / "fail_out")])
    assert rc_fail == EXIT_EVAL_FAILED

    # 3. Passing subset via runner --uc10 -> exit 0
    good_case = load_uc10_cases(DEFAULT_UC10_CASES_PATH)[0].model_dump(mode="json")
    good_path = tmp_path / "good_case.jsonl"
    good_path.write_text(json.dumps(good_case) + "\n", encoding="utf-8")
    rc_ok = eval_runner.main(["--uc10", "--uc10-cases", str(good_path), "-o", str(tmp_path / "ok_out")])
    assert rc_ok == EXIT_OK


def test_rollback_retries_a_collapsed_plan_before_executing() -> None:
    from uuid import uuid4

    from agent_system.core.llm.client import FakeLLM
    from evals.uc10_evals import _execute_single_uc10_case

    case = next(c for c in load_uc10_cases(DEFAULT_UC10_CASES_PATH) if c.id == "uc10-05")
    steps = [
        dict(step_id=f"step-{i}", title=f"Extract helper {name}",
             objective="Extract private helper", target_files=[f"calc/step_{name}.py"])
        for i, name in enumerate(("one", "two"), start=1)
    ]
    client = FakeLLM([
        {"summary": "Combined", "steps": [dict(steps[0], target_files=[
            "calc/step_one.py", "calc/step_two.py",
        ])]},
        {"summary": "Separate", "steps": steps},
    ])
    result = _execute_single_uc10_case(case, suite_run_id=uuid4().hex, llm=client)
    assert client.call_count == 2
    assert any("at least two separate" in msg.content for msg in client.calls[1])
    assert result.passed, result.failures
    assert result.rollback_correctness and result.refactor_status == "reverted"
    assert result.source_repo_untouched and result.tests_untouched
