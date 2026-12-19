"""
LangGraph graph for the UC-01 issue triage subagent.

Flow:

    receive_request → gather_context → generate ──(LLM error)────────────────────────► END
                                          ▲  └──► validate ──(valid)──► filter_files → route → END
                                          │               ├─(invalid, attempts left)──► retry ─┐
                                          └───────────────┼────────────────────────────────────┘
                                                          └─(invalid, no attempts)──► give_up → END

Rules:
- Only this graph controls retries. The validator and route decider are pure functions: no LLM calls, no retries.
- LLM network/API/timeout failures (`LLMError`) end the run immediately with status="failed"; they are
  not schema errors and are not retried as such.
- Every step is recorded in the trace (same run_id) so a run can be followed end to end.
- Every terminating branch puts `result` into the state; `IssueAgent.run` returns that value.
"""

from __future__ import annotations

import logging
import operator
import time
from collections.abc import Collection
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Any, Callable, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from pydantic import ValidationError

from agent_system.core.config import config
from agent_system.core.contracts import (
    GatherContextInput,
    GatherContextOutput,
    IssueRequest,
    IssueResult,
    IssueTicket,
    Route,
    ValidationResult,
)
from agent_system.core.llm.client import LLMClient, LLMError, LLMMessage, parse_json_object
from agent_system.core.llm.metered import complete_traced
from agent_system.core.redaction import redact_secrets
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.skills import (
    LoadedSkill,
    ROLE_TOOL_POLICIES,
    SkillContractError,
    SkillError,
    SkillLoader,
    SkillPermissionError,
    SkillScopedRegistry,
    SkillSecurityError,
    extract_registry_tools,
    neutralize_skill_delimiters,
    render_skill_prompt_block,
    validate_skill_permissions,
)
from agent_system.subagents.issue_agent.prompts import (
    build_initial_messages,
    build_retry_messages,
    ticket_json_schema,
)
from agent_system.subagents.issue_agent.skills.bug_fix import bug_fix_context
from agent_system.subagents.issue_agent.skills.gather_context import gather_context
from agent_system.subagents.issue_agent.ticket_rules import (
    check_ticket_rules,
    format_pydantic_error,
    route_message,
    wrapped_ticket_hint,
)
from agent_system.subagents.issue_agent.tracing import TracingRegistry
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

TicketValidator = Callable[[dict[str, Any], str], ValidationResult]
"""(raw_ticket, repo_path) -> ValidationResult. Pure function provided by the validation module."""

RouteDecider = Callable[[IssueTicket], tuple[Route, str]]
"""valid ticket -> (selected route, short reason). Pure function provided by the validation module."""

SkillFn = Callable[[GatherContextInput, Any], GatherContextOutput]

BUILTIN_SKILL_EXECUTORS: dict[str, SkillFn] = {
    "gather_context": gather_context,
    "bug-fix": bug_fix_context,
}

MAX_TRACE_ERRORS = 10

# Each attempt runs 3 nodes (generate, validate, retry); EXTRA_STEPS covers the remaining graph nodes.
STEPS_PER_ATTEMPT = 3
EXTRA_STEPS = 10


class TriageData(TypedDict, total=False):
    request: IssueRequest
    supplemental_context: str
    pinned_skill: dict[str, Any] | None
    warnings: Annotated[list[str], operator.add]  # nodes only append warnings, never overwrite
    messages: list[LLMMessage]
    attempt: int  # number of LLM calls made so far
    response_text: str  # raw output of the latest LLM call
    errors: list[str]  # errors from the latest validation
    validation: ValidationResult | None
    ticket: IssueTicket | None  # None when the latest validation failed
    result: IssueResult  # only set once the graph has finished


class TraceSnapshot(TypedDict):
    run_id: str
    steps: list[dict[str, Any]]


class TriageState(TriageData, total=False):
    trace: TraceRecorder  # used inside node implementations


class CheckpointState(TriageData, total=False):
    trace: TraceSnapshot  # JSON at checkpoint boundaries; no pickle object


class IssueAgent:
    """
    Triage subagent: coordinates the LLM, skill/tools and validator for one issue.

    Args:
        llm: LLM client (real or FakeLLM).
        registry: ToolRegistry the skill uses to call tools.
        skill: Context-gathering skill, `gather_context` by default.
        validator: Ticket validator (validation module). None = only check the contract schema.
        route_decider: Route rules (validation module). None = keep the route the ticket proposes.
        max_retries: Maximum regenerations after the first attempt (2 => at most 3 generations).
        checkpointer: State storage; defaults to InMemorySaver for run/resume in one process.
        inherit_checkpointer: Use the calling graph's checkpointer when running as a subgraph.
    """

    def __init__(
        self,
        llm: LLMClient,
        registry: Any,
        skill: SkillFn | str | None = None,
        validator: TicketValidator | None = None,
        route_decider: RouteDecider | None = None,
        max_retries: int = config.MAX_RETRY_ATTEMPTS,
        checkpointer: BaseCheckpointSaver | None = None,
        *,
        inherit_checkpointer: bool = False,
        skill_name: str | None = None,
        skills_root: str | Path | None = None,
        agent_role: str | None = None,
        agent_allowed_tools: Collection[str] | None = None,
        pinned_skill: dict[str, Any] | None = None,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self.llm = llm
        self.registry = registry
        self.pinned_skill: dict[str, Any] | None = (
            dict(pinned_skill) if isinstance(pinned_skill, dict) else None
        )
        self._executor_error: str | None = None
        self._interrupted_trace_steps: list[dict[str, Any]] | None = None
        self._used_default_skill: bool = False
        self._explicit_skills_root: Path | None = (
            Path(skills_root) if skills_root is not None else None
        )

        if skill is None and skill_name is None:
            pinned_name = (
                self.pinned_skill.get("skill_name") or self.pinned_skill.get("name")
                if self.pinned_skill is not None
                else None
            )
            if isinstance(pinned_name, str) and pinned_name.strip():
                self._explicit_skill_name: str | None = pinned_name.strip()
                self.skill_name = pinned_name.strip()
                self.skill: SkillFn | None = BUILTIN_SKILL_EXECUTORS.get(self.skill_name)
                self._has_registered_executor = self.skill is not None
                if not self._has_registered_executor:
                    self._executor_error = (
                        f"Skill '{self.skill_name}' has a contract but no registered executor callable"
                    )
            else:
                self._used_default_skill = True
                self._explicit_skill_name = None
                self.skill_name = "gather_context"
                self.skill = gather_context
                self._has_registered_executor = True
            self._is_contract_backed_skill = True
        elif isinstance(skill, str):
            self._explicit_skill_name = skill
            if skill_name is not None and skill_name != skill:
                self._executor_error = f"Conflicting skill='{skill}' and skill_name='{skill_name}'"
            self.skill_name = skill
            self.skill = BUILTIN_SKILL_EXECUTORS.get(skill)
            self._has_registered_executor = (self.skill is not None) and (
                self._executor_error is None
            )
            if self.skill is None and self._executor_error is None:
                self._executor_error = f"Skill '{skill}' has no registered executor callable"
            self._is_contract_backed_skill = True
        elif skill is None and skill_name is not None:
            self._explicit_skill_name = skill_name
            self.skill_name = skill_name
            self.skill = BUILTIN_SKILL_EXECUTORS.get(skill_name)
            self._has_registered_executor = self.skill is not None
            if not self._has_registered_executor:
                self._executor_error = f"Skill '{skill_name}' has no registered executor callable"
            self._is_contract_backed_skill = True
        elif callable(skill):
            self._explicit_skill_name = skill_name
            fn_skill_name = getattr(skill, "skill_name", None)
            if skill_name is not None and fn_skill_name is not None and fn_skill_name != skill_name:
                self._executor_error = (
                    f"Skill callable '{fn_skill_name}' cannot be used as executor for skill_name='{skill_name}'"
                )
            self.skill_name = skill_name if skill_name is not None else (fn_skill_name or "gather_context")
            self.skill = skill
            self._has_registered_executor = self._executor_error is None
            self._is_contract_backed_skill = bool(
                fn_skill_name is not None
                or skill_name is not None
                or skills_root is not None
                or agent_role is not None
                or agent_allowed_tools is not None
            )
            if not self._is_contract_backed_skill:
                self.pinned_skill = None
        else:
            self._explicit_skill_name = skill_name
            self.skill_name = str(skill_name or "invalid_skill")
            self.skill = None
            self._has_registered_executor = False
            self._executor_error = (
                f"Invalid skill executor specification of type '{type(skill).__name__}'"
            )
            self._is_contract_backed_skill = True

        effective_root = skills_root
        if effective_root is None and self.pinned_skill is not None:
            pinned_root_val = self.pinned_skill.get("skills_root")
            if isinstance(pinned_root_val, (str, Path)) and str(pinned_root_val).strip():
                effective_root = pinned_root_val
        self.skills_root = Path(effective_root) if effective_root is not None else None

        effective_role = agent_role
        if effective_role is None and self.pinned_skill is not None:
            pinned_role_val = self.pinned_skill.get("agent_role")
            if isinstance(pinned_role_val, str) and pinned_role_val.strip():
                effective_role = pinned_role_val
        self.agent_role = effective_role
        self.agent_allowed_tools = (
            frozenset(agent_allowed_tools) if agent_allowed_tools is not None else None
        )
        self.skill_loader = SkillLoader(
            skills_root=self.skills_root,
            agent_allowed_tools=self.agent_allowed_tools,
            agent_role=self.agent_role,
        )
        self.validator = validator
        self.route_decider = route_decider
        self.max_retries = max_retries
        self.max_attempts = max_retries + 1
        self.checkpointer = checkpointer
        if self.checkpointer is None and not inherit_checkpointer:
            self.checkpointer = InMemorySaver()
        self.graph = self._build_graph()

    def run(self, request: IssueRequest, trace: TraceRecorder, *, supplemental_context: str = "") -> IssueResult:
        settings = self._run_config(trace.run_id)
        if self.checkpointer is None:
            settings.pop("configurable")
        elif self.graph.get_state(settings).values:
            raise ValueError("Run already exists; resume its pending approval or use a new run_id")
        self._interrupted_trace_steps = None
        initial_state: CheckpointState = {
            "request": request,
            "trace": {"run_id": trace.run_id, "steps": deepcopy(trace.steps)},
            "supplemental_context": supplemental_context,
            "warnings": [],
            "attempt": 0,
        }
        if self.pinned_skill is not None:
            initial_state["pinned_skill"] = deepcopy(self.pinned_skill)
        try:
            final_state = self.graph.invoke(initial_state, settings)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            failed_steps = getattr(exc, "_failed_trace_steps", None)
            if isinstance(failed_steps, list):
                trace.steps[:] = failed_steps
            raise
        if final_state.get("__interrupt__") and self._interrupted_trace_steps is not None:
            trace.steps[:] = list(self._interrupted_trace_steps)
            public_state = {
                **final_state,
                "trace": {"run_id": trace.run_id, "steps": list(self._interrupted_trace_steps)},
            }
            return self._public_result(public_state)
        trace.steps[:] = final_state["trace"]["steps"]
        return self._public_result(final_state)

    def resume(self, run_id: str, decision: dict[str, Any]) -> IssueResult:
        """Resume a human decision on the existing checkpoint, without new input."""
        settings = self._run_config(run_id)
        snapshot = self.graph.get_state(settings)
        pending = [item for task in snapshot.tasks for item in task.interrupts]
        if not pending:
            raise ValueError("No pending approval exists for this run_id")
        if len(pending) != 1:
            raise ValueError("Resume one pending approval at a time")

        snapshot_values = snapshot.values if isinstance(snapshot.values, dict) else {}
        snapshot_pinned = snapshot_values.get("pinned_skill")
        if snapshot_pinned is not None:
            if not self._is_contract_backed_skill:
                raise SkillSecurityError(
                    "Cannot resume a contract-backed checkpoint with an unlinked ad-hoc skill callable"
                )
            if not isinstance(snapshot_pinned, dict):
                raise SkillSecurityError(
                    "Checkpoint contains corrupted pinned skill configuration for tool approval resume"
                )
            pinned_name = snapshot_pinned.get("skill_name") or snapshot_pinned.get("name")
            pinned_root = snapshot_pinned.get("skills_root")
            pinned_version = snapshot_pinned.get("version")
            pinned_hash = snapshot_pinned.get("content_hash")
            raw_tools = snapshot_pinned.get("allowed_tools")
            if (
                not isinstance(pinned_name, str)
                or not pinned_name.strip()
                or not isinstance(pinned_root, str)
                or not pinned_root.strip()
                or not isinstance(pinned_version, str)
                or not pinned_version.strip()
                or not isinstance(pinned_hash, str)
                or not pinned_hash.strip()
                or not isinstance(raw_tools, (list, tuple, set, frozenset))
                or not raw_tools
                or not all(isinstance(t, str) and t.strip() for t in raw_tools)
            ):
                raise SkillSecurityError(
                    "Checkpoint contains incomplete pinned skill configuration for tool approval resume"
                )
            pending_value = pending[0].value
            if isinstance(pending_value, dict):
                pending_tool = pending_value.get("tool_name")
                pinned_tool_set = {str(t).strip() for t in raw_tools}
                if pending_tool and pending_tool not in pinned_tool_set:
                    raise SkillPermissionError(
                        f"Pending approval tool '{pending_tool}' is outside pinned allowed_tools "
                        f"{sorted(pinned_tool_set)} for skill '{pinned_name.strip()}'"
                    )
        elif self._is_contract_backed_skill:
            raise SkillSecurityError(
                "Checkpoint is missing pinned skill configuration for tool approval resume; please restart the run"
            )

        self._interrupted_trace_steps = None
        final_state = self.graph.invoke(Command(resume={pending[0].id: decision}), settings)
        if final_state.get("__interrupt__") and self._interrupted_trace_steps is not None:
            public_state = {
                **final_state,
                "trace": {
                    "run_id": final_state["trace"]["run_id"],
                    "steps": list(self._interrupted_trace_steps),
                },
            }
            return self._public_result(public_state)
        return self._public_result(final_state)

    def _run_config(self, run_id: str) -> dict[str, Any]:
        if not run_id:
            raise ValueError("A stable run_id is required")
        return {"configurable": {"thread_id": run_id},
                "recursion_limit": STEPS_PER_ATTEMPT * self.max_attempts + EXTRA_STEPS}

    @staticmethod
    def _public_result(state: dict[str, Any]) -> IssueResult:
        if state.get("__interrupt__"):
            return IssueResult(
                status="needs_user", run_id=state["trace"]["run_id"],
                message="A tool action requires your approval before this run can continue.",
                warnings=state["warnings"], trace=state["trace"]["steps"],
                approval_requests=[item.value for item in state["__interrupt__"]],
            )
        return state["result"]

    def _checkpoint_node(self, node: Callable[[TriageState], dict[str, Any]]):
        """Persist trace mutations explicitly using JSON, without pickle objects."""
        def invoke(state: CheckpointState) -> dict[str, Any]:
            trace = TraceRecorder(state["trace"]["run_id"])
            trace.steps = deepcopy(state["trace"]["steps"])
            try:
                result = node({**state, "trace": trace})
            except GraphBubbleUp:
                self._interrupted_trace_steps = list(trace.steps)
                raise
            except Exception as exc:
                setattr(exc, "_failed_trace_steps", list(trace.steps))
                raise
            return {**result, "trace": {"run_id": trace.run_id, "steps": trace.steps}}
        return invoke

    def _build_graph(self):
        graph = StateGraph(CheckpointState)
        graph.add_node("receive_request", self._checkpoint_node(self._receive_request))
        graph.add_node("gather_context", self._checkpoint_node(self._gather_context))
        graph.add_node("generate", self._checkpoint_node(self._generate))
        graph.add_node("validate", self._checkpoint_node(self._validate_ticket))
        graph.add_node("retry", self._checkpoint_node(self._retry))
        graph.add_node("give_up", self._checkpoint_node(self._give_up))
        graph.add_node("filter_files", self._checkpoint_node(self._filter_files))
        graph.add_node("route", self._checkpoint_node(self._route))

        graph.add_edge(START, "receive_request")
        graph.add_edge("receive_request", "gather_context")
        graph.add_edge("gather_context", "generate")
        graph.add_conditional_edges(
            "generate", self._after_generate, {"validate": "validate", "end": END}
        )
        graph.add_conditional_edges(
            "validate",
            self._after_validate,
            {"filter_files": "filter_files", "retry": "retry", "give_up": "give_up"},
        )
        graph.add_edge("retry", "generate")
        graph.add_edge("filter_files", "route")
        graph.add_edge("route", END)
        graph.add_edge("give_up", END)
        return graph.compile(checkpointer=self.checkpointer)

    def _receive_request(self, state: TriageState) -> dict[str, Any]:
        request = state["request"]
        state["trace"].add(
            "request_received",
            request_id=request.request_id,
            title=redact_secrets(request.title)[:200],
            has_clarified_text=bool(request.clarified_text),
            repo_path=request.repo_path,
        )
        existing_pinned = state.get("pinned_skill")
        if isinstance(existing_pinned, dict) and existing_pinned:
            return {"pinned_skill": dict(existing_pinned)}
        if self.pinned_skill is not None:
            return {"pinned_skill": dict(self.pinned_skill)}
        if (
            self._is_contract_backed_skill
            and self._has_registered_executor
            and self._executor_error is None
        ):
            bound_registry = self.registry
            if isinstance(bound_registry, ToolRegistry):
                bound_registry = bound_registry.for_workspace(
                    request.repo_path, run_id=state["trace"].run_id
                )
            try:
                loaded, version, effective_tools, _ = self._resolve_loaded_skill(bound_registry)
            except SkillError:
                return {}
            if loaded is not None and effective_tools is not None:
                return {
                    "pinned_skill": {
                        "skill_name": loaded.name,
                        "skills_root": str(self.skill_loader._resolve_root()),
                        "version": version,
                        "content_hash": loaded.content_hash,
                        "allowed_tools": sorted(effective_tools),
                        "agent_role": self.agent_role,
                    }
                }
        return {}

    def _resolve_loaded_skill(
        self,
        registry: Any,
        state_pinned: dict[str, Any] | None = None,
    ) -> tuple[LoadedSkill | None, str, frozenset[str] | None, SkillFn]:
        """Load the active skill contract and return `(loaded_skill, version, effective_allowed_tools, executor_fn)`."""
        if state_pinned is not None and not self._is_contract_backed_skill:
            raise SkillSecurityError(
                "Cannot resume a contract-backed checkpoint with an unlinked ad-hoc skill callable"
            )
        if self._is_contract_backed_skill or state_pinned is not None:
            active_pinned = state_pinned if state_pinned is not None else self.pinned_skill
            if active_pinned is not None:
                if not isinstance(active_pinned, dict):
                    raise SkillSecurityError("Invalid pinned_skill format in checkpoint state")
                pinned_name = active_pinned.get("skill_name") or active_pinned.get("name")
                pinned_root = active_pinned.get("skills_root")
                pinned_version = active_pinned.get("version")
                pinned_hash = active_pinned.get("content_hash")
                raw_tools = active_pinned.get("allowed_tools")
                pinned_role = active_pinned.get("agent_role")

                if (
                    not isinstance(pinned_name, str)
                    or not pinned_name.strip()
                    or not isinstance(pinned_root, str)
                    or not pinned_root.strip()
                    or not isinstance(pinned_version, str)
                    or not pinned_version.strip()
                    or not isinstance(pinned_hash, str)
                    or not pinned_hash.strip()
                    or not isinstance(raw_tools, (list, tuple, set, frozenset))
                    or not raw_tools
                    or not all(isinstance(t, str) and t.strip() for t in raw_tools)
                ):
                    raise SkillSecurityError(
                        "Corrupted or incomplete pinned_skill metadata in checkpoint state"
                    )

                pinned_name = pinned_name.strip()
                if not self._used_default_skill and self.skill_name != pinned_name:
                    raise SkillContractError(
                        f"Cannot override pinned skill '{pinned_name}' with '{self.skill_name}' on resume"
                    )

                if self._explicit_skills_root is not None:
                    try:
                        explicit_resolved = self._explicit_skills_root.expanduser().resolve()
                        pinned_resolved = Path(pinned_root).expanduser().resolve()
                    except OSError as exc:
                        raise SkillSecurityError(
                            f"Could not resolve skills_root while verifying pinned skill: {exc}"
                        ) from exc
                    if explicit_resolved != pinned_resolved:
                        raise SkillSecurityError(
                            f"Cannot override pinned skills_root '{pinned_root}' with '{self._explicit_skills_root}' on resume"
                        )

                pinned_loader = SkillLoader(
                    skills_root=pinned_root,
                    agent_role=pinned_role,
                )
                loaded = pinned_loader.load(
                    pinned_name,
                    agent_role=pinned_role,
                )

                if loaded.version != pinned_version or loaded.content_hash != pinned_hash:
                    raise SkillContractError(
                        f"Skill '{loaded.name}' contract version/hash changed while run was paused "
                        f"(pinned={pinned_version}, current={loaded.version})"
                    )

                pinned_tools = frozenset(str(t).strip() for t in raw_tools)
                if not (pinned_tools <= frozenset(loaded.allowed_tools)):
                    raise SkillPermissionError(
                        f"Skill '{loaded.name}' contract no longer permits pinned tool scope"
                    )

                if self.agent_role is not None and self.agent_role != pinned_role:
                    validate_skill_permissions(loaded, agent_role=self.agent_role)
                    role_policy = ROLE_TOOL_POLICIES.get(self.agent_role.strip().lower())
                    if role_policy is not None:
                        revoked_by_role = pinned_tools - role_policy
                        if revoked_by_role:
                            raise SkillPermissionError(
                                f"Role '{self.agent_role}' revoked tool(s) {sorted(revoked_by_role)} "
                                f"required by pinned skill '{loaded.name}'"
                            )

                host_tools = extract_registry_tools(registry)
                revoked = pinned_tools - host_tools
                if revoked:
                    raise SkillPermissionError(
                        f"Host registry revoked tool(s) {sorted(revoked)} required by pinned skill '{loaded.name}'"
                    )

                if self.agent_allowed_tools is not None:
                    revoked_by_agent = pinned_tools - self.agent_allowed_tools
                    if revoked_by_agent:
                        raise SkillPermissionError(
                            f"Agent allowlist revoked tool(s) {sorted(revoked_by_agent)} required by pinned skill '{loaded.name}'"
                        )

                if self._executor_error is not None:
                    raise SkillContractError(self._executor_error)

                if self._used_default_skill or not self._has_registered_executor or self.skill is None:
                    resolved_skill_fn = BUILTIN_SKILL_EXECUTORS.get(loaded.name)
                    if resolved_skill_fn is None:
                        raise SkillContractError(
                            f"Skill '{loaded.name}' has no registered executor callable"
                        )
                else:
                    resolved_skill_fn = self.skill

                return loaded, loaded.version, pinned_tools & host_tools, resolved_skill_fn

            loaded = self.skill_loader.load(
                self.skill_name,
                registry=registry,
                agent_allowed_tools=self.agent_allowed_tools,
                agent_role=self.agent_role,
            )
            if self._executor_error is not None:
                raise SkillContractError(self._executor_error)
            if not self._has_registered_executor or self.skill is None:
                raise SkillContractError(
                    f"Skill '{self.skill_name}' has a valid contract but no registered executor callable"
                )
            effective_tools = frozenset(loaded.allowed_tools) & extract_registry_tools(registry)
            if self.agent_allowed_tools is not None:
                effective_tools = effective_tools & self.agent_allowed_tools
            return loaded, loaded.version, effective_tools, self.skill

        # Ad-hoc test callable without a skill_name attribute: still resolve deterministic version for trace
        assert self.skill is not None
        try:
            loaded_default = SkillLoader().load("gather_context")
            return None, loaded_default.version, None, self.skill
        except Exception:
            return None, "sha256:000000000000", None, self.skill

    def _gather_context(self, state: TriageState) -> dict[str, Any]:
        request, trace = state["request"], state["trace"]
        registry = self.registry
        if isinstance(registry, ToolRegistry):
            registry = registry.for_workspace(request.repo_path, run_id=trace.run_id)
        traced_registry = TracingRegistry(registry, trace)
        skill_input = GatherContextInput(
            title=request.title,
            description=request.description,
            repo_path=request.repo_path,
            clarified_text=request.clarified_text,
            conversation_context=state.get("supplemental_context") or None,
        )

        state_pinned = state.get("pinned_skill") or self.pinned_skill
        pinned_name = (
            state_pinned.get("skill_name") or state_pinned.get("name")
            if isinstance(state_pinned, dict)
            else None
        )
        if isinstance(pinned_name, str) and pinned_name.strip():
            active_skill_name = pinned_name.strip()
        else:
            active_skill_name = self.skill_name

        started = time.perf_counter()
        try:
            loaded_skill, skill_version, pinned_effective_tools, active_skill_fn = (
                self._resolve_loaded_skill(registry, state_pinned=state_pinned)
            )
        except SkillError as exc:
            error_msg = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
            trace.add(
                "skill_start",
                skill=active_skill_name,
                version="unverified",
                run_id=trace.run_id,
            )
            trace.add(
                "skill_error",
                skill=active_skill_name,
                version="unverified",
                run_id=trace.run_id,
                status="failed",
                error=error_msg,
                tools=[],
                duration_ms=ms_since(started),
            )
            trace.add(
                "skill_end",
                skill=active_skill_name,
                version="unverified",
                run_id=trace.run_id,
                status="failed",
                success=False,
                error=error_msg,
                tools=[],
                source_count=0,
                files_found=0,
                keywords=[],
                duration_ms=ms_since(started),
            )
            raise

        execution_registry: Any = traced_registry
        skill_prompt_block = ""
        if loaded_skill is not None:
            active_skill_name = loaded_skill.name
            pinned_role = (
                state_pinned.get("agent_role")
                if isinstance(state_pinned, dict)
                else None
            )
            effective_role = self.agent_role or pinned_role
            execution_registry = SkillScopedRegistry(
                traced_registry,
                loaded_skill,
                allowed_tools=pinned_effective_tools,
                agent_allowed_tools=pinned_effective_tools,
                agent_role=effective_role,
            )
            skill_prompt_block = render_skill_prompt_block(loaded_skill)

        trace.add(
            "skill_start",
            skill=active_skill_name,
            version=skill_version,
            run_id=trace.run_id,
        )
        warnings: list[str] = []
        context: GatherContextOutput | None = None
        context_error: str | None = None
        try:
            context = active_skill_fn(skill_input, execution_registry)
        except GraphBubbleUp:
            raise
        except SkillError as exc:
            context_error = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
            trace.add(
                "skill_error",
                skill=active_skill_name,
                version=skill_version,
                run_id=trace.run_id,
                status="failed",
                error=context_error,
                tools=traced_registry.tools_called,
                duration_ms=ms_since(started),
            )
            trace.add(
                "skill_end",
                skill=active_skill_name,
                version=skill_version,
                run_id=trace.run_id,
                status="failed",
                success=False,
                error=context_error,
                tools=traced_registry.tools_called,
                source_count=0,
                files_found=0,
                keywords=[],
                duration_ms=ms_since(started),
            )
            raise
        except Exception as exc:
            context_error = neutralize_skill_delimiters(f"{type(exc).__name__}: {exc}")
            logger.exception("%s failed (run=%s)", active_skill_name, trace.run_id)
            trace.add(
                "skill_error",
                skill=active_skill_name,
                version=skill_version,
                run_id=trace.run_id,
                status="failed",
                error=context_error,
                tools=traced_registry.tools_called,
                duration_ms=ms_since(started),
            )
            trace.add(
                "skill_end",
                skill=active_skill_name,
                version=skill_version,
                run_id=trace.run_id,
                status="failed",
                success=False,
                error=context_error,
                tools=traced_registry.tools_called,
                source_count=0,
                files_found=0,
                keywords=[],
                duration_ms=ms_since(started),
            )
            warnings.append(
                f"Could not gather context from the repository ({context_error}); "
                "the result may lack evidence."
            )
        else:
            trace.add(
                "skill_end",
                skill=active_skill_name,
                version=skill_version,
                run_id=trace.run_id,
                status="completed",
                success=True,
                tools=traced_registry.tools_called,
                source_count=len(context.sources),
                files_found=len(context.files_found),
                keywords=context.keywords_used,
                duration_ms=ms_since(started),
            )
            warnings.extend(f"Tool error while gathering context: {e}" for e in traced_registry.errors)

        return {
            "messages": build_initial_messages(
                request,
                context,
                context_error,
                state.get("supplemental_context", ""),
                skill_prompt_block=skill_prompt_block,
            ),
            "warnings": warnings,
        }

    def _generate(self, state: TriageState) -> dict[str, Any]:
        trace, messages = state["trace"], state["messages"]
        attempt = state["attempt"] + 1
        trace.add(
            "llm_request",
            attempt=attempt,
            max_attempts=self.max_attempts,
            provider=getattr(self.llm, "name", type(self.llm).__name__),
            model=getattr(self.llm, "model", ""),
            message_count=len(messages),
        )
        started = time.perf_counter()
        try:
            response = complete_traced(self.llm, trace, messages, ticket_json_schema())
        except LLMError as exc:
            trace.add(
                "llm_error",
                attempt=attempt,
                error_type=exc.kind,
                error=str(exc),
                duration_ms=ms_since(started),
            )
            message = (
                f"LLM call failed ({exc.kind}): {exc}. This is an LLM connection/service error, "
                "not a schema error; no ticket was created. Please try again later."
            )
            return {"attempt": attempt, "result": _failed(state, message, error_type=exc.kind)}

        trace.add(
            "llm_response",
            attempt=attempt,
            chars=len(response.text),
            usage=response.usage,
            duration_ms=ms_since(started),
        )
        return {"attempt": attempt, "response_text": response.text}

    @staticmethod
    def _after_generate(state: TriageState) -> str:
        return "end" if "result" in state else "validate"

    def _validate_ticket(self, state: TriageState) -> dict[str, Any]:
        ticket, errors, validation = self._check_response(
            state["response_text"], state["request"].repo_path
        )
        state["trace"].add(
            "validation",
            attempt=state["attempt"],
            valid=not errors,
            errors=errors[:MAX_TRACE_ERRORS],
            warnings=validation.warnings if validation else [],
            invalid_files=validation.invalid_files if validation else [],
        )
        return {"ticket": ticket, "errors": errors, "validation": validation}

    def _check_response(
        self, text: str, repo_path: str
    ) -> tuple[IssueTicket | None, list[str], ValidationResult | None]:
        """Return (ticket if valid, list of errors, validator result if any)."""
        try:
            raw = parse_json_object(text)
        except ValueError as exc:
            return None, [f"Output is not a valid JSON object: {exc}"], None

        ticket: IssueTicket | None
        try:
            ticket = IssueTicket.model_validate(raw)
        except ValidationError as exc:
            ticket = None
            errors = wrapped_ticket_hint(raw) + [format_pydantic_error(e) for e in exc.errors()]
        else:
            errors = check_ticket_rules(ticket)

        validation: ValidationResult | None = None
        if self.validator is not None:
            validation = self.validator(raw, repo_path)
            errors.extend(e for e in validation.errors if e not in errors)
            if not validation.is_valid and not validation.errors:
                errors.append("Validator marked the ticket invalid without giving a specific error")

        return (ticket if not errors else None), errors, validation

    def _after_validate(self, state: TriageState) -> str:
        if state["ticket"] is not None:
            return "filter_files"
        return "retry" if state["attempt"] < self.max_attempts else "give_up"

    def _retry(self, state: TriageState) -> dict[str, Any]:
        attempt, errors = state["attempt"], state["errors"]
        state["trace"].add(
            "retry",
            attempt=attempt,
            next_attempt=attempt + 1,
            reason="invalid_schema",
            error_count=len(errors),
        )
        retry_messages = build_retry_messages(
            state["response_text"], errors, attempt, self.max_attempts
        )
        return {"messages": state["messages"] + retry_messages}

    def _give_up(self, state: TriageState) -> dict[str, Any]:
        errors = state["errors"]
        state["trace"].add(
            "retry_exhausted", attempts=self.max_attempts, errors=errors[:MAX_TRACE_ERRORS]
        )
        message = (
            f"Could not produce a valid ticket after {self.max_attempts} generations "
            f"(1 initial + {self.max_retries} retries). Last errors: " + "; ".join(errors[:5])
        )
        return {"result": _failed(state, message, error_type="invalid_schema")}

    def _filter_files(self, state: TriageState) -> dict[str, Any]:
        ticket, validation, trace = state["ticket"], state["validation"], state["trace"]
        if validation is None:
            if ticket.affected_files:
                return {
                    "warnings": [
                        "No validation module: affected_files were not verified to exist in the repo."
                    ]
                }
            return {}

        warnings = list(validation.warnings)
        if not validation.invalid_files and validation.valid_files is None:
            return {"warnings": warnings}

        if validation.valid_files is not None:
            kept = list(dict.fromkeys(validation.valid_files))
        else:
            invalid = set(validation.invalid_files or [])
            kept = [f for f in ticket.affected_files if f not in invalid]

        removed = list(dict.fromkeys(validation.invalid_files or []))
        if removed:
            trace.add("affected_files_filtered", removed=removed, kept=kept)
            warnings.append(
                "Removed affected_files that do not exist or are outside the repo: " + ", ".join(removed)
            )
        elif set(ticket.affected_files) != set(kept):
            trace.add("affected_files_filtered", removed=[], kept=kept)

        return {
            "ticket": ticket.model_copy(update={"affected_files": kept}),
            "warnings": warnings,
        }

    def _route(self, state: TriageState) -> dict[str, Any]:
        ticket = state["ticket"]
        warnings = list(state["warnings"])
        proposed = ticket.route
        if self.route_decider is not None:
            selected, reason = self.route_decider(ticket)
        else:
            selected, reason = proposed, "Route proposed by the agent; passed schema and consistency checks"

        if selected != proposed:
            warnings.append(f"Route adjusted from '{proposed}' to '{selected}': {reason}")
            ticket = ticket.model_copy(update={"route": selected})

        state["trace"].add("route", selected=selected, proposed=proposed, reason=reason)
        status = "needs_user" if selected == "ask_user" else "completed"
        result = _finish(state["trace"], status, ticket, route_message(ticket), warnings)
        return {"ticket": ticket, "result": result}


def _failed(state: TriageState, message: str, error_type: str) -> IssueResult:
    return _finish(state["trace"], "failed", None, message, state["warnings"], error_type=error_type)


def _finish(
    trace: TraceRecorder,
    status: str,
    ticket: IssueTicket | None,
    message: str,
    warnings: list[str],
    **extra: Any,
) -> IssueResult:
    unique_warnings = list(dict.fromkeys(warnings))
    trace.add("finish", status=status, warning_count=len(unique_warnings), **extra)
    return IssueResult(
        status=status,
        ticket=ticket,
        message=message,
        warnings=unique_warnings,
        run_id=trace.run_id,
        trace=trace.steps,
    )
