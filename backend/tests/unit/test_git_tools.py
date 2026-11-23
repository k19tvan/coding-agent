"""Tests for git_* tools."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agent_system.core.contracts import GitCommitInput, GitPushInput, GitReadInput
from agent_system.subagents.issue_agent.tools.git_tools import (
    git_commit,
    git_diff,
    git_log,
    git_push,
    git_status,
)


def sh(cwd: Path, *args: str) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    sh(tmp_path, "git", "init", "-q", "-b", "main")
    sh(tmp_path, "git", "config", "user.email", "t@example.com")
    sh(tmp_path, "git", "config", "user.name", "T")
    (tmp_path / "a.py").write_text("x = 1\n")
    sh(tmp_path, "git", "add", "a.py")
    sh(tmp_path, "git", "commit", "-q", "-m", "init")
    return tmp_path


def read(repo: Path, **kw) -> GitReadInput:
    return GitReadInput(repo_path=str(repo), **kw)


def test_status_diff_log(repo: Path) -> None:
    (repo / "a.py").write_text("x = 2\n")
    assert "a.py" in git_status(read(repo)).output
    assert "+x = 2" in git_diff(read(repo)).output
    assert "init" in git_log(read(repo)).output


def test_diff_rejects_option_ref(repo: Path) -> None:
    assert not git_diff(read(repo, ref="--output=evil.txt")).success
    assert not (repo / "evil.txt").exists()


def test_commit_stages_changes_but_never_credentials(repo: Path) -> None:
    (repo / "a.py").write_text("x = 2\n")
    (repo / ".env").write_text("SECRET=1\n")
    out = git_commit(GitCommitInput(repo_path=str(repo), message="update"))
    assert out.success, out.error
    tracked = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout
    assert ".env" not in tracked and "a.py" in tracked
    assert "update" in git_log(read(repo)).output


def test_commit_with_denied_or_escaping_path_fails(repo: Path) -> None:
    assert not git_commit(GitCommitInput(repo_path=str(repo), message="m", paths=[".env"])).success
    assert not git_commit(GitCommitInput(repo_path=str(repo), message="m", paths=["../x"])).success


def test_commit_nothing_to_commit(repo: Path) -> None:
    assert not git_commit(GitCommitInput(repo_path=str(repo), message="m")).success


@pytest.mark.parametrize("branch", ["main", "master", "HEAD:main"])
def test_push_to_protected_branch_refused_by_tool(repo: Path, branch: str) -> None:
    out = git_push(GitPushInput(repo_path=str(repo), branch=branch))
    assert not out.success and "prohibited" in out.error
