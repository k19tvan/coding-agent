"""Contracts, durable task files and diff idempotency of the feature agent."""

import json

import pytest
from pydantic import ValidationError

from agent_system.subagents.feature_agent.contracts import PlanProposal, PlanStep, TaskPlan
from agent_system.subagents.feature_agent.idempotency import PatchConflict, pending_diff
from agent_system.subagents.feature_agent.store import TaskStore

MODIFY = (
    "--- a/app.py\n+++ b/app.py\n@@ -1,2 +1,4 @@\n def one():\n     return 1\n+\n"
    "+X = 1\n"
)
CREATE = "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,2 @@\n+A = 1\n+B = 2\n"


def make_plan(**overrides):
    data = {
        "goal": "Add a feature", "constraints": ["no new dependencies"], "acceptance_criteria": ["it works"],
        "steps": [{"id": "S1", "title": "first", "files": ["a.py"]}, {"id": "S2", "title": "second", "files": ["b.py"]}],
    } | overrides
    return TaskPlan.model_validate(data)


def test_plan_defaults_and_statuses():
    plan = make_plan()
    assert [step.status for step in plan.steps] == ["todo", "todo"]
    assert plan.contract == {"goal": "Add a feature", "constraints": ["no new dependencies"],
                             "acceptance_criteria": ["it works"]}
    with pytest.raises(ValidationError):
        PlanStep(id="S1", title="t", status="finished")


@pytest.mark.parametrize("overrides", [
    {"steps": []},
    {"steps": [{"id": f"S{n}", "title": "t"} for n in range(9)]},
    {"steps": [{"id": "S1", "title": "a"}, {"id": "S1", "title": "b"}]},
    {"acceptance_criteria": []},
    {"acceptance_criteria": ["  "]},
    {"goal": ""},
])
def test_plan_rejects_invalid_shapes(overrides):
    with pytest.raises(ValidationError):
        make_plan(**overrides)


def test_proposal_rejects_unknown_fields_and_converts_to_plan():
    with pytest.raises(ValidationError):
        PlanProposal.model_validate({"goal": "g", "acceptance_criteria": ["c"], "steps": [], "extra": 1})
    proposal = PlanProposal.model_validate({
        "goal": "g", "acceptance_criteria": ["c"], "steps": [{"id": "S1", "title": "t", "files": ["x.py"]}],
    })
    assert proposal.to_plan().steps[0].status == "todo"


def test_store_writes_state_atomically_and_appends_progress(tmp_path):
    store = TaskStore(tmp_path, "task-1")
    assert store.read_state() is None
    store.write_state({"status": "running", "plan": {"goal": "g"}})
    store.write_state({"status": "completed", "plan": {"goal": "g"}})
    assert store.read_state()["status"] == "completed"
    assert sorted(path.name for path in store.directory.iterdir()) == ["task_state.json"]
    store.log("step S1 done")
    store.log("api_key=sk-abcdefgh12345678 leaked\nsecond line")
    lines = store.read_log()
    assert len(lines) == 2 and lines[0].endswith("step S1 done")
    assert "sk-abcdefgh12345678" not in lines[1] and "\n" not in lines[1]
    assert store.directory == tmp_path.resolve() / ".agent_memory" / "tasks" / "task-1"


def test_store_ignores_corrupt_state_file(tmp_path):
    store = TaskStore(tmp_path, "t")
    store.directory.mkdir(parents=True)
    store.state_path.write_text("{not json", encoding="utf-8")
    assert store.read_state() is None
    store.state_path.write_text(json.dumps([1]), encoding="utf-8")
    assert store.read_state() is None


def test_pending_diff_detects_untouched_and_applied_modification(tmp_path):
    (tmp_path / "app.py").write_text("def one():\n    return 1\n", encoding="utf-8")
    assert pending_diff(MODIFY, tmp_path) == MODIFY
    (tmp_path / "app.py").write_text("def one():\n    return 1\n\nX = 1\n", encoding="utf-8")
    assert pending_diff(MODIFY, tmp_path) == ""


def test_pending_diff_handles_new_files_and_partial_application(tmp_path):
    (tmp_path / "app.py").write_text("def one():\n    return 1\n", encoding="utf-8")
    both = MODIFY + CREATE
    assert pending_diff(both, tmp_path) == both
    (tmp_path / "new.py").write_text("A = 1\nB = 2\n", encoding="utf-8")
    remaining = pending_diff(both, tmp_path)
    assert "app.py" in remaining and "new.py" not in remaining


def test_pending_diff_reports_conflicts(tmp_path):
    (tmp_path / "app.py").write_text("something else entirely\n", encoding="utf-8")
    with pytest.raises(PatchConflict):
        pending_diff(MODIFY, tmp_path)
    (tmp_path / "new.py").write_text("A = 99\n", encoding="utf-8")
    with pytest.raises(PatchConflict):
        pending_diff(CREATE, tmp_path)
    (tmp_path / "app.py").unlink()
    with pytest.raises(PatchConflict):
        pending_diff(MODIFY, tmp_path)
    with pytest.raises(PatchConflict):
        pending_diff("not a diff", tmp_path)
