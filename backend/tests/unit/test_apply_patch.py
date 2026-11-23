"""Tests for apply_patch: atomicity, test-integrity guard, policy for the override flag."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_system.core.contracts import ApplyPatchInput
from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy
from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (tmp_path / "other.py").write_text("X = 1\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text(
        "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    return tmp_path


def run(repo: Path, diff: str, **kw):
    return apply_patch(ApplyPatchInput(repo_path=str(repo), diff=diff, **kw))


FIX = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""


def test_valid_patch_applies(repo: Path) -> None:
    out = run(repo, FIX)
    assert out.success, out.error
    assert out.files_changed == ["calc.py"]
    assert (out.lines_added, out.lines_removed) == (1, 1)
    assert (repo / "calc.py").read_text() == "def add(a, b):\n    return a + b\n"


def test_wrong_line_numbers_still_apply_by_context(repo: Path) -> None:
    out = run(repo, FIX.replace("-1,2 +1,2", "-40,2 +40,2"))
    assert out.success, out.error


def test_bad_hunk_leaves_every_file_unchanged(repo: Path) -> None:
    diff = FIX + """--- a/other.py
+++ b/other.py
@@ -1 +1 @@
-X = 999
+X = 2
"""
    out = run(repo, diff)
    assert not out.success
    assert "other.py" in out.error
    assert (repo / "calc.py").read_text() == "def add(a, b):\n    return a - b\n"
    assert (repo / "other.py").read_text() == "X = 1\n"


def test_garbage_diff_is_rejected(repo: Path) -> None:
    assert not run(repo, "not a diff").success


def test_create_and_delete_files(repo: Path) -> None:
    diff = """--- /dev/null
+++ b/new.py
@@ -0,0 +1 @@
+Y = 2
--- a/other.py
+++ /dev/null
@@ -1 +0,0 @@
-X = 1
"""
    out = run(repo, diff)
    assert out.success, out.error
    assert (repo / "new.py").read_text() == "Y = 2\n"
    assert not (repo / "other.py").exists()


def test_path_traversal_is_blocked(repo: Path) -> None:
    out = run(repo, "--- a/../evil.py\n+++ b/../evil.py\n@@ -0,0 +1 @@\n+boom\n")
    assert not out.success
    assert not (repo.parent / "evil.py").exists()


EDIT_ASSERT = """--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -2,4 +2,4 @@
 
 
 def test_add():
-    assert add(1, 2) == 3
+    assert add(1, 2) == -1
"""


def test_guard_blocks_modifying_assertion(repo: Path) -> None:
    out = run(repo, EDIT_ASSERT)
    assert not out.success
    assert "Test-integrity guard" in out.error
    assert "== 3" in (repo / "tests" / "test_calc.py").read_text()


def test_guard_blocks_deleting_assertion_and_test_function(repo: Path) -> None:
    diff = """--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1,5 +1 @@
 from calc import add
-
-
-def test_add():
-    assert add(1, 2) == 3
"""
    out = run(repo, diff)
    assert not out.success and "Test-integrity guard" in out.error


def test_guard_blocks_deleting_test_file(repo: Path) -> None:
    diff = """--- a/tests/test_calc.py
+++ /dev/null
@@ -1,5 +0,0 @@
-from calc import add
-
-
-def test_add():
-    assert add(1, 2) == 3
"""
    assert not run(repo, diff).success


def test_guard_allows_adding_new_test_file_and_assertions(repo: Path) -> None:
    diff = """--- /dev/null
+++ b/tests/test_new.py
@@ -0,0 +1,2 @@
+def test_new():
+    assert 1 == 1
"""
    assert run(repo, diff).success


def test_flag_bypasses_guard_but_policy_requires_approval(repo: Path) -> None:
    out = run(repo, EDIT_ASSERT, issue_says_test_is_wrong=True)
    assert out.success, out.error
    action = Action(
        action_type="apply_patch",
        payload={"input": {"repo_path": str(repo), "diff": EDIT_ASSERT, "issue_says_test_is_wrong": True}, "kwargs": {}},
    )
    assert SecurityPolicy(repo).classify(action).risk == RiskLevel.REQUIRES_APPROVAL


def test_policy_allows_plain_source_patch(repo: Path) -> None:
    action = Action(
        action_type="apply_patch",
        payload={"input": {"repo_path": str(repo), "diff": FIX, "issue_says_test_is_wrong": False}, "kwargs": {}},
    )
    assert SecurityPolicy(repo).classify(action).risk == RiskLevel.SAFE
