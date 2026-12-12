"""A correction has a single owner, a bounded retry and a recoverable preimage."""
from pathlib import Path
from types import SimpleNamespace

import pytest
from unidiff import PatchSet

from agent_system.core.llm.client import OpenAICompatibleClient
from agent_system.subagents.bugfix_agent.contracts import TestRun
from agent_system.subagents.feature_agent import correction
from agent_system.subagents.feature_agent.proposers import LLMStepProposer, ProposedStep, _render_diff
from agent_system.subagents.feature_agent.python_edits import PythonFile
from agent_system.subagents.issue_agent.tools.apply_patch import _apply_hunks
from tests.feature_support import LOG_FILE, LocalBackend, ScriptedPlanner, make_repo
from tests.unit.test_feature_agent import Interrupt, make_agent, request_for

OLD = "def count():\n    return 0\n"
FIRST = OLD.replace("0", "1")
FINAL = OLD.replace("0", "2")


class Proposal(LLMStepProposer):
    def propose(self, *args, **kwargs):
        return ProposedStep(_render_diff(LOG_FILE, OLD, FIRST), "change count")


@pytest.mark.parametrize("mode", ["pass", "interrupt", "drift", "bad_signature", "still_fails"])
def test_correct_failed_step(tmp_path, monkeypatch, mode):
    repo = make_repo(tmp_path / "repo")
    (repo / LOG_FILE).write_text(OLD)
    llm = OpenAICompatibleClient("offline", base_url="http://localhost")
    calls, writes, checks = [], [], []

    def complete(*args):
        calls.append(True)
        return SimpleNamespace(text=FINAL.replace("()", "(x)") if mode == "bad_signature" else FINAL)

    monkeypatch.setattr(correction, "_complete", complete)

    class Backend(LocalBackend):
        def run_tests(self, command):
            checks.append(True)
            fail = len(checks) > 1 and (mode == "still_fails" or len(checks) == 2)
            return TestRun(status="completed", outcomes={"tests/test_base.py::test_ok": "failed" if fail else "passed"})

        def apply_patch(self, command):
            result = super().apply_patch(command)
            writes.append(command.diff)
            if len(writes) == 2 and mode in {"interrupt", "drift"}:
                if mode == "drift":
                    (self.workspace_root / LOG_FILE).write_text("# external edit\n")
                raise Interrupt()
            return result

    agent = make_agent(tmp_path, llm=llm, planner=ScriptedPlanner(1), proposer=Proposal(llm), backend=Backend)
    if mode in {"interrupt", "drift"}:
        with pytest.raises(Interrupt):
            agent.start(request_for(repo), "recover")
        report = agent.resume("recover")
    else:
        report = agent.start(request_for(repo), "recover")
    assert len(calls) == 1
    assert (repo / LOG_FILE).read_text() == OLD
    assert len(writes) == (1 if mode == "bad_signature" else 2)
    if mode in {"drift", "still_fails", "bad_signature"}:
        assert report.status == "failed"
        assert report.stop_reason == ("patch_conflict" if mode == "drift" else "verification_failed")
    else:
        assert report.status == "completed" and len(checks) == 3
        assert Path(report.workspace, LOG_FILE).read_text() == FINAL
        assert _apply_hunks(OLD, PatchSet(report.plan.steps[0].patch)[0]) == FINAL


def test_infer_new_method_only_when_unambiguous():
    module = PythonFile("tree.py", "# comment\n" * 1500 + "class Tree:\n    pass\nclass Node:\n    pass\n")
    assert module.new_method_context("Add walk", "Tree.walk and Tree.walk")[0:2] == ("Tree", "walk")
    assert module.new_method_context("Add walk", "Tree.walk or Node.walk") is None
    assert module.new_method_context("Add another method", "Tree.walk") is None


def test_select_traceback_before_dispatcher_and_recognize_junit_modules():
    module = SimpleNamespace(path="pkg/model.py")
    handler = (None, module, "replace Model.walk", None, 4, 9, 2)
    cli = (None, module, "replace main", None, 20, 400, 9)
    key = lambda item: correction._rank_candidate(item, ["pkg/model.py:L9"], "main")
    assert max([cli, handler], key=key) == handler
    assert correction._failure_in_file("tests/test_api.py", {"tests.test_api.TestCLI::test_call"})
    assert not correction._failure_in_file("tests/test_api.py", {"tests.test_api_extra::test_call"})


def test_review_omits_masked_draft_and_protects_sensitive_preimage():
    draft = "def count():\n    token = next(items)\n    return 1\n"
    assert correction._review_source("app.py", "replace count", OLD, draft) == OLD
    assert correction._review_source("app.py", "replace count", "", draft) == "def count():\n    pass"
    assert correction._review_source("app.py", "replace count", draft, draft) is None


def test_unwrap_only_one_python_fence():
    code = correction._definition_text("```python\n    def count():\n        return 2\n```")
    assert code == FINAL.strip()
    with pytest.raises((ValueError, SyntaxError)):
        correction._signature(code + "\n" + FIRST)


def test_combine_only_adjacent_source_edits_with_identical_test_requirements():
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan
    from agent_system.subagents.feature_agent.proposers import _combine_adjacent_edits

    steps = [PlanStep(id=f"S{i}", title=f"Task {i}", files=[path]) for i, path in enumerate(
        ["a.py", "a.py", "a.py", "other.py", "a.py", "tests/test_a.py", "tests/test_a.py"])]
    steps[2].tests = ["tests/test_existing.py"]
    plan = TaskPlan(goal="Add API", steps=steps, acceptance_criteria=["Existing tests pass"])
    result = _combine_adjacent_edits(plan)
    assert [s.id for s in result.steps] == ["S0", "S2", "S3", "S4", "S5", "S6"]
    assert result.steps[0].title == "Task 0 / Task 1"
    assert result.steps[1].tests == ["tests/test_existing.py"]
    assert plan.steps[0].title == "Task 0"


def test_correction_accepts_one_structured_definition_only():
    import json

    assert correction._definition_text(json.dumps({"code": FINAL})) == FINAL.strip()
    for invalid in ({"code": FIRST, "other": "ignored"}, {"code": [FIRST]}, {"edits": []}):
        with pytest.raises(ValueError):
            correction._definition_text(json.dumps(invalid))


def test_class_outline_exposes_attribute_names_without_values():
    source = """class Tree:
    def __init__(self):
        self.children = []
        self._hidden = 'private value'
        self.label = 'example'
"""
    module = PythonFile("tree.py", "# comment\n" * 1500 + source)
    outline = module.new_method_context("Add Tree.walk")[2]
    assert "Instance fields: children, label" in outline
    assert all(term not in outline for term in ("_hidden", "private value", "example"))


def test_newly_generated_regression_can_use_only_unspent_source_retry():
    from agent_system.subagents.feature_agent.contracts import PlanStep

    active = PlanStep(id="check", title="test", files=["tests/test_api.py"], attempts=1)
    owner = PlanStep(id="api", title="implement", files=["api.py"], status="done")
    failures = {"tests.test_api::test_result"}
    assert correction.correction_budget(active, owner, failures, 2) is owner
    assert correction.correction_budget(active, owner, {"tests.test_other::test_result"}, 2) is None
    assert correction.correction_budget(active, owner, failures, 1) is None
    owner.attempts = 1
    assert correction.correction_budget(active, owner, failures, 2) is None
    active.attempts = 0
    assert correction.correction_budget(active, owner, failures, 2) is active
