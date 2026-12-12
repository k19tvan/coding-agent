import pytest
from pydantic import ValidationError

from agent_system.subagents.feature_agent.contracts import FileEdit, PlanStep, StepEdit
from agent_system.subagents.feature_agent.proposers import ProposalError, build_step_diff, materialize


def test_edit_anchors_are_resolved_against_the_same_original():
    edit = FileEdit(path="a.py", replacements=[{"old": "a = 1", "new": "b = 2"},
                                               {"old": "b = 2", "new": "c = 3"}])
    assert materialize(edit, "a = 1\r\nb = 2\r\n") == "b = 2\nc = 3\n"


@pytest.mark.parametrize("anchors", [["missing"], ["x"], ["xy", "yz"]])
def test_stale_ambiguous_and_overlapping_edits_fail(anchors):
    edit = FileEdit(path="a.py", replacements=[{"old": s, "new": "1"} for s in anchors])
    with pytest.raises(ProposalError):
        materialize(edit, "xyzx")


def test_new_file_needs_content_and_existing_file_needs_valid_syntax(tmp_path):
    step = PlanStep(id="one", title="edit", files=["a.py"])
    edit = StepEdit(edits=[{"path": "a.py", "replacements": [{"old": "x", "new": "("}]}])
    with pytest.raises(ProposalError, match="new"):
        build_step_diff(step, edit, tmp_path)
    (tmp_path / "a.py").write_text("x = 1\n")
    with pytest.raises(ProposalError, match="syntax"):
        build_step_diff(step, edit, tmp_path)
    assert (tmp_path / "a.py").read_text() == "x = 1\n"
    with pytest.raises(ValidationError):
        FileEdit(path="a.py", content="x", replacements=[{"old": "x", "new": ""}])


def test_only_descriptive_metadata_is_ignored():
    from agent_system.subagents.feature_agent.proposers import parse_step_edit
    import json
    edit = {"path": "lib.py", "replacements": [
        {"old": "a", "new": "b", "summary": "rename", "replacement_index": 0}]}
    assert parse_step_edit(json.dumps({"edits": [edit]})).edits[0].replacements[0].new == "b"
    edit["command"] = "invalid"
    with pytest.raises(ValidationError):
        parse_step_edit(json.dumps({"edits": [edit]}))


def test_line_edits_reference_original_lines_and_support_creation():
    from agent_system.subagents.feature_agent.line_edits import parse_blocks
    edits = parse_blocks("@@ a.py 1 0\nx = 0\n@@ END\n@@ a.py 2 2\nz = 3\n@@ END\n"
                         "@@ b.py 1 0\npass\n@@ END", {"a.py": "a = 1\nb = 2\n", "b.py": None})
    assert [e.content for e in edits.edits] == ["x = 0\na = 1\nz = 3\n", "pass\n"]


@pytest.mark.parametrize("response", ["@@ ../b.py 1 1\nx\n@@ END", "@@ a.py 0 0\nx\n@@ END",
    "@@ a.py 1 2\n@@ END", "@@ a.py 1 1\nmissing_end", "@@ a.py 1 1\n1|x\n@@ END",
    "@@ a.py 1 1\nx\n@@ END\n@@ a.py 1 1\ny\n@@ END", "@@ a.py 1 1\n(\n@@ END"])
def test_invalid_line_edits_are_rejected(response):
    from agent_system.subagents.feature_agent.line_edits import parse_blocks
    with pytest.raises(ValueError):
        parse_blocks(response, {"a.py": "a = 1\n"})


def test_numbered_provider_end_to_end(tmp_path, monkeypatch):
    from agent_system.core.llm.client import OpenAICompatibleClient, LLMResponse
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.feature_agent.proposers import LLMStepProposer
    from agent_system.subagents.feature_agent.contracts import TaskPlan

    def answer(self, messages, response_schema=None):
        assert "1|x = 1" in messages[-1].content and response_schema is None
        return LLMResponse(text="@@ a.py 1 1\nx = 2\n@@ END")

    monkeypatch.setattr(OpenAICompatibleClient, "complete", answer)
    (tmp_path / "a.py").write_text("x = 1\n")
    plan = TaskPlan(goal="update x", acceptance_criteria=["x = 2"],
                    steps=[PlanStep(id="one", title="edit", files=["a.py"])])
    client = OpenAICompatibleClient(model="unit", api_key="", base_url="http://localhost")
    result = LLMStepProposer(client).propose(plan, plan.steps[0], tmp_path, summary="",
                                            history=[], feedback="", trace=TraceRecorder("unit"))
    assert "+x = 2" in result.diff


def test_identical_appends_do_not_duplicate_code():
    from agent_system.subagents.feature_agent.line_edits import parse_blocks
    block = "@@ a.py APPEND\ny = 2\n@@ END\n"
    assert parse_blocks(block * 2, {"a.py": "x = 1\n"}).edits[0].content == "x = 1\ny = 2\n"


def test_context_alignment_only_recovers_unchanged_unique_anchors():
    from agent_system.subagents.feature_agent.line_edits import align_insertion
    original = ["one", "two", "three", "four", "five"]
    assert align_insertion(original, ["two", "new", "three", "four"], 0, 3) == (1, 4)
    assert align_insertion(original, ["two", "new", "four"], 0, 3) == (0, 3)
    assert align_insertion(original + ["two"], ["two", "new", "three", "four"], 0, 3) == (0, 3)


def test_only_unchanged_context_may_overlap():
    from agent_system.subagents.feature_agent.line_edits import parse_blocks
    original = {"a.py": "x = 1\ny = 2\nz = 3\n"}
    reply = "@@ a.py 1 2\nx = 4\ny = 2\n@@ END\n@@ a.py 2 3\ny = 2\nz = 5\n@@ END"
    assert parse_blocks(reply, original).edits[0].content == "x = 4\ny = 2\nz = 5\n"
    with pytest.raises(ValueError, match="overlaps"):
        parse_blocks(reply.replace("y = 2", "y = 9"), original)


@pytest.mark.parametrize("bad_output", [
    "@@ a.py 1 1\nx = 3\n@@ END\n@@ a.py 1 1\nx = 4\n@@ END",
    "@@ a.py 1 1\n    x = 2\n@@ END",
    "@@ a.py 1 1\nx = 2\n@@ a.py 2 2\ny = 1\n@@ END",
])
def test_invalid_numbered_edit_retries_with_exact_original_text(tmp_path, monkeypatch, bad_output):
    from agent_system.core.llm.client import OpenAICompatibleClient, LLMResponse
    from agent_system.core.trace import TraceRecorder
    from agent_system.subagents.feature_agent.proposers import LLMStepProposer
    from agent_system.subagents.feature_agent.contracts import TaskPlan

    def answer(self, messages, response_schema=None):
        if response_schema is None:
            return LLMResponse(text=bad_output)
        assert "1|x = 1" not in messages[-1].content
        assert "replacements" in messages[0].content
        return LLMResponse(text='{"edits":[{"path":"a.py","replacements":[{"old":"x = 1","new":"x = 2"}]}]}')

    monkeypatch.setattr(OpenAICompatibleClient, "complete", answer)
    (tmp_path / "a.py").write_text("x = 1\n")
    plan = TaskPlan(goal="update x", acceptance_criteria=["x = 2"],
                    steps=[PlanStep(id="one", title="edit", files=["a.py"])])
    proposer = LLMStepProposer(OpenAICompatibleClient(model="unit", api_key="", base_url="http://localhost"))
    trace = TraceRecorder("retry")
    def attempt(feedback):
        return proposer.propose(plan, plan.steps[0], tmp_path, summary="", history=[],
                                feedback=feedback, trace=trace)
    with pytest.raises(ProposalError, match="Invalid step edit") as first:
        attempt("")
    assert "+x = 2" in attempt(str(first.value)).diff
    assert (tmp_path / "a.py").read_text() == "x = 1\n"
    assert sum(e["step"] == "feature_edit_retry" for e in trace.steps) == 1
    monkeypatch.setattr(OpenAICompatibleClient, "complete", lambda *args, **kwargs:
                        LLMResponse(text='{"edits":[{"path":"a.py","content":"x = 0"}]}'))
    with pytest.raises(ProposalError, match="exact replacements"):
        attempt(str(first.value))
