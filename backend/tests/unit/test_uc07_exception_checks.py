import ast

import pytest

from agent_system.subagents.test_generation_agent.exception_checks import explicit_exception_checks


def test_verify_declared_type_preserves_call_and_message():
    source = '''import pytest
def test_invalid():
    with pytest.raises(ValueError, match="số âm"):
        parse(-1)
    with pytest.raises(KeyError) as err:
        lookup("bad")'''
    result = explicit_exception_checks(source, {"ValueError", "KeyError"})
    ast.parse(result)
    assert 'match="số âm") as _caught_3:' in result
    assert 'parse(-1)\n    assert _caught_3.type is ValueError' in result
    assert 'lookup("bad")\n    assert err.type is KeyError' in result
    assert explicit_exception_checks(result, {"ValueError", "KeyError"}) == result


@pytest.mark.parametrize("body", [
    "with pytest.raises(Exception):\n        parse(-1)",
    "with pytest.raises(TypeError):\n        parse(-1)",
    "with pytest.raises(errors.ValueError):\n        parse(-1)",
    "with pytest.raises(ValueError): parse(-1)",
    "with pytest.raises(ValueError) as error:\n        parse(-1)\n    assert error.value.code == 42",
    "with pytest.raises(ValueError):\n        parse(_caught_2)",
    "with (pytest.raises(ValueError)):\n        parse(-1)",
    "with pytest.raises(ValueError):\n        parse(",
    "with pytest.raises((ValueError, KeyError)):\n        parse(-1)",
    "with pytest.raises(ValueError), other():\n        parse(-1)",
    "with pytest.raises(ValueError) as obj.attr:\n        parse(-1)",
])
def test_avoid_unsupported_or_already_checked_exceptions(body):
    source = "def test_invalid():\n    " + body
    assert explicit_exception_checks(source, {"ValueError", "Exception"}) == source


def test_skip_helpers_and_undeclared_types():
    source = "def check():\n    with pytest.raises(ValueError):\n        parse(-1)"
    assert explicit_exception_checks(source, {"ValueError"}) == source
    assert explicit_exception_checks(source.replace("check", "test_check"), set()) == source.replace("check", "test_check")


def test_failure_triage_receives_relevant_test_after_a_large_prefix(tmp_path):
    from agent_system.core.contracts import FailedTest
    from agent_system.core.llm.client import LLMResponse
    from agent_system.subagents.issue_agent.tools.workspace import Workspace
    from agent_system.subagents.test_generation_agent.ast_analyzer import analyze_python_module
    from agent_system.subagents.test_generation_agent.bug_classifier import classify_test_failure
    from agent_system.subagents.test_generation_agent.contracts import TestGenerationRequest, TestRunSummary

    class CheckTriageInput:
        def complete(self, messages, response_schema=None):
            text = messages[-1].content
            assert "def test_bad()" in text and "def test_noise" not in text
            assert "wrong expected result" in text
            return LLMResponse(text='{"classification":"wrong_test","failing_test_name":"test_bad"}')

    (tmp_path / "maths.py").write_text('def double(x):\n    return 2 * x\n')
    analysis = analyze_python_module(Workspace(tmp_path), target_file="maths.py")
    result = classify_test_failure(
        analysis=analysis, request=TestGenerationRequest(repo_path=str(tmp_path), target_file="maths.py"),
        test_source="def test_noise(): pass\n#" + "x" * 17000 + "\ndef test_bad(): assert double(3) == 4",
        test_run=TestRunSummary(status="failed", exit_code=1, failures=[
            FailedTest(name="tests/test_maths.py::test_bad", kind="failure", message="wrong expected result"),
        ]), llm=CheckTriageInput(), run_id="focused",
    )
    assert result.classification == "wrong_test"
