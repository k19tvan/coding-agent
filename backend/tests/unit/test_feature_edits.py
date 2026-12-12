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
