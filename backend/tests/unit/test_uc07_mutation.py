"""Unit and E2E tests for UC-07 opt-in lightweight pure-AST mutation checking."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Sequence

import pytest

from agent_system.core.contracts import RunTestsOutput
from agent_system.subagents.test_generation_agent import agent as uc07_agent
from agent_system.subagents.test_generation_agent.agent import generate_unit_tests
from agent_system.subagents.test_generation_agent.contracts import TestGenerationRequest
from agent_system.subagents.test_generation_agent.mutation import (
    generate_ast_mutants,
    run_mutation_check,
)


def _create_sample_repo(root: Path, *, strong_test: bool = True) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "mut-demo"\n[tool.pytest.ini_options]\npythonpath = ["."]\n',
        encoding="utf-8",
    )
    (root / "billing").mkdir(parents=True, exist_ok=True)
    (root / "billing" / "__init__.py").write_text("", encoding="utf-8")
    mod = root / "billing" / "calc.py"
    mod.write_text(
        '''"""Billing helper module."""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__ = ["compute_total"]

if TYPE_CHECKING:
    _UNUSED_LIMIT = 100


def compute_total(price: int, qty: int, vip: bool = False) -> int:
    """Compute order total cleanly."""
    if qty <= 0:
        return 0
    total = price * qty
    if vip and total >= 100:
        return total - 10
    return total
''',
        encoding="utf-8",
    )
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    if strong_test:
        (root / "tests" / "test_calc.py").write_text(
            """from billing.calc import compute_total


def test_compute_total_regular_and_vip():
    assert compute_total(10, 0) == 0
    assert compute_total(10, 5, vip=False) == 50
    assert compute_total(25, 4, vip=True) == 90
    assert compute_total(10, 5, vip=True) == 50
""",
            encoding="utf-8",
        )
    else:
        (root / "tests" / "test_calc.py").write_text(
            """from billing.calc import compute_total


def test_compute_total_weak():
    result = compute_total(10, 5, vip=False)
    assert result > 0
""",
            encoding="utf-8",
        )
    return mod


class TestASTMutantGenerator:
    def test_skips_docstrings_annotations_type_checking_and_all(self, tmp_path: Path) -> None:
        mod = _create_sample_repo(tmp_path)
        source = mod.read_text(encoding="utf-8")
        mutants = generate_ast_mutants(source, target_file="billing/calc.py", max_mutants=20)
        assert mutants
        assert all(m.compile_valid for m in mutants)
        for mutant in mutants:
            assert '"Billing helper module."' in mutant.mutated_source
            assert "__all__ = ['compute_total']" in mutant.mutated_source
            assert "_UNUSED_LIMIT = 100" in mutant.mutated_source
            assert "price: int" in mutant.mutated_source


class TestOptInMutationCheck:
    def test_default_request_does_not_run_mutation_check(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        _create_sample_repo(tmp_path)
        monkeypatch.setattr(
            uc07_agent,
            "run_mutation_check",
            lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Mutation check must not run by default")),
        )
        req = TestGenerationRequest(
            repo_path=str(tmp_path),
            target_file="billing/calc.py",
            min_coverage_delta=0.0,
        )
        assert req.enable_mutation_check is False
        report = generate_unit_tests(req)
        assert report.status == "completed"
        assert report.mutation is None
        assert "## Mutation Check" not in report.summary_markdown

    def test_strong_vs_weak_tests_and_source_repo_invariance(self, tmp_path: Path) -> None:
        strong_repo = tmp_path / "strong"
        weak_repo = tmp_path / "weak"
        strong_mod = _create_sample_repo(strong_repo, strong_test=True)
        _create_sample_repo(weak_repo, strong_test=False)

        before_sha = hashlib.sha256(strong_mod.read_bytes()).hexdigest()

        strong_summary = run_mutation_check(
            strong_repo,
            target_file="billing/calc.py",
            test_rel_path="tests/test_calc.py",
            max_mutants=8,
            mutant_timeout_seconds=15,
            total_timeout_seconds=60,
        )
        weak_summary = run_mutation_check(
            weak_repo,
            target_file="billing/calc.py",
            test_rel_path="tests/test_calc.py",
            max_mutants=8,
            mutant_timeout_seconds=15,
            total_timeout_seconds=60,
        )

        after_sha = hashlib.sha256(strong_mod.read_bytes()).hexdigest()
        assert before_sha == after_sha
        assert strong_summary.status == "completed"
        assert strong_summary.killed >= 1
        assert strong_summary.evaluated_denominator == strong_summary.killed + strong_summary.survived
        assert strong_summary.mutation_score == pytest.approx(
            round(strong_summary.killed / strong_summary.evaluated_denominator, 4)
        )
        assert weak_summary.survived >= 1
        assert (strong_summary.mutation_score or 0.0) > (weak_summary.mutation_score or 0.0)

    def test_timeout_and_collection_error_excluded_from_killed_and_denominator(
        self, tmp_path: Path
    ) -> None:
        _create_sample_repo(tmp_path, strong_test=True)
        call_index = {"n": 0}
        seen_workspaces: list[Path] = []

        def fake_runner(
            ws_root: Path, selector: str, timeout: int, extra_pp: Sequence[str]
        ) -> RunTestsOutput:
            seen_workspaces.append(ws_root)
            idx = call_index["n"]
            call_index["n"] += 1
            if idx == 0:
                return RunTestsOutput(success=True, status="passed", exit_code=0, passed=1, failed=0, errors=0)
            if idx == 1:
                return RunTestsOutput(success=False, status="failed", exit_code=1, passed=0, failed=1, errors=0)
            if idx == 2:
                return RunTestsOutput(success=False, status="timeout", exit_code=None, passed=0, failed=0, errors=0)
            if idx == 3:
                return RunTestsOutput(success=False, status="error", exit_code=2, passed=0, failed=0, errors=1)
            return RunTestsOutput(success=True, status="passed", exit_code=0, passed=1, failed=0, errors=0)

        summary = run_mutation_check(
            tmp_path,
            target_file="billing/calc.py",
            test_rel_path="tests/test_calc.py",
            max_mutants=4,
            mutant_timeout_seconds=5,
            total_timeout_seconds=60,
            run_tests_fn=fake_runner,
        )
        assert summary.status == "completed"
        assert summary.killed == 1
        assert summary.timeout == 1
        assert summary.error == 1
        assert summary.survived == 1
        assert summary.evaluated_denominator == 2
        assert summary.mutation_score == pytest.approx(0.5)
        assert seen_workspaces and all(not p.exists() for p in seen_workspaces)

    def test_invalid_baseline_skips_mutation_and_cleans_workspace(self, tmp_path: Path) -> None:
        _create_sample_repo(tmp_path, strong_test=True)
        seen_workspaces: list[Path] = []

        def failing_baseline(
            ws_root: Path, selector: str, timeout: int, extra_pp: Sequence[str]
        ) -> RunTestsOutput:
            seen_workspaces.append(ws_root)
            return RunTestsOutput(success=False, status="failed", exit_code=1, passed=0, failed=1, errors=0)

        summary = run_mutation_check(
            tmp_path,
            target_file="billing/calc.py",
            test_rel_path="tests/test_calc.py",
            max_mutants=5,
            run_tests_fn=failing_baseline,
        )
        assert summary.status == "skipped_invalid_baseline"
        assert summary.total_generated == 0
        assert seen_workspaces and all(not p.exists() for p in seen_workspaces)

    def test_opt_in_e2e_agent_populates_mutation_report_and_markdown(self, tmp_path: Path) -> None:
        mod = _create_sample_repo(tmp_path, strong_test=False)
        before_sha = hashlib.sha256(mod.read_bytes()).hexdigest()

        req = TestGenerationRequest(
            repo_path=str(tmp_path),
            target_file="billing/calc.py",
            min_coverage_delta=0.0,
            enable_mutation_check=True,
            max_mutants=4,
            mutant_timeout_seconds=15,
            mutation_total_timeout_seconds=60,
        )
        report = generate_unit_tests(req)
        after_sha = hashlib.sha256(mod.read_bytes()).hexdigest()

        assert report.status == "completed"
        assert report.invariance is not None and report.invariance.verified is True
        assert before_sha == after_sha
        assert report.mutation is not None
        assert report.mutation.enabled is True
        assert report.mutation.status == "completed"
        assert report.mutation.total_generated >= 1
        assert report.mutation.killed >= 1
        assert "## Mutation Check (Opt-In)" in report.summary_markdown
