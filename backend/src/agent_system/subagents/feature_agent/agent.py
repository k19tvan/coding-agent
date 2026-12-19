"""UC-04 feature agent: plan, execute step by step, checkpoint after every node, and resume.

The graph is checkpointed by LangGraph (`thread_id` = task id). `task_state.json` and `progress.log`
in the task workspace mirror the same state for people. A step records its diff before applying it,
so a step interrupted at any point is resumed without re-running finished steps or duplicating edits.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from unidiff import PatchSet

from agent_system.core.config import config as app_config
from agent_system.core.llm.client import LLMAPIError, LLMClient, LLMConnectionError, LLMError, LLMTimeoutError, OpenAICompatibleClient
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator.checkpointer import open_checkpointer, thread_config
from agent_system.orchestrator.compaction import (
    ChatMessage,
    CompactionError,
    CompactionPolicy,
    compact_history,
    render_summary,
)
from agent_system.orchestrator.memory import RepoMemory
from agent_system.subagents.bugfix_agent.backend import T03RepairBackend
from agent_system.subagents.bugfix_agent.contracts import PatchCommand, TestCommand, TestRun, regression_ids
from agent_system.subagents.bugfix_agent.ports import MissingDependency, RepairBackend
from agent_system.subagents.issue_agent.tools.workspace import Workspace

from .contracts import (
    TASK_ID_PATTERN,
    TERMINAL_STATUSES,
    FeatureTaskReport,
    FeatureTaskRequest,
    PlanStep,
    TaskPlan,
)
from .conventions import extract_conventions
from .correction import digest, propose_correction
from .idempotency import PatchConflict, pending_diff
from .proposers import LLMPlanner, LLMStepProposer, Planner, ProposalError, StepProposer, read_text_file
from .store import TaskStore

RECURSION_LIMIT = 300
PATCH_TIMEOUT_SECONDS = 60.0

BackendFactory = Callable[[Path, str], RepairBackend]


def default_backend(workspace: Path, run_id: str) -> RepairBackend:
    """T03 sandbox; network isolation is required wherever the platform can provide it."""
    return T03RepairBackend(workspace, run_id, require_network_namespace=os.name != "nt")


class TaskNotFound(LookupError):
    """No checkpoint exists for the task id."""


class TaskIdConflict(ValueError):
    """A task with this id already exists."""


@dataclass
class FeatureAgentConfig:
    max_step_attempts: int = 3
    test_timeout_seconds: float = 120.0
    compaction: CompactionPolicy = field(default_factory=CompactionPolicy)
    workspaces_dir: Path | None = None
    checkpoint_path: str | Path | None = None

    def __post_init__(self) -> None:
        if self.max_step_attempts < 1 or self.test_timeout_seconds <= 0:
            raise ValueError("Feature agent limits must be positive")


class FeatureState(TypedDict, total=False):
    task_id: str
    run_id: str
    request: dict[str, Any]
    workspace: str
    status: str
    stop_reason: str
    detail: str
    plan: dict[str, Any]
    contract: dict[str, Any]
    active: str
    baseline: dict[str, str]
    history: list[ChatMessage]
    context_summary: dict[str, str]
    feedback: str
    correction: dict[str, str]
    tests_passed: bool
    approvals: list[dict[str, Any]]
    review_message: str
    trace_steps: list[dict[str, Any]]


def default_workspaces_dir() -> Path:
    return Path(os.environ.get("AGENT_TASK_WORKSPACES") or app_config.PROJECT_ROOT / ".agent_memory" / "workspaces")


def validate_task_id(task_id: str) -> str:
    if not isinstance(task_id, str) or not TASK_ID_PATTERN.fullmatch(task_id):
        raise ValueError("task_id must be 1-64 characters of letters, digits, '_' or '-'")
    return task_id


def selector_variants(selector: str) -> tuple[str, ...]:
    """A test selector as a file path and as the dotted module id that the T03 backend reports."""
    # Models sometimes paste a command such as "pytest -q tests/test_x.py"; keep the test target only.
    targets = [token for token in selector.split() if ".py" in token or "::" in token]
    if len(targets) == 1:
        selector = targets[0]
    path, separator, node = selector.partition("::")
    if path.endswith(".py"):
        path = path[:-3]
    dotted = path.replace("\\", "/").strip("/").replace("/", ".")
    return (selector, f"{dotted}{separator}{node}")


def load_conventions(request: FeatureTaskRequest, trace: TraceRecorder) -> dict[str, str]:
    """Load the repository's learned conventions, size-capped; an unreadable memory is skipped."""
    try:
        conventions = RepoMemory(request.issue.repo_path).prompt_conventions()
    except (OSError, ValueError) as exc:
        trace.add("repo_memory_error", error_type=type(exc).__name__)
        return {}
    if conventions:
        trace.add("repo_memory_loaded", entries=len(conventions))
    return conventions


class FeatureAgent:
    def __init__(
        self, llm: LLMClient, *, backend_factory: BackendFactory | None = None,
        planner: Planner | None = None, proposer: StepProposer | None = None,
        config: FeatureAgentConfig | None = None,
    ) -> None:
        self.llm = llm
        self.backend_factory = backend_factory or default_backend
        self.planner = planner or LLMPlanner(llm)
        self.proposer = proposer or LLMStepProposer(llm)
        self.config = config or FeatureAgentConfig()

    def start(self, request: FeatureTaskRequest, task_id: str | None = None) -> FeatureTaskReport:
        """Copy the repository into a persistent workspace and run the task until it stops."""
        task_id = validate_task_id(task_id or uuid4().hex[:12])
        source = Path(request.issue.repo_path)
        if not source.is_dir():
            raise ValueError(f"Repository path is not a directory: {request.issue.repo_path}")
        with open_checkpointer(self.config.checkpoint_path) as saver:
            graph = _build_graph(saver, _Runtime(self))
            if graph.get_state(thread_config(task_id)).values:
                raise TaskIdConflict(f"Task {task_id} already exists; use resume")
        base = (self.config.workspaces_dir or default_workspaces_dir()) / task_id
        workspace = Workspace.create(source, base_dir=_ensure_dir(base))
        initial: FeatureState = {
            "task_id": task_id, "run_id": task_id, "request": request.model_dump(mode="json"),
            "workspace": str(workspace.root), "status": "running", "stop_reason": "", "detail": "",
            "history": [], "context_summary": {}, "feedback": "", "approvals": [],
            "trace_steps": [],
        }
        return self._invoke(task_id, initial, resumed=False)

    def resume(self, task_id: str) -> FeatureTaskReport:
        """Continue from the last checkpoint. Finished tasks are returned unchanged."""
        validate_task_id(task_id)
        with open_checkpointer(self.config.checkpoint_path) as saver:
            graph = _build_graph(saver, _Runtime(self))
            snapshot = graph.get_state(thread_config(task_id))
            if not snapshot.values:
                raise TaskNotFound(f"No saved task with id {task_id}")
            values = dict(snapshot.values)
            if values.get("status") in TERMINAL_STATUSES or values.get("review_message"):
                return self._report(values, resumed=False)
            interrupted = bool(snapshot.next)
        TaskStore(values["workspace"], task_id).log(
            "task resumed from the last checkpoint" + ("" if interrupted else f" after {values['status']}")
        )
        update: FeatureState | None = None
        if not interrupted:
            # A graph that reached END restarts from START; plan_task skips planning when a plan exists.
            update = {"status": "running", "stop_reason": "", "detail": "", "approvals": []}
        return self._invoke(task_id, update, resumed=True)

    def status(self, task_id: str) -> FeatureTaskReport:
        validate_task_id(task_id)
        with open_checkpointer(self.config.checkpoint_path) as saver:
            snapshot = _build_graph(saver, _Runtime(self)).get_state(thread_config(task_id))
        if not snapshot.values:
            raise TaskNotFound(f"No saved task with id {task_id}")
        return self._report(dict(snapshot.values), resumed=False)

    def _invoke(self, task_id: str, update: FeatureState | None, *, resumed: bool) -> FeatureTaskReport:
        with open_checkpointer(self.config.checkpoint_path) as saver:
            graph = _build_graph(saver, _Runtime(self))
            run_config = {**thread_config(task_id), "recursion_limit": RECURSION_LIMIT}
            final = graph.invoke(update, run_config, durability="sync")
        return self._report(dict(final), resumed=resumed)

    def _report(self, state: dict[str, Any], *, resumed: bool) -> FeatureTaskReport:
        plan = TaskPlan.model_validate(state["plan"]) if state.get("plan") else None
        done = [step for step in plan.steps if step.status == "done" and step.patch] if plan else []
        diff = "".join(step.patch for step in done)
        files = sorted({patched.path for step in done for patched in PatchSet(step.patch)})
        store = TaskStore(state["workspace"], state["task_id"])
        next_steps = [state["review_message"]] if state.get("review_message") else []
        if state.get("status") in {"blocked", "needs_user"} and not next_steps:
            next_steps.append(f"Run `issue-agent resume {state['task_id']}` to continue from the last checkpoint.")
        elif state.get("status") == "failed" and plan:
            pending = [step.id for step in plan.steps if step.status != "done"]
            next_steps.append(f"Review {store.directory} and fix manually; unfinished steps: {', '.join(pending)}")
        repo_path = ""
        if state.get("request"):
            repo_path = FeatureTaskRequest.model_validate(state["request"]).issue.repo_path
        return FeatureTaskReport(
            task_id=state["task_id"], run_id=state.get("run_id", state["task_id"]),
            status=state.get("status", "running"), stop_reason=state.get("stop_reason", ""),
            detail=state.get("detail", ""), plan=plan, repo_path=repo_path,
            workspace=state["workspace"],
            task_dir=str(store.directory), diff=diff, files_changed=files, resumed=resumed,
            approval_requests=list(state.get("approvals", [])), next_steps=next_steps,
            trace=list(state.get("trace_steps", [])),
        )


def _ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


class _Runtime:
    """Per-invocation collaborators; node functions stay pure functions of (state, runtime)."""

    def __init__(self, agent: FeatureAgent) -> None:
        self.agent = agent
        self.config = agent.config
        self._backends: dict[str, RepairBackend] = {}

    def backend(self, state: FeatureState) -> RepairBackend:
        workspace = state["workspace"]
        if workspace not in self._backends:
            self._backends[workspace] = self.agent.backend_factory(Path(workspace), state["run_id"])
        return self._backends[workspace]


def _build_graph(saver, runtime: _Runtime):
    flow = _Flow(runtime)
    graph = StateGraph(FeatureState)
    graph.add_node("plan_task", flow.guarded("plan_task", flow.plan_task))
    graph.add_node("select_step", flow.guarded("select_step", flow.select_step))
    graph.add_node("propose_step", flow.guarded("propose_step", flow.propose_step))
    graph.add_node("apply_step", flow.guarded("apply_step", flow.apply_step))
    graph.add_node("verify_step", flow.guarded("verify_step", flow.verify_step))
    graph.add_node("correct_step", flow.guarded("correct_step", flow.correct_step))
    graph.add_node("finalize", flow.guarded("finalize", flow.finalize))
    graph.add_edge(START, "plan_task")
    graph.add_conditional_edges("plan_task", _continue("select_step"), ["select_step", END])
    graph.add_conditional_edges("select_step", flow.after_select, ["propose_step", "finalize", END])
    graph.add_conditional_edges("propose_step", _continue("apply_step"), ["apply_step", END])
    graph.add_conditional_edges("apply_step", flow.after_apply, ["verify_step", "propose_step", END])
    graph.add_conditional_edges("verify_step", flow.after_verify, ["correct_step", "select_step", END])
    graph.add_conditional_edges("correct_step", _continue("verify_step"), ["verify_step", END])
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=saver)


def _continue(target: str):
    return lambda state: target if state.get("status") == "running" else END


class _Flow:
    def __init__(self, runtime: _Runtime) -> None:
        self.rt = runtime
        self.config = runtime.config

    # ----- plumbing -----------------------------------------------------------------------------
    def guarded(self, name: str, fn: Callable[[FeatureState, TraceRecorder, TaskStore], dict[str, Any]]):
        """Run a node with a trace, durable files and a mapping from errors to resumable statuses."""
        def node(state: FeatureState) -> dict[str, Any]:
            trace = TraceRecorder(state["run_id"])
            trace.steps[:] = state.get("trace_steps", [])
            store = TaskStore(state["workspace"], state["task_id"])
            started = time.monotonic()
            trace.add("feature_step", node=name, active=state.get("active", ""))
            try:
                update = fn(state, trace, store)
            except GraphBubbleUp:
                raise
            except ApprovalRequired as exc:
                update = self._stop("needs_user", "approval_required",
                                    "A tool action needs approval; nothing was approved automatically",
                                    approvals=[exc.request])
            except (LLMTimeoutError, LLMConnectionError) as exc:
                update = self._stop("blocked", "provider_unavailable", f"{type(exc).__name__}: {exc}")
            except LLMAPIError as exc:
                update = self._stop(*(("blocked", "provider_rate_limited", "LLM provider returned HTTP 429")
                                      if exc.status_code == 429 else ("failed", "provider_error", str(exc))))
            except LLMError as exc:
                update = self._stop("failed", "provider_error", str(exc))
            except MissingDependency as exc:
                update = self._stop("blocked", "missing_t03", str(exc))
            except Exception as exc:
                trace.add("feature_error", node=name, error=f"{type(exc).__name__}: {exc}"[:300])
                update = self._stop("failed", "execution_error", f"{type(exc).__name__}: {exc}")
            trace.add("feature_step_end", node=name, duration_ms=int((time.monotonic() - started) * 1000))
            merged = {**state, **update}
            if merged.get("status") != "running":
                store.log(f"task {merged['status']}: {merged.get('stop_reason', '')} {merged.get('detail', '')}")
                trace.finish_run(merged["status"])
                trace.write()
            update["trace_steps"] = list(trace.steps)
            self._persist(store, {**state, **update})
            return update
        return node

    @staticmethod
    def _stop(status: str, reason: str, detail: str, approvals: list | None = None) -> dict[str, Any]:
        update: dict[str, Any] = {"status": status, "stop_reason": reason, "detail": detail[:1000]}
        if approvals is not None:
            update["approvals"] = approvals
        return update

    @staticmethod
    def _persist(store: TaskStore, state: dict[str, Any]) -> None:
        store.write_state({
            key: state.get(key) for key in (
                "task_id", "run_id", "status", "stop_reason", "detail", "workspace", "plan", "active",
                "context_summary",
            )
        })

    @staticmethod
    def _plan(state: FeatureState) -> TaskPlan:
        return TaskPlan.model_validate(state["plan"])

    @staticmethod
    def _dump(plan: TaskPlan) -> dict[str, Any]:
        return plan.model_dump(mode="json")

    def _fail_step(self, plan: TaskPlan, step: PlanStep, reason: str, detail: str, store: TaskStore) -> dict[str, Any]:
        step.status, step.result = "failed", detail[:3000]
        store.log(f"step {step.id} failed: {detail}")
        return {"plan": self._dump(plan), **self._stop("failed", reason, f"Step {step.id}: {detail}")}

    # ----- nodes --------------------------------------------------------------------------------
    def plan_task(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        if state.get("plan"):
            return {}
        request = FeatureTaskRequest.model_validate(state["request"])
        workspace = Path(state["workspace"])
        store.log(f"task {state['task_id']} started: {request.issue.title}")
        conventions = load_conventions(request, trace)
        plan = self.rt.agent.planner.plan(request.model_copy(update={"conventions": conventions}), workspace, trace)
        plan.conventions = conventions
        plan.specification = (request.issue.clarified_text or request.issue.description or request.issue.title)[:16000]
        baseline = self._baseline(state)
        trace.add("plan_created", steps=len(plan.steps))
        store.log(f"plan created with {len(plan.steps)} steps: goal={plan.goal}")
        return {"plan": self._dump(plan), "contract": plan.contract, "baseline": baseline, "active": ""}

    def _baseline(self, state: FeatureState) -> dict[str, str]:
        try:
            run = self._run_tests(state)
        except Exception:
            return {}
        return dict(run.outcomes) if run.status == "completed" else {}

    def _run_tests(self, state: FeatureState) -> TestRun:
        command = TestCommand(selector=[], timeout=self.config.test_timeout_seconds)
        return TestRun.model_validate(self.rt.backend(state).run_tests(command))

    def select_step(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        plan = self._plan(state)
        if plan.contract != state.get("contract"):
            return self._stop("failed", "plan_modified", "Goal, constraints or acceptance criteria changed")
        step = next((s for s in plan.steps if s.status != "done"), None)
        if step is None:
            return {"active": ""}
        if step.status == "failed":
            return self._stop("failed", "step_failed", f"Step {step.id} already failed")
        if step.status == "todo":
            step.status = "doing"
            store.log(f"step {step.id} started: {step.title}")
        else:
            store.log(f"step {step.id} found in progress; checking what was already applied")
        trace.add("step_selected", step_id=step.id, status=step.status)
        return {"plan": self._dump(plan), "active": step.id, "feedback": state.get("feedback", "")}

    def after_select(self, state: FeatureState) -> str:
        if state.get("status") != "running":
            return END
        return "propose_step" if state.get("active") else "finalize"

    def propose_step(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        plan = self._plan(state)
        step = next(s for s in plan.steps if s.id == state["active"])
        if step.patch:
            trace.add("step_patch_reused", step_id=step.id)
            return {}
        history, summary = self._compact(state, step, trace, store)
        feedback = state.get("feedback", "")
        while step.attempts < self.config.max_step_attempts:
            try:
                proposal = self.rt.agent.proposer.propose(
                    plan, step, Path(state["workspace"]), summary=render_summary(summary),
                    history=history, feedback=feedback, trace=trace,
                )
            except ProposalError as exc:
                step.attempts += 1
                feedback = str(exc)[:800]
                trace.add("step_proposal_rejected", step_id=step.id, attempt=step.attempts, error=feedback[:300])
                store.log(f"step {step.id} proposal rejected: {feedback}")
                continue
            step.patch, step.result = proposal.diff, proposal.summary[:3000]
            trace.add("step_patch_recorded", step_id=step.id, chars=len(proposal.diff))
            return {"plan": self._dump(plan), "history": history, "context_summary": summary, "feedback": ""}
        return self._fail_step(plan, step, "proposal_failed", feedback or "No valid edit was produced", store)

    def _compact(self, state: FeatureState, step: PlanStep, trace: TraceRecorder, store: TaskStore):
        history = list(state.get("history", []))
        summary = dict(state.get("context_summary", {}))
        try:
            replacement = compact_history(
                self.rt.agent.llm, history, summary, step.title, self.config.compaction, trace,
            )
        except CompactionError as exc:
            trace.add("context_compaction_failed", error=str(exc)[:200])
            store.log(f"context compaction failed: {exc}")
            return history[-6:], summary
        if replacement is None:
            return history, summary
        trace.add("context_compacted", message_count=len(history))
        store.log(f"context compacted: {len(history)} messages replaced by a validated 5-section summary")
        return [], replacement

    def apply_step(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        plan = self._plan(state)
        step = next(s for s in plan.steps if s.id == state["active"])
        workspace = Path(state["workspace"])
        try:
            remaining = pending_diff(step.patch, workspace)
        except PatchConflict as exc:
            return self._fail_step(plan, step, "patch_conflict", str(exc), store)
        if not remaining:
            trace.add("step_already_applied", step_id=step.id)
            store.log(f"step {step.id}: recorded diff is already applied; not applying it again")
            return {}
        if remaining != step.patch:
            trace.add("step_partially_applied", step_id=step.id)
            store.log(f"step {step.id}: applying only the files still pending")
        result = self.rt.backend(state).apply_patch(PatchCommand(diff=remaining, timeout=PATCH_TIMEOUT_SECONDS))
        trace.add("step_patch_applied", step_id=step.id, applied=result.applied)
        if result.applied:
            store.log(f"step {step.id}: diff applied")
            return {}
        step.attempts += 1
        step.patch = ""
        if step.attempts >= self.config.max_step_attempts:
            return self._fail_step(plan, step, "patch_rejected", result.error or "Patch was rejected", store)
        store.log(f"step {step.id}: patch rejected, asking for a new edit: {result.error}")
        return {"plan": self._dump(plan), "feedback": f"The previous diff was rejected: {result.error}"[:800]}

    def after_apply(self, state: FeatureState) -> str:
        if state.get("status") != "running":
            return END
        plan = self._plan(state)
        step = next(s for s in plan.steps if s.id == state["active"])
        return "verify_step" if step.patch else "propose_step"

    def verify_step(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        plan = self._plan(state)
        step = next(s for s in plan.steps if s.id == state["active"])
        run = self._run_tests(state)
        trace.add("step_tested", step_id=step.id, status=run.status, tests=len(run.outcomes))
        problem = self._verification_problem(step, run, state.get("baseline", {}))
        if problem:
            client = self.rt.agent.llm
            if (run.status == "completed" and run.failed_ids
                    and self.config.max_step_attempts > 1 and isinstance(client, OpenAICompatibleClient)
                    and isinstance(self.rt.agent.proposer, LLMStepProposer)):
                original = Path(FeatureTaskRequest.model_validate(state["request"]).issue.repo_path)
                try:
                    fix = propose_correction(client, plan, Path(state["workspace"]), original, run, trace,
                                             active=step, limit=self.config.max_step_attempts)
                except (ValueError, SyntaxError, OSError, LLMError, ProposalError) as exc:
                    trace.add("correction_rejected", step_id=step.id, error_type=type(exc).__name__)
                else:
                    if fix:
                        charged = next(item for item in plan.steps if item.id == fix["charged"])
                        charged.attempts += 1
                        trace.add("correction_planned", step_id=step.id, file=fix["file"], charged=charged.id)
                        return {"correction": fix, "plan": self._dump(plan)}
            return self._fail_step(plan, step, "verification_failed", problem, store)
        step.status = "done"
        step.result = f"{step.result} | tests: {sum(v == 'passed' for v in run.outcomes.values())} passed"[:3000]
        message = f"Step {step.id} done: {step.title}. Files: {', '.join(step.files)}. {step.result}"
        history = [*state.get("history", []), {"role": "assistant", "content": message}]
        store.log(f"step {step.id} done: {step.result}")
        trace.add("step_done", step_id=step.id)
        return {"plan": self._dump(plan), "history": history, "feedback": "", "active": "", "tests_passed": True}

    def after_verify(self, state: FeatureState) -> str:
        if state.get("status") != "running":
            return END
        return "correct_step" if state.get("correction") else "select_step"

    def correct_step(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        # The correction is checkpointed before writing, as is the original proposal.
        plan = self._plan(state)
        step = next(s for s in plan.steps if s.id == state["active"])
        fix = state["correction"]
        owner = next(s for s in plan.steps if s.id == fix["owner"])
        workspace = Path(state["workspace"])

        def fingerprint():
            return digest(read_text_file(workspace, fix["file"]) or "")

        if fingerprint() == fix["before"]:
            command = PatchCommand(diff=fix["delta"], timeout=PATCH_TIMEOUT_SECONDS)
            result = self.rt.backend(state).apply_patch(command)
            if not result.applied:
                return self._fail_step(plan, step, "patch_rejected", "Correction rejected", store)
        if fingerprint() != fix["after"]:
            return self._fail_step(plan, step, "patch_conflict", "Correction preimage changed", store)
        owner.patch = fix["net"]
        trace.add("correction_applied", step_id=step.id, file=fix["file"])
        store.log(f"step {step.id}: corrected {fix['file']}, re-running full verification")
        return {"plan": self._dump(plan), "correction": {}}

    @staticmethod
    def _verification_problem(step: PlanStep, run: TestRun, baseline: dict[str, str]) -> str:
        if run.status != "completed":
            return f"Test run did not complete ({run.status}): {run.error}"[:500]
        if regressions := regression_ids(baseline, run):
            return f"Regressions against the baseline: {', '.join(regressions[:10])}"
        if run.failed_ids:
            return f"Failing tests: {', '.join(sorted(run.failed_ids)[:10])}"
        for selector in step.tests:
            variants = selector_variants(selector)
            matching = [status for key, status in run.outcomes.items() if key.startswith(variants)]
            if not matching or any(status not in {"passed", "xfailed"} for status in matching):
                return f"Required tests did not pass: {selector}"
        return ""

    @staticmethod
    def _learn(state: FeatureState, trace: TraceRecorder, store: TaskStore) -> None:
        """Save conventions the original repository demonstrates; a memory failure never fails the task."""
        repo_path = FeatureTaskRequest.model_validate(state["request"]).issue.repo_path
        try:
            found = extract_conventions(repo_path, tests_passed=bool(state.get("tests_passed")))
            learned = RepoMemory(repo_path).learn(found, state["run_id"])
        except (OSError, ValueError) as exc:
            trace.add("repo_memory_error", error_type=type(exc).__name__)
            store.log(f"repository memory not updated: {type(exc).__name__}")
            return
        if learned:
            keys = ", ".join(entry.key for entry in learned)
            trace.add("repo_memory_learned", keys=[entry.key for entry in learned])
            store.log(f"learned repository conventions: {keys}")

    def finalize(self, state: FeatureState, trace: TraceRecorder, store: TaskStore) -> dict[str, Any]:
        review_message = ""
        if self.rt.agent.backend_factory is default_backend:
            from agent_system.orchestrator.handoff import review_delivery

            request = FeatureTaskRequest.model_validate(state["request"])
            diff = "".join(s.patch for s in self._plan(state).steps if s.status == "done")
            review = review_delivery(request.issue.repo_path, diff, trace,
                                     task_context=request.issue.title + "\n" + request.issue.description)
            review_message = review.message
            if review.outcome.status != "approved":
                store.log("implementation tested, manual review required")
                return {"status": "needs_user", "stop_reason": "review_required",
                        "detail": review_message, "review_message": review_message, "active": ""}
        self._learn(state, trace, store)
        store.log("all steps done; task completed")
        trace.add("task_completed")
        return {"status": "completed", "review_message": review_message, "stop_reason": "all_steps_done", "detail": "", "active": ""}


__all__ = [
    "FeatureAgent",
    "FeatureAgentConfig",
    "TaskIdConflict",
    "TaskNotFound",
    "load_conventions",
    "validate_task_id",
]
