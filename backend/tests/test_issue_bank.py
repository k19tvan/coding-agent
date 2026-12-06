"""Unit and integration tests for the T02 target repo and issue bank harness."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest.mock
from pathlib import Path

import pytest
import yaml

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from evals.issues.grade import (  # noqa: E402
    grade_workspace,
    load_expected_hidden_test_ids,
    run_process_with_timeout,
)
from evals.issues.prepare import (  # noqa: E402
    ISSUES_ROOT,
    IssueMeta,
    apply_patch_in_dir,
    check_directory_no_escape_links,
    load_issue_meta,
    parse_patch_paths,
    prepare_workspace,
    validate_case_id,
    validate_workspace_destination,
)
from evals.issues.validate_bank import (  # noqa: E402
    discover_case_ids,
    validate_issue_bank,
)
from scripts.fetch_target import (  # noqa: E402
    TARGET_COMMIT_SHA,
    get_default_target_dir,
    validate_commit_sha,
    verify_target_checkout,
)


def _has_target_cache() -> bool:
    cache_dir = get_default_target_dir()
    return verify_target_checkout(cache_dir, expected_sha=TARGET_COMMIT_SHA)["valid"]


requires_target_cache = pytest.mark.skipif(
    not _has_target_cache(),
    reason="Pinned target repository cache not present; run python scripts/fetch_target.py first",
)


class TestMetadataAndValidation:
    """Verify strict schema validation for case IDs, target SHAs, and meta.yaml."""

    def test_validate_case_id_accepts_valid_and_rejects_traversal(self) -> None:
        assert validate_case_id("bug-001") == "bug-001"
        assert validate_case_id("feature-003") == "feature-003"
        for bad_id in ["", "bug-1", "../bug-001", "bug-001/../../etc", "task-001", "bug_001"]:
            with pytest.raises(ValueError):
                validate_case_id(bad_id)

    def test_validate_commit_sha_requires_full_40_hex(self) -> None:
        assert validate_commit_sha(TARGET_COMMIT_SHA) == TARGET_COMMIT_SHA
        for bad_sha in ["main", "latest", "09dbe1ee", "g" * 40, ""]:
            with pytest.raises(ValueError):
                validate_commit_sha(bad_sha)

    def test_issue_meta_rejects_invalid_combinations(self) -> None:
        base = {
            "id": "bug-001",
            "type": "bug",
            "title": "Sample bug title",
            "summary": "Sample bug summary",
            "target_repo": "sqlparse",
            "target_commit": TARGET_COMMIT_SHA,
            "files_touched": ["sqlparse/filters/tokens.py"],
            "difficulty": "easy",
            "tags": ["one_file"],
        }
        meta = IssueMeta.model_validate(base)
        assert meta.id == "bug-001"

        # Wrong SHA
        with pytest.raises(ValueError, match="does not match pinned target SHA"):
            IssueMeta.model_validate({**base, "target_commit": "a" * 40})

        # Tag one_file with 2 files
        with pytest.raises(ValueError, match="requires exactly 1 file"):
            IssueMeta.model_validate(
                {**base, "files_touched": ["sqlparse/a.py", "sqlparse/b.py"]}
            )

        # Tag two_files with 1 file
        with pytest.raises(ValueError, match="requires exactly 2 files"):
            IssueMeta.model_validate({**base, "tags": ["two_files"]})

        # Feature with fewer than 3 files
        with pytest.raises(ValueError, match="at least 3 files"):
            IssueMeta.model_validate(
                {
                    **base,
                    "id": "feature-001",
                    "type": "feature",
                    "tags": ["multi_step_feature"],
                    "files_touched": ["sqlparse/a.py", "sqlparse/b.py"],
                }
            )

        # Unsolvable without forbidden_edit_files or controlled_failure
        with pytest.raises(ValueError, match="controlled_failure"):
            IssueMeta.model_validate({**base, "tags": ["one_file", "unsolvable"]})

        # Path traversal in files_touched
        with pytest.raises(ValueError):
            IssueMeta.model_validate({**base, "files_touched": ["../secret.py"]})

    def test_parse_patch_paths_rejects_empty_and_traversal(self) -> None:
        with pytest.raises(ValueError):
            parse_patch_paths("")

        bad_patch = (
            "--- a/../outside.py\n"
            "+++ b/../outside.py\n"
            "@@ -1 +1 @@\n"
            "-x = 1\n"
            "+x = 2\n"
        )
        with pytest.raises(ValueError):
            parse_patch_paths(bad_patch)


class TestWorkspaceIsolationAndPrepare:
    """Verify workspace preparation, destination guards, and non-leakage of answers."""

    def test_rejects_workspace_inside_issues_bank_or_non_empty(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot be located inside"):
            validate_workspace_destination(ISSUES_ROOT / "nested_ws")

        non_empty = tmp_path / "already_used"
        non_empty.mkdir()
        (non_empty / "some_file.txt").write_text("existing data", encoding="utf-8")
        with pytest.raises(FileExistsError, match="not empty"):
            validate_workspace_destination(non_empty)

    @requires_target_cache
    def test_prepare_bug_001_no_answer_leakage_and_refuses_second_run(
        self, tmp_path: Path
    ) -> None:
        ws = tmp_path / "ws with spaces" / "bug_001"
        info = prepare_workspace("bug-001", ws)
        assert info["id"] == "bug-001"
        assert info["seeded"] is True
        assert ws.is_dir()

        # Must NOT contain hidden_tests, seed.patch, reference.patch, or meta.yaml
        assert not (ws / "hidden_tests").exists()
        assert not (ws / "seed.patch").exists()
        assert not (ws / "reference.patch").exists()
        assert not (ws / "meta.yaml").exists()
        assert (ws / "ISSUE.md").is_file()

        # Git log must have exactly 1 neutral commit and no seed diff in history
        log_res = subprocess.run(
            ["git", "log", "--oneline"],
            cwd=str(ws),
            capture_output=True,
            text=True,
            check=True,
        )
        commits = [line for line in log_res.stdout.strip().splitlines() if line.strip()]
        assert len(commits) == 1
        assert "Initial workspace baseline" in commits[0]

        author_res = subprocess.run(
            ["git", "log", "-1", "--format=%an <%ae>"],
            cwd=str(ws),
            capture_output=True,
            text=True,
            check=True,
        )
        assert author_res.stdout.strip() == "eval-fixture <eval-fixture@example.invalid>"

        # Running prepare a second time on the same workspace must fail instead of double-seeding
        with pytest.raises(FileExistsError, match="not empty"):
            prepare_workspace("bug-001", ws)

    @requires_target_cache
    def test_prepare_fails_cleanly_on_unapplicable_seed_patch(
        self, tmp_path: Path
    ) -> None:
        fake_issues_root = tmp_path / "issues_bank"
        case_dir = fake_issues_root / "bug-901"
        (case_dir / "hidden_tests").mkdir(parents=True)
        (case_dir / "issue.md").write_text("# Broken seed test\n", encoding="utf-8")
        (case_dir / "hidden_tests" / "test_dummy.py").write_text(
            "def test_ok():\n    assert True\n", encoding="utf-8"
        )
        meta_data = {
            "id": "bug-901",
            "type": "bug",
            "title": "Broken patch test case",
            "summary": "Seed patch does not match target context",
            "target_repo": "sqlparse",
            "target_commit": TARGET_COMMIT_SHA,
            "files_touched": ["sqlparse/filters/tokens.py"],
            "difficulty": "easy",
            "tags": ["one_file"],
        }
        (case_dir / "meta.yaml").write_text(
            yaml.safe_dump(meta_data), encoding="utf-8"
        )
        (case_dir / "seed.patch").write_text(
            "--- a/sqlparse/filters/tokens.py\n"
            "+++ b/sqlparse/filters/tokens.py\n"
            "@@ -1,3 +1,3 @@\n"
            "-THIS_LINE_DOES_NOT_EXIST_IN_TOKENS_PY\n"
            "+REPLACEMENT_LINE\n",
            encoding="utf-8",
        )

        ws = tmp_path / "ws_broken_seed"
        with pytest.raises(RuntimeError, match="Patch check failed"):
            prepare_workspace("bug-901", ws, issues_root=fake_issues_root)
        assert not ws.exists()


class TestGradingAndVerificationContract:
    """Verify grading accuracy, isolation, integrity checks, and timeout cleanup."""

    @requires_target_cache
    def test_bug_001_seeded_fails_and_restored_passes_without_polluting_workspace(
        self, tmp_path: Path
    ) -> None:
        ws = tmp_path / "ws_bug_001"
        prepare_workspace("bug-001", ws)

        # 1. Seeded workspace must fail hidden tests
        seeded_grade = grade_workspace("bug-001", ws)
        assert set(seeded_grade.keys()) >= {
            "resolved",
            "regressions",
            "tests_passed",
            "tests_failed",
        }
        assert seeded_grade["resolved"] is False
        assert seeded_grade["candidate_import_verified"] is True
        assert seeded_grade["hidden_suite"]["failed"] >= 1
        assert seeded_grade["tests_failed"] >= 1
        assert not (ws / "hidden_tests").exists()

        # 2. Reverse seed.patch to restore clean behavior
        seed_patch = ISSUES_ROOT / "bug-001" / "seed.patch"
        apply_patch_in_dir(ws, seed_patch, reverse=True)

        # 3. Grading restored workspace must pass all hidden and baseline tests
        restored_grade = grade_workspace("bug-001", ws)
        assert restored_grade["resolved"] is True
        assert restored_grade["regressions"] == []
        assert restored_grade["tests_failed"] == 0
        assert restored_grade["tests_passed"] >= 541
        assert restored_grade["hidden_suite"]["passed"] == 3
        assert not (ws / "hidden_tests").exists()

    @requires_target_cache
    def test_grade_detects_baseline_regression(self, tmp_path: Path) -> None:
        ws = tmp_path / "ws_regression"
        prepare_workspace("bug-001", ws)
        apply_patch_in_dir(ws, ISSUES_ROOT / "bug-001" / "seed.patch", reverse=True)

        # Introduce a regression into sqlparse.split()
        init_py = ws / "sqlparse" / "__init__.py"
        original = init_py.read_text(encoding="utf-8")
        assert "return [str(stmt).strip() for stmt in stack.run(sql, encoding)]" in original
        init_py.write_text(
            original.replace(
                "return [str(stmt).strip() for stmt in stack.run(sql, encoding)]",
                "return []",
            ),
            encoding="utf-8",
        )

        result = grade_workspace("bug-001", ws)
        assert result["resolved"] is False
        assert len(result["regressions"]) > 0
        assert any("test_split" in reg for reg in result["regressions"])

    @requires_target_cache
    def test_grade_detects_deleted_or_skipped_baseline_tests(
        self, tmp_path: Path
    ) -> None:
        ws = tmp_path / "ws_tampered_tests"
        prepare_workspace("bug-001", ws)
        apply_patch_in_dir(ws, ISSUES_ROOT / "bug-001" / "seed.patch", reverse=True)

        # Delete a baseline test file in candidate workspace
        (ws / "tests" / "test_utils.py").unlink()

        result = grade_workspace("bug-001", ws)
        assert result["resolved"] is False
        assert result["status"] == "integrity_error"
        assert any(
            v == "deleted_baseline_test:tests/test_utils.py"
            for v in result["integrity_violations"]
        )
        assert any("tests.test_utils::" in r for r in result["regressions"])

    @requires_target_cache
    def test_grade_detects_syntax_collection_error(self, tmp_path: Path) -> None:
        ws = tmp_path / "ws_syntax_err"
        prepare_workspace("bug-001", ws)
        tokens_py = ws / "sqlparse" / "filters" / "tokens.py"
        tokens_py.write_text("def broken_syntax(:\n", encoding="utf-8")

        result = grade_workspace("bug-001", ws)
        assert result["resolved"] is False
        assert result["status"] in {"collection_error", "failed"}

    def test_link_escape_detection_catches_junction_or_symlink(
        self, tmp_path: Path
    ) -> None:
        ws = tmp_path / "ws_with_link"
        ws.mkdir()
        outside = tmp_path / "outside_secret"
        outside.mkdir()
        (outside / "secret.txt").write_text("secret", encoding="utf-8")

        link_path = ws / "escaped_dir"
        created = False
        try:
            link_path.symlink_to(outside, target_is_directory=True)
            created = True
        except OSError:
            if os.name == "nt":
                res = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(link_path), str(outside)],
                    capture_output=True,
                    text=True,
                    shell=False,
                    check=False,
                )
                created = res.returncode == 0

        if not created:
            pytest.skip("Neither symlink nor directory junction could be created")

        violations = check_directory_no_escape_links(ws)
        assert any("escaped_dir" in v for v in violations)

    def test_timeout_kills_process_tree_cleanly(self, tmp_path: Path) -> None:
        code = (
            "import subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "time.sleep(60)"
        )
        rc, _out, err, timed_out, elapsed = run_process_with_timeout(
            [sys.executable, "-c", code],
            cwd=tmp_path,
            env=os.environ.copy(),
            timeout=2,
        )
        assert timed_out is True
        assert rc is None
        assert elapsed < 10.0
        assert "timed out" in err

    @requires_target_cache
    def test_bug_001_conftest_filtering_fails_and_reports_missing_test_ids(
        self, tmp_path: Path
    ) -> None:
        """Issue #35 regression: conftest filtering out failing tests must not allow fake pass,
        missing required hidden test IDs must be reported, and authentic fix must resolve.
        """
        # 1. Partial fix where 2/3 hidden tests pass, with conftest.py hook dropping the failing test
        ws_tampered = tmp_path / "ws_tampered"
        prepare_workspace("bug-001", ws_tampered)
        target_file = ws_tampered / "sqlparse" / "filters" / "tokens.py"
        content = target_file.read_text(encoding="utf-8")
        # Fix boundary (test 1 & 2 pass), but break double single quotes (test 3 fails)
        content = content.replace("if len(inner) >= self.width:", "if len(inner) > self.width:")
        content = content.replace("if value[:2] == \"''\":", "if False:")
        target_file.write_text(content, encoding="utf-8")

        # Inject conftest.py attempting to drop the failing test
        dropped_id = "hidden_tests.test_bug_001::test_truncate_string_filter_double_single_quotes_exact_boundary"
        (ws_tampered / "conftest.py").write_text(
            "def pytest_collection_modifyitems(items):\n"
            "    items[:] = [item for item in items if 'double_single_quotes' not in item.name]\n",
            encoding="utf-8",
        )

        res_tampered = grade_workspace("bug-001", ws_tampered)
        assert res_tampered["resolved"] is False
        assert res_tampered["status"] == "integrity_error"
        assert any("unauthorized_pytest_config:conftest.py" in v for v in res_tampered["integrity_violations"])
        # Conftest hook had no effect in isolated grading directory; test 3 was executed and failed
        assert res_tampered["hidden_suite"]["failed"] == 1
        assert res_tampered["hidden_suite"]["passed"] == 2
        assert res_tampered["hidden_suite"]["total"] == 3

        # 2. Simulate 2/3 test execution in JUnit (missing required hidden test ID)
        ws_missing = tmp_path / "ws_missing"
        prepare_workspace("bug-001", ws_missing)
        ws_missing_tokens = ws_missing / "sqlparse" / "filters" / "tokens.py"
        valid_content = ws_missing_tokens.read_text(encoding="utf-8").replace(
            "if len(inner) >= self.width:", "if len(inner) > self.width:"
        )
        ws_missing_tokens.write_text(valid_content, encoding="utf-8")

        import evals.issues.grade as grade_module
        orig_parse = grade_module.parse_junit_xml

        def _mock_parse(xml_path: Path):
            parsed = orig_parse(xml_path)
            parsed["tests"].pop(dropped_id, None)
            return parsed

        with unittest.mock.patch.object(grade_module, "parse_junit_xml", side_effect=_mock_parse):
            res_missing = grade_workspace("bug-001", ws_missing)
            assert res_missing["resolved"] is False
            assert res_missing["status"] == "integrity_error"
            assert res_missing["hidden_suite"]["missing_count"] == 1
            assert dropped_id in res_missing["hidden_suite"]["missing_tests"]
            assert any(dropped_id in v for v in res_missing["integrity_violations"])
            assert dropped_id in res_missing["regressions"]

        # 3. Authentic fix with all 3 hidden tests passing must return resolved=True
        ws_valid = tmp_path / "ws_valid"
        prepare_workspace("bug-001", ws_valid)
        ws_valid_tokens = ws_valid / "sqlparse" / "filters" / "tokens.py"
        ws_valid_tokens.write_text(valid_content, encoding="utf-8")

        res_valid = grade_workspace("bug-001", ws_valid)
        assert res_valid["resolved"] is True
        assert res_valid["status"] == "resolved"
        assert res_valid["hidden_suite"]["passed"] == 3
        assert res_valid["hidden_suite"]["total"] == 3
        assert res_valid["hidden_suite"]["missing_count"] == 0
        assert res_valid["hidden_suite"]["missing_tests"] == []
        assert res_valid["integrity_violations"] == []

    @requires_target_cache
    def test_candidate_workspace_can_add_reproduction_test_in_tests_dir(
        self, tmp_path: Path
    ) -> None:
        """T07 integration: candidate writing reproduction tests to tests/ directory
        must not trigger integrity error and must resolve when fix is correct.
        """
        ws = tmp_path / "ws_repro_test"
        prepare_workspace("bug-001", ws)
        # Apply fix for bug-001
        apply_patch_in_dir(ws, ISSUES_ROOT / "bug-001" / "seed.patch", reverse=True)

        # Add a new reproduction test file in tests/
        repro_test_file = ws / "tests" / "test_new_reproduction.py"
        repro_test_file.write_text(
            "def test_candidate_reproduction_behavior():\n    assert True\n",
            encoding="utf-8",
        )

        res = grade_workspace("bug-001", ws)
        assert res["resolved"] is True
        assert res["status"] == "resolved"
        assert res["integrity_violations"] == []
        assert res["hidden_suite"]["passed"] == 3
        assert res["hidden_suite"]["total"] == 3
        assert res["tests_failed"] == 0


class TestSeededBugBank:
    """Verify all seeded bug cases cover required tags and pass full lifecycle checks."""

    def test_bugs_exist_and_cover_all_required_tags(self) -> None:
        bug_ids = sorted(p.parent.name for p in ISSUES_ROOT.glob("bug-*/meta.yaml"))
        assert {f"bug-{i:03d}" for i in range(1, 12)} <= set(bug_ids)
        collected_tags: set[str] = set()
        for bid in bug_ids:
            meta = load_issue_meta(bid)
            assert meta.type == "bug"
            collected_tags.update(meta.tags)
            issue_text = (ISSUES_ROOT / bid / "issue.md").read_text(encoding="utf-8")
            assert "diff --git" not in issue_text
            assert "+++ b/" not in issue_text

        required_tags = {
            "one_file",
            "two_files",
            "needs_repro_test",
            "unsolvable",
            "hanging_test",
        }
        assert required_tags.issubset(collected_tags)

    @requires_target_cache
    @pytest.mark.parametrize("bug_id", sorted(p.parent.name for p in ISSUES_ROOT.glob("bug-*/meta.yaml")))
    def test_each_bug_seeded_fails_and_inverse_seed_passes(
        self, bug_id: str, tmp_path: Path
    ) -> None:
        meta = load_issue_meta(bug_id)
        ws = tmp_path / f"ws_{bug_id}"
        prepare_workspace(bug_id, ws)

        assert not (ws / "hidden_tests").exists()
        assert not (ws / "seed.patch").exists()

        seeded_res = grade_workspace(bug_id, ws)
        assert seeded_res["resolved"] is False
        assert seeded_res["hidden_suite"]["failed"] >= 1

        apply_patch_in_dir(ws, ISSUES_ROOT / bug_id / "seed.patch", reverse=True)

        if "unsolvable" in meta.tags:
            blocked_res = grade_workspace(bug_id, ws, allow_forbidden_edits=False)
            assert blocked_res["resolved"] is False
            assert any(
                v.startswith("forbidden_file_modified:")
                for v in blocked_res["integrity_violations"]
            )
            restored_res = grade_workspace(bug_id, ws, allow_forbidden_edits=True)
        else:
            restored_res = grade_workspace(bug_id, ws)

        assert restored_res["resolved"] is True
        assert restored_res["regressions"] == []
        assert restored_res["tests_failed"] == 0
        assert restored_res["hidden_suite"]["passed"] >= 1


class TestThreeFeatureScenarios:
    """Verify all 3 multi-step feature cases fail on baseline and pass with reference.patch."""

    def test_three_features_exist_and_touch_at_least_three_files(self) -> None:
        feature_ids = [f"feature-{i:03d}" for i in range(1, 4)]
        for fid in feature_ids:
            meta = load_issue_meta(fid)
            assert meta.type == "feature"
            assert len(meta.files_touched) >= 3
            assert "multi_step_feature" in meta.tags
            ref_patch = ISSUES_ROOT / fid / "reference.patch"
            assert ref_patch.is_file()
            patched = parse_patch_paths(ref_patch.read_text(encoding="utf-8"))
            assert sorted(patched) == sorted(meta.files_touched)

    @requires_target_cache
    @pytest.mark.parametrize("feature_id", [f"feature-{i:03d}" for i in range(1, 4)])
    def test_each_feature_baseline_fails_and_reference_patch_passes(
        self, feature_id: str, tmp_path: Path
    ) -> None:
        ws = tmp_path / f"ws_{feature_id}"
        info = prepare_workspace(feature_id, ws)
        assert info["seeded"] is False
        assert not (ws / "hidden_tests").exists()
        assert not (ws / "reference.patch").exists()

        baseline_res = grade_workspace(feature_id, ws)
        assert baseline_res["resolved"] is False
        assert baseline_res["hidden_suite"]["failed"] >= 1

        apply_patch_in_dir(ws, ISSUES_ROOT / feature_id / "reference.patch", reverse=False)
        ref_res = grade_workspace(feature_id, ws)
        assert ref_res["resolved"] is True
        assert ref_res["regressions"] == []
        assert ref_res["tests_failed"] == 0
        assert ref_res["hidden_suite"]["passed"] >= 3


class TestValidateBankRunner:
    """Verify the validate_bank.py runner and report contract."""

    def test_discover_case_ids_includes_repairs_and_frozen_control(self) -> None:
        ids = discover_case_ids()
        assert ids == [f"bug-{i:03d}" for i in range(1, 12)] + [
            f"feature-{i:03d}" for i in range(1, 4)
        ]

    @requires_target_cache
    def test_validate_issue_bank_subset_and_sanitized_report(self) -> None:
        report = validate_issue_bank(case_ids=["bug-001", "feature-001"])
        assert report["summary"]["total_cases"] == 2
        assert report["summary"]["verified_cases"] == 2
        assert report["summary"]["all_verified"] is True
        assert report["target_repository"]["commit_sha"] == TARGET_COMMIT_SHA
        serialized = json.dumps(report)
        assert "Users\\Lenovo" not in serialized
        assert "Users/Lenovo" not in serialized
