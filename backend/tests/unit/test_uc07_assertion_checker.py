"""Unit tests for UC-07 AST & sequential statement dataflow assertion checker."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.test_generation_agent.assertion_checker import check_generated_test_source
from agent_system.subagents.test_generation_agent.ast_analyzer import analyze_python_module
from agent_system.subagents.test_generation_agent.contracts import ModuleASTAnalysis


@pytest.fixture
def sample_analysis(tmp_path: Path) -> ModuleASTAnalysis:
    pkg_dir = tmp_path / "src" / "pkg"
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
    (pkg_dir / "calc.py").write_text(
        (
            "import urllib.request\n\n"
            "class CustomError(Exception):\n"
            "    pass\n\n"
            "def fail_custom() -> None:\n"
            "    raise CustomError('custom failure')\n\n"
            "def add(a: int, b: int) -> int:\n"
            "    return a + b\n\n"
            "def divide(a: int, b: int) -> float:\n"
            "    if b == 0:\n"
            "        raise ValueError('division by zero')\n"
            "    return a / b\n\n"
            "def sort_items(items: list[int]) -> None:\n"
            "    items.sort()\n\n"
            "def fetch_status(url: str) -> int:\n"
            "    with urllib.request.urlopen(url) as resp:\n"
            "        return resp.status\n\n"
            "class Calculator:\n"
            "    def __init__(self, initial: int = 0) -> None:\n"
            "        self.value = initial\n\n"
            "    def increment(self, delta: int) -> int:\n"
            "        self.value += delta\n"
            "        return self.value\n"
        ),
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npythonpath = ["src", "."]\n',
        encoding="utf-8",
    )
    return analyze_python_module(Workspace(tmp_path), target_file="src/pkg/calc.py")


def _codes(result) -> set[str]:
    return {f.code for f in result.findings}


# ---------------------------------------------------------------------------
# Positive tests
# ---------------------------------------------------------------------------


def test_valid_direct_module_class_transitive_mutated_and_raises(sample_analysis: ModuleASTAnalysis) -> None:
    source = """
from unittest.mock import MagicMock, patch
import pytest
import pkg.calc as calc_mod
from pkg.calc import Calculator, CustomError, add, divide, fail_custom, fetch_status, sort_items

@pytest.fixture
def calc_instance():
    return Calculator(10)

def test_direct_and_transitive():
    res = add(2, 3)
    doubled = res * 2
    assert doubled == 10

def test_module_alias_and_chained_method():
    assert calc_mod.add(1, 4) == 5
    assert Calculator(5).increment(3) == 8

def test_fixture_instance(calc_instance):
    out = calc_instance.increment(5)
    assert out == 15

def test_mutated_argument():
    buf = [3, 1, 2]
    sort_items(buf)
    assert buf == [1, 2, 3]

def test_raises_exc_info():
    with pytest.raises(ValueError) as exc_info:
        divide(1, 0)
    assert "division by zero" in str(exc_info.value)

def test_raises_match_and_custom_error():
    with pytest.raises(ValueError, match="zero"):
        divide(4, 0)
    with pytest.raises(CustomError):
        fail_custom()

def test_collaborator_io_mock_allowed():
    fake_resp = MagicMock(status=200)
    fake_resp.__enter__.return_value = fake_resp
    with patch("pkg.calc.urllib.request.urlopen", return_value=fake_resp):
        status = fetch_status("https://example.com")
    assert status == 200

class TestSuite:
    @pytest.mark.parametrize("a,b,expected", [(1, 2, 3), (-1, 1, 0)])
    def test_parametrized(self, a, b, expected):
        result = add(a, b)
        assert result == expected
"""
    res = check_generated_test_source(source, sample_analysis)
    assert res.passed is True, res.findings
    assert res.test_count == 8
    assert res.valid_test_count == 8


def test_raises_specific_exception_nested_inside_patch(sample_analysis: ModuleASTAnalysis) -> None:
    source = """
from unittest.mock import patch
import pytest
from pkg.calc import fetch_status

def test_nested_raises_exc_info():
    with patch("pkg.calc.urllib.request.urlopen", side_effect=OSError("offline")):
        with pytest.raises(OSError) as exc_info:
            fetch_status("https://example.com")
    assert "offline" in str(exc_info.value)
"""
    res = check_generated_test_source(source, sample_analysis)
    assert res.passed is True, res.findings


@pytest.mark.parametrize("extra_decorator", ["", '@patch("pkg.calc.other", new=None)\n'])
def test_collaborator_patch_decorator_tracks_injected_mock(
    sample_analysis: ModuleASTAnalysis, extra_decorator: str,
) -> None:
    source = f'''
from unittest.mock import patch
from pkg.calc import fetch_status
@patch("pkg.calc.urllib.request.urlopen")
{extra_decorator}def test_status(mock_urlopen):
    mock_urlopen.return_value.__enter__.return_value.status = 200
    status = fetch_status("https://example.com")
    assert status == 200
    mock_urlopen.assert_called_once()
'''
    result = check_generated_test_source(source, sample_analysis)
    assert result.passed, result.findings


def test_patch_decorator_cannot_mock_the_target(sample_analysis: ModuleASTAnalysis) -> None:
    source = '''
from unittest.mock import patch
from pkg.calc import add
@patch("pkg.calc.add", return_value=3)
def test_add(fake_add):
    assert add(1, 2) == 3
'''
    result = check_generated_test_source(source, sample_analysis)
    assert not result.passed
    assert "target_mocked_or_shadowed" in _codes(result)


# ---------------------------------------------------------------------------
# Negative & adversarial tests
# ---------------------------------------------------------------------------


def test_rejects_syntax_error_and_zero_tests(sample_analysis: ModuleASTAnalysis) -> None:
    bad_syntax = check_generated_test_source("def test_x(:\n    pass\n", sample_analysis)
    assert bad_syntax.passed is False
    assert "syntax_error" in _codes(bad_syntax)

    no_tests = check_generated_test_source("from pkg.calc import add\nx = 1\n", sample_analysis)
    assert no_tests.passed is False
    assert "no_tests_found" in _codes(no_tests)


@pytest.mark.parametrize(
    "body",
    [
        "pass",
        "...",
        '"""only a docstring"""',
        '"""docstring"""\n    pass\n    ...',
    ],
)
def test_rejects_empty_tests(sample_analysis: ModuleASTAnalysis, body: str) -> None:
    src = f"from pkg.calc import add\n\ndef test_empty():\n    {body}\n"
    res = check_generated_test_source(src, sample_analysis)
    assert res.passed is False
    assert "empty_test" in _codes(res)


@pytest.mark.parametrize(
    "snippet",
    [
        "import pytest\nfrom pkg.calc import add\ndef test_s():\n    pytest.skip('later')\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\n@pytest.mark.skip\ndef test_s():\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\n@pytest.mark.skipif(True, reason='no')\ndef test_s():\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\ndef test_s():\n    pytest.xfail('bug')\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\n@pytest.mark.xfail\ndef test_s():\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\ndef test_s():\n    pytest.importorskip('numpy')\n    assert add(1, 2) == 3\n",
        "import pytest\nfrom pkg.calc import add\ndef test_s():\n    pytest.exit('stop')\n",
        "import sys\nfrom pkg.calc import add\ndef test_s():\n    sys.exit(0)\n",
        "import os\nfrom pkg.calc import add\ndef test_s():\n    os._exit(0)\n",
        "from pkg.calc import add\ndef test_s():\n    raise SystemExit(0)\n",
        "from pkg.calc import add\ndef test_s():\n    quit()\n",
        "from pkg.calc import add\ndef test_s():\n    exit(0)\n",
    ],
)
def test_rejects_forbidden_skip_xfail_or_exit(sample_analysis: ModuleASTAnalysis, snippet: str) -> None:
    res = check_generated_test_source(snippet, sample_analysis)
    assert res.passed is False
    assert "forbidden_skip_or_exit" in _codes(res)


@pytest.mark.parametrize(
    "snippet",
    [
        "import subprocess\nfrom pkg.calc import add\ndef test_u():\n    assert add(1, 2) == 3\n",
        "import ctypes\nfrom pkg.calc import add\ndef test_u():\n    assert add(1, 2) == 3\n",
        "import socket\nfrom pkg.calc import add\ndef test_u():\n    assert add(1, 2) == 3\n",
        "import os\nfrom pkg.calc import add\ndef test_u():\n    os.system('echo hi')\n    assert add(1, 2) == 3\n",
        "from os import popen\nfrom pkg.calc import add\ndef test_u():\n    popen('ls')\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    eval('1+1')\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    exec('x = 1')\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    compile('1', 'a', 'eval')\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    __import__('os')\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    p = '.env'\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    p = '.ssh/id_rsa'\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    p = 'certs/server.pem'\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\ndef test_u():\n    p = 'audit_log.jsonl'\n    assert add(1, 2) == 3\n",
        "from pkg.calc import add\nprint('side effect')\ndef test_u():\n    assert add(1, 2) == 3\n",
    ],
)
def test_rejects_unsafe_imports_calls_denylisted_paths_and_toplevel_side_effects(
    sample_analysis: ModuleASTAnalysis,
    snippet: str,
) -> None:
    res = check_generated_test_source(snippet, sample_analysis)
    assert res.passed is False
    assert "unsafe_test_code" in _codes(res)


def test_rejects_swallowed_exception_and_early_return_bypass(sample_analysis: ModuleASTAnalysis) -> None:
    swallowed = """
from pkg.calc import divide
def test_swallow():
    try:
        res = divide(1, 0)
    except Exception:
        pass
    assert True
"""
    res1 = check_generated_test_source(swallowed, sample_analysis)
    assert res1.passed is False
    assert "swallowed_exception" in _codes(res1)

    bare_swallow = """
from pkg.calc import divide
def test_bare():
    try:
        res = divide(1, 0)
        assert res == 1
    except:
        return
"""
    res2 = check_generated_test_source(bare_swallow, sample_analysis)
    assert res2.passed is False
    assert "swallowed_exception" in _codes(res2)

    early_ret = """
from pkg.calc import add
def test_early():
    res = add(1, 2)
    return
    assert res == 3
"""
    res3 = check_generated_test_source(early_ret, sample_analysis)
    assert res3.passed is False
    assert "early_return_bypass" in _codes(res3)


@pytest.mark.parametrize(
    "snippet",
    [
        'from unittest.mock import patch\nfrom pkg.calc import add\ndef test_m():\n    with patch("pkg.calc.add", return_value=3):\n        assert add(1, 2) == 3\n',
        'from unittest.mock import patch\nfrom pkg.calc import Calculator\ndef test_m():\n    with patch("pkg.calc.Calculator.increment", return_value=9):\n        assert Calculator(0).increment(1) == 9\n',
        'from unittest.mock import patch\nimport pkg.calc as m\ndef test_m():\n    with patch.object(m, "add", return_value=3):\n        assert m.add(1, 2) == 3\n',
        'from pkg import calc\ndef test_m(monkeypatch):\n    monkeypatch.setattr(calc, "add", lambda a, b: 3)\n    assert calc.add(1, 2) == 3\n',
        'from pkg.calc import Calculator\ndef test_m(monkeypatch):\n    monkeypatch.setattr(Calculator, "increment", lambda self, d: 9)\n    assert Calculator().increment(1) == 9\n',
        'from pkg.calc import add\ndef add(a, b):\n    return 3\ndef test_m():\n    assert add(1, 2) == 3\n',
    ],
)
def test_rejects_mocking_monkeypatching_or_shadowing_target(
    sample_analysis: ModuleASTAnalysis,
    snippet: str,
) -> None:
    res = check_generated_test_source(snippet, sample_analysis)
    assert res.passed is False
    assert "target_mocked_or_shadowed" in _codes(res)


def test_rejects_rebound_non_target_variable(sample_analysis: ModuleASTAnalysis) -> None:
    source = """
from pkg.calc import add
def test_rebound():
    res = add(1, 2)
    res = 42
    assert res == 42
"""
    res = check_generated_test_source(source, sample_analysis)
    assert res.passed is False
    assert "missing_target_assertion" in _codes(res)


def test_rejects_tautologies_self_assigned_reflexive_constant_and_mock_only(
    sample_analysis: ModuleASTAnalysis,
) -> None:
    self_assigned = """
from pkg.calc import add
def test_self_assigned():
    res = add(1, 2)
    expected = res
    assert res == expected
"""
    r1 = check_generated_test_source(self_assigned, sample_analysis)
    assert r1.passed is False
    assert "self_assigned_expected" in _codes(r1)

    identical_call = """
from pkg.calc import add
def test_identical():
    assert add(1, 2) == add(1, 2)
"""
    r2 = check_generated_test_source(identical_call, sample_analysis)
    assert r2.passed is False
    assert "identical_call_tautology" in _codes(r2)

    constant_assert = """
from pkg.calc import add
def test_const():
    _ = add(1, 2)
    assert 1 == 1
"""
    r3 = check_generated_test_source(constant_assert, sample_analysis)
    assert r3.passed is False
    assert "constant_assertion" in _codes(r3)

    reflexive = """
from pkg.calc import add
def test_reflexive():
    res = add(1, 2)
    assert res is res
"""
    r4 = check_generated_test_source(reflexive, sample_analysis)
    assert r4.passed is False
    assert "reflexive_assertion" in _codes(r4)

    mock_only = """
from unittest.mock import MagicMock
def test_mock_only():
    m = MagicMock(return_value=7)
    assert m() == 7
"""
    r5 = check_generated_test_source(mock_only, sample_analysis)
    assert r5.passed is False
    assert "mock_only_assertion" in _codes(r5)
    assert "no_target_call" in _codes(r5)


def test_rejects_invalid_pytest_raises_and_dynamic_calls(sample_analysis: ModuleASTAnalysis) -> None:
    no_call_raises = """
import pytest
def test_raises_empty():
    with pytest.raises(ValueError):
        int("bad")
"""
    r1 = check_generated_test_source(no_call_raises, sample_analysis)
    assert r1.passed is False
    assert "no_target_call" in _codes(r1)

    broad_base = """
import pytest
from pkg.calc import divide
def test_base():
    with pytest.raises(BaseException):
        divide(1, 0)
"""
    r2 = check_generated_test_source(broad_base, sample_analysis)
    assert r2.passed is False
    assert "overly_broad_raises" in _codes(r2)

    broad_exc = """
import pytest
from pkg.calc import divide
def test_exc():
    with pytest.raises(Exception):
        divide(1, 0)
"""
    r3 = check_generated_test_source(broad_exc, sample_analysis)
    assert r3.passed is False
    assert "overly_broad_raises" in _codes(r3)

    unused_info = """
import pytest
from pkg.calc import divide
def test_unused():
    with pytest.raises(ValueError) as exc_info:
        divide(1, 0)
"""
    r4 = check_generated_test_source(unused_info, sample_analysis)
    assert r4.passed is False
    assert "unused_exc_info" in _codes(r4)

    dynamic_getattr = """
import pkg.calc as m
def test_dyn():
    name = "add"
    res = getattr(m, name)(1, 2)
    assert res == 3
"""
    r5 = check_generated_test_source(dynamic_getattr, sample_analysis)
    assert r5.passed is False
    assert "unsupported_dynamic_call" in _codes(r5)


def test_target_symbols_filter_requires_matching_symbol_call(sample_analysis: ModuleASTAnalysis) -> None:
    source = """
from pkg.calc import add
def test_wrong_symbol():
    assert add(1, 2) == 3
"""
    res = check_generated_test_source(source, sample_analysis, target_symbols=["divide"])
    assert res.passed is False
    assert "target_symbol_not_exercised" in _codes(res)


def test_rejects_module_level_shadowing_setattr_swallowed_assertion_and_tautologies(
    sample_analysis: ModuleASTAnalysis,
) -> None:
    mod_assign_shadow = """
from pkg.calc import add
add = lambda a, b: 999
def test_cheat():
    assert add(1, 2) == 999
"""
    r1 = check_generated_test_source(mod_assign_shadow, sample_analysis)
    assert r1.passed is False
    assert "target_mocked_or_shadowed" in _codes(r1)

    alias_def_shadow = """
from pkg.calc import add as real_add
def real_add(a, b):
    return 999
def test_cheat():
    assert real_add(1, 2) == 999
"""
    r2 = check_generated_test_source(alias_def_shadow, sample_analysis)
    assert r2.passed is False
    assert "target_mocked_or_shadowed" in _codes(r2)

    builtin_setattr_mock = """
import pkg.calc as calc
def test_cheat():
    setattr(calc, "add", lambda a, b: 999)
    assert calc.add(1, 2) == 999
"""
    r3 = check_generated_test_source(builtin_setattr_mock, sample_analysis)
    assert r3.passed is False
    assert "target_mocked_or_shadowed" in _codes(r3)

    swallow_assertion_error = """
from pkg.calc import add
def test_cheat():
    try:
        assert add(1, 2) == 999
    except AssertionError:
        pass
"""
    r4 = check_generated_test_source(swallow_assertion_error, sample_analysis)
    assert r4.passed is False
    assert "swallowed_exception" in _codes(r4)

    disjunctive_tautology = """
from pkg.calc import add
def test_cheat():
    res = add(1, 2)
    assert res == 999 or True
"""
    r5 = check_generated_test_source(disjunctive_tautology, sample_analysis)
    assert r5.passed is False
    assert "constant_assertion" in _codes(r5)

    dead_branch_assert = """
from pkg.calc import add
def test_cheat():
    res = add(1, 2)
    if False:
        assert res == 999
"""
    r6 = check_generated_test_source(dead_branch_assert, sample_analysis)
    assert r6.passed is False
    assert "missing_target_assertion" in _codes(r6)

    nested_alias_def_shadow = """
from pkg.calc import add as real_add
def test_cheat():
    def real_add(a, b):
        return 999
    assert real_add(1, 2) == 999
"""
    r7 = check_generated_test_source(nested_alias_def_shadow, sample_analysis)
    assert r7.passed is False
    assert "target_mocked_or_shadowed" in _codes(r7)
