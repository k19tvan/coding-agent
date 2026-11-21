"""
Issue triage subagent (UC-01), implemented with LangGraph.

Use `create_issue_agent(llm)` to get a subagent wired with the default validator, route decider and
tool registry, or build `IssueAgent(...)` directly to swap individual parts (tests/evals).
"""

from __future__ import annotations

from collections.abc import Collection
import importlib
import logging
from pathlib import Path
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from agent_system.core.config import config
from agent_system.core.llm.client import LLMClient
from agent_system.subagents.issue_agent.graph import BUILTIN_SKILL_EXECUTORS, IssueAgent, SkillFn
from agent_system.subagents.issue_agent.skills.bug_fix import bug_fix_context, bug_fix_skill
from agent_system.subagents.issue_agent.skills.gather_context import gather_context
from agent_system.subagents.issue_agent.tools.registry import default_registry

__all__ = [
    "BUILTIN_SKILL_EXECUTORS",
    "IssueAgent",
    "bug_fix_context",
    "bug_fix_skill",
    "create_issue_agent",
    "gather_context",
]

logger = logging.getLogger(__name__)

# Hook functions of the validation module; see docs/decisions/02_agent_loop_interfaces.md
VALIDATOR_HOOK = ("agent_system.subagents.issue_agent.validation.issue_schema", "validate_ticket")
ROUTE_DECIDER_HOOK = ("agent_system.subagents.issue_agent.validation.routing", "decide_route")


def create_issue_agent(
    llm: LLMClient,
    registry: Any | None = None,
    skill: SkillFn | str | None = None,
    *,
    skill_name: str | None = None,
    skills_root: str | Path | None = None,
    agent_role: str | None = None,
    agent_allowed_tools: Collection[str] | None = None,
    pinned_skill: dict[str, Any] | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    inherit_checkpointer: bool = False,
) -> IssueAgent:
    """
    Create an IssueAgent with the default configuration.

    Args:
        llm: LLM client for the subagent.
        registry: ToolRegistry (defaults to `default_registry`).
        skill: Context-gathering skill callable or skill name (defaults to `gather_context` when neither `skill` nor `skill_name` is specified).
        skill_name: Optional skill contract name in `skills/<name>/SKILL.md` (e.g., `"gather_context"`, `"bug-fix"`).
        skills_root: Optional custom skills root directory.
        agent_role: Optional role policy name (e.g., `"reviewer"`, `"issue_agent"`).
        agent_allowed_tools: Optional explicit allowlist of tool names for the agent.
        pinned_skill: Optional pinned skill snapshot restored when resuming a paused run.
    """
    return IssueAgent(
        llm=llm,
        registry=registry if registry is not None else default_registry,
        skill=skill,
        validator=_load_hook(*VALIDATOR_HOOK),
        route_decider=_load_hook(*ROUTE_DECIDER_HOOK),
        max_retries=config.MAX_RETRY_ATTEMPTS,
        checkpointer=checkpointer,
        inherit_checkpointer=inherit_checkpointer,
        skill_name=skill_name,
        skills_root=skills_root,
        agent_role=agent_role,
        agent_allowed_tools=agent_allowed_tools,
        pinned_skill=pinned_skill,
    )


def _load_hook(module_name: str, attr: str) -> Any:
    """
    Load a hook function from the validation module if the module exists.

    Only skipped when that module itself is missing; import errors raised inside the module still propagate.
    """
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            return None
        raise
    hook = getattr(module, attr, None)
    if hook is None:
        logger.warning("Module %s does not define '%s'; skipping hook.", module_name, attr)
    return hook
