"""Deterministic collaborators for feature-agent tests (no network, no model)."""

from __future__ import annotations

import os
import signal
from collections.abc import Callable
from pathlib import Path

from agent_system.core.contracts import ApplyPatchInput
from agent_system.subagents.bugfix_agent.contracts import PatchCommand, PatchResult, TestCommand, TestRun
from agent_system.subagents.feature_agent.contracts import PlanStep, StepEdit, TaskPlan
from agent_system.subagents.feature_agent.proposers import ProposedStep, build_step_diff, read_text_file
from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch

LOG_FILE = "feature/log.py"


def make_repo(root: Path) -> Path:
    (root / "feature").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "feature" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_base.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return root


def scripted_plan(count: int = 4) -> TaskPlan:
    return TaskPlan(
        goal="Record every step in feature/log.py",
        constraints=["Keep the package importable"],
        acceptance_criteria=["feature/log.py lists every step exactly once"],
        steps=[PlanStep(id=f"S{n}", title=f"Add step {n}", files=[LOG_FILE]) for n in range(1, count + 1)],
    )


class ScriptedPlanner:
    def __init__(self, count: int = 4) -> None:
        self.count = count
        self.calls = 0

    def plan(self, request, workspace, trace) -> TaskPlan:
        self.calls += 1
        return scripted_plan(self.count)


class ScriptedProposer:
    """Appends one line per step; `on_propose` lets a test interrupt the process at a chosen point."""

    def __init__(self, journal: Path | None = None, on_propose: Callable[[str], None] | None = None) -> None:
        self.journal = journal
        self.on_propose = on_propose
        self.proposed: list[str] = []

    def propose(self, plan, step, workspace, *, summary, history, feedback, trace) -> ProposedStep:
        if self.on_propose:
            self.on_propose(step.id)
        self.proposed.append(step.id)
        record(self.journal, f"propose {step.id}")
        current = read_text_file(workspace, LOG_FILE) or ""
        edit = StepEdit(edits=[{"path": LOG_FILE, "content": f"{current}STEP {step.id}\n"}], summary=f"added {step.id}")
        return ProposedStep(build_step_diff(step, edit, workspace), edit.summary)


class LocalBackend:
    """Applies patches with the real T03 tool; reports a passing suite without spawning pytest."""

    def __init__(self, workspace: Path, run_id: str = "test", journal: Path | None = None,
                 after_apply: Callable[[], None] | None = None, outcomes: dict | None = None) -> None:
        self.workspace_root = Path(workspace)
        self.journal = journal
        self.after_apply = after_apply
        self.outcomes = outcomes if outcomes is not None else {"tests/test_base.py::test_ok": "passed"}
        self.test_runs = 0
        self.patches: list[str] = []

    def run_tests(self, command: TestCommand) -> TestRun:
        self.test_runs += 1
        return TestRun(status="completed", outcomes=dict(self.outcomes))

    def apply_patch(self, command: PatchCommand) -> PatchResult:
        result = apply_patch(ApplyPatchInput(repo_path=str(self.workspace_root), diff=command.diff))
        record(self.journal, "apply " + ",".join(sorted({line[6:] for line in command.diff.splitlines() if line.startswith("+++ b/")})))
        self.patches.append(command.diff)
        if result.success and self.after_apply:
            self.after_apply()
        return PatchResult(applied=result.success, error=result.error or "")

    def get_diff(self, *, timeout: float) -> str:
        return ""


def record(journal: Path | None, line: str) -> None:
    if journal is not None:
        with journal.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
            stream.flush()
            os.fsync(stream.fileno())


def sigkill() -> None:
    os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))
