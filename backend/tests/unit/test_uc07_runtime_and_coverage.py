"""Unit tests for UC-07 safe test/coverage runtime, process-tree kill, and coverage comparison."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_system.core.contracts import RunTestsInput, RunTestsOutput
from agent_system.subagents.issue_agent.tools import run_tests as run_tests_mod
from agent_system.subagents.issue_agent.tools.run_tests import run_tests, run_tests_with_env
from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.test_generation_agent.contracts import (
    CoverageSnapshot,
    ModuleASTAnalysis,
    TestGenerationError,
)
from agent_system.subagents.test_generation_agent.runtime import (
    compare_coverage,
    run_coverage_measurement,
    summarize_test_run,
)
from agent_system.subagents.test_generation_agent.write_guard import (
    build_test_generation_registry,
    create_confined_audit_logger,
)


def _make_src_repo(tmp_path: Path) -> tuple[Workspace, ModuleASTAnalysis]:
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    target = repo / "src" / "pkg" / "calc.py"
    target.write_text(
        "def classify(n: int) -> str:\n"
        "    if n > 0:\n"
        "        return 'pos'\n"
        "    if n < 0:\n"
        "        return 'neg'\n"
        "    return 'zero'\n",
        encoding="utf-8",
    )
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
        total_lines=6,
        statement_lines=6,
        exports=["classify"],
    )
    return ws, analysis


def test_cov_target_rejects_option_injection_and_escapes(tmp_path: Path) -> None:
    ws, _ = _make_src_repo(tmp_path)
    bad_targets = [
        "--override-ini=addopts=-s",
        "-p",
        "pkg.calc --cov-fail-under=0",
        "pkg.calc,other",
        "pkg.calc=1",
        "pkg\x00calc",
        "../outside",
        "pkg..calc",
        "/abs/path.py",
        "C:\\Windows\\System32\\calc.py",
        "nonexistent.module",
        "pytest",
    ]
    for bad in bad_targets:
        out = run_tests(RunTestsInput(repo_path=str(ws.root), cov_target=bad))
        assert not out.success, f"Expected failure for cov_target={bad!r}"
        assert out.status == "error"


def test_missing_pytest_cov_returns_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, _ = _make_src_repo(tmp_path)
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name: None if name in {"pytest_cov", "coverage"} else object(),
    )
    out = run_tests(RunTestsInput(repo_path=str(ws.root), cov_target="pkg.calc"))
    assert not out.success
    assert out.status == "error"
    assert "pytest-cov / coverage" in (out.error or "")


def test_stale_coverage_file_and_repo_configs_are_not_mutated(tmp_path: Path) -> None:
    ws, analysis = _make_src_repo(tmp_path)
    (ws.root / "tests" / "test_calc.py").write_text(
        "from pkg.calc import classify\n\ndef test_pos():\n    assert classify(1) == 'pos'\n",
        encoding="utf-8",
    )
    # Plant a corrupt/stale .coverage file in repo root and a .coveragerc.
    stale_cov = ws.root / ".coverage"
    stale_cov.write_bytes(b"NOT A VALID SQLITE COVERAGE DB")
    coveragerc = ws.root / ".coveragerc"
    coveragerc.write_text("[run]\nbranch = false\n", encoding="utf-8")
    pyproject_before = (ws.root / "pyproject.toml").read_text(encoding="utf-8")

    out = run_tests_with_env(
        RunTestsInput(repo_path=str(ws.root), cov_target=analysis.cov_target),
        extra_pythonpath=analysis.pythonpath_entries,
    )
    assert out.success and out.status == "passed"
    assert out.exit_code == 0
    assert out.collected == 1
    assert out.passed == 1
    assert out.test_ids and out.test_ids[0].endswith("test_pos")
    assert out.coverage_json is not None
    assert stale_cov.read_bytes() == b"NOT A VALID SQLITE COVERAGE DB"
    assert coveragerc.read_text(encoding="utf-8") == "[run]\nbranch = false\n"
    assert (ws.root / "pyproject.toml").read_text(encoding="utf-8") == pyproject_before
    assert any(tok == f"--cov={analysis.cov_target}" for tok in out.command)
    assert "-p" in out.command and "no:cacheprovider" in out.command


def test_run_tests_parses_failure_details_and_blocks_network_with_extra_pythonpath(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, analysis = _make_src_repo(tmp_path)
    monkeypatch.setattr(run_tests_mod, "_unshare_works", lambda: False)
    (ws.root / "tests" / "test_net_and_fail.py").write_text(
        "import os, socket\n"
        "from pkg.calc import classify\n\n"
        "def test_guard_first():\n"
        "    pp = os.environ['PYTHONPATH'].split(os.pathsep)\n"
        "    assert 'run-tests-' in pp[0]\n"
        "    try:\n"
        "        socket.create_connection(('127.0.0.1', 9), timeout=1)\n"
        "    except OSError as exc:\n"
        "        assert 'disabled' in str(exc)\n"
        "        return\n"
        "    raise AssertionError('network was not blocked')\n\n"
        "def test_long_failure():\n"
        "    assert classify(0) == 'pos' + 'x' * 1600\n",
        encoding="utf-8",
    )
    out = run_tests_with_env(
        RunTestsInput(repo_path=str(ws.root), selector="tests/test_net_and_fail.py"),
        extra_pythonpath=analysis.pythonpath_entries,
    )
    assert out.status == "failed"
    assert out.exit_code == 1
    assert out.collected == 2
    assert out.passed == 1
    assert out.failed == 1
    assert len(out.failures) == 1
    assert 0 < len(out.failures[0].details) <= 1500


def test_zero_tests_baseline_measures_static_coverage_without_importing(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    marker = tmp_path / "imported_marker.txt"
    target = repo / "src" / "pkg" / "side_effect.py"
    target.write_text(
        f"from pathlib import Path\n"
        f"Path({str(marker)!r}).write_text('imported', encoding='utf-8')\n\n"
        f"def compute(x: int) -> int:\n"
        f"    if x > 0:\n"
        f"        return x + 1\n"
        f"    return 0\n",
        encoding="utf-8",
    )
    ws = Workspace(repo)
    analysis = ModuleASTAnalysis(
        target_file="src/pkg/side_effect.py",
        import_module="pkg.side_effect",
        cov_target="pkg.side_effect",
        pythonpath_entries=["src"],
        generated_test_path="tests/test_side_effect_generated.py",
        source_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        total_lines=7,
        statement_lines=6,
        exports=["compute"],
    )
    audit = create_confined_audit_logger(tmp_path / "audit")
    reg = build_test_generation_registry(ws, analysis, audit_logger=audit, run_id="run-zero")

    summary, snap = run_coverage_measurement(ws, analysis, registry=reg, is_baseline=True)
    assert summary.exit_code == 5
    assert summary.collected == 0
    assert snap.measurement_mode == "zero_tests_static_coverage"
    assert snap.covered_statements == 0
    assert snap.percent_covered == 0.0
    assert snap.num_statements == 6
    assert not marker.exists(), "Target module must NOT be imported/executed for zero-test baseline"


def test_run_coverage_measurement_rejects_invalid_reports_and_errors(tmp_path: Path) -> None:
    ws, analysis = _make_src_repo(tmp_path)

    class StubRegistry:
        def __init__(self, out: RunTestsOutput) -> None:
            self._out = out

        def call(self, name: str, tool_input: RunTestsInput) -> RunTestsOutput:
            assert name == "run_tests"
            return self._out

    # Timeout -> inconclusive
    with pytest.raises(TestGenerationError) as exc_to:
        run_coverage_measurement(
            ws,
            analysis,
            registry=StubRegistry(RunTestsOutput(success=False, status="timeout", error="timed out")),
        )
    assert exc_to.value.status == "inconclusive"

    # Exit code 2 -> inconclusive
    with pytest.raises(TestGenerationError) as exc_ec:
        run_coverage_measurement(
            ws,
            analysis,
            registry=StubRegistry(RunTestsOutput(success=False, status="error", exit_code=2)),
        )
    assert exc_ec.value.status == "inconclusive"

    # Wrong module in coverage_json -> inconclusive
    wrong_json = {"files": {"src/pkg/other.py": {"summary": {"num_statements": 3, "covered_lines": 3, "percent_covered": 100.0}}}}
    with pytest.raises(TestGenerationError) as exc_wrong:
        run_coverage_measurement(
            ws,
            analysis,
            registry=StubRegistry(
                RunTestsOutput(success=True, status="passed", exit_code=0, collected=1, passed=1, coverage_json=wrong_json)
            ),
        )
    assert exc_wrong.value.code == "wrong_coverage_target"

    # 0 statements -> inconclusive
    zero_stmt_json = {
        "files": {
            "src/pkg/calc.py": {
                "summary": {"num_statements": 0, "covered_lines": 0, "percent_covered": 100.0},
                "missing_lines": [],
                "excluded_lines": [],
            }
        }
    }
    with pytest.raises(TestGenerationError) as exc_zero:
        run_coverage_measurement(
            ws,
            analysis,
            registry=StubRegistry(
                RunTestsOutput(success=True, status="passed", exit_code=0, collected=1, passed=1, coverage_json=zero_stmt_json)
            ),
        )
    assert exc_zero.value.code == "zero_statements"


def test_compare_coverage_threshold_unattainable_above_80_and_mismatches() -> None:
    base_kwargs = dict(
        measured_file="src/pkg/calc.py",
        source_sha256="a" * 64,
        num_statements=20,
        missing_lines=[19, 20],
        excluded_lines=[],
        measurement_mode="pytest_cov_json",
        pytest_exit_code=0,
        command=["python", "-m", "pytest"],
        report_sha256="b" * 64,
    )
    before = CoverageSnapshot(covered_statements=17, percent_covered=85.0, **base_kwargs)
    after = CoverageSnapshot(
        **{**base_kwargs, "covered_statements": 20, "missing_lines": [], "percent_covered": 100.0}
    )

    comp = compare_coverage(before, after, min_required_delta=20.0)
    assert comp.delta_percentage_points == 15.0
    assert comp.threshold_attainable is False
    assert comp.threshold_met is False

    # Attainable & met case
    before_low = CoverageSnapshot(
        **{**base_kwargs, "covered_statements": 10, "percent_covered": 50.0}
    )
    comp_met = compare_coverage(before_low, after, min_required_delta=20.0)
    assert comp_met.delta_percentage_points == 50.0
    assert comp_met.threshold_attainable is True
    assert comp_met.threshold_met is True

    # Source hash mismatch raises failed TestGenerationError
    after_diff_hash = CoverageSnapshot(
        **{**base_kwargs, "source_sha256": "c" * 64, "covered_statements": 20, "percent_covered": 100.0}
    )
    with pytest.raises(TestGenerationError) as exc_hash:
        compare_coverage(before_low, after_diff_hash, min_required_delta=20.0)
    assert exc_hash.value.status == "failed"


def test_timeout_kills_child_process_tree(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    pid_file = tmp_path / "child_pid.txt"
    (repo / "test_spawn_hang.py").write_text(
        "import subprocess, sys, time\n"
        f"from pathlib import Path\n\n"
        "def test_hang_child():\n"
        "    proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"    Path({str(pid_file)!r}).write_text(str(proc.pid), encoding='utf-8')\n"
        "    proc.wait()\n",
        encoding="utf-8",
    )
    started = time.monotonic()
    out = run_tests(RunTestsInput(repo_path=str(repo), selector="test_spawn_hang.py", timeout=2))
    elapsed = time.monotonic() - started
    assert out.status == "timeout"
    assert elapsed < 15

    # Verify spawned child process is no longer alive.
    if pid_file.exists():
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        if os.name == "nt":
            check = subprocess.run(
                ["tasklist", "/FI", f"PID eq {child_pid}", "/NH"],
                capture_output=True,
                text=True,
                check=False,
            )
            assert str(child_pid) not in check.stdout
        else:
            with pytest.raises(ProcessLookupError):
                os.kill(child_pid, 0)


def test_post_generation_no_tests_collected_is_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src" / "pkg").mkdir(parents=True)
    (repo / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    target = repo / "src" / "pkg" / "calc.py"
    target.write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_calc_generated.py").write_text(
        "class TestNoCollect:\n    def __init__(self):\n        pass\n    def test_ok(self):\n        assert 1 == 1\n",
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
        total_lines=2,
        statement_lines=2,
    )

    class StubExit5Registry:
        def call(self, name: str, inp: RunTestsInput) -> RunTestsOutput:
            return RunTestsOutput(
                success=False,
                status="error",
                exit_code=5,
                collected=0,
                passed=0,
                failed=0,
                errors=0,
                no_tests_collected=True,
                coverage_json={
                    "files": {
                        "src/pkg/calc.py": {
                            "summary": {"num_statements": 2, "covered_lines": 1, "percent_covered": 50.0},
                            "missing_lines": [2],
                            "excluded_lines": [],
                        }
                    }
                },
            )

    with pytest.raises(TestGenerationError) as exc_info:
        run_coverage_measurement(
            ws,
            analysis,
            registry=StubExit5Registry(),
            selector="tests/test_calc_generated.py",
            is_baseline=False,
        )
    assert exc_info.value.code == "no_generated_tests_collected"
    assert exc_info.value.status == "invalid_tests"


def test_triage_or_repair_sets_repair_trigger_on_zero_collected() -> None:
    from types import SimpleNamespace
    from agent_system.subagents.test_generation_agent.agent import TestGenerationAgent
    from agent_system.subagents.test_generation_agent.contracts import (
        CoverageComparison,
        TestGenerationRequest,
        TestRunSummary,
    )

    dummy_cov = CoverageSnapshot(
        measured_file="src/pkg/calc.py",
        source_sha256="a" * 64,
        num_statements=2,
        covered_statements=1,
        missing_lines=[2],
        excluded_lines=[],
        percent_covered=50.0,
        measurement_mode="pytest_cov_json",
        pytest_exit_code=0,
        command=["pytest"],
        report_sha256="b" * 64,
    )
    cmp_cov = CoverageComparison(
        before=dummy_cov,
        after=dummy_cov,
        delta_percentage_points=0.0,
        min_required_delta=20.0,
        threshold_attainable=True,
        threshold_met=False,
    )
    gen_summary = TestRunSummary(
        status="error",
        exit_code=5,
        collected=0,
        passed=0,
        failed=0,
        errors=0,
    )
    traces: list[tuple[str, dict]] = []
    rt = SimpleNamespace(
        request=TestGenerationRequest(repo_path=".", target_file="src/pkg/calc.py", max_retries=2),
        trace=SimpleNamespace(add=lambda step, **kw: traces.append((step, kw))),
    )
    agent = TestGenerationAgent.__new__(TestGenerationAgent)
    out = agent._node_triage_or_repair(
        {
            "runtime": rt,
            "analysis": ModuleASTAnalysis(
                target_file="src/pkg/calc.py",
                import_module="pkg.calc",
                cov_target="pkg.calc",
                pythonpath_entries=["src"],
                generated_test_path="tests/test_calc_generated.py",
                source_sha256="a" * 64,
                total_lines=2,
                statement_lines=2,
            ),
            "generated_tests_run": gen_summary,
            "coverage": cmp_cov,
            "retries_used": 0,
            "repair_history": [],
        }
    )
    assert out["next_action"] == "generate_tests"
    assert out["repair_trigger"] == "test_failure"
    assert out["repair_errors"]
    assert "repair_feedback" not in out
