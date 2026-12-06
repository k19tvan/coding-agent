"""Unit tests for UC-07 pure-AST target resolver and module analyzer."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_system.subagents.issue_agent.tools.workspace import Workspace
from agent_system.subagents.test_generation_agent.ast_analyzer import (
    ResolvedTarget,
    analyze_python_module,
    resolve_target_module,
)
from agent_system.subagents.test_generation_agent.contracts import TestGenerationError


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_resolve_src_layout_and_pyproject_pythonpath(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        '[tool.pytest.ini_options]\npythonpath = ["src", "."]\n',
    )
    _write(tmp_path, "src/acme/__init__.py", "")
    _write(tmp_path, "src/acme/math_ops.py", "def add(a: int, b: int) -> int:\n    return a + b\n")

    ws = Workspace(tmp_path)
    by_file = resolve_target_module(ws, target_file="src/acme/math_ops.py")
    assert isinstance(by_file, ResolvedTarget)
    assert by_file.target_file == "src/acme/math_ops.py"
    assert by_file.import_module == "acme.math_ops"
    assert by_file.cov_target == "acme.math_ops"
    assert "src" in by_file.pythonpath_entries
    assert by_file.generated_test_path == "tests/test_math_ops_generated.py"
    assert len(by_file.source_sha256) == 64

    by_mod = resolve_target_module(ws, dotted_module="acme.math_ops")
    assert by_mod == by_file


def test_resolve_dotted_package_init_module(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/__init__.py", "VERSION = '1.0'\n")
    ws = Workspace(tmp_path)
    resolved = resolve_target_module(ws, dotted_module="pkg")
    assert resolved.target_file == "pkg/__init__.py"
    assert resolved.import_module == "pkg"
    assert resolved.generated_test_path == "tests/test_pkg_generated.py"


def test_resolve_collision_safe_generated_test_path(tmp_path: Path) -> None:
    _write(tmp_path, "src/pkg_a/__init__.py", "")
    _write(tmp_path, "src/pkg_a/utils.py", "def a() -> int:\n    return 1\n")
    _write(tmp_path, "src/pkg_b/__init__.py", "")
    _write(tmp_path, "src/pkg_b/utils.py", "def b() -> int:\n    return 2\n")

    ws = Workspace(tmp_path)
    resolved = resolve_target_module(ws, target_file="src/pkg_a/utils.py")
    assert resolved.generated_test_path == "tests/test_pkg_a_utils_generated.py"


def test_resolve_conflict_when_generated_test_already_exists(tmp_path: Path) -> None:
    _write(tmp_path, "calc.py", "def add(x: int, y: int) -> int:\n    return x + y\n")
    _write(tmp_path, "tests/test_calc_generated.py", "def test_old():\n    assert True\n")

    ws = Workspace(tmp_path)
    with pytest.raises(TestGenerationError) as exc_info:
        resolve_target_module(ws, target_file="calc.py")
    assert exc_info.value.code == "test_file_exists_conflict"
    assert exc_info.value.status == "blocked"


@pytest.mark.parametrize(
    "bad_target",
    [
        "",
        "../outside.py",
        "sub/../../escape.py",
        "/etc/passwd.py",
        "C:\\temp\\evil.py",
        "C:evil.py",
        ".env",
        "secrets/server.pem",
        ".ssh/id_rsa",
        "audit_log.jsonl",
        "README.md",
        "missing_file.py",
        "tests/test_existing.py",
        "pkg/foo_test.py",
        "tests/conftest.py",
    ],
)
def test_resolve_rejects_unsafe_missing_non_py_and_test_paths(tmp_path: Path, bad_target: str) -> None:
    _write(tmp_path, "README.md", "# docs\n")
    _write(tmp_path, "tests/test_existing.py", "def test_ok(): pass\n")
    _write(tmp_path, "pkg/foo_test.py", "def test_ok(): pass\n")
    _write(tmp_path, "tests/conftest.py", "")
    _write(tmp_path, ".env", "SECRET=1\n")

    ws = Workspace(tmp_path)
    with pytest.raises(TestGenerationError) as exc_info:
        resolve_target_module(ws, target_file=bad_target)
    assert exc_info.value.code == "invalid_target_module"


def test_resolve_rejects_mismatched_file_and_dotted_module(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "x = 1\n")
    _write(tmp_path, "b.py", "x = 2\n")
    ws = Workspace(tmp_path)
    with pytest.raises(TestGenerationError) as exc_info:
        resolve_target_module(ws, target_file="a.py", dotted_module="b")
    assert exc_info.value.code == "invalid_target_module"


def test_zero_import_execution_proof(tmp_path: Path) -> None:
    """Analyzer must parse modules via ast.parse only and never execute module top-level code."""
    _write(
        tmp_path,
        "explosive.py",
        (
            "import nonexistent_module_that_cannot_be_imported\n"
            "raise RuntimeError('boom if imported or executed!')\n\n"
            "def safe_add(a: int, b: int) -> int:\n"
            "    return a + b\n"
        ),
    )
    ws = Workspace(tmp_path)
    analysis = analyze_python_module(ws, target_file="explosive.py")
    assert [f.name for f in analysis.public_functions] == ["safe_add"]


def test_analyze_extracts_symbols_branches_exceptions_io_and_conventions(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "pyproject.toml",
        '[tool.pytest.ini_options]\npythonpath = ["src", "."]\n',
    )
    _write(
        tmp_path,
        "tests/conftest.py",
        (
            "import pytest\n\n"
            "@pytest.fixture(scope='module')\n"
            "def sample_config():\n"
            "    return {'env': 'test'}\n"
        ),
    )
    _write(
        tmp_path,
        "tests/test_other.py",
        "from app.service import ping\n\ndef test_ping():\n    assert ping() == 'pong'\n",
    )
    _write(tmp_path, "src/app/__init__.py", "")
    _write(tmp_path, "src/app/remote.py", "def notify(msg: str) -> None:\n    pass\n")
    _write(
        tmp_path,
        "src/app/service.py",
        (
            "import os\n"
            "import sqlite3\n"
            "import subprocess\n"
            "import time\n"
            "import urllib.request\n"
            "from pathlib import Path\n"
            "from .remote import notify\n\n"
            "__all__ = ['process_order', 'OrderClient', '_exported_helper']\n\n"
            "def _private_ignored() -> None:\n"
            "    pass\n\n"
            "def _exported_helper(x: int = 1, *args: int, flag: bool = False, **kw: str) -> int:\n"
            "    return x if flag else 0\n\n"
            "async def process_order(order_id: str, /, retries: int = 2) -> str:\n"
            "    \"\"\"Process an order.\"\"\"\n"
            "    if not order_id or retries < 0:\n"
            "        raise ValueError('bad order')\n"
            "    elif order_id == 'skip':\n"
            "        return 'skipped'\n"
            "    for attempt in range(retries):\n"
            "        try:\n"
            "            token = os.getenv('API_TOKEN')\n"
            "            _ = os.environ['APP_MODE']\n"
            "            with urllib.request.urlopen('https://example.com') as resp:\n"
            "                data = resp.read()\n"
            "            Path('out.txt').write_text('ok')\n"
            "            with open('log.txt', 'w') as fh:\n"
            "                fh.write(token or '')\n"
            "            sqlite3.connect(':memory:')\n"
            "            subprocess.run(['echo', 'hi'], check=True)\n"
            "            time.sleep(0.1)\n"
            "            notify(order_id)\n"
            "            return str(data)\n"
            "        except OSError:\n"
            "            continue\n"
            "    while False:\n"
            "        pass\n"
            "    match order_id:\n"
            "        case 'a':\n"
            "            return 'a'\n"
            "    return 'done'\n\n"
            "class OrderClient:\n"
            "    def __init__(self, endpoint: str) -> None:\n"
            "        self.endpoint = endpoint\n\n"
            "    def _secret(self) -> None:\n"
            "        pass\n\n"
            "    def fetch(self) -> str:\n"
            "        return self.endpoint\n"
        ),
    )

    ws = Workspace(tmp_path)
    analysis = analyze_python_module(ws, dotted_module="app.service")

    assert analysis.exports == ["process_order", "OrderClient", "_exported_helper"]
    fn_names = [f.name for f in analysis.public_functions]
    assert fn_names == ["_exported_helper", "process_order"]
    assert "_private_ignored" not in fn_names

    helper_info = analysis.public_functions[0]
    assert [p.kind for p in helper_info.parameters] == [
        "positional_or_keyword",
        "var_positional",
        "keyword_only",
        "var_keyword",
    ]

    proc_info = analysis.public_functions[1]
    assert proc_info.is_async is True
    assert proc_info.parameters[0].kind == "positional_only"
    assert proc_info.parameters[1].has_default is True
    assert proc_info.parameters[1].default_repr == "2"

    assert len(analysis.public_classes) == 1
    cls_info = analysis.public_classes[0]
    assert cls_info.name == "OrderClient"
    assert [m.name for m in cls_info.methods] == ["__init__", "fetch"]

    branch_kinds = {b.kind for b in analysis.branches}
    assert {"if", "elif", "for", "while", "try", "except", "ternary", "bool_op", "match"}.issubset(branch_kinds)

    assert len(analysis.raised_exceptions) == 1
    assert analysis.raised_exceptions[0].exception_type == "ValueError"
    assert "not order_id" in analysis.raised_exceptions[0].condition_hint

    io_kinds = {d.kind for d in analysis.io_dependencies}
    assert {"network", "subprocess", "filesystem", "database", "env", "time", "collaborator"}.issubset(io_kinds)
    mock_targets = {d.suggested_mock_target for d in analysis.io_dependencies}
    assert "urllib.request.urlopen" in mock_targets
    assert "app.service.notify" in mock_targets

    assert analysis.existing_conventions.conftest_files == ["tests/conftest.py"]
    assert analysis.existing_conventions.existing_test_files == ["tests/test_other.py"]
    assert analysis.existing_conventions.import_style == "from_import"
    assert any(f.name == "sample_config" and f.scope == "module" for f in analysis.existing_conventions.fixtures)
    assert "def test_ping" in analysis.existing_conventions.sample_test_snippet


def test_analyze_symbol_groups_balanced_and_bounded(tmp_path: Path) -> None:
    funcs = []
    for i in range(7):
        ifs = "\n".join(f"    if x == {j}: return {j}" for j in range(i + 1))
        funcs.append(f"def f{i}(x: int) -> int:\n{ifs}\n    return -1\n")
    _write(tmp_path, "many.py", "\n".join(funcs))

    ws = Workspace(tmp_path)
    analysis = analyze_python_module(ws, target_file="many.py", max_symbols_per_group=3)
    assert len(analysis.symbol_groups) == 3
    assert all(1 <= len(g.symbols) <= 3 for g in analysis.symbol_groups)
    flattened = [s for g in analysis.symbol_groups for s in g.symbols]
    assert sorted(flattened) == [f"f{i}" for i in range(7)]


def test_analyze_target_symbols_filter_and_missing_symbol_error(tmp_path: Path) -> None:
    _write(tmp_path, "mod.py", "def alpha():\n    return 1\n\ndef beta():\n    return 2\n")
    ws = Workspace(tmp_path)

    filtered = analyze_python_module(ws, target_file="mod.py", target_symbols=["beta"])
    assert [s for g in filtered.symbol_groups for s in g.symbols] == ["beta"]

    with pytest.raises(TestGenerationError) as exc_info:
        analyze_python_module(ws, target_file="mod.py", target_symbols=["nonexistent"])
    assert exc_info.value.code == "symbol_not_found"


def test_analyze_syntax_error_in_target(tmp_path: Path) -> None:
    _write(tmp_path, "broken.py", "def broken(:\n    pass\n")
    ws = Workspace(tmp_path)
    with pytest.raises(TestGenerationError) as exc_info:
        analyze_python_module(ws, target_file="broken.py")
    assert exc_info.value.code == "syntax_error_in_target"
