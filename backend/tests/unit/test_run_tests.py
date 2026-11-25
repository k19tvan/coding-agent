"""Tests for run_tests: results parsing, timeout and network isolation."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from agent_system.core.contracts import RunTestsInput
from agent_system.subagents.issue_agent.tools.run_tests import run_tests


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "test_ok.py").write_text("def test_ok():\n    assert True\n")
    (tmp_path / "test_bad.py").write_text("def test_bad():\n    assert 1 == 2\n")
    (tmp_path / "test_hang.py").write_text("import time\n\ndef test_hang():\n    time.sleep(60)\n")
    (tmp_path / "test_net.py").write_text(
        "import socket\n\ndef test_net():\n    socket.create_connection(('127.0.0.1', 9), timeout=1)\n"
    )
    return tmp_path


def run(repo: Path, selector: str | None = None, timeout: int = 60):
    return run_tests(RunTestsInput(repo_path=str(repo), selector=selector, timeout=timeout))


def test_passing_selector(repo: Path) -> None:
    out = run(repo, "test_ok.py")
    assert out.status == "passed" and out.success
    assert (out.passed, out.failed, out.errors) == (1, 0, 0)


def test_failure_is_parsed_from_junit(repo: Path) -> None:
    out = run(repo, "test_bad.py")
    assert out.status == "failed" and not out.success
    assert out.failed == 1
    assert out.failures[0].name.endswith("test_bad") and out.failures[0].kind == "failure"


def test_hanging_test_times_out_and_is_killed(repo: Path) -> None:
    started = time.monotonic()
    out = run(repo, "test_hang.py", timeout=2)
    assert out.status == "timeout"
    assert time.monotonic() - started < 15


def test_network_calls_fail(repo: Path) -> None:
    out = run(repo, "test_net.py")
    assert out.status == "failed"


def test_socket_guard_blocks_network_without_unshare(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agent_system.subagents.issue_agent.tools import run_tests as module

    monkeypatch.setattr(module, "_unshare_works", lambda: False)
    out = run(repo, "test_net.py")
    assert out.status == "failed"
    assert "Network access is disabled" in out.failures[0].message or "disabled" in out.output_tail


def test_selector_cannot_be_an_option_or_escape(repo: Path) -> None:
    assert run(repo, "--co").status == "error"
    assert run(repo, "../outside.py").status == "error"


def test_junit_keeps_separate_relative_locations_for_each_failure(tmp_path: Path) -> None:
    from agent_system.subagents.issue_agent.tools.run_tests import _parse_junit

    report = tmp_path / "report.xml"
    report.write_text(
        '<testsuite tests="2" failures="1" errors="1">'
        '<testcase name="test_first"><failure message="first">tests/test_a.py:8:\n'
        'lib/one.py:15: ValueError\n../other.py:1: ignored</failure></testcase>'
        '<testcase name="test_second"><error message="second">lib/two.py:21: OSError\n'
        '/outside.py:3: ignored</error></testcase></testsuite>'
    )
    *_, failures = _parse_junit(report)
    assert [(f.name, f.location) for f in failures] == [
        ("test_first", "lib/one.py:L15"), ("test_second", "lib/two.py:L21"),
    ]
