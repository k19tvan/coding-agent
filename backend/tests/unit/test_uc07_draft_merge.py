"""Unit tests for UC-07 multi-draft AST merge warnings and invalid-draft recovery."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.test_generation_agent import (
    TestGenerationRequest,
    generate_unit_tests,
)
from agent_system.subagents.test_generation_agent.agent import _merge_generated_test_modules


def _make_multi_group_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "multi_mod_repo"
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "calc.py").write_text(
        "\n".join(
            [
                "def add(a: int, b: int) -> int:",
                "    return a + b",
                "",
                "def sub(a: int, b: int) -> int:",
                "    return a - b",
                "",
                "def mul(a: int, b: int) -> int:",
                "    return a * b",
                "",
                "def div(a: int, b: int) -> float:",
                "    if b == 0:",
                "        raise ValueError('zero')",
                "    return a / b",
                "",
            ]
        ),
        encoding="utf-8",
    )
    (repo / "tests").mkdir(exist_ok=True)
    (repo / "tests" / "__init__.py").write_text("", encoding="utf-8")
    return repo


def test_merge_helper_records_redacted_warning_and_keeps_valid_drafts() -> None:
    valid_src = "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n"
    broken_src = (
        "def test_broken(:\n"
        "    # CANARY_SECRET_LEAK_999 sk-ant-secret1234567890\n"
        "    pass\n"
    )
    warnings: list[str] = []
    merged = _merge_generated_test_modules(
        [valid_src, broken_src],
        draft_ids=["group_1", "group_2"],
        warnings_out=warnings,
    )
    assert "def test_add" in merged
    assert len(warnings) == 1
    assert "group_2" in warnings[0]
    assert "SyntaxError" in warnings[0]
    assert "CANARY_SECRET_LEAK_999" not in warnings[0]
    assert "sk-ant-secret1234567890" not in warnings[0]


def test_merge_helper_raises_when_all_drafts_unparseable() -> None:
    warnings: list[str] = []
    with pytest.raises(ValueError, match="failed Python AST parsing"):
        _merge_generated_test_modules(
            ["def bad_one(:", "class BadTwo(:"],
            draft_ids=["g1", "g2"],
            warnings_out=warnings,
        )
    assert len(warnings) == 2
    assert "g1" in warnings[0] and "g2" in warnings[1]


def test_agent_preserves_valid_group_and_warns_on_broken_group(tmp_path: Path) -> None:
    repo = _make_multi_group_repo(tmp_path)
    valid_group_1 = json.dumps(
        {
            "test_file_content": (
                "from calc import add, sub, mul\n\n"
                "def test_basic_ops():\n"
                "    assert add(2, 3) == 5\n"
                "    assert sub(5, 2) == 3\n"
                "    assert mul(3, 4) == 12\n"
            ),
            "target_symbols_covered": ["add", "sub", "mul"],
            "mocked_dependencies": [],
            "rationale": "Group 1 tests",
        }
    )
    broken_group_2 = json.dumps(
        {
            "test_file_content": "def test_div(:\n    # CANARY_SECRET_DRAFT_ABC\n    assert False\n",
            "target_symbols_covered": ["div"],
            "mocked_dependencies": [],
            "rationale": "Broken draft",
        }
    )
    llm = FakeLLM([valid_group_1, broken_group_2])
    report = generate_unit_tests(
        TestGenerationRequest(
            repo_path=str(repo),
            target_file="calc.py",
            max_symbols_per_group=2,
            min_coverage_delta=20.0,
            max_retries=0,
        ),
        llm=llm,
    )
    assert report.status == "completed"
    assert any("group_2" in w and "SyntaxError" in w for w in report.warnings)
    assert "CANARY_SECRET_DRAFT_ABC" not in " ".join(report.warnings)
    assert "test_basic_ops" in report.generated_test_source


def test_agent_handles_all_unparseable_drafts_and_retries_cleanly(tmp_path: Path) -> None:
    repo = _make_multi_group_repo(tmp_path)
    broken_1 = json.dumps({"test_file_content": "def a(:", "target_symbols_covered": ["add"]})
    broken_2 = json.dumps({"test_file_content": "def b(:", "target_symbols_covered": ["div"]})

    # Case 1: max_retries=0 -> invalid_tests with clear parse warnings
    report_fail = generate_unit_tests(
        TestGenerationRequest(
            repo_path=str(repo),
            target_file="calc.py",
            max_symbols_per_group=2,
            max_retries=0,
        ),
        llm=FakeLLM([broken_1, broken_2]),
    )
    assert report_fail.status == "invalid_tests"
    assert report_fail.error_code == "schema_error"
    assert len(report_fail.warnings) >= 2
    assert any("group_1" in w for w in report_fail.warnings)

    # Case 2: max_retries=1 -> repair succeeds and warnings stay in report
    repaired = json.dumps(
        {
            "test_file_content": (
                "import pytest\nfrom calc import add, sub, mul, div\n\n"
                "def test_all_calc():\n"
                "    assert add(1, 2) == 3\n"
                "    assert sub(5, 3) == 2\n"
                "    assert mul(2, 4) == 8\n"
                "    assert div(6, 2) == 3.0\n"
                "    with pytest.raises(ValueError):\n"
                "        div(1, 0)\n"
            ),
            "target_symbols_covered": ["add", "sub", "mul", "div"],
            "mocked_dependencies": [],
            "rationale": "Repaired valid test file",
        }
    )
    report_repaired = generate_unit_tests(
        TestGenerationRequest(
            repo_path=str(repo),
            target_file="calc.py",
            max_symbols_per_group=2,
            min_coverage_delta=20.0,
            max_retries=1,
        ),
        llm=FakeLLM([broken_1, broken_2, repaired]),
    )
    assert report_repaired.status == "completed"
    assert any("group_1" in w for w in report_repaired.warnings)
    assert len(report_repaired.repair_history) == 1
