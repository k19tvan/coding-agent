"""Public Python import checks used by the UC06 reviewer."""

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.reviewer_agent import ReviewerAgent
from agent_system.subagents.reviewer_agent.import_impact import (
    import_line,
    module_name,
    renamed_function,
)


@pytest.mark.parametrize(("path", "expected"), [
    ("pkg/calc.py", "pkg.calc"),
    ("backend/src/pkg/calc.py", "pkg.calc"),
    ("src/pkg/reports/__init__.py", "pkg.reports"),
    ("src/__init__.py", None),
    ("src/bad-name/calc.py", None),
])
def test_module_name(path, expected):
    assert module_name(path) == expected


@pytest.mark.parametrize(("source", "consumer", "producer", "package"), [
    ("from .calc import total", "pkg.view", "pkg.calc", False),
    ("from ..calc import total as amount", "pkg.ui.view", "pkg.calc", False),
    ("from . import total", "pkg.view", "pkg", False),
    ("from .calc import total as amount", "pkg", "pkg.calc", True),
    ("from .. import total", "pkg.ui", "pkg", True),
])
def test_relative_import(source, consumer, producer, package):
    assert import_line(source, consumer, producer, "total", package=package) == 1


def test_import_line_points_to_original_symbol_in_multiline_import():
    source = "from pkg.calc import (\n    subtotal,\n    total as amount,\n)\n"
    assert import_line(source, "view", "pkg.calc", "total") == 3
    assert import_line(source, "view", "pkg.calc", "amount") is None


@pytest.mark.parametrize("source", [
    "from pkg.other import total",
    "from pkg.calc import amount as total",
    "from pkg.calc import *",
    "import pkg.calc as total",
    "def render():\n    from pkg.calc import total",
    "from ..pkg.calc import total",
    "from pkg.calc import (total,",
    "from pkg.calc import total\x00",
])
def test_skip_unrelated_nested_or_invalid_import(source):
    assert import_line(source, "pkg.view", "pkg.calc", "total") is None


def test_async_rename_requires_the_definition_line_in_the_diff():
    before = "async def total(): pass"
    after = "@cached\nasync def calculate_total(): pass"
    assert renamed_function(before, after, {2}) == ("total", "calculate_total", 2)
    assert renamed_function(before, after, {1}) is None


@pytest.mark.parametrize("shim", [
    "total = calculate_total",
    "class total: pass",
    "class Registry:\n    global total\n    total = calculate_total",
    "from .compat import total",
    "from .compat import legacy_total as total",
    "from .compat import *",
    "if legacy_enabled:\n    total = calculate_total",
    "if legacy_enabled:\n    def total(): return calculate_total()",
])
def test_skip_rename_when_old_name_may_still_be_exported(shim):
    after = f"def calculate_total(): pass\n{shim}"
    assert renamed_function("def total(): pass", after, {1}) is None


def test_skip_rename_with_dynamic_module_exports():
    shim = "\ndef __getattr__(name): return globals().get('calculate_total')"
    before = "def total(): pass" + shim
    after = "def calculate_total(): pass" + shim
    assert renamed_function(before, after, {1}) is None


@pytest.mark.parametrize(("before", "after"), [
    ("def _total(): pass", "def calculate_total(): pass"),
    ("def total(): pass", "def first(): pass\ndef second(): pass"),
    ("def total(): pass", "def total(): return 1"),
    ("def total(", "def calculate_total(): pass"),
    ("def total(): pass", "def calculate_total("),
])
def test_skip_private_ambiguous_or_invalid_rename(before, after):
    assert renamed_function(before, after, {1, 2}) is None


@pytest.mark.parametrize("after", [
    "def calculate_total(items):\n    total = sum(items)\n    return total",
    "async def calculate_total(items):\n    from .helpers import total\n    return total(items)",
    "def calculate_total(items): return sum(items)\nclass Invoice:\n    total = 0",
])
def test_local_name_does_not_keep_the_old_module_export(after):
    before = "def total(items): return sum(items)"
    assert renamed_function(before, after, {1, 2, 3}) == ("total", "calculate_total", 1)


@pytest.mark.parametrize("repair", [False, True])
def test_review_package_reexport_under_src(tmp_path, repair):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "calc.py").write_text("def total(): return 1\n", encoding="utf-8")
    (package / "__init__.py").write_text(
        "from .calc import (\n    total as amount,\n)\n", encoding="utf-8"
    )
    diff = """--- a/src/pkg/calc.py
+++ b/src/pkg/calc.py
@@ -1 +1 @@
-def total(): return 1
+def calculate_total(): return 1
"""
    if repair:
        diff += """--- a/src/pkg/__init__.py
+++ b/src/pkg/__init__.py
@@ -2 +2 @@
-    total as amount,
+    calculate_total as amount,
"""

    agent = ReviewerAgent(tmp_path, llm=FakeLLM([{"verdict": "approve", "findings": []}]))
    report = agent.review(diff)
    hits = [finding for finding in report.findings if finding.rule == "broken-python-import"]
    if repair:
        assert not hits
    else:
        finding, = hits
        assert (finding.file, finding.line) == ("src/pkg/calc.py", 1)
        assert "src/pkg/__init__.py:L2" in finding.message
        assert "'total' from 'pkg.calc'" in finding.message
