"""Unit and evaluation tests for UC-08 / T13 CI Log Analysis Subagent.

Verifies:
1. LogReducer strips ANSI, deduplicates progress, and preserves 100% of error lines.
2. Token bounding works on large logs without dropping root cause exceptions.
3. CI Error Memory correctly correlates recurring failures via error signature.
4. Flaky failures recommend controlled reruns rather than code edits.
5. Overall diagnosis accuracy achieves >= 75% on the sample log suite.
"""

from __future__ import annotations

from pathlib import Path
import pytest

from agent_system.subagents.ci_agent.contracts import LogDiagnosis, ReducedLog
from agent_system.subagents.ci_agent.error_memory import CIErrorMemory
from agent_system.subagents.ci_agent.log_reducer import LogReducer
from agent_system.subagents.ci_agent.agent import CIAgent, diagnose_ci_log

LOGS_DIR = Path(__file__).resolve().parents[2] / "evals" / "logs"


@pytest.fixture
def reducer() -> LogReducer:
    return LogReducer(max_chars=4_000)


@pytest.fixture
def memory(tmp_path: Path) -> CIErrorMemory:
    return CIErrorMemory(storage_path=tmp_path / "ci_error_memory.json")


@pytest.fixture
def ci_agent(memory: CIErrorMemory, reducer: LogReducer) -> CIAgent:
    return CIAgent(memory=memory, reducer=reducer)


def test_log_reducer_strips_ansi_and_preserves_error_lines(reducer: LogReducer):
    """Test ANSI stripping and error line preservation."""
    ansi_log = (
        "\x1b[31mFAILED\x1b[0m tests/test_math.py::test_sqrt\n"
        "Traceback (most recent call last):\n"
        '  File "math_lib.py", line 12, in sqrt\n'
        "    raise ValueError('negative number')\n"
        "E   ValueError: negative number\n"
    )
    reduced = reducer.reduce(ansi_log)
    assert "\x1b[" not in reduced.summary_text
    assert any("ValueError: negative number" in line for line in reduced.preserved_error_lines)
    assert len(reduced.stack_traces) >= 1
    assert "math_lib.py" in reduced.stack_traces[0]


def test_log_reducer_token_bounding_and_deduplication():
    """Test that large logs are reduced within budget without losing root cause."""
    small_reducer = LogReducer(max_chars=1_500)
    huge_log = (
        "============================= test session starts =============================\n"
        + "\n".join(f"tests/test_{i}.py . [ {i}%]" for i in range(2000))
        + "\n=================================== FAILURES ===================================\n"
        + "___________________________ test_failure_target ___________________________\n"
        + "Traceback (most recent call last):\n"
        + '  File "core.py", line 99, in compute\n'
        + "    1 / 0\n"
        + "E   ZeroDivisionError: division by zero\n"
        + "=========================== short test summary info ===========================\n"
        + "FAILED tests/test_target.py::test_failure_target - ZeroDivisionError: division by zero\n"
    )

    reduced = small_reducer.reduce(huge_log)
    assert reduced.raw_char_count > 20_000
    assert reduced.reduced_char_count <= 2_500
    assert reduced.reduction_ratio > 0.85
    # Critical invariant: ZeroDivisionError must not be lost
    assert any("ZeroDivisionError" in line for line in reduced.preserved_error_lines)
    assert "ZeroDivisionError" in reduced.summary_text


def test_ci_agent_classifies_code_bug(ci_agent: CIAgent):
    """Log 01: ZeroDivisionError classifies as code_bug."""
    log_path = LOGS_DIR / "log_01_code_bug_zerodivision.txt"
    diag = ci_agent.diagnose(log_path.read_text(encoding="utf-8"))
    assert diag.category == "code_bug"
    assert diag.exception_type == "ZeroDivisionError"
    assert "calculator.py" in diag.suspect_files[0]
    assert diag.rerun_recommended is False


def test_ci_agent_classifies_wrong_test(ci_agent: CIAgent):
    """Log 02: AssertionError with outdated contract classifies as wrong_test."""
    log_path = LOGS_DIR / "log_02_wrong_test_assertion.txt"
    diag = ci_agent.diagnose(log_path.read_text(encoding="utf-8"))
    assert diag.category == "wrong_test"
    assert "AssertionError" in (diag.exception_type or "")
    assert "update test assertions" in diag.fix_suggestion.lower() or "assertion" in diag.fix_suggestion.lower()


def test_ci_agent_classifies_flaky_timeout(ci_agent: CIAgent):
    """Log 03 & 08: Intermittent timeouts classify as flaky and recommend rerun."""
    log_path = LOGS_DIR / "log_03_flaky_timeout_race.txt"
    diag = ci_agent.diagnose(log_path.read_text(encoding="utf-8"))
    assert diag.category == "flaky"
    assert diag.rerun_recommended is True
    assert "pytest --count" in diag.fix_suggestion or "rerun" in diag.fix_suggestion.lower()


def test_ci_agent_classifies_env_dependency(ci_agent: CIAgent):
    """Log 04 & 07: Missing packages/binaries classify as env_dependency."""
    log_path = LOGS_DIR / "log_04_env_dependency_missing_pkg.txt"
    diag = ci_agent.diagnose(log_path.read_text(encoding="utf-8"))
    assert diag.category == "env_dependency"
    assert any(err in (diag.exception_type or "") for err in ("ModuleNotFoundError", "ImportError"))
    assert "dependency" in diag.fix_suggestion.lower() or "uv add" in diag.fix_suggestion.lower()


def test_ci_error_memory_recurring_failure(memory: CIErrorMemory):
    """Recurring failure matches signature and cites previous diagnosis."""
    agent = CIAgent(memory=memory)
    log_path = LOGS_DIR / "log_06_code_bug_attribute_error.txt"
    log_content = log_path.read_text(encoding="utf-8")

    # First run
    diag1 = agent.diagnose(log_content)
    assert len(diag1.similar_past_failures) == 0

    # Second run with same error
    diag2 = agent.diagnose(log_content)
    assert len(diag2.similar_past_failures) >= 1
    assert diag2.similar_past_failures[0]["category"] == "code_bug"
    assert diag2.similar_past_failures[0]["signature"] == diag1.error_signature


def test_overall_diagnosis_accuracy_meets_threshold(ci_agent: CIAgent):
    """Verify >= 75% accuracy across all sample evaluation logs."""
    expected_categories = {
        "log_01_code_bug_zerodivision.txt": "code_bug",
        "log_02_wrong_test_assertion.txt": "wrong_test",
        "log_03_flaky_timeout_race.txt": "flaky",
        "log_04_env_dependency_missing_pkg.txt": "env_dependency",
        "log_05_long_multi_failure_5000_lines.txt": "code_bug",
        "log_06_code_bug_attribute_error.txt": "code_bug",
        "log_07_env_missing_binary.txt": "env_dependency",
        "log_08_flaky_rerun_flakiness.txt": "flaky",
    }

    correct = 0
    total = len(expected_categories)

    for filename, expected in expected_categories.items():
        path = LOGS_DIR / filename
        assert path.exists(), f"Log file missing: {filename}"
        diag = ci_agent.diagnose(path.read_text(encoding="utf-8"))
        if diag.category == expected:
            correct += 1
        else:
            print(f"Mismatch in {filename}: expected {expected}, got {diag.category}")

    accuracy = correct / total
    assert accuracy >= 0.75, f"Accuracy {accuracy:.2f} is below 0.75 threshold"
    assert accuracy >= 0.875  # Target 100% or close


@pytest.mark.parametrize(
    "text",
    [
        "Traceback (most recent call last):\n  File 'a.py', line 1, in f\nValueError: boom",
        "============ FAILURES ============\n___ test_x ___\nE   AssertionError: no",
        "FAILED tests/test_a.py::test_x - AssertionError",
    ],
)
def test_raw_ci_logs_are_auto_routed(text: str) -> None:
    from agent_system.orchestrator.process import _looks_like_ci_log

    assert _looks_like_ci_log(text)


def test_bug_report_with_embedded_traceback_is_not_a_ci_log() -> None:
    from agent_system.orchestrator.process import _looks_like_ci_log

    report = "ZeroDivisionError in divide\nCalling divide(10, 0) fails:\nTraceback (most recent call last):\nZeroDivisionError: x"
    assert not _looks_like_ci_log(report)
