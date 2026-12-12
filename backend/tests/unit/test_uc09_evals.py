"""Unit tests for the UC-09 declarative dataset, real-Git evaluation runner, and report exporter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_system.core.llm.client import FakeLLM, LLMMessage
from agent_system.subagents.release_notes_agent.offline_llm import OfflineReleaseNotesLLM
import evals.runner as eval_runner
from evals.uc09_evals import (
    DEFAULT_UC09_CASES_PATH,
    EXIT_EVAL_CONFIG_ERROR,
    EXIT_EVAL_FAILED,
    EXIT_OK,
    LATEST_JSON_FILENAME,
    LATEST_MD_FILENAME,
    UC09DatasetError,
    UC09SuiteReport,
    load_uc09_cases,
    main as uc09_main,
    parse_uc09_cases,
    run_uc09_suite,
)


def test_validator_claim_benchmark_rejects_all_ungrounded_claims() -> None:
    from evals.uc09_validator_benchmark import run_benchmark
    report = run_benchmark()
    assert len(report["cases"]) >= 12
    assert report["grounded_total"] >= 5
    assert report["ungrounded_rejection_rate"] == 1.0
    assert report["grounded_accepted"] + report["grounded_false_rejections"] == report["grounded_total"]


@pytest.mark.parametrize("content", [None, "", '{"case_id":"x","verified_by_human":false}\n'])
def test_validator_human_reference_pending(tmp_path, content) -> None:
    from evals.uc09_validator_benchmark import compare_against_human_references
    ref = tmp_path / "human.jsonl"
    if content is not None:
        ref.write_text(content, encoding="utf-8")
    assert compare_against_human_references(tmp_path / "not-needed.jsonl", ref) == {
        "status": "pending_human_reference", "human_metrics": None,
    }


def test_validator_verified_reference_comparison_and_missing_case(tmp_path) -> None:
    from evals.uc09_validator_benchmark import compare_against_human_references
    generated = tmp_path / "generated.jsonl"
    ref = tmp_path / "human.jsonl"
    generated.write_text(json.dumps({"case_id":"x", "claims":["Update divide", "Extra"]}), encoding="utf-8")
    ref.write_text(json.dumps({"case_id":"x", "verified_by_human":True, "annotator":"reviewer", "expected_claims":["update divide"]}), encoding="utf-8")
    metrics = compare_against_human_references(generated, ref)["human_metrics"]
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 1.0
    generated.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="missing annotated cases"):
        compare_against_human_references(generated, ref)


def test_load_default_uc09_cases_validates_all_five_mandatory_scenarios() -> None:
    cases = load_uc09_cases(DEFAULT_UC09_CASES_PATH)
    assert len(cases) == 5
    assert [c.id for c in cases] == [
        "UC09-01",
        "UC09-02",
        "UC09-03",
        "UC09-04",
        "UC09-05",
    ]
    assert [c.scenario for c in cases] == [
        "single_bug_fix",
        "multi_commit_feature",
        "docs_only_change",
        "breaking_api_change",
        "vague_commit_messages",
    ]


def test_load_uc09_cases_missing_file_raises_dataset_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.jsonl"
    with pytest.raises(UC09DatasetError, match="does not exist"):
        load_uc09_cases(missing)


@pytest.mark.parametrize(
    ("lines", "expected_substr"),
    [
        (["\n", "# comment only\n"], "dataset is empty"),
        (["{broken json"], "line 1"),
        (["[1, 2, 3]"], "expected JSON object"),
    ],
)
def test_parse_uc09_cases_rejects_malformed_or_empty_inputs(
    lines: list[str],
    expected_substr: str,
) -> None:
    with pytest.raises(UC09DatasetError, match=expected_substr):
        parse_uc09_cases(lines, source="inline.jsonl")


def test_parse_uc09_cases_rejects_duplicate_ids_overlapping_categories_and_unsafe_paths() -> None:
    base_case = load_uc09_cases(DEFAULT_UC09_CASES_PATH)[0].model_dump(mode="json")

    # 1. Duplicate IDs
    dup_lines = [json.dumps(base_case), json.dumps(base_case)]
    with pytest.raises(UC09DatasetError, match="duplicate case id 'UC09-01'"):
        parse_uc09_cases(dup_lines, source="dup.jsonl")

    # 2. Overlapping non-empty and empty categories
    overlap_case = json.loads(json.dumps(base_case))
    overlap_case["expected"]["expected_empty_categories"] = ["fixed", "added"]
    with pytest.raises(UC09DatasetError, match="overlap"):
        parse_uc09_cases([json.dumps(overlap_case)], source="overlap.jsonl")

    # 3. Path traversal in commit files
    traversal_case = json.loads(json.dumps(base_case))
    traversal_case["commits"][0]["files"] = {"../escape.py": "x = 1\n"}
    with pytest.raises(UC09DatasetError, match="unsafe path segment"):
        parse_uc09_cases([json.dumps(traversal_case)], source="traversal.jsonl")

    # 4. Unknown extra field
    extra_case = json.loads(json.dumps(base_case))
    extra_case["unexpected_flag"] = True
    with pytest.raises(UC09DatasetError, match="invalid UC-09 case schema"):
        parse_uc09_cases([json.dumps(extra_case)], source="extra.jsonl")


def test_uc09_scorer_detects_parroted_vague_commit_and_wrong_category(tmp_path: Path) -> None:
    all_cases = load_uc09_cases(DEFAULT_UC09_CASES_PATH)
    uc09_05 = next(c for c in all_cases if c.id == "UC09-05")
    subset_path = tmp_path / "subset_uc09_05.jsonl"
    subset_path.write_text(json.dumps(uc09_05.model_dump(mode="json")) + "\n", encoding="utf-8")

    helper_double = OfflineReleaseNotesLLM()

    def _corrupted_reply(messages: list[LLMMessage] | tuple[LLMMessage, ...]) -> dict[str, object]:
        resp = helper_double.complete(messages)
        draft = json.loads(resp.text)
        # Move `added` items into `changed` AND parrot 'wip' in title to trigger both checks
        added_items = draft["changelog_entry"]["added"]
        draft["changelog_entry"]["changed"] = added_items
        draft["changelog_entry"]["added"] = []
        draft["pr_description"]["title"] = "wip update for `src/net/retry.py`"
        return draft

    bad_llm = FakeLLM([_corrupted_reply])
    suite = run_uc09_suite(cases_path=subset_path, output_dir=tmp_path / "bad_out", llm=bad_llm)

    assert suite.total_cases == 1
    assert suite.passed_cases == 0
    assert suite.failed_cases == 1
    assert suite.category_accuracy == 0.0
    assert suite.hallucinated_changes_count >= 1
    case_res = suite.cases[0]
    assert not case_res.passed
    assert any("wip" in h.lower() for h in case_res.hallucinated_changes)
    assert any("category 'added'" in f for f in case_res.failures)


def test_run_uc09_suite_full_five_cases_offline_and_report_exports(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    out_dir = tmp_path / "uc09_reports"

    suite = run_uc09_suite(output_dir=out_dir)

    assert suite.total_cases == 5
    assert suite.passed_cases == 5
    assert suite.failed_cases == 0
    assert suite.pass_rate == 1.0
    assert suite.schema_valid_rate == 1.0
    assert suite.valid_claim_refs_rate == 1.0
    assert suite.out_of_diff_files_count == 0
    assert suite.hallucinated_changes_count == 0
    assert suite.category_accuracy == 1.0
    assert suite.is_offline is True
    assert suite.offline_note is not None
    assert "Offline 5/5 verifies pipeline/collector/AST/validator/skill mechanics" in suite.offline_note
    assert "NOT evidence of live LLM generation quality" in suite.offline_note

    # Verify UC09-04 breaking changes and UC09-02 multi-commit testing status specifically
    by_id = {c.case_id: c for c in suite.cases}
    assert by_id["UC09-01"].actual_non_empty_categories == ["fixed"]
    assert by_id["UC09-02"].actual_testing_status == "tests_modified_not_executed"
    assert len(by_id["UC09-02"].in_range_commit_shas) == 3
    assert by_id["UC09-03"].actual_motivation_status == "inferred_from_diff"
    assert set(by_id["UC09-03"].actual_non_empty_categories) == {"added", "changed"}
    assert by_id["UC09-04"].actual_breaking is True
    assert set(by_id["UC09-04"].actual_non_empty_categories) == {"changed", "removed"}
    assert by_id["UC09-05"].actual_non_empty_categories == ["added"]

    json_file = out_dir / LATEST_JSON_FILENAME
    md_file = out_dir / LATEST_MD_FILENAME
    assert json_file.is_file()
    assert md_file.is_file()

    reloaded = UC09SuiteReport.model_validate_json(json_file.read_text(encoding="utf-8"))
    assert reloaded.suite_run_id == suite.suite_run_id
    assert len(reloaded.source_head_sha) == 40 or reloaded.source_head_sha == "unknown"

    md_text = md_file.read_text(encoding="utf-8")
    assert suite.suite_run_id in md_text
    assert "NOT evidence of live LLM generation quality" in md_text
    for c in suite.cases:
        assert c.case_id in md_text
        assert c.run_id in md_text


def test_runner_cli_uc09_flag_and_standalone_cli(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "fake")

    runner_out = tmp_path / "runner_cli"
    rc_runner = eval_runner.main(["--uc09", "-o", str(runner_out)])
    assert rc_runner == EXIT_OK
    assert (runner_out / LATEST_JSON_FILENAME).is_file()
    assert (runner_out / LATEST_MD_FILENAME).is_file()

    standalone_out = tmp_path / "standalone_cli"
    rc_standalone = uc09_main(["-o", str(standalone_out)])
    assert rc_standalone == EXIT_OK
    assert (standalone_out / LATEST_JSON_FILENAME).is_file()

    rc_bad = uc09_main(["--cases", str(tmp_path / "missing.jsonl"), "-o", str(tmp_path / "err")])
    assert rc_bad == EXIT_EVAL_CONFIG_ERROR
    assert EXIT_EVAL_FAILED == 1


def test_added_modules_require_direct_commit_evidence_and_no_duplicate_items():
    from agent_system.subagents.release_notes_agent.agent import _cite_added_modules
    from agent_system.subagents.release_notes_agent.contracts import (
        ChangedFileRecord, ChangelogEntry, ChangelogItem, CommitRecord, ReleaseEvidenceBundle,
    )

    sha = "a" * 40
    paths = ["pkg/core.py", "pkg/__init__.py", "tests/test_core.py", "pkg/old.py", "unlinked.py"]
    bundle = ReleaseEvidenceBundle(
        repo_path=".", requested_base_ref="base", requested_head_ref="head",
        resolved_base_sha="b"*40, effective_base_sha="b"*40, resolved_head_sha=sha,
        commits=[CommitRecord(sha=sha, short_sha=sha[:12], subject="Export helpers",
                              files_touched=paths[:-1])],
        changed_files=[ChangedFileRecord(path=p, status="modified" if p == paths[3] else "added",
                                         is_python=True, is_test=p.startswith("tests/"), lines_added=2)
                       for p in paths],
    )
    item = ChangelogItem(text="Introduced helper module", refs=[sha], files=[paths[0]])
    log = ChangelogEntry(added=[item])
    assert _cite_added_modules(log, bundle) == 1
    assert _cite_added_modules(log, bundle) == 0
    assert [entry.files for entry in log.added] == [[paths[0]], [paths[1]]]
    assert log.added[1].refs == [sha]
    assert not _cite_added_modules(ChangelogEntry(), bundle)
