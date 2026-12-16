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


@pytest.mark.parametrize("mode", ["pass", "interrupt", "drift", "bad_signature", "still_fails", "traversal_retry",
                                  "syntax_retry", "json_retry"])
def test_correct_failed_step(tmp_path, monkeypatch, mode):
    repo = make_repo(tmp_path / "repo")
    (repo / LOG_FILE).write_text(OLD)
    llm = OpenAICompatibleClient("offline", base_url="http://localhost")
    calls, writes, checks = [], [], []

    def complete(*args):
        calls.append(True)
        if mode in {"syntax_retry", "json_retry"} and len(calls) == 1:
            return SimpleNamespace(text="def count():\nreturn 2" if mode == "syntax_retry" else '{"code":')
        if mode == "traversal_retry":
            if len(calls) == 1:
                return SimpleNamespace(text=(
                    "def count():\n    for item in items:\n"
                    "        if item.ttype is None:\n            continue\n"
                    "        if item.is_group:\n            visit(item)\n    return 2\n"
                ))
            assert "null category" in args[2][-1].content
        return SimpleNamespace(text=FINAL.replace("()", "(x)") if mode == "bad_signature" else FINAL)

    monkeypatch.setattr(correction, "_complete", complete)
    if mode == "traversal_retry":
        monkeypatch.setattr(correction, "_python_context", lambda *args: {"model.py": (
            "class Item:\n    def __init__(self, ttype):\n        self.ttype = ttype\n"
            "class Group(Item):\n    def __init__(self):\n"
            "        super().__init__(None, children)\n        self.is_group = True\n"
        )})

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

    agent = make_agent(tmp_path, llm=llm, planner=ScriptedPlanner(1), proposer=Proposal(llm),
                       backend=Backend, max_step_attempts=2)
    if mode in {"interrupt", "drift"}:
        with pytest.raises(Interrupt):
            agent.start(request_for(repo), "recover")
        report = agent.resume("recover")
    else:
        report = agent.start(request_for(repo), "recover")
    assert len(calls) == (2 if mode in {"traversal_retry", "syntax_retry", "json_retry", "bad_signature"} else 1)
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
    draft = "def count():\n    token = 'private-credential-value'\n    return 1\n"
    assert correction._review_source("app.py", "replace count", OLD, draft) == OLD
    assert correction._review_source("app.py", "replace count", "", draft) == "def count():\n    pass"
    assert correction._review_source("app.py", "replace count", draft, draft) is None


def test_review_preserves_token_iteration_code():
    draft = "def count():\n    token = next(items)\n    return 1\n"
    assert correction._review_source("app.py", "replace count", OLD, draft) == draft


def test_exhausted_draft_can_restart_from_clean_preimage_without_changing_signature():
    assert correction._review_source("app.py", "replace count", OLD, FIRST, regenerate=True) == OLD
    assert correction._review_source("app.py", "replace count", "", FIRST,
                                     regenerate=True) == "def count():\n    pass"
    assert correction._review_source("app.py", "replace count", "def count(x):\n    return x\n",
                                     FIRST, regenerate=True) is None


@pytest.mark.parametrize("operation, code, trimming, mutation", [
    ("replace StripSuffix.process", "return item.is_whitespace", True, False),
    ("replace Collect.walk", "return item.is_whitespace", False, False),
    ("replace Collect.walk", "return list(item.flatten())", False, False),
    ("replace Rename.walk", "item.value = list(item.flatten())[-1].value", False, True),
])
def test_algorithm_hints_do_not_leak_into_unrelated_read_only_traversal(operation, code, trimming, mutation):
    module = PythonFile("tree.py", "class Tree:\n    pass\n")
    hints = module.review_hints({"model.py": "def flatten(self):\n    yield self\n"},
                               f"@@ {operation}\ndef walk(item):\n    {code}\n@@ END")
    assert ("suffix" in hints) == trimming
    assert ("Mutate the relevant leaf" in hints) == mutation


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


def test_dependency_outline_distinguishes_instances_from_classes():
    source = """class Category(tuple):
    pass
Root = Category()
Leaf = Root.Leaf
api_token = 'private-credential'
client = connect('private-credential')
"""
    outline = PythonFile.api_excerpt(source, "Add a new filter")
    assert all(value in outline for value in ("class Category(tuple):", "Root = Category()", "Leaf = Root.Leaf"))
    assert "private-credential" not in outline


@pytest.mark.parametrize("specification, expected", [
    ("Add processing", ["pkg/tokens.py", "pkg/model.py"]),
    ("Use utils.normalize()", ["pkg/utils.py", "pkg/tokens.py"]),
])
def test_dependency_budget_prioritizes_explicit_and_frequently_used_namespaces(specification, expected):
    source = """from pkg import utils, model, tokens as T
def process():
    utils.first()
    utils.second()
    return model.Item(T.One), model.Item(T.Two), model.Item(T.Three), T.Four
"""
    assert list(PythonFile("pkg/process.py", source).dependencies(specification))[:2] == expected


def test_dependency_outline_preserves_constructors_and_helper_return_contracts():
    source = """class Item:
    def __init__(self, kind, value):
        self.kind = kind
        self.value = value
    def get_name(self):
        \"\"\"Return the display alias, not the underlying identity.\"\"\"
        return self.alias
    def get_real_name(self):
        \"\"\"Return the underlying identity.\"\"\"
        return self.value
"""
    outline = PythonFile.api_excerpt(source, "Implement traversal")
    assert "def __init__(self, kind, value)" in outline
    assert "self.kind = kind" in outline
    assert "Return the display alias, not the underlying identity." in outline
    assert "Return the underlying identity." in outline


def test_dependency_outline_preserves_membership_and_dynamic_attribute_protocols():
    source = """class Category(tuple):
    def __contains__(self, value):
        return value[:len(self)] == self
    def __getattr__(self, name):
        return Category(self + (name,))
"""
    outline = PythonFile.api_excerpt(source, "Use a category hierarchy")
    assert "def __contains__(self, value)" in outline and "value[:len(self)] == self" in outline
    assert "def __getattr__(self, name)" in outline and "Category(self + (name,))" in outline


@pytest.mark.parametrize("body, rejected", [
    ("use(T)\nfrom pkg import tokens as T", True),
    ("if enabled:\n    from pkg import tokens as T\nuse(T)", False),
    ("from pkg import tokens as T\nuse(T)", False),
    ("def later():\n    return T\nfrom pkg import tokens as T\nreturn later()", False),
    ("T = previous\nuse(T)\nfrom pkg import tokens as T", False),
    ("global T\nuse(T)\nfrom pkg import tokens as T", False),
])
def test_local_imports_do_not_shadow_module_bindings_before_use(body, rejected):
    from textwrap import indent
    module = PythonFile("app.py", "from pkg import tokens as T\n")
    code = "def process():\n" + indent(body, "    ") + "\n"
    if rejected:
        with pytest.raises(ValueError, match="Local import shadows module binding T"):
            module.check_scope(code)
    else:
        module.check_scope(code)


@pytest.mark.parametrize("body, rejected", [
    ("item = items[i]", True),
    ("if flag:\n    pending = True\nelse:\n    i += 1", True),
    ("if flag:\n    continue\ni += 1", True),
    ("if flag:\n    pending = True\ni += 1", False),
    ("if flag:\n    i += 1\n    continue\ni += 1", False),
    ("if flag:\n    break\ni += 1", False),
    ("if flag:\n    return\ni += 1", False),
    ("items.pop(i)", False),
    ("del items[i]", False),
    ("other = items\nother.pop(i)", False),
    ("consume(items)", False),
])
def test_index_loop_must_update_on_every_path_or_shrink_its_sequence(body, rejected):
    from textwrap import indent
    code = "def process(items):\n    i = 0\n    while i < len(items):\n" + indent(body, "        ") + "\n"
    module = PythonFile("app.py", "")
    if rejected:
        with pytest.raises(ValueError, match="Index loop can repeat"):
            module.edit("@@ append\n" + code + "@@ END")
    else:
        module.edit("@@ append\n" + code + "@@ END")


def test_index_progress_guard_does_not_assume_unknown_counter_or_closure_mutation():
    module = PythonFile("app.py", "")
    module.check_indexing("def process(items, i):\n    while i < len(items):\n        advance()\n")
    module.check_indexing(
        "def process(items):\n    def advance():\n        nonlocal i\n        i += 1\n"
        "    i = 0\n    while i < len(items):\n        advance()\n"
    )


def test_new_test_context_includes_existing_public_cli_usage(tmp_path):
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan
    from agent_system.subagents.feature_agent.proposers import _python_context

    (tmp_path / "pkg").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "pkg/cli.py").write_text("def main(args):\n    return args\n")
    public = ("def test_existing(tmp_path):\n    path = tmp_path / 'input.txt'\n"
              "    path.write_text('example')\n    assert cli.main([str(path)]) == 0\n")
    (tmp_path / "tests/test_cli.py").write_text(public)
    plan = TaskPlan(goal="Add an option", acceptance_criteria=["CLI accepts the option"],
                    steps=[PlanStep(id="cli", title="Add flag", files=["pkg/cli.py"], status="done")])
    examples = _python_context(PythonFile("tests/test_new.py", ""), plan, tmp_path)
    assert public in examples["tests/test_cli.py"]
    assert (tmp_path / "tests/test_cli.py").read_text() == public


def test_python_revision_receives_actual_target_not_unrelated_module_prefix(tmp_path, monkeypatch):
    import json
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.feature_agent import proposers
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan

    source = PythonFile("app.py", "# unrelated\n" * 700 + OLD)
    step = PlanStep(id="source", title="Fix count", files=["app.py"])
    plan = TaskPlan(goal="Correct count", steps=[step], acceptance_criteria=["count returns two"])
    calls = []

    def complete(client, trace, messages, schema):
        calls.append(messages)
        if len(calls) == 1:
            return SimpleNamespace(text="@@ replace count\n" + FIRST + "@@ END")
        assert OLD in messages[-1].content or json.dumps(OLD)[1:-1] in messages[-1].content
        return SimpleNamespace(text=json.dumps({"code": FINAL}))

    monkeypatch.setattr(proposers, "_complete", complete)
    monkeypatch.setattr(PythonFile, "review_hints", lambda *args: "Preserve the original contract")
    proposer = LLMStepProposer(OpenAICompatibleClient("offline", base_url="http://localhost"))
    edit = proposer._python_edit(source, plan, step, tmp_path, "", [], "", TraceRecorder("actual-source"))
    assert len(calls) == 2 and edit.content.endswith(FINAL)


@pytest.mark.parametrize("path, declaration, rejected", [
    ("pkg/__init__.py", "from pkg import local_api", True),
    ("src/pkg/__init__.py", "from pkg import local_api", True),
    ("pkg.py", "from pkg import local_api", True),
    ("pkg/__init__.py", "from pkg import helpers", False),
    ("pkg/__init__.py", "from pkg.helpers import local_api", False),
])
def test_local_exports_do_not_create_circular_self_imports(path, declaration, rejected):
    module = PythonFile(path, "import sys\n\n__all__ = []\n")
    response = (
        "@@ imports\n" + declaration +
        "\n@@ export\nlocal_api\n@@ append\ndef local_api():\n    return 42\n@@ END"
    )
    if rejected:
        with pytest.raises(ValueError, match="self-import"):
            module.edit(response)
    else:
        assert "def local_api():" in module.edit(response).content


@pytest.mark.parametrize("mode", ["initial", "malformed_diagnosis", "borrowed_budget", "attribute", "details",
                                  "complex_small_module"])
def test_large_module_correction_uses_public_failure_diagnosis_before_code(tmp_path, monkeypatch, mode):
    import json
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan

    regenerate = mode == "borrowed_budget"
    original, workspace = tmp_path / "original", tmp_path / "workspace"
    original.mkdir()
    workspace.mkdir()
    prefix = "# context\n" * 1500
    before, current = prefix + OLD, prefix + FIRST
    if mode == "attribute":
        current = prefix + "def count():\n    for item in items:\n        sub_tokens = item.tokens\n    return 1\n"
    if mode == "complex_small_module":
        prefix = ""
        before = OLD
        current = "def count():\n" + "    # implementation context\n" * 50 + "    return 1\n"
    (original / "app.py").write_text(before)
    (workspace / "app.py").write_text(current)
    step = PlanStep(id="source", title="Fix count", files=["app.py"], status="done" if regenerate else "doing",
                    patch=_render_diff("app.py", before, current))
    active = (PlanStep(id="tests", title="Verify count", files=["tests/test_app.py"],
                       status="doing", attempts=1) if regenerate else step)
    plan = TaskPlan(goal="Correct count", steps=[step, active] if regenerate else [step],
                    acceptance_criteria=["count returns two"])
    calls = []
    trace = TraceRecorder("diagnose-contract")
    if regenerate:
        trace.add("correction_diagnosis", file="app.py", symbol="count", diagnosis={
            "root_cause": "The changed branch violates the return contract",
            "repair_checks": ["Use the required return value without changing the signature"],
        })

    def complete(client, trace, messages, schema):
        calls.append(schema)
        if mode == "attribute":
            assert "sub_tokens = item.tokens" in messages[-1].content
            assert "[REDACTED]" not in messages[-1].content
        if mode == "details":
            assert "actual public traceback frame" in messages[-1].content
            assert "private_credential_value" not in messages[-1].content
        if "root_cause" in schema["properties"]:
            assert any("expected two but got one" in message.content for message in messages)
            if regenerate:
                assert '"regenerate_from_original_or_stub": false' in messages[-1].content
                assert "return 1" in messages[-1].content
            if mode == "malformed_diagnosis" and len(calls) == 1:
                return SimpleNamespace(text='{"root_cause": "Incorrect branch", "repair_checks": "wrong type"}')
            return SimpleNamespace(text=json.dumps({
                "root_cause": "The changed branch violates the return contract",
                "repair_checks": ["Use the required return value without changing the signature"],
            }))
        assert "The changed branch violates the return contract" in messages[-1].content
        return SimpleNamespace(text=FINAL)

    monkeypatch.setattr(correction, "_complete", complete)
    client = OpenAICompatibleClient("offline", base_url="http://localhost")
    fix = correction.propose_correction(
        client, plan, workspace, original,
        TestRun(status="completed", outcomes={"tests/test_app.py::test_count": "failed"},
                failures=["expected two but got one"],
                failure_details={"tests/test_app.py::test_count":
                                 "actual public traceback frame\napi_key=private_credential_value"}
                if mode == "details" else {}),
        trace, active=active, limit=2,
    )
    assert len(calls) == {"initial": 2, "malformed_diagnosis": 3, "borrowed_budget": 2, "attribute": 2,
                          "details": 2, "complex_small_module": 2}[mode]
    assert _apply_hunks(before, PatchSet(fix["net"])[0]) == prefix + FINAL
    assert (workspace / "app.py").read_text() == current


def test_labeled_json_dependency_context_preserves_bound_source_references():
    import json
    from agent_system.subagents.feature_agent.prompts import _block

    code = "def walk(items):\n    for item in items:\n        sub_tokens = item.tokens\n    return sub_tokens\n"
    block = _block("dependency_api", {"tree.py": code})
    assert json.loads(block.partition("\n")[2])["tree.py"] == code


def test_referenced_class_api_is_not_truncated_behind_unrelated_classes():
    noise = "".join(f"class Noise{i}:\n    def get_value(self):\n        return {'x' * 160!r}\n"
                    for i in range(30))
    target = "class Wanted:\n    def get_identity(self):\n        return self.identifier\n"
    excerpt = PythonFile.api_excerpt(noise + target, "Implement Wanted.walk")
    assert excerpt.startswith("class Wanted:")
    assert "return self.identifier" in excerpt
    assert len(excerpt) <= 4800


def test_dependency_api_keeps_inherited_contracts_and_complete_python_symbols():
    import ast
    from agent_system.core.redaction import redact_secrets

    source = (
        "class Names:\n"
        "    def get_parent_name(self):\n"
        f"        {'Return the parent identity. ' * 20!r}\n"
        "        return self.parent\n"
        "class Collection(Names):\n"
        "    def __init__(self, tokens=None):\n"
        "        self.tokens = tokens or []\n"
        "    def get_identifiers(self):\n"
        "        return iter(self.tokens)\n"
    )
    excerpt = PythonFile.api_excerpt(source, "Implement Collection.walk")
    ast.parse(excerpt)
    assert "class Names:" in excerpt and "def get_parent_name(" in excerpt
    assert "def get_identifiers(" in excerpt and "tokens=None" in excerpt
    assert "body omitted" in excerpt
    assert redact_secrets(excerpt) == excerpt


def test_new_regression_tests_receive_multiline_cli_positional_input_contract(tmp_path):
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan
    from agent_system.subagents.feature_agent.proposers import _python_context

    package = tmp_path / "pkg"
    package.mkdir()
    (package / "cli.py").write_text(
        "import argparse\n"
        "def main(args=None):\n    return create_parser().parse_args(args)\n"
        "def create_parser():\n    parser = argparse.ArgumentParser()\n"
        "    parser.add_argument(\n        'filenames', metavar='FILE', nargs='*',\n"
        "        help='input file paths')\n    return parser\n")
    plan = TaskPlan(goal="Add CLI option", acceptance_criteria=["Read input files"],
                    steps=[PlanStep(id="source", title="Update CLI", files=["pkg/cli.py"], status="done")])
    examples = _python_context(PythonFile("tests/test_cli_new.py", ""), plan, tmp_path)
    assert "CLI positional input contract" in examples["pkg/cli.py"]
    assert "'filenames'" in examples["pkg/cli.py"]
    assert "input file paths" in examples["pkg/cli.py"]


@pytest.mark.parametrize("expression", ["True", "result == expected or True", "result == expected and False"])
def test_feature_regression_tests_reject_constant_assertion_bypasses(tmp_path, expression):
    from agent_system.subagents.feature_agent.contracts import FileEdit, PlanStep, StepEdit
    from agent_system.subagents.feature_agent.proposers import ProposalError, build_step_diff

    path = "tests/test_new.py"
    step = PlanStep(id="test", title="Verify feature", files=[path])
    edit = StepEdit(edits=[FileEdit(path=path, content=f"def test_feature():\n    assert {expression}\n")])
    with pytest.raises(ProposalError, match="assertion|tautology|constant"):
        build_step_diff(step, edit, tmp_path)


def test_large_module_new_method_receives_existing_method_implementations(tmp_path, monkeypatch):
    import json
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.feature_agent import proposers
    from agent_system.subagents.feature_agent.contracts import PlanStep, TaskPlan

    source = PythonFile("pkg/tree.py", "# padding\n" * 1500 +
                        "class Tree:\n    def get_label(self):\n        return self.label\n")
    step = PlanStep(id="source", title="Implement Tree.walk", files=["pkg/tree.py"], status="doing")
    plan = TaskPlan(goal="Add tree walk", specification="Implement Tree.walk", steps=[step],
                    acceptance_criteria=["Return the existing label"])

    def complete(client, trace, messages, schema):
        assert "edited_module_api" in messages[-1].content
        assert "return self.label" in messages[-1].content
        return SimpleNamespace(text=json.dumps({"code": "def walk(self):\n    return self.get_label()"}))

    monkeypatch.setattr(proposers, "_complete", complete)
    client = OpenAICompatibleClient("offline", base_url="http://localhost")
    edit = LLMStepProposer(client)._python_edit(
        source, plan, step, tmp_path, "", [], "", TraceRecorder("method-api"))
    assert "def walk(self):" in edit.content


@pytest.mark.parametrize("guard, nullable, rejected", [
    ("item.ttype is None", True, True),
    ("item.ttype is None and not item.is_group", True, False),
    ("item.ttype is None", False, False),
])
def test_traversal_preserves_composites_with_a_proven_null_category(guard, nullable, rejected):
    api = """class Item:
    def __init__(self, ttype, value):
        self.ttype = ttype
class Group(Item):
    def __init__(self, children):
        super().__init__(None, children)
        self.is_group = True
""" if nullable else "class Group:\n    pass\n"
    code = f"""def walk(items):
    for item in items:
        if {guard}:
            continue
        if item.is_group:
            walk(item.children)
"""
    if rejected:
        with pytest.raises(ValueError, match="null category"):
            PythonFile.check_traversal(code, {"model.py": api})
    else:
        PythonFile.check_traversal(code, {"model.py": api})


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
