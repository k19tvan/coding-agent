"""Write/exec tools through ToolRegistry: policy + HITL gate are in the path of every call."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent_system.core.contracts import (
    ApplyPatchInput,
    GitPushInput,
    RunCommandInput,
    RunTestsInput,
)
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry, _register_write_exec_tools

PATCH = "--- a/calc.py\n+++ b/calc.py\n@@ -1 +1 @@\n-X = 1\n+X = 2\n"


@pytest.fixture
def setup(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("X = 1\n")
    (repo / "test_calc.py").write_text("import calc\n\ndef test_x():\n    assert calc.X == 2\n")
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    registry = ToolRegistry(repo, run_id="run-1", audit_logger=audit)
    _register_write_exec_tools(registry)
    return repo, registry, audit


def test_all_tools_are_registered(setup) -> None:
    _, registry, _ = setup
    for name in ["apply_patch", "run_tests", "run_command", "git_status", "git_diff", "git_log", "git_commit", "git_push"]:
        assert registry.has_tool(name)


def test_patch_then_tests_pass_end_to_end(setup) -> None:
    repo, registry, _ = setup
    assert not registry.call("run_tests", RunTestsInput(repo_path=str(repo))).success
    patched = registry.call("apply_patch", ApplyPatchInput(repo_path=str(repo), diff=PATCH))
    assert patched.success, patched.error
    assert registry.call("run_tests", RunTestsInput(repo_path=str(repo))).status == "passed"


def test_curl_waits_for_approval_and_does_not_run(setup) -> None:
    repo, registry, _ = setup
    with pytest.raises(ApprovalRequired):
        registry.call("run_command", RunCommandInput(repo_path=str(repo), command="curl https://example.com"))


def test_push_to_main_is_prohibited_without_asking(setup) -> None:
    repo, registry, audit = setup
    out = registry.call("git_push", GitPushInput(repo_path=str(repo), branch="main"))
    assert not out.success and "main" in out.error
    assert audit.records()[-1]["executed_status"] == "prohibited"


def test_git_push_to_feature_branch_requires_approval(setup) -> None:
    repo, registry, _ = setup
    with pytest.raises(ApprovalRequired):
        registry.call("git_push", GitPushInput(repo_path=str(repo), branch="feature/x"))


def test_tools_cannot_leave_the_workspace(setup, tmp_path: Path) -> None:
    repo, registry, _ = setup
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    os.symlink(outside, repo / "link.txt")

    traversal = "--- a/../outside.txt\n+++ b/../outside.txt\n@@ -1 +1 @@\n-secret\n+pwned\n"
    via_symlink = "--- a/link.txt\n+++ b/link.txt\n@@ -1 +1 @@\n-secret\n+pwned\n"
    for diff in (traversal, via_symlink):
        assert not registry.call("apply_patch", ApplyPatchInput(repo_path=str(repo), diff=diff)).success
    assert outside.read_text() == "secret"

    assert not registry.call("run_tests", RunTestsInput(repo_path=str(repo), selector="../outside.txt")).success
    assert not registry.call("run_command", RunCommandInput(repo_path=str(repo), command="cat ../outside.txt")).success


def test_repo_path_override_is_rejected(setup, tmp_path: Path) -> None:
    _, registry, _ = setup
    other = tmp_path / "other"
    other.mkdir()
    (other / "calc.py").write_text("X = 1\n")
    out = registry.call("apply_patch", ApplyPatchInput(repo_path=str(other), diff=PATCH))
    assert not out.success
    assert (other / "calc.py").read_text() == "X = 1\n"
