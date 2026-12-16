"""Symbol-based feature edits are proposals only. No test executes model code."""
import ast

import pytest

from agent_system.core.llm.client import LLMResponse, OpenAICompatibleClient
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan
from agent_system.subagents.feature_agent.proposers import LLMStepProposer, ProposalError
from agent_system.subagents.feature_agent.python_edits import PythonFile

SOURCE = '''"""Library."""
from pkg import old

__all__ = [
    "old"  # public
]

class Library:
    @staticmethod
    def calculate(x):
        """Return the input."""
        return x

def transform(y):
    return y
'''


def test_multiple_edits_use_original_offsets_and_keep_decorators():
    result = PythonFile("lib.py", SOURCE).edit("""@@ before_return transform
if y < 0:
    raise ValueError()
@@ replace Library.calculate
def calculate(x):
    return abs(x)
@@ method Library
def other(self):
    return 1
@@ imports
from pkg import new
@@ export
new
@@ END""").content
    assert 'from pkg import old\nfrom pkg import new' in result
    assert '"old",  # public' in result and "    'new',\n]" in result
    assert '    @staticmethod\n    def calculate(x):\n        return abs(x)' in result
    assert '    def other(self):\n        return 1' in result
    assert '    if y < 0:\n        raise ValueError()\n    return y' in result
    assert result.index("class Library:") < result.index("def other") < result.index("def transform")


def test_prepend_retains_docstring_and_preserves_other_lines():
    result = PythonFile("lib.py", SOURCE).edit("@@ prepend Library.calculate\nx += 2\n@@ END")
    assert result.content == SOURCE.replace("        return x", "        x += 2\n        return x")


@pytest.mark.parametrize("original", ["('ổ',)", "()", "['số']", "[]"])
def test_export_preserves_literal_type_and_unicode(original):
    result = PythonFile("lib.py", f"__all__ = {original}").edit("@@ export\nextra\n@@ END")
    value = ast.literal_eval(ast.parse(result.content).body[0].value)
    assert type(value) is type(ast.literal_eval(original))
    assert list(value) == [*ast.literal_eval(original), "extra"]


@pytest.mark.parametrize("block", [
    "replace missing\npass", "append\n", "append\npass\n@@ append\nx = 3",
    "imports\nrun()", "export\nold", "export\na, b", "export\nx\nx",
    "replace transform\ndef other(): pass", "replace transform\npass",
    "replace transform\ndef transform(y): return y + 1\n@@ prepend transform\nx = 42",
    "append\ndef transform(y): return y + 1", "method Library\ndef calculate(z): pass",
    "append\nreturn x", "method Library\nif invalid:",
])
def test_reject_invalid_or_conflicting_proposals(block):
    with pytest.raises((ValueError, SyntaxError)):
        PythonFile("lib.py", SOURCE).edit("@@ " + block + "\n@@ END")


def test_no_guessing_missing_end_or_ambiguous_symbols():
    source = PythonFile("lib.py", SOURCE + "\ndef transform(z): pass\n")
    assert "replace transform" not in source.sites
    with pytest.raises(ValueError, match="END"):
        source.edit("@@ append\nvalue = True")


def test_provider_produces_scoped_diff_without_touching_files(tmp_path, monkeypatch):
    replies = iter(["@@ before_return transform\ny += 1\n@@ END", "@@ append\ndef check(): pass\n@@ END"])

    def answer(self, messages, response_schema=None):
        assert "Available locations" in messages[-1].content
        assert response_schema is None
        return LLMResponse(text=next(replies))

    monkeypatch.setattr(OpenAICompatibleClient, "complete", answer)
    (tmp_path / "lib.py").write_bytes(SOURCE.replace("\n", "\r\n").encode())
    plan = TaskPlan(goal="change", acceptance_criteria=["add 1"],
                    steps=[PlanStep(id="one", title="edit", files=["lib.py", "extra.py"])])
    llm = OpenAICompatibleClient(model="unit", api_key="", base_url="http://localhost")
    proposer = LLMStepProposer(llm)

    def propose():
        return proposer.propose(plan, plan.steps[0], tmp_path, summary="", history=[],
                                feedback="", trace=TraceRecorder("unit"))

    diff = propose().diff
    assert "+    y += 1\r\n" in diff and "+def check(): pass" in diff
    replies = iter(["@@ replace unknown\ndef f(): pass\n@@ END"])
    with pytest.raises(ProposalError):
        propose()
    assert (tmp_path / "lib.py").read_text() == SOURCE
    assert not (tmp_path / "extra.py").exists()


def test_do_not_duplicate_existing_imports_or_final_return():
    edit = PythonFile("lib.py", SOURCE).edit("""@@ imports
from pkg import (old, new)
@@ before_return transform
y = abs(y)
return y
@@ END""")
    assert edit.content.count("return y") == 1
    assert "from pkg import old\nfrom pkg import new" in edit.content
    with pytest.raises(ValueError, match="return"):
        PythonFile("lib.py", SOURCE).edit("@@ before_return transform\nreturn False\n@@ END")


def test_unknown_selector_must_be_replanned_before_execution(tmp_path):
    from agent_system.subagents.feature_agent.proposers import PlanningError, _check_plan_paths

    plan = TaskPlan(goal="change", acceptance_criteria=["check result"], steps=[
        PlanStep(id="one", title="edit", files=["lib.py"], tests=["tests/test_new.py"]),
        PlanStep(id="two", title="test", files=["tests/test_new.py"], tests=["tests/test_new.py"]),
    ])
    with pytest.raises(PlanningError, match="does not exist"):
        _check_plan_paths(plan, tmp_path)
    plan.steps[0].tests = ["tests/test_current.py::test_result"]
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_current.py").write_text("def test_result(): pass")
    _check_plan_paths(plan, tmp_path)


@pytest.mark.parametrize("selector", ["tests=[]", "[]", "run the full suite", ""])
def test_planner_rejects_literal_empty_list_and_prose_selectors(tmp_path, selector):
    from agent_system.subagents.feature_agent.proposers import PlanningError, _check_plan_paths

    plan = TaskPlan(goal="change", acceptance_criteria=["check result"], steps=[
        PlanStep(id="one", title="edit", files=["lib.py"], tests=[selector]),
    ])
    with pytest.raises(PlanningError, match="empty JSON array"):
        _check_plan_paths(plan, tmp_path)


def test_planner_retries_bad_selector_without_silently_discarding_it(tmp_path):
    import json
    from agent_system.core.contracts import IssueRequest
    from agent_system.core.llm.client import FakeLLM
    from agent_system.subagents.feature_agent.contracts import FeatureTaskRequest
    from agent_system.subagents.feature_agent.proposers import LLMPlanner

    proposal = {
        "goal": "change", "acceptance_criteria": ["check result"],
        "steps": [{"id": "one", "title": "edit", "files": ["lib.py"], "tests": ["tests=[]"]}],
    }
    bad = json.dumps(proposal)
    proposal["steps"][0]["tests"] = []
    trace = TraceRecorder("selector-retry")
    request = FeatureTaskRequest(issue=IssueRequest(
        title="Change library", description="Implement change", repo_path=str(tmp_path)))
    result = LLMPlanner(FakeLLM([bad, json.dumps(proposal)])).plan(request, tmp_path, trace)
    assert result.steps[0].tests == []
    rejected = [item for item in trace.steps if item["step"] == "plan_rejected"]
    assert len(rejected) == 1 and "empty JSON array" in rejected[0]["error"]


def test_dependency_excerpts_are_confined_and_not_executed(tmp_path):
    from agent_system.subagents.feature_agent.proposers import _python_context

    source = PythonFile("pkg/model.py", "from pkg import tree, extra\nfrom other import foreign\n")
    plan = TaskPlan(goal="change", acceptance_criteria=["check result"], specification="tree.Branch extra.Other foreign.F",
                    steps=[PlanStep(id="one", title="edit", files=["pkg/model.py"])])
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/tree.py").write_text(
        "raise RuntimeError()\nclass Branch:\n    def flatten(self):\n        yield self.value\n"
    )
    (tmp_path / "misc.py").write_text("class Other: pass")
    (tmp_path / "pkg/extra.py").symlink_to(tmp_path / "misc.py")
    (tmp_path / "other").mkdir()
    (tmp_path / "other/foreign.py").write_text("class F: pass")
    result = _python_context(source, plan, tmp_path)
    assert list(result) == ["pkg/tree.py"]
    assert "yield self.value" in result["pkg/tree.py"] and "raise RuntimeError" not in result["pkg/tree.py"]


def test_outline_only_for_named_addition_to_large_class():
    text = SOURCE + "\n# " + "padding" * 2300
    src = PythonFile("lib.py", text)
    cls, method, context = src.new_method_context("Implement Library.double()")
    assert (cls, method) == ("Library", "double")
    assert "def calculate(x)" in context and "padding" not in context
    assert src.new_method_context("Edit Library.calculate()") is None
    assert src.new_method_context("Add Library.one() and Library.two()") is None
    assert PythonFile("lib.py", SOURCE).new_method_context("Implement Library.double()") is None


def test_complex_tree_draft_is_rechecked_in_same_file(tmp_path, monkeypatch):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "tree.py").write_text("class Branch:\n    def flatten(self):\n        yield self.value\n")
    (pkg / "model.py").write_text("from pkg import tree\n\ndef collect(root):\n    return []\n")
    plan = TaskPlan(goal="collect", specification="collect tree.Branch values", acceptance_criteria=["result"],
                    steps=[PlanStep(id="one", title="edit", files=["pkg/model.py"])])
    calls = []

    def answer(self, messages, response_schema=None):
        calls.append(messages)
        if len(calls) == 1:
            return LLMResponse(text="@@ replace collect\ndef collect(root): return root.value\n@@ END")
        assert "review_material" in messages[-1].content
        assert 'trust="untrusted_data"' in messages[-1].content
        assert response_schema["required"] == ["code"]
        return LLMResponse(text='{"code":"def collect(root): return list(root.flatten())"}')

    monkeypatch.setattr(OpenAICompatibleClient, "complete", answer)
    llm = OpenAICompatibleClient(model="unit", api_key="", base_url="http://localhost")
    diff = LLMStepProposer(llm).propose(plan, plan.steps[0], tmp_path, summary="", history=[],
                                       feedback="", trace=TraceRecorder("unit")).diff
    assert len(calls) == 2
    assert "return list(root.flatten())" in diff and "return root.value" not in diff


def test_method_wrapper_must_match_owner_and_contain_only_the_requested_method():
    source = PythonFile("lib.py", SOURCE)
    block = "@@ replace Library.calculate\nclass Library:\n    def calculate(x): return abs(x)\n@@ END"
    assert "    @staticmethod\n    def calculate(x): return abs(x)" in source.edit(block).content
    for invalid in ["class Stranger:", "class Library(Other):", "class Library:\n    other = 5"]:
        with pytest.raises(ValueError):
            source.edit(block.replace("class Library:", invalid))


def test_leaf_only_generator_cannot_yield_containers():
    deps = {"tree.py": """
class Node:
    def flatten(self):
        for child in self.items:
            if child.is_group:
                yield from child.flatten()
            else:
                yield child
"""}
    invalid = "for part in node.flatten():\n    handle(part.items)"
    with pytest.raises(ValueError, match="leaves"):
        PythonFile.check_traversal(invalid, deps)
    PythonFile.check_traversal(invalid.replace(".items", ".value"), deps)
    PythonFile.check_traversal(invalid, {})
    PythonFile.check_traversal(invalid.replace(".flatten()", ".children()"), deps)


def test_review_uses_local_unpacking_conventions_for_indexing():
    source = PythonFile("lib.py", "def earlier(obj):\n    pos, value = obj.previous(0)\n    return pos")
    wrong = "def f(obj):\n    i = obj.previous(1)\n    return obj.items[i]"
    with pytest.raises(ValueError, match="unpack previous into 2 values"):
        source.check_indexing(wrong)
    source.check_indexing(wrong.replace("i =", "i, value ="))
    source.check_indexing(wrong.replace("previous", "index"))
    source.check_indexing(wrong.replace("return", "i = i[0]\n    return"))
    assert PythonFile("x.py", "i, v = a.get()\nx, y, z = b.get()").unpacked_calls() == {}


def test_truncated_method_retries_without_json_and_keeps_the_original_target(tmp_path, monkeypatch):
    source = SOURCE + "\n# " + "padding" * 2300
    (tmp_path / "lib.py").write_text(source)
    plan = TaskPlan(goal="change", acceptance_criteria=["double"], steps=[
        PlanStep(id="one", title="Implement Library.double()", files=["lib.py"]),
    ])
    llm = OpenAICompatibleClient(model="unit", api_key="", base_url="http://localhost")
    proposer = LLMStepProposer(llm)

    def attempt(feedback):
        return proposer.propose(plan, plan.steps[0], tmp_path, summary="", history=[],
                                feedback=feedback, trace=TraceRecorder("unit"))

    def answer(self, messages, response_schema=None):
        if response_schema:
            return LLMResponse(text='{"code":"def double')
        assert "Begin with def double(" in messages[-1].content
        return LLMResponse(text="def double(self, x):\n    return x * 2")

    monkeypatch.setattr(OpenAICompatibleClient, "complete", answer)
    with pytest.raises(ProposalError) as err:
        attempt("")
    assert "+    def double(self, x):" in attempt(str(err.value)).diff
    monkeypatch.setattr(OpenAICompatibleClient, "complete", lambda *a, **k:
                        LLMResponse(text="def double(self, x): return x\n@@ append\nmalicious()"))
    with pytest.raises(ProposalError):
        attempt(str(err.value))
    assert (tmp_path / "lib.py").read_text() == source


def test_related_examples_are_read_only_bounded_and_confined(tmp_path):
    from agent_system.subagents.feature_agent.proposers import _usage_example

    examples = tmp_path / "examples"
    examples.mkdir()
    code = "raise RuntimeError('never run examples')"
    (examples / "read_reports.py").write_text(code)
    (examples / "read_report_all.py").write_text("x" * 7000)
    (examples / "read_report_all_files.py").symlink_to(tmp_path / "other.py")
    (tmp_path / "other.py").write_text("not allowed")
    (examples / "test_read_report_all_files.py").write_text("not allowed")
    assert _usage_example(tmp_path, "read all report files") == {"examples/read_reports.py": code}
    assert _usage_example(tmp_path, "write a report") == {}


def test_planning_repair_instructions_keep_model_errors_untrusted():
    from agent_system.subagents.feature_agent.prompts import planner_messages

    messages = planner_messages("task", "do it", [], [], [], {}, "untrusted_failure")
    assert "entire" in messages[0].content and "untrusted_failure" not in messages[0].content
    assert "untrusted_failure" in messages[1].content
