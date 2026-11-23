"""Tests for run_command."""

from __future__ import annotations

from pathlib import Path

from agent_system.core.contracts import RunCommandInput
from agent_system.subagents.issue_agent.tools.run_command import run_command


def run(repo: Path, command: str, timeout: int = 20):
    return run_command(RunCommandInput(repo_path=str(repo), command=command, timeout=timeout))


def test_runs_without_shell(tmp_path: Path) -> None:
    out = run(tmp_path, "echo hello; echo injected")
    assert out.success
    assert out.stdout.strip() == "hello; echo injected"


def test_allowlisted_pytest_runs(tmp_path: Path) -> None:
    (tmp_path / "test_a.py").write_text("def test_a():\n    assert True\n")
    out = run(tmp_path, "python -m pytest -q")
    assert out.success and "1 passed" in out.stdout


def test_missing_binary_and_nonzero_exit(tmp_path: Path) -> None:
    assert not run(tmp_path, "definitely-not-a-binary").success
    assert run(tmp_path, "python -c 'import sys; sys.exit(3)'").exit_code == 3


def test_timeout_kills_process(tmp_path: Path) -> None:
    out = run(tmp_path, "sleep 30", timeout=1)
    assert out.timed_out and not out.success


def test_hard_denied_command_is_never_executed(tmp_path: Path) -> None:
    out = run(tmp_path, "git push origin main")
    assert not out.success and "main" in out.error


def test_denylisted_path_is_refused(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SECRET=1")
    out = run(tmp_path, "cat .env")
    assert not out.success and out.stdout == ""
