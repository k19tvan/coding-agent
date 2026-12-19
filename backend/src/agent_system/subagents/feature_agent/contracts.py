"""UC-04 contracts: the persisted task plan and the structured step edit."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_system.core.contracts import IssueRequest

StepStatus = Literal["todo", "doing", "done", "failed"]
TaskStatus = Literal["running", "completed", "failed", "blocked", "needs_user"]
TERMINAL_STATUSES = frozenset({"completed", "failed"})
TASK_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_STEPS = 8


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class PlanStep(Contract):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    title: str = Field(min_length=1, max_length=300)
    files: list[str] = Field(default_factory=list, max_length=10)
    status: StepStatus = "todo"
    result: str = Field(default="", max_length=3000)
    # Existing tests (node ids or files) that must pass once the step is applied.
    tests: list[str] = Field(default_factory=list, max_length=10)
    attempts: int = Field(default=0, ge=0)
    # The diff recorded before it is applied; it makes an interrupted step checkable for idempotency.
    patch: str = Field(default="", max_length=200_000)


class TaskPlan(Contract):
    goal: str = Field(min_length=1, max_length=2000)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=20)
    steps: list[PlanStep] = Field(min_length=1, max_length=MAX_STEPS)
    # Preserve the original specification across steps and process restarts.
    specification: str = Field(default="", max_length=16000)
    # Learned repository conventions loaded when the task started; untrusted data, not part of the contract.
    conventions: dict[str, str] = Field(default_factory=dict, max_length=50)

    @field_validator("constraints", "acceptance_criteria")
    @classmethod
    def entries_are_text(cls, values: list[str]) -> list[str]:
        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError("Entries must be non-empty strings")
        return [value.strip() for value in values]

    @model_validator(mode="after")
    def unique_step_ids(self):
        ids = [step.id for step in self.steps]
        if len(set(ids)) != len(ids):
            raise ValueError("Step ids must be unique")
        return self

    @property
    def contract(self) -> dict:
        """The immutable part of the plan that a resume must not change."""
        return {
            "goal": self.goal,
            "constraints": self.constraints,
            "acceptance_criteria": self.acceptance_criteria,
        }


class PlannedStep(Contract):
    """A step as proposed by the planner, before the host assigns runtime fields."""

    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")
    title: str = Field(min_length=1, max_length=300)
    files: list[str] = Field(default_factory=list, max_length=10)
    tests: list[str] = Field(default_factory=list, max_length=10)


class PlanProposal(Contract):
    goal: str = Field(min_length=1, max_length=2000)
    constraints: list[str] = Field(default_factory=list, max_length=20)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=20)
    steps: list[PlannedStep] = Field(min_length=1, max_length=MAX_STEPS)

    def to_plan(self) -> TaskPlan:
        return TaskPlan(
            goal=self.goal, constraints=self.constraints, acceptance_criteria=self.acceptance_criteria,
            steps=[PlanStep(**step.model_dump()) for step in self.steps],
        )


class Replacement(Contract):
    old: str = Field(min_length=1, max_length=40000)
    new: str = Field(max_length=40000)


class FileEdit(Contract):
    path: str = Field(min_length=1, max_length=300)
    content: str | None = Field(default=None, max_length=40_000)
    replacements: list[Replacement] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def one_edit_form(self):
        if (self.content is None) == (not self.replacements):
            raise ValueError("Provide complete content or nonempty replacements, never both")
        return self


class StepEdit(Contract):
    edits: list[FileEdit] = Field(min_length=1, max_length=10)
    summary: str = Field(default="", max_length=1000)


class FeatureTaskRequest(Contract):
    issue: IssueRequest
    # Optional seeds from the UC-01 triage ticket.
    acceptance_criteria: list[str] = Field(default_factory=list, max_length=20)
    affected_files: list[str] = Field(default_factory=list, max_length=20)
    conventions: dict[str, str] = Field(default_factory=dict, max_length=50)


class FeatureTaskReport(Contract):
    task_id: str
    run_id: str
    status: TaskStatus
    stop_reason: str = ""
    detail: str = ""
    plan: TaskPlan | None = None
    repo_path: str = ""
    workspace: str = ""
    task_dir: str = ""
    diff: str = ""
    files_changed: list[str] = Field(default_factory=list)
    resumed: bool = False
    approval_requests: list[dict] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    trace: list[dict] = Field(default_factory=list)
