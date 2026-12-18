"""Real T03 subprocesses/patches; scripted models only for deterministic assertions."""

import time
from pathlib import Path

import pytest

from agent_system.core.contracts import IssueRequest, RunTestsInput
from agent_system.core.llm.client import FakeLLM
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixConfig, BugFixRequest
from agent_system.subagents.bugfix_agent.backend import T03RepairBackend
from agent_system.subagents.bugfix_agent.contracts import PatchCommand, TestCommand
from agent_system.subagents.issue_agent.tools.registry import default_registry
from agent_system.subagents.issue_agent.tools.run_tests import run_tests

DIFF = "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "tests").mkdir()
    (root / "tests/test_calc.py").write_text(
        "from calc import add\ndef test_add():\n    assert add(1, 2) == 3\n"
        "def test_baseline():\n    assert add(2, 0) == 2\n"
    )
    registry = default_registry.for_workspace(root, run_id="real-t03")
    registry.audit_logger = AuditLogger(tmp_path / "audit.jsonl")
    backend = T03RepairBackend(root, "real-t03", registry=registry,
                               require_network_namespace=False)
    return root, backend


def request(root):
    return BugFixRequest(issue=IssueRequest(
        title="Bug in calc.py add", description="calc.py add(1, 2) returns -1 instead of 3",
        repo_path=str(root),
    ))


def hypothesis(messages):
    # Citation is real read evidence, not a forged fixture location.
    import re
    citation = re.search(r'(?<![\w./-])calc\.py:L\d+', messages[-1].content).group()
    return {"root_cause": "add subtracts instead of adding", "files": ["calc.py"],
            "evidence": [citation]}


def test_real_repair_reads_patches_runs_pytest_and_reports(setup):
    root, backend = setup
    llm = FakeLLM([hypothesis, {"diff": DIFF}])
    report = BugFixAgent(llm, backend).run(request(root))
    assert report.status == "success", report.model_dump()
    assert report.full_suite.passed and report.regressions == []
    assert report.diff == DIFF
    assert "return a + b" in (root / "calc.py").read_text()
    assert any(step["step"] == "skill_start" for step in report.trace)
    assert "apply_patch" in backend.registry.audit_logger.path.read_text()


def test_run_relative_diff_contains_new_reproduction_test(setup):
    root, backend = setup
    patch = "--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,3 @@\n+from calc import add\n+def test_repro():\n+    assert add(1, 2) == 3\n"
    assert backend.get_diff(timeout=2) == ""
    assert backend.apply_patch(PatchCommand(diff=patch, timeout=5)).applied
    assert "+++ b/tests/test_repro.py" in backend.get_diff(timeout=2)
    targeted = backend.run_tests(TestCommand(selector=["tests/test_repro.py"], timeout=10))
    assert "assert add(1, 2) == 3" in targeted.failure_details["tests.test_repro::test_repro"]
    suite = backend.run_tests(TestCommand(timeout=10))
    assert targeted.failed_ids <= suite.failed_ids
    assert backend.apply_patch(PatchCommand(diff=DIFF, timeout=5)).applied
    assert backend.run_tests(TestCommand(timeout=10)).passed
    assert "+++ b/calc.py" in backend.get_diff(timeout=2)


def test_agent_creates_failing_reproduction_then_repairs(setup):
    root, backend = setup
    (root / "tests/test_calc.py").write_text("def test_existing():\n    assert True\n")
    backend.snapshot.original = backend.snapshot.read(timeout=2)
    reproduction = "--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,3 @@\n+from calc import add\n+def test_repro():\n+    assert add(1, 2) == 3\n"
    llm = FakeLLM([{"diff": reproduction, "selector": ["tests/test_repro.py"]},
                   hypothesis, {"diff": DIFF}])
    report = BugFixAgent(llm, backend).run(request(root))
    assert report.status == "success", report.model_dump()
    assert report.reproduction.failed_ids and report.full_suite.passed
    assert report.reproduction_tests == ["tests/test_repro.py"]
    assert set(report.files_changed) == {"calc.py", "tests/test_repro.py"}


def test_generated_reproduction_times_out_then_passes_after_source_fix(setup):
    root, backend = setup
    (root / "calc.py").write_text("def add(a, b):\n    while b:\n        pass\n    return a\n")
    (root / "tests/test_calc.py").write_text(
        "from calc import add\ndef test_existing():\n    assert add(2, 0) == 2\n"
    )
    backend.snapshot.original = backend.snapshot.read(timeout=2)
    repro = ("--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,3 @@\n"
             "+from calc import add\n+def test_hang():\n+    assert add(1, 2) == 3\n")
    fix = ("--- a/calc.py\n+++ b/calc.py\n@@ -1,4 +1,2 @@\n def add(a, b):\n"
           "-    while b:\n-        pass\n-    return a\n+    return a + b\n")
    llm = FakeLLM([{"diff": repro, "selector": ["tests/test_repro.py"]}, hypothesis, {"diff": fix}])
    report = BugFixAgent(llm, backend, config=BugFixConfig(test_timeout_seconds=4)).run(request(root))
    assert report.status == "success", report.next_steps
    assert report.reproduction.status == "timeout" and not report.regressions
    assert report.target_test.passed and report.full_suite.passed


def test_real_unsolved_bug_stops_with_attempts_and_next_steps(setup):
    root, backend = setup
    wrong = DIFF.replace("return a + b", "return a * b")
    llm = FakeLLM([hypothesis, {"diff": wrong}])
    report = BugFixAgent(llm, backend, config=BugFixConfig(max_iterations=1)).run(request(root))
    assert report.status == "failed" and report.stop_reason == "iteration_limit"
    assert len(report.iterations) == 1 and report.rejected_hypotheses and report.next_steps
    assert report.iterations[0].test_result.failed_ids


def test_real_regression_prevents_success(setup):
    root, backend = setup
    # Repairs the reported input, but breaks the previously passing add(2, 0).
    wrong = DIFF.replace("return a + b", "return 3")
    llm = FakeLLM([hypothesis, {"diff": wrong}])
    report = BugFixAgent(llm, backend, config=BugFixConfig(max_iterations=1)).run(request(root))
    assert report.status == "failed"
    assert any("test_baseline" in item for item in report.regressions)


def test_real_timeout_stops_agent_without_model_or_retry(setup):
    root, backend = setup
    (root / "tests/test_hang.py").write_text("import time\ndef test_hang():\n    time.sleep(60)\n")
    # Capture new run starting state after the host installs its test fixture.
    backend.snapshot.original = backend.snapshot.read(timeout=2)
    llm = FakeLLM(["unused"])
    started = time.monotonic()
    report = BugFixAgent(llm, backend, config=BugFixConfig(test_timeout_seconds=1)).run(request(root))
    assert report.stop_reason == "test_timeout"
    assert llm.call_count == 0 and time.monotonic() - started < 12


def test_existing_assertion_patch_is_blocked(setup):
    root, backend = setup
    patch = "--- a/tests/test_calc.py\n+++ b/tests/test_calc.py\n@@ -3 +3 @@\n-    assert add(1, 2) == 3\n+    assert True\n"
    with pytest.raises(ValueError, match="Existing tests"):
        backend.apply_patch(PatchCommand(diff=patch, timeout=5))
    assert backend.get_diff(timeout=2) == ""


def test_sensitive_symlink_patch_is_blocked(setup, tmp_path):
    root, backend = setup
    outside = tmp_path / "outside.py"
    outside.write_text("x = 1\n")
    (root / "alias.py").symlink_to(outside)
    with pytest.raises(ValueError):
        backend.apply_patch(PatchCommand(
            diff="--- a/alias.py\n+++ b/alias.py\n@@ -1 +1 @@\n-x = 1\n+x = 2\n", timeout=5,
        ))
    assert outside.read_text() == "x = 1\n"


def test_dependency_change_requires_real_hitl(setup):
    root, backend = setup
    (root / "pyproject.toml").write_text('[project]\nname = "original"\n')
    patch = '--- a/pyproject.toml\n+++ b/pyproject.toml\n@@ -2 +2 @@\n-name = "original"\n+name = "changed"\n'
    with pytest.raises(ApprovalRequired):
        backend.apply_patch(PatchCommand(diff=patch, timeout=5))
    assert '"original"' in (root / "pyproject.toml").read_text()


def test_per_test_status_and_multiple_selectors_are_stable(setup):
    root, backend = setup
    (root / "tests/test_skip.py").write_text(
        'import pytest\n@pytest.mark.skip(reason="skip")\ndef test_skip(): pass\n'
        '@pytest.mark.xfail\ndef test_xfail(): assert False\n'
    )
    out = run_tests(RunTestsInput(repo_path=str(root), selector=["tests/test_calc.py", "tests/test_skip.py"]))
    assert sorted(out.outcomes.values()) == ["failed", "passed", "skipped", "xfailed"]
    subset = backend.run_tests(TestCommand(selector=["tests/test_calc.py::test_baseline"], timeout=10))
    assert set(subset.outcomes) <= set(out.outcomes)


def test_required_network_namespace_fails_closed(setup, monkeypatch):
    from agent_system.subagents.issue_agent.tools import run_tests as module
    root, _ = setup
    monkeypatch.setattr(module, "_unshare_works", lambda: False)
    result = run_tests(RunTestsInput(repo_path=str(root), require_network_namespace=True))
    assert result.status == "error" and not result.outcomes


def test_diff_never_truncates_and_does_not_include_credentials(setup):
    root, backend = setup
    (root / ".env").write_text("SECRET=private-credential\n")
    assert backend.get_diff(timeout=2) == ""
    (root / "large.txt").write_text("a" * 210_000)
    with pytest.raises(ValueError, match="refusing truncation"):
        backend.get_diff(timeout=2)


def test_git_hooks_cannot_be_written_by_repair(setup):
    root, backend = setup
    with pytest.raises(ValueError, match="relative workspace path"):
        backend.apply_patch(PatchCommand(
            diff="--- /dev/null\n+++ b/.git/hooks/pre-commit\n@@ -0,0 +1 @@\n+echo unsafe\n", timeout=5,
        ))
    assert not (root / ".git/hooks/pre-commit").exists()


def test_agent_applies_exact_line_replacement_with_t03(setup):
    root, backend = setup
    model = FakeLLM([hypothesis, {
        "path": "calc.py", "before": ["    return a - b"],
        "after": ["    result = a + b", "    return result"],
    }])
    report = BugFixAgent(model, backend).run(request(root))
    assert report.status == "success", report.next_steps
    assert report.full_suite.passed and report.lines_changed == 3
    assert "result = a + b" in (root / "calc.py").read_text()


def test_real_exception_points_to_workspace_implementation(setup):
    root, backend = setup
    (root / "calc.py").write_text("def add(a, b):\n    raise ValueError('invalid inputs')\n")
    result = backend.run_tests(TestCommand(selector=["tests/test_calc.py"], timeout=10))
    assert "calc.py:L2" in result.source_locations
    assert all(not path.startswith("/") for path in result.source_locations)


def test_diff_compares_logical_lines_across_eol_styles(setup):
    root, backend = setup
    path = root / "calc.py"
    path.write_bytes(b"def add(a, b):\r\n    return a - b\r\n")
    backend.snapshot.original = backend.snapshot.read(timeout=2)
    path.write_bytes(b"def add(a, b):\n    return a + b\n")
    assert backend.get_diff(timeout=2) == DIFF

    path.write_bytes(b"def add(a, b):\n    return a - b\n")
    assert "+++ b/calc.py" in backend.get_diff(timeout=2)

    path.write_bytes(b"def add(a, b):\n    return a + b")
    assert backend.get_diff(timeout=2).endswith("+    return a + b\n\\ No newline at end of file\n")


def test_caught_name_error_and_regression_outside_original_selector(setup):
    root, backend = setup
    (root / "calc.py").write_text(
        "import json\n"
        "def distance(values):\n"
        "    result = []\n"
        "    try:\n"
        "        for value in values:\n"
        "            result.append(math.sqrt(value))\n"
        "    except Exception as exc:\n"
        "        print(exc)\n"
        "    return result\n"
    )
    (root / "tests/test_calc.py").write_text(
        "from calc import distance\ndef test_valid():\n    assert distance([4]) == [2]\n"
    )
    (root / "tests/test_batch.py").write_text(
        "from calc import distance\ndef test_invalid_second():\n    assert distance([4, -1]) == []\n"
    )
    backend.snapshot.original = backend.snapshot.read(timeout=3)
    req = request(root)
    req.issue.title = "Repair distance() in calc.py"
    req.issue.description = "distance([4]) should return [2]. Invalid input should yield an empty list."
    req.selector = ["tests/test_calc.py"]

    def diagnose(messages):
        prompt = messages[-1].content
        assert 'undefined_names_in_pytest_output\n["math"]' in prompt
        assert "1 | import json" in prompt
        return {"root_cause": "Missing module binding", "files": ["calc.py"], "evidence": ["calc.py:L6"]}

    def retry(messages):
        prompt = messages[-1].content
        assert "regressions_to_fix" in prompt and "current_suite" in prompt
        assert "test_invalid_second" in prompt and "assert distance([4, -1]) == []" in prompt
        assert "original_failures_now_passing" in prompt
        return {"root_cause": "Partial results survive validation failure", "files": ["calc.py"],
                "evidence": ["calc.py:L8"]}

    llm = FakeLLM([
        diagnose, {"edits": [{"path": "calc.py", "start_line": 1, "after": ["import json", "import math"]}]},
        retry, {"edits": [{"path": "calc.py", "start_line": 9, "after": ["        return []"]}]},
    ])
    report = BugFixAgent(llm, backend).run(req)
    assert report.status == "success", report.next_steps
    assert report.iterations[0].target_test.passed
    assert report.iterations[0].regressions == ["tests.test_batch::test_invalid_second"]
    assert len(report.iterations) == 2 and report.full_suite.passed
    assert report.regressions == []


@pytest.mark.parametrize("accept", [True, False])
def test_repeated_batch_mutation_requires_model_choice_and_real_tests(setup, accept):
    root, backend = setup
    (root / "calc.py").write_text(
        "import json\n"
        "def convert(records):\n"
        "    result = []\n"
        "    try:\n"
        "        for x in records:\n"
        "            if not math.isfinite(x):\n"
        "                raise ValueError\n"
        "            result.append(x)\n"
        "        for x in records:\n"
        "            result.append(x)\n"
        "    except Exception as exc:\n"
        "        print(exc)\n"
        "    return result\n"
    )
    (root / "tests/test_calc.py").write_text(
        "from calc import convert\ndef test_ok():\n    assert convert([3]) == [3]\n"
        "def test_partial():\n    assert convert([3, float('inf')]) == []\n"
    )
    backend.snapshot.original = backend.snapshot.read(timeout=3)
    req = request(root)
    req.issue.title = "Fix convert() in calc.py"
    req.issue.description = "Reject the whole list if one value is invalid. Return valid input only once."

    def choose(messages):
        assert "use_candidate" in messages[-1].content
        assert "import math" in messages[-1].content
        return {"use_candidate": accept}

    replies = [{"root_cause": "missing math import and duplicate append",
                "files": ["calc.py"], "evidence": ["calc.py:L6"]}, choose]
    if not accept:
        replies.append({"edits": [{"path": "calc.py", "start_line": 1, "after": ["import json", "import math"]}]})
    report = BugFixAgent(FakeLLM(replies), backend, config=BugFixConfig(max_iterations=1)).run(req)
    assert report.status == ("success" if accept else "failed"), report.next_steps
    assert (root / "calc.py").read_text().count("result.append(x)") == (1 if accept else 2)
    assert (root / "calc.py").read_text().count("import math") == 1
    assert any(step["step"] == "bugfix_candidate" and step["kind"] == "defer_duplicate_write"
               for step in report.trace) == accept
