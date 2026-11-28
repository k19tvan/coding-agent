"""Adversarial unit tests for UC-07 write confinement, audit isolation, and workspace invariance."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from agent_system.core.contracts import ApplyPatchInput, RunTestsInput
from agent_system.core.security.audit_logger import AuditLogError
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.test_generation_agent.contracts import (
    AssertionCheckResult,
    FunctionSymbolInfo,
    ModuleASTAnalysis,
    TestGenerationError,
    validate_request_id,
)
from agent_system.subagents.test_generation_agent.write_guard import (
    WorkspaceSnapshot,
    build_test_generation_registry,
    build_unified_add_diff,
    create_confined_audit_logger,
    make_scoped_test_apply_patch,
)


def _make_repo(tmp_path: Path) -> tuple[Workspace, ModuleASTAnalysis]:
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    target = repo / "src" / "pkg" / "calc.py"
    target_src = (
        "def add(a: int, b: int) -> int:\n"
        "    if a < 0:\n"
        "        return a + b\n"
        "    return a + b\n"
    )
    target.write_text(target_src, encoding="utf-8")
    (repo / "tests" / "test_existing.py").write_text(
        "from pkg.calc import add\n\ndef test_existing():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    (repo / "tests" / "conftest.py").write_text("import pytest\n", encoding="utf-8")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n[tool.pytest.ini_options]\npythonpath = ["src"]\n',
        encoding="utf-8",
    )
    ws = Workspace(repo)
    analysis = ModuleASTAnalysis(
        target_file="src/pkg/calc.py",
        import_module="pkg.calc",
        cov_target="pkg.calc",
        pythonpath_entries=["src"],
        generated_test_path="tests/test_calc_generated.py",
        source_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        total_lines=4,
        statement_lines=4,
        exports=["add"],
        public_functions=[
            FunctionSymbolInfo(
                name="add",
                qualname="add",
                lineno=1,
                end_lineno=4,
            )
        ],
    )
    return ws, analysis


def _modify_diff(rel_path: str, old_line: str, new_line: str) -> str:
    return (
        f"--- a/{rel_path}\n"
        f"+++ b/{rel_path}\n"
        f"@@ -1,1 +1,1 @@\n"
        f"-{old_line}\n"
        f"+{new_line}\n"
    )


def test_scoped_patch_blocks_source_existing_tests_conftest_pyproject_and_flags(
    tmp_path: Path,
) -> None:
    ws, analysis = _make_repo(tmp_path)
    scoped_patch = make_scoped_test_apply_patch(ws, analysis)

    blocked_cases = [
        _modify_diff("src/pkg/calc.py", "def add(a: int, b: int) -> int:", "def add(a, b):"),
        _modify_diff("tests/test_existing.py", "from pkg.calc import add", "from pkg.calc import add # x"),
        _modify_diff("tests/conftest.py", "import pytest", "import pytest  # hacked"),
        _modify_diff("pyproject.toml", '[project]', '[project] # hacked'),
        build_unified_add_diff("tests/other_generated.py", "def test_x():\n    assert 1 == 1\n"),
    ]
    for diff in blocked_cases:
        out = scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=diff))
        assert not out.success
        assert out.error

    valid_diff = build_unified_add_diff(
        "tests/test_calc_generated.py",
        "from pkg.calc import add\n\ndef test_add_pos():\n    assert add(2, 3) == 5\n",
    )
    flag_out = scoped_patch(
        ApplyPatchInput(
            repo_path=str(ws.root),
            diff=valid_diff,
            issue_says_test_is_wrong=True,
        )
    )
    assert not flag_out.success
    assert "issue_says_test_is_wrong" in (flag_out.error or "")

    # Delete and rename attempts are blocked.
    delete_diff = (
        "--- a/tests/test_calc_generated.py\n"
        "+++ /dev/null\n"
        "@@ -1,1 +0,0 @@\n"
        "-x\n"
    )
    assert not scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=delete_diff)).success

    rename_diff = (
        "--- a/tests/test_calc_generated.py\n"
        "+++ b/tests/test_calc_renamed.py\n"
        "@@ -1,1 +1,1 @@\n"
        "-x\n"
        "+y\n"
    )
    assert not scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=rename_diff)).success


def test_scoped_patch_blocks_traversal_and_preexisting_collision(tmp_path: Path) -> None:
    ws, analysis = _make_repo(tmp_path)
    scoped_patch = make_scoped_test_apply_patch(ws, analysis)

    traversal_diff = build_unified_add_diff(
        "../outside_test.py",
        "def test_escape():\n    assert True\n",
    )
    out_trav = scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=traversal_diff))
    assert not out_trav.success

    # Preexisting generated test collision must be rejected without touching the file.
    preexisting = ws.root / "tests" / "test_calc_generated.py"
    preexisting.write_text("# preexisting user test\n", encoding="utf-8")
    colliding_diff = build_unified_add_diff(
        "tests/test_calc_generated.py",
        "from pkg.calc import add\n\ndef test_add():\n    assert add(1, 1) == 2\n",
    )
    out_col = scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=colliding_diff))
    assert not out_col.success
    assert "preexisting" in (out_col.error or "").lower()
    assert preexisting.read_text(encoding="utf-8") == "# preexisting user test\n"


def test_scoped_patch_blocks_symlink_or_windows_junction_escape(tmp_path: Path) -> None:
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    target = repo / "src" / "pkg" / "calc.py"
    target.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    link_tests = repo / "tests"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_tests), str(outside_dir)],
            check=True,
            capture_output=True,
        )
    else:
        os.symlink(outside_dir, link_tests)

    ws = Workspace(repo)
    analysis = ModuleASTAnalysis(
        target_file="src/pkg/calc.py",
        import_module="pkg.calc",
        cov_target="pkg.calc",
        pythonpath_entries=["src"],
        generated_test_path="tests/test_calc_generated.py",
        source_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        total_lines=2,
        statement_lines=2,
        exports=["add"],
    )
    scoped_patch = make_scoped_test_apply_patch(ws, analysis)
    diff = build_unified_add_diff(
        "tests/test_calc_generated.py",
        "from pkg.calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
    )
    out = scoped_patch(ApplyPatchInput(repo_path=str(ws.root), diff=diff))
    assert not out.success
    assert not (outside_dir / "test_calc_generated.py").exists()


def test_scoped_patch_creates_and_retries_run_owned_test_file(tmp_path: Path) -> None:
    ws, analysis = _make_repo(tmp_path)
    scoped_patch = make_scoped_test_apply_patch(ws, analysis)

    first_content = (
        "from pkg.calc import add\n\n"
        "def test_add_positive():\n"
        "    assert add(2, 3) == 5\n"
    )
    out1 = scoped_patch(
        ApplyPatchInput(
            repo_path=str(ws.root),
            diff=build_unified_add_diff("tests/test_calc_generated.py", first_content),
        )
    )
    assert out1.success, out1.error
    gen_file = ws.root / "tests" / "test_calc_generated.py"
    assert gen_file.read_text(encoding="utf-8") == first_content

    # Retry update on the same run-owned file replaces content cleanly.
    second_content = (
        "from pkg.calc import add\n\n"
        "def test_add_positive():\n"
        "    assert add(2, 3) == 5\n\n"
        "def test_add_negative():\n"
        "    assert add(-1, 4) == 3\n"
    )
    out2 = scoped_patch(
        ApplyPatchInput(
            repo_path=str(ws.root),
            diff=build_unified_add_diff("tests/test_calc_generated.py", second_content),
        )
    )
    assert out2.success, out2.error
    assert gen_file.read_text(encoding="utf-8") == second_content

    # Invalid retry (assertion checker rejects trivial/tautological test) must preserve previous draft.
    bad_content = "def test_tautology():\n    assert 1 == 1\n"
    out3 = scoped_patch(
        ApplyPatchInput(
            repo_path=str(ws.root),
            diff=build_unified_add_diff("tests/test_calc_generated.py", bad_content),
        )
    )
    assert not out3.success
    assert gen_file.read_text(encoding="utf-8") == second_content


def test_request_id_and_confined_audit_logger_prevent_filesystem_escape(tmp_path: Path) -> None:
    for unsafe_id in ["../escape", "a/b", "a\\b", "C:evil", "CON", "run\nnewline", "x" * 129]:
        with pytest.raises(TestGenerationError):
            validate_request_id(unsafe_id)

    assert validate_request_id("valid-req_01.ok") == "valid-req_01.ok"

    audit_root = tmp_path / "audit-root"
    logger = create_confined_audit_logger(audit_root)
    assert logger.path.parent == audit_root.resolve()
    assert logger.path.name.startswith("audit-")
    assert logger.path.name.endswith(".jsonl")
    assert "escape" not in logger.path.name

    rec = logger.append(
        run_id="../escape",
        action_type="run_tests",
        payload={"repo_path": str(tmp_path)},
        user_decision="not_required",
        executed_status="succeeded",
    )
    assert rec["run_id"] == "../escape"
    assert len(logger.records()) == 1
    assert not (tmp_path / "escape.jsonl").exists()

    # Symlinked or junctioned audit_root must be refused.
    real_target = tmp_path / "real_target"
    real_target.mkdir()
    bad_root = tmp_path / "linked_audit"
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(bad_root), str(real_target)],
            check=True,
            capture_output=True,
        )
    else:
        os.symlink(real_target, bad_root)
    with pytest.raises(AuditLogError):
        create_confined_audit_logger(bad_root)


def test_workspace_snapshot_verifies_invariance_and_detects_mutations(tmp_path: Path) -> None:
    ws, analysis = _make_repo(tmp_path)
    # Ignored artifacts should not pollute the snapshot.
    (ws.root / ".pytest_cache").mkdir()
    (ws.root / ".pytest_cache" / "state").write_text("cached", encoding="utf-8")
    (ws.root / ".coverage.stale").write_text("stale", encoding="utf-8")

    snap = WorkspaceSnapshot.capture(ws.root)
    assert ".pytest_cache/state" not in snap.file_hashes
    assert ".coverage.stale" not in snap.file_hashes
    assert "src/pkg/calc.py" in snap.file_hashes

    gen = ws.root / "tests" / "test_calc_generated.py"
    gen.write_text("from pkg.calc import add\n\ndef test_a():\n    assert add(1, 2) == 3\n", encoding="utf-8")
    proof_ok = snap.verify_invariance(
        analysis.target_file,
        run_created_test_file=analysis.generated_test_path,
    )
    assert proof_ok.verified
    assert proof_ok.modified_preexisting_files == []
    assert proof_ok.deleted_preexisting_files == []
    assert proof_ok.unexpected_new_files == []
    assert proof_ok.run_created_test_file == "tests/test_calc_generated.py"

    # Mutating a preexisting file or creating an unexpected file breaks invariance.
    (ws.root / "extra.py").write_text("x = 1\n", encoding="utf-8")
    (ws.root / "src" / "pkg" / "calc.py").write_text("def add(a, b):\n    return 0\n", encoding="utf-8")
    proof_bad = snap.verify_invariance(
        analysis.target_file,
        run_created_test_file=analysis.generated_test_path,
    )
    assert not proof_bad.verified
    assert "src/pkg/calc.py" in proof_bad.modified_preexisting_files
    assert "extra.py" in proof_bad.unexpected_new_files


def test_build_test_generation_registry_allows_only_scoped_tools(tmp_path: Path) -> None:
    ws, analysis = _make_repo(tmp_path)
    audit = create_confined_audit_logger(tmp_path / "audit")
    reg = build_test_generation_registry(ws, analysis, audit_logger=audit, run_id="run-123")
    tool_names = {entry["name"] for entry in reg.list_tools()}
    assert tool_names == {"list_files", "read_file", "search_code", "apply_patch", "run_tests"}
    assert not reg.has_tool("run_command")
    assert not reg.has_tool("git_commit")
    assert not reg.has_tool("git_push")

    # Calling apply_patch with issue_says_test_is_wrong=True triggers HITL ApprovalRequired via policy.
    with pytest.raises(ApprovalRequired):
        reg.call(
            "apply_patch",
            ApplyPatchInput(
                repo_path=str(ws.root),
                diff=build_unified_add_diff("tests/test_calc_generated.py", "x = 1\n"),
                issue_says_test_is_wrong=True,
            ),
        )
    # Run tests works cleanly through the bound registry with src/ pythonpath from analysis.
    out = reg.call("run_tests", RunTestsInput(repo_path=str(ws.root), selector="tests/test_existing.py"))
    assert out.success and out.passed == 1
