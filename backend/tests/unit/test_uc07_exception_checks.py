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
