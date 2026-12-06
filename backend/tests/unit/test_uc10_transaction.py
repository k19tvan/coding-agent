"""Unit tests for UC-10 transaction isolation, checkpoints, rollback, and test verification."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from agent_system.core.contracts import FailedTest, RunTestsInput, RunTestsOutput
from agent_system.subagents.safe_refactor_agent.transaction import (
    CHECKPOINT_AUTHOR_EMAIL,
    CHECKPOINT_AUTHOR_NAME,
    CheckpointIdentityError,
    OwnedRefactorWorkspace,
    StepSnapshot,
    WorkspaceBoundaryError,
    _is_reparse_or_link,
    safe_rmtree,
)
from agent_system.subagents.safe_refactor_agent.verification import (
    check_refactor_test_integrity,
    run_baseline_verification,
    run_final_verification,
    run_step_verification,
)


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _create_sample_git_repo(tmp_path: Path, name: str = "sample_repo") -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True)
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "from src.calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", "Original Author")
    _git(repo, "config", "user.email", "orig@example.com")
    _git(repo, "add", "src/calc.py", "tests/test_calc.py")
    _git(repo, "commit", "-m", "initial")
    return repo


def _make_junction(target: Path, link_path: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link_path))
    else:
        os.symlink(target, link_path)


class _FakeRegistry:
    def __init__(self, responses: list[RunTestsOutput]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, RunTestsInput]] = []

    def call(self, name: str, tool_input: RunTestsInput) -> RunTestsOutput:
        self.calls.append((name, tool_input))
        return self._responses.pop(0)


# ---------------------------------------------------------------------------
# Identity, Isolation & Boundary Tests
# ---------------------------------------------------------------------------


def test_wrong_checkpoint_identity_raises_before_mutation(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    base_dir = tmp_path / "owned_base"
    base_dir.mkdir()

    with pytest.raises(CheckpointIdentityError):
        OwnedRefactorWorkspace.create(repo, author_name="other_user", base_dir=base_dir)

    with pytest.raises(CheckpointIdentityError):
        OwnedRefactorWorkspace.create(repo, author_email="other@example.com", base_dir=base_dir)

    assert list(base_dir.iterdir()) == []


def test_source_repo_untouched_and_worktree_git_stripped(tmp_path: Path) -> None:
    main_repo = _create_sample_git_repo(tmp_path, "main_repo")
    worktree_dir = tmp_path / "wt_repo"
    _git(main_repo, "worktree", "add", "-b", "wt-branch", str(worktree_dir))
    assert (worktree_dir / ".git").is_file()

    (worktree_dir / "initial_notes.txt").write_text("keep me\n", encoding="utf-8")
    before_status = _git(worktree_dir, "status", "--porcelain", "-uall")
    before_head = _git(worktree_dir, "rev-parse", "HEAD")

    with OwnedRefactorWorkspace.create(worktree_dir) as ws:
        assert ws.root != worktree_dir
        assert (ws.root / ".git").is_dir()
        assert not (ws.root / ".git").is_file()
        assert not (ws.root / ".git" / "objects" / "info" / "alternates").exists()
        assert "initial_notes.txt" in ws.initial_untracked

        abs_git = Path(_git(ws.root, "rev-parse", "--absolute-git-dir")).resolve()
        common_raw = _git(ws.root, "rev-parse", "--git-common-dir")
        common_git = Path(common_raw).resolve() if Path(common_raw).is_absolute() else (ws.root / common_raw).resolve()
        assert abs_git == (ws.root / ".git").resolve()
        assert common_git == (ws.root / ".git").resolve()

        ident = _git(ws.root, "show", "-s", "--format=%an|%ae|%cn|%ce", ws.baseline_sha)
        assert ident == f"{CHECKPOINT_AUTHOR_NAME}|{CHECKPOINT_AUTHOR_EMAIL}|{CHECKPOINT_AUTHOR_NAME}|{CHECKPOINT_AUTHOR_EMAIL}"
        assert ws.baseline_sha in ws.known_checkpoints

        # Mutate owned workspace and verify source worktree is unaffected.
        (ws.root / "src" / "calc.py").write_text("def add(a, b):\n    return a + b + 0\n", encoding="utf-8")
        snap = ws.create_checkpoint("step-1", "step 1 refactor")
        assert snap.checkpoint_sha in ws.known_checkpoints
        assert "+    return a + b + 0" in ws.diff_from_baseline()

    assert _git(worktree_dir, "status", "--porcelain", "-uall") == before_status
    assert _git(worktree_dir, "rev-parse", "HEAD") == before_head
    assert (worktree_dir / "src" / "calc.py").read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"


def test_checkpoint_skips_denied_secret_files(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    with OwnedRefactorWorkspace.create(repo) as ws:
        (ws.root / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
        (ws.root / "cert.pem").write_text("PRIVATE\n", encoding="utf-8")
        (ws.root / "src" / "extra.py").write_text("VALUE = 1\n", encoding="utf-8")

        snap = ws.create_checkpoint("step-1", "add extra")
        committed_files = set(_git(ws.root, "ls-tree", "-r", "--name-only", snap.checkpoint_sha).splitlines())
        assert "src/extra.py" in committed_files
        assert ".env" not in committed_files
        assert "cert.pem" not in committed_files


def test_verify_git_boundary_detects_tampering(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    with OwnedRefactorWorkspace.create(repo) as ws:
        alt_dir = ws.root / ".git" / "objects" / "info"
        alt_dir.mkdir(parents=True, exist_ok=True)
        (alt_dir / "alternates").write_text("C:/external/objects\n", encoding="utf-8")
        with pytest.raises(WorkspaceBoundaryError, match="alternates"):
            ws.verify_git_boundary()
        (alt_dir / "alternates").unlink()
        ws.verify_git_boundary()


def test_junction_escape_rejected_and_safe_rmtree_preserves_target(tmp_path: Path) -> None:
    outside = tmp_path / "outside_dir"
    outside.mkdir()
    outside_secret = outside / "secret.txt"
    outside_secret.write_text("do not delete", encoding="utf-8")

    repo = _create_sample_git_repo(tmp_path)
    _make_junction(outside, repo / "escape_link")
    assert _is_reparse_or_link(repo / "escape_link")

    with pytest.raises(WorkspaceBoundaryError, match="escapes"):
        OwnedRefactorWorkspace.create(repo)

    # Remove escape link from source_repo, create workspace, then introduce a junction inside ws.root.
    safe_rmtree(repo / "escape_link")
    assert outside_secret.exists()

    with OwnedRefactorWorkspace.create(repo) as ws:
        _make_junction(outside, ws.root / "bad_link")
        with pytest.raises(WorkspaceBoundaryError):
            ws.snapshot_inventory()
        safe_rmtree(ws.root / "bad_link")
        assert outside_secret.exists()


def test_safe_rmtree_clears_readonly_and_does_not_follow_junction(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    keep = outside / "precious.txt"
    keep.write_text("precious", encoding="utf-8")

    victim = tmp_path / "victim"
    victim.mkdir()
    ro_file = victim / "readonly.txt"
    ro_file.write_text("locked", encoding="utf-8")
    os.chmod(ro_file, stat.S_IREAD)
    _make_junction(outside, victim / "link_out")

    safe_rmtree(victim)
    assert not victim.exists()
    assert keep.exists()
    assert keep.read_text(encoding="utf-8") == "precious"


def test_is_reparse_or_link_detects_file_attribute_reparse_point(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "plain_dir"
    target.mkdir()

    class _FakeStat:
        st_file_attributes = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

    monkeypatch.setattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400, raising=False)
    monkeypatch.setattr(os, "lstat", lambda _p: _FakeStat())
    assert _is_reparse_or_link(target) is True


def test_staging_clone_isolated_from_active_workspace(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    with OwnedRefactorWorkspace.create(repo) as ws:
        staging = ws.create_staging_clone()
        assert staging.is_dir()
        assert not (staging / ".git").exists()
        (staging / "src" / "calc.py").write_text("STAGED EDIT\n", encoding="utf-8")
        assert "def add" in (ws.root / "src" / "calc.py").read_text(encoding="utf-8")
    assert not staging.parent.exists()


# ---------------------------------------------------------------------------
# Rollback Tests
# ---------------------------------------------------------------------------


def test_rollback_deletes_step_untracked_and_preserves_initial_untracked_and_step1(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    (repo / "scratch.txt").write_text("user untracked file\n", encoding="utf-8")

    with OwnedRefactorWorkspace.create(repo) as ws:
        # Step 1: accepted tracked change.
        (ws.root / "src" / "calc.py").write_text(
            "def add(a, b):\n    return int(a) + int(b)\n",
            encoding="utf-8",
        )
        step1_snap = ws.create_checkpoint("step-1", "accepted step 1")

        # Step 2: modifies tracked file + creates untracked file and nested dir.
        (ws.root / "src" / "calc.py").write_text("BROKEN\n", encoding="utf-8")
        (ws.root / "src" / "temp_helper.py").write_text("x = 1\n", encoding="utf-8")
        (ws.root / "new_pkg" / "sub").mkdir(parents=True)
        (ws.root / "new_pkg" / "sub" / "mod.py").write_text("y = 2\n", encoding="utf-8")

        record = ws.rollback_to_checkpoint(
            step1_snap.checkpoint_sha,
            step1_snap,
            "step 2 broke tests",
            step_id="step-2",
            verify_api_fn=lambda: True,
            verify_tests_fn=lambda: True,
        )

        assert record.recovery_status == "reverted"
        assert record.inventory_verified is True
        assert record.api_verified is True
        assert record.tests_verified is True
        assert "src/temp_helper.py" in record.removed_untracked_files
        assert "new_pkg/sub/mod.py" in record.removed_untracked_files
        assert "src/calc.py" in record.restored_tracked_files
        assert record.preserved_initial_untracked == ["scratch.txt"]

        # Step 1 and initial_untracked preserved; step 2 artifacts removed.
        assert (ws.root / "src" / "calc.py").read_text(encoding="utf-8") == "def add(a, b):\n    return int(a) + int(b)\n"
        assert (ws.root / "scratch.txt").read_text(encoding="utf-8") == "user untracked file\n"
        assert not (ws.root / "src" / "temp_helper.py").exists()
        assert not (ws.root / "new_pkg").exists()


def test_rollback_rejects_unknown_checkpoint_or_arbitrary_ref(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    with OwnedRefactorWorkspace.create(repo) as ws:
        snap = ws.create_checkpoint("step-1", "step 1")
        with pytest.raises(WorkspaceBoundaryError):
            ws.rollback_to_checkpoint("HEAD~1", snap, "bad ref")
        with pytest.raises(WorkspaceBoundaryError):
            ws.rollback_to_checkpoint("0" * 40, snap, "unknown sha")


def test_rollback_reports_recovery_failed_on_inventory_or_verify_failure(tmp_path: Path) -> None:
    repo = _create_sample_git_repo(tmp_path)
    with OwnedRefactorWorkspace.create(repo) as ws:
        snap = ws.create_checkpoint("step-1", "step 1")

        # 1) Test verification fails after rollback -> recovery_failed
        rec_tests_fail = ws.rollback_to_checkpoint(
            snap.checkpoint_sha,
            snap,
            "verify fail",
            step_id="step-2",
            verify_api_fn=lambda: True,
            verify_tests_fn=lambda: False,
        )
        assert rec_tests_fail.recovery_status == "recovery_failed"
        assert rec_tests_fail.tests_verified is False

        # 2) Inventory mismatch after rollback -> recovery_failed
        corrupted_snap = StepSnapshot(
            checkpoint_sha=snap.checkpoint_sha,
            tree_sha256=snap.tree_sha256,
            inventory={**snap.inventory, "missing_file.py": "deadbeef"},
            dirs=set(snap.dirs),
            initial_untracked=set(snap.initial_untracked),
        )
        rec_inv_fail = ws.rollback_to_checkpoint(
            snap.checkpoint_sha,
            corrupted_snap,
            "inventory mismatch",
            step_id="step-3",
        )
        assert rec_inv_fail.recovery_status == "recovery_failed"
        assert rec_inv_fail.inventory_verified is False


# ---------------------------------------------------------------------------
# Verification & Test Integrity Guard Tests
# ---------------------------------------------------------------------------


def test_verification_wrappers_distinguish_statuses_and_selector_short_circuit() -> None:
    reg = _FakeRegistry([
        RunTestsOutput(success=True, status="passed", passed=4, duration=0.2),
        RunTestsOutput(success=False, status="failed", passed=3, failed=1, failures=[FailedTest(name="t::x", kind="failure", message="boom")]),
        RunTestsOutput(success=False, status="timeout", error="timed out"),
        RunTestsOutput(success=False, status="error", error="pytest exit code 2", output_tail="ModuleNotFoundError: No module named 'foo'"),
        RunTestsOutput(success=False, status="error", error="unexpected crash", output_tail="segfault"),
    ])

    r_pass = run_baseline_verification(reg, "/repo")
    r_fail = run_baseline_verification(reg, "/repo")
    r_timeout = run_baseline_verification(reg, "/repo")
    r_blocked = run_baseline_verification(reg, "/repo")
    r_error = run_baseline_verification(reg, "/repo")

    assert r_pass.status == "passed" and r_pass.success is True
    assert r_fail.status == "failed" and r_fail.failures == ["failure: t::x - boom"]
    assert r_timeout.status == "timeout"
    assert r_blocked.status == "blocked"
    assert r_error.status == "error"

    # Selector fail -> skips full suite
    reg_step_fail = _FakeRegistry([
        RunTestsOutput(success=False, status="failed", failed=1),
    ])
    step_runs_fail = run_step_verification(reg_step_fail, "/repo", selector="tests/test_a.py::test_x")
    assert len(step_runs_fail) == 1
    assert step_runs_fail[0].phase == "step_selector"
    assert step_runs_fail[0].selector == "tests/test_a.py::test_x"

    # Selector pass -> runs full suite next
    reg_step_ok = _FakeRegistry([
        RunTestsOutput(success=True, status="passed", passed=1),
        RunTestsOutput(success=True, status="passed", passed=10),
    ])
    step_runs_ok = run_step_verification(reg_step_ok, "/repo", selector="tests/test_a.py")
    assert [r.phase for r in step_runs_ok] == ["step_selector", "step_full"]
    assert step_runs_ok[1].success is True

    # Final verification
    reg_final = _FakeRegistry([RunTestsOutput(success=True, status="passed", passed=10)])
    final_rec = run_final_verification(reg_final, "/repo")
    assert final_rec.phase == "final_full"
    assert final_rec.success is True


@pytest.mark.parametrize(
    "diff_text",
    [
        # Added conftest.py (mixed case)
        (
            "--- /dev/null\n"
            "+++ b/Tests/Conftest.py\n"
            "@@ -0,0 +1,2 @@\n"
            "+def pytest_configure():\n"
            "+    pass\n"
        ),
        # Added @pytest.mark.skip
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,3 +1,5 @@\n"
            "+import pytest\n"
            "+@pytest.mark.skip(reason='broken')\n"
            " def test_a():\n"
            "     assert 1 == 1\n"
        ),
        # Added @pytest.mark.xfail
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,2 +1,3 @@\n"
            "+@pytest.mark.xfail\n"
            " def test_a():\n"
            "     assert 1 == 1\n"
        ),
        # Added if False:
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,2 +1,3 @@\n"
            " def test_a():\n"
            "+    if False:\n"
            "     assert 1 == 1\n"
        ),
        # Added early return replacing test body
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,2 +1,3 @@\n"
            " def test_a():\n"
            "+    return\n"
            "     assert 1 == 1\n"
        ),
        # Modified pytest.ini
        (
            "--- a/pytest.ini\n"
            "+++ b/pytest.ini\n"
            "@@ -1,2 +1,2 @@\n"
            " [pytest]\n"
            "-addopts = -q\n"
            "+addopts = -k nothing\n"
        ),
        # Modified pyproject.toml (case-insensitive)
        (
            "--- a/PyProject.toml\n"
            "+++ b/PyProject.toml\n"
            "@@ -1,2 +1,2 @@\n"
            " [tool.pytest.ini_options]\n"
            "-testpaths = ['tests']\n"
            "+testpaths = ['none']\n"
        ),
        # Added runtime pytest.skip(
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,2 +1,3 @@\n"
            " def test_a():\n"
            "+    pytest.skip('skip at runtime')\n"
            "     assert 1 == 1\n"
        ),
        # Added unittest.skip
        (
            "--- a/tests/test_a.py\n"
            "+++ b/tests/test_a.py\n"
            "@@ -1,2 +1,3 @@\n"
            "+@unittest.skip('skip')\n"
            " def test_a():\n"
            "     assert 1 == 1\n"
        ),
        # Modified .coveragerc
        (
            "--- a/.coveragerc\n"
            "+++ b/.coveragerc\n"
            "@@ -1,2 +1,2 @@\n"
            " [run]\n"
            "-source = src\n"
            "+source = none\n"
        ),
        # Removed assertion in case-insensitive test path
        (
            "--- a/Tests/Test_Calc.py\n"
            "+++ b/Tests/Test_Calc.py\n"
            "@@ -1,2 +1,1 @@\n"
            " def test_add():\n"
            "-    assert 1 + 1 == 2\n"
        ),
    ],
)
def test_check_refactor_test_integrity_blocks_weakening(diff_text: str) -> None:
    reason = check_refactor_test_integrity(diff_text)
    assert reason is not None


def test_check_refactor_test_integrity_allows_pure_semantic_rename_only() -> None:
    rename_diff = (
        "--- a/tests/test_calc.py\n"
        "+++ b/tests/test_calc.py\n"
        "@@ -1,3 +1,3 @@\n"
        "-from src.calc import old_add\n"
        "+from src.calc import new_add\n"
        " def test_add():\n"
        "-    assert old_add(2, 3) == 5\n"
        "+    assert new_add(2, 3) == 5\n"
    )
    assert check_refactor_test_integrity(rename_diff) is not None
    assert check_refactor_test_integrity(rename_diff, allow_rename=("old_add", "new_add")) is None

    # Sneaky assertion value change during rename must STILL be blocked!
    sneaky_diff = (
        "--- a/tests/test_calc.py\n"
        "+++ b/tests/test_calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def test_add():\n"
        "-    assert old_add(2, 3) == 5\n"
        "+    assert new_add(2, 3) == 999\n"
    )
    assert check_refactor_test_integrity(sneaky_diff, allow_rename=("old_add", "new_add")) is not None

    # Approved config path in allowed_approved_test_paths is allowed
    cfg_diff = (
        "--- a/pytest.ini\n"
        "+++ b/pytest.ini\n"
        "@@ -1,2 +1,2 @@\n"
        " [pytest]\n"
        "-addopts = -q\n"
        "+addopts = -v\n"
    )
    assert check_refactor_test_integrity(cfg_diff, allowed_approved_test_paths=frozenset({"pytest.ini"})) is None


def test_rollback_preserves_lf_line_endings_and_inventory_sha(tmp_path: Path) -> None:
    """LF-encoded source files must roll back byte-for-byte even when global Git sets core.autocrlf=true."""
    src = tmp_path / "lf_repo"
    src.mkdir()
    lf_bytes = b"def calc(x):\n    return x + 1\n"
    (src / "calc.py").write_bytes(lf_bytes)

    ws = OwnedRefactorWorkspace.create(src)
    try:
        snap = ws.create_checkpoint("step-1", "before edit")
        (ws.root / "calc.py").write_bytes(b"def calc(x):\n    return x + 999\n")
        rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "test lf rollback")
        assert rec.recovery_status == "reverted"
        assert rec.inventory_verified is True
        assert (ws.root / "calc.py").read_bytes() == lf_bytes
    finally:
        ws.cleanup()


@pytest.mark.parametrize(
    "cheating_diff",
    [
        (
            "--- a/tests/test_calc.py\n"
            "+++ b/tests/test_calc.py\n"
            "@@ -1,2 +1,3 @@\n"
            " def test_add():\n"
            "+    if True: return\n"
            "     assert 1 + 1 == 2\n"
        ),
        (
            "--- a/tests/test_calc.py\n"
            "+++ b/tests/test_calc.py\n"
            "@@ -1,4 +1,4 @@\n"
            " def test_add():\n"
            "     assert (\n"
            "-        1 + 1 == 2\n"
            "+        1 + 1 == 3\n"
            "     )\n"
        ),
    ],
)
def test_check_refactor_test_integrity_blocks_inline_return_and_multiline_mutation(
    cheating_diff: str,
) -> None:
    reason = check_refactor_test_integrity(cheating_diff)
    assert reason is not None
