"""T07-owned contracts. These are NOT a declaration of T03's final tool schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agent_system.core.contracts import ContextSource, IssueRequest

TestStatus = Literal["passed", "failed", "error", "skipped", "xfailed"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class BugFixConfig(Contract):
    max_iterations: int = Field(default=5, ge=1, le=5)
    max_patch_retries: int = Field(default=2, ge=0, le=4)
    max_tokens: int = Field(default=120_000, ge=1)
    time_limit_seconds: float = Field(default=600, gt=0, allow_inf_nan=False)
    test_timeout_seconds: float = Field(default=120, gt=0, allow_inf_nan=False)
    max_context_chars: int = Field(default=20_000, ge=1000, le=100_000)
    # No invented provider prices: absent rates produce cost_usd=None.
    input_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    output_usd_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class BugFixRequest(Contract):
    issue: IssueRequest
    selector: list[str] = Field(default_factory=list)
    # Trusted host-supplied baseline (never sent to the model).
    baseline: dict[str, TestStatus] = Field(default_factory=dict)


class TestCommand(Contract):
    __test__ = False
    selector: list[str] = Field(default_factory=list)
    timeout: float = Field(gt=0, allow_inf_nan=False)


class TestRun(Contract):
    __test__ = False
    status: Literal["completed", "timeout", "error"]
    outcomes: dict[str, TestStatus] = Field(default_factory=dict)
    failures: list[str] = Field(default_factory=list)
    failure_details: dict[str, str] = Field(default_factory=dict)
    source_locations: list[str] = Field(default_factory=list)
    undefined_names: list[str] = Field(default_factory=list, max_length=5)
    duration: float = Field(default=0, ge=0, allow_inf_nan=False)
    error: str = ""

    @property
    def passed(self) -> bool:
        # Zero collected tests, incomplete runs and skips cannot prove success.
        return (
            self.status == "completed"
            and bool(self.outcomes)
            and any(value == "passed" for value in self.outcomes.values())
            and all(value in {"passed", "xfailed"} for value in self.outcomes.values())
        )

    @property
    def failed_ids(self) -> set[str]:
        return {key for key, value in self.outcomes.items() if value in {"failed", "error"}}


def verified_reproduction(reproduction: TestRun, target: TestRun, suite: TestRun,
                          reproduction_tests: list[str]) -> bool:
    if not target.passed or suite.status != "completed":
        return False
    if reproduction.status == "timeout":
        # A timed-out process produces no JUnit IDs. Require fresh test IDs from
        # the same generated selector to pass both by themselves and in the suite.
        return bool(reproduction_tests) and all(
            result == "passed" and suite.outcomes.get(test_id) == "passed"
            for test_id, result in target.outcomes.items()
        )
    return (reproduction.status == "completed" and bool(reproduction.failed_ids)
            and all(target.outcomes.get(t) == suite.outcomes.get(t) == "passed"
                    for t in reproduction.failed_ids))


class PatchCommand(Contract):
    diff: str = Field(min_length=1, max_length=200_000)
    timeout: float = Field(gt=0, allow_inf_nan=False)


class PatchResult(Contract):
    applied: bool
    error: str = ""


class CandidateDecision(Contract):
    use_candidate: bool = Field(strict=True)


class Hypothesis(Contract):
    root_cause: str = Field(min_length=1, max_length=3000)
    files: list[str] = Field(min_length=1, max_length=20)
    evidence: list[str] = Field(
        min_length=1, max_length=20,
        description="Observed source citations, e.g. module.py:L12 or module.py:L12-L18; put explanations in root_cause",
    )


class PatchProposal(Contract):
    diff: str = Field(min_length=1, max_length=200_000)
    size_justification: str = Field(default="", max_length=3000)


class LineReplacement(Contract):
    path: str
    before: list[str] = Field(min_length=1, max_length=150, description="Exact contiguous source lines, including indentation, without newline characters")
    after: list[str] = Field(max_length=150, description="Replacement lines, including indentation, without newline characters")
    size_justification: str = ""


class FunctionEdit(Contract):
    code: str = Field(min_length=1, max_length=12000,
                      description="One complete Python function with its original name and signature")
    size_justification: str = Field(default="", max_length=3000)


class RangeReplacement(Contract):
    path: str
    start_line: int = Field(ge=1, description="First numbered source line to replace (inclusive)")
    end_line: int | None = Field(default=None, ge=1, description="Omit for a single-line edit. Set only for deleting/replacing two or more original lines (inclusive).")
    after: list[str] = Field(max_length=150, description="New lines with exact indentation and no line-number prefixes")
    size_justification: str = Field(default="", max_length=3000, description="Omit for small, local fixes")

    @field_validator("after", mode="before")
    @classmethod
    def expand_multiline_entries(cls, value):
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return [line for item in value for line in (item.splitlines() or [""])]
        return value


class RangeEditSet(Contract):
    edits: list[RangeReplacement] = Field(min_length=1, max_length=12)
    size_justification: str = Field(default="", max_length=3000, description="Omit for small, local fixes")

    @field_validator("edits", mode="before")
    @classmethod
    def expand_continued_paths(cls, edits):
        """A later range may continue the immediately preceding explicit file."""
        if not isinstance(edits, list):
            return edits
        expanded = []
        path = None
        for item in edits:
            if isinstance(item, dict):
                if "path" not in item and path is not None:
                    item = {**item, "path": path}
                path = item.get("path")
            else:
                path = getattr(item, "path", None)
            expanded.append(item)
        return expanded


class SourceLookup(Contract):
    inspect_files: list[str] = Field(min_length=1, max_length=3)
    search_terms: list[str] = Field(max_length=6, description="Literal identifiers or words to locate in those files")


class NewTestFile(Contract):
    path: str = Field(description="Path of a new tests/test_*.py module")
    content: str = Field(min_length=1, max_length=20000, description="Complete Python module, with newlines and indentation")
    size_justification: str = Field(default="", max_length=3000)


class TestExpectations(Contract):
    __test__ = False
    consistent: bool = Field(strict=True)
    reason: str = Field(min_length=1, max_length=500)


class ReproductionPlan(PatchProposal):
    selector: list[str] = Field(min_length=1, max_length=10)


class LocatedContext(Contract):
    summary: str = ""
    sources: list[ContextSource] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    skill_prompt: str = ""
    public_tests: list[ContextSource] = Field(default_factory=list)
    option_sources: list[ContextSource] = Field(default_factory=list)
    # Bounded, tool-read source buffers for follow-up lookups; never serialized into prompts.
    indexed_files: dict[str, str] = Field(default_factory=dict, exclude=True, repr=False)
    truncated_files: set[str] = Field(default_factory=set, exclude=True, repr=False)


class Iteration(Contract):
    number: int = Field(ge=1, le=5)
    observation: str = ""
    # A concise evidence-based rationale, not hidden model reasoning.
    reasoning: str = ""
    action: str = ""
    hypothesis: Hypothesis | None = None
    target_test: TestRun | None = None
    test_result: TestRun | None = None
    regressions: list[str] = Field(default_factory=list)
    error: str = ""


class BugFixReport(Contract):
    status: Literal["success", "failed", "blocked", "needs_user"]
    run_id: str
    stop_reason: str
    root_cause: str = ""
    diff: str = ""
    diff_available: bool = False
    files_changed: list[str] = Field(default_factory=list)
    lines_changed: int = Field(default=0, ge=0)
    iterations: list[Iteration] = Field(default_factory=list, max_length=5)
    rejected_hypotheses: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    size_justification: str = ""
    baseline: dict[str, TestStatus] = Field(default_factory=dict)
    reproduction: TestRun | None = None
    reproduction_tests: list[str] = Field(default_factory=list)
    target_test: TestRun | None = None
    full_suite: TestRun | None = None
    regressions: list[str] = Field(default_factory=list)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    estimated_tokens: int = Field(default=0, ge=0)
    usage_complete: bool = True
    cost_usd: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    duration_ms: int = Field(default=0, ge=0)
    tool_calls: int = Field(default=0, ge=0)
    llm_calls: int = Field(default=0, ge=0)
    approval_requests: list[dict] = Field(default_factory=list)
    trace: list[dict] = Field(default_factory=list)

    @model_validator(mode="after")
    def evidence_required(self):
        if (len(self.files_changed) > 3 or self.lines_changed > 100) and not self.size_justification.strip():
            raise ValueError("Large diffs require size_justification")
        if self.status == "success":
            if (
                not self.diff_available or not self.diff.strip()
                or self.target_test is None or not self.target_test.passed
                or self.full_suite is None or self.full_suite.status != "completed"
                or not self.full_suite.outcomes or self.regressions
                or regression_ids(self.baseline, self.full_suite)
                or self.reproduction is None or not verified_reproduction(
                    self.reproduction, self.target_test, self.full_suite, self.reproduction_tests
                )
            ):
                raise ValueError("Success requires an actual diff and verified tests without regressions")
        return self


def regression_ids(baseline: dict[str, TestStatus], current: TestRun) -> list[str]:
    """Previously passing tests becoming missing/skipped/failing are regressions too."""
    lost_passes = {
        key for key, value in baseline.items()
        if value == "passed" and current.outcomes.get(key) != "passed"
    }
    new_failures = {
        key for key in current.failed_ids if baseline.get(key) not in {"failed", "error"}
    }
    return sorted(lost_passes | new_failures)


class CollectionExtension(Contract):
    id: int = Field(ge=1)
    members: list[str] = Field(min_length=1, max_length=12)


class CollectionEdits(Contract):
    extensions: list[CollectionExtension] = Field(min_length=1, max_length=8)
