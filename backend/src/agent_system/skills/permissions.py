"""Load-time and runtime tool permission enforcement for the Skills Framework.

Enforces least privilege at two layers:
1. Load-time (`validate_skill_permissions`): verifies that every tool in a skill's
   `allowed_tools` is registered and permitted for the calling agent/role.
2. Runtime (`SkillScopedRegistry`): wraps `ToolRegistry` / `TracingRegistry` and blocks
   any tool call not explicitly listed in the active skill's `allowed_tools` before the
   underlying tool or HITL graph is invoked.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from agent_system.skills.contracts import (
    LoadedSkill,
    SkillContract,
    SkillPermissionError,
    TOOL_NAME_RE,
)

ROLE_TOOL_POLICIES: dict[str, frozenset[str]] = {
    "reviewer": frozenset({"list_files", "read_file", "search_code", "git_diff"}),
    "read_only": frozenset({"list_files", "read_file", "search_code"}),
    "issue_agent": frozenset({"list_files", "read_file", "search_code"}),
    "release_notes_agent": frozenset(
        {
            "list_files",
            "read_file",
            "search_code",
            "git_log",
            "git_diff",
            "git_resolve_refs",
            "git_show_file",
        }
    ),
    "test_generation_agent": frozenset({
        "list_files",
        "read_file",
        "search_code",
        "apply_patch",
        "run_tests",
    }),
    "safe_refactor_agent": frozenset(
        {
            "list_files",
            "read_file",
            "search_code",
            "apply_patch",
            "run_tests",
            "git_status",
            "git_diff",
        }
    ),
}


def extract_registry_tools(registry: Any) -> set[str]:
    """Extract the set of registered tool names from a ToolRegistry, TracingRegistry, or collection."""
    if registry is None:
        return set()
    if hasattr(registry, "list_tools") and callable(registry.list_tools):
        tools = registry.list_tools()
        names: set[str] = set()
        for entry in tools:
            if isinstance(entry, Mapping) and isinstance(entry.get("name"), str):
                names.add(entry["name"])
            elif isinstance(entry, str):
                names.add(entry)
        return names
    for attr in ("_inner", "inner", "_registry", "registry"):
        inner_obj = getattr(registry, attr, None)
        if inner_obj is not None and inner_obj is not registry:
            return extract_registry_tools(inner_obj)
    if isinstance(registry, Mapping):
        return {str(k) for k in registry.keys()}
    if isinstance(registry, Collection) and not isinstance(registry, (str, bytes)):
        return {str(item) for item in registry}
    call_fn = getattr(registry, "call", None)
    if callable(call_fn):
        closure = getattr(call_fn, "__closure__", None) or ()
        for cell in closure:
            try:
                cell_val = cell.cell_contents
            except ValueError:
                continue
            if cell_val is not registry and (
                hasattr(cell_val, "list_tools") or hasattr(cell_val, "_inner")
            ):
                return extract_registry_tools(cell_val)
        return set(ROLE_TOOL_POLICIES["read_only"])
    raise SkillPermissionError(
        f"Cannot extract available tools from registry of type '{type(registry).__name__}'"
    )


def _compute_effective_tools(
    *,
    registry: Any | None = None,
    agent_allowed_tools: Collection[str] | None = None,
    agent_role: str | None = None,
) -> set[str] | None:
    effective_tools: set[str] | None = None

    if agent_allowed_tools is not None:
        effective_tools = {str(t) for t in agent_allowed_tools}

    if registry is not None:
        reg_tools = extract_registry_tools(registry)
        effective_tools = reg_tools if effective_tools is None else (effective_tools & reg_tools)

    if agent_role is not None:
        if not isinstance(agent_role, str) or not agent_role.strip():
            raise SkillPermissionError("agent_role must be a non-empty string when provided")
        role_key = agent_role.strip().lower()
        if role_key not in ROLE_TOOL_POLICIES:
            raise SkillPermissionError(f"Unknown agent role '{agent_role}'")
        role_tools = set(ROLE_TOOL_POLICIES[role_key])
        effective_tools = role_tools if effective_tools is None else (effective_tools & role_tools)

    return effective_tools


def validate_skill_permissions(
    contract: SkillContract | LoadedSkill,
    *,
    registry: Any | None = None,
    agent_allowed_tools: Collection[str] | None = None,
    agent_role: str | None = None,
) -> frozenset[str]:
    """Validate that `contract.allowed_tools` is a subset of the permitted tools for the registry/agent/role."""
    skill_contract = contract.contract if isinstance(contract, LoadedSkill) else contract
    requested = list(skill_contract.allowed_tools)

    for tool_name in requested:
        if not isinstance(tool_name, str) or not TOOL_NAME_RE.fullmatch(tool_name):
            raise SkillPermissionError(
                f"Skill '{skill_contract.name}' specifies invalid tool identifier '{tool_name}'"
            )

    effective_tools = _compute_effective_tools(
        registry=registry,
        agent_allowed_tools=agent_allowed_tools,
        agent_role=agent_role,
    )

    if effective_tools is not None:
        disallowed = [tool for tool in requested if tool not in effective_tools]
        if disallowed:
            raise SkillPermissionError(
                f"Skill '{skill_contract.name}' requests disallowed or unregistered tool(s) "
                f"{disallowed}; permitted tools: {sorted(effective_tools)}"
            )

    return frozenset(requested)


_BLOCKED_SCOPED_ATTRS: frozenset[str] = frozenset({
    "_inner",
    "inner",
    "registry",
    "_registry",
    "_tools",
    "_tool_graph",
    "__dict__",
    "_SkillScopedRegistry__inner",
})


def _unwrap_inner(scoped: SkillScopedRegistry) -> Any:
    return object.__getattribute__(scoped, "_SkillScopedRegistry__inner")


class SkillScopedRegistry:
    """Runtime proxy around ToolRegistry or TracingRegistry that enforces a skill's `allowed_tools`."""

    def __init__(
        self,
        inner: Any,
        skill: LoadedSkill | SkillContract | str | None = None,
        *,
        skill_name: str | None = None,
        allowed_tools: Collection[str] | None = None,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> None:
        if isinstance(skill, (LoadedSkill, SkillContract)):
            resolved_name = skill_name if skill_name is not None else skill.name
            resolved_tools = (
                list(allowed_tools) if allowed_tools is not None else list(skill.allowed_tools)
            )
        elif isinstance(skill, str):
            resolved_name = skill_name if skill_name is not None else skill
            if allowed_tools is None:
                raise ValueError("allowed_tools must be provided when skill is a name string")
            resolved_tools = list(allowed_tools)
        else:
            if not skill_name:
                raise ValueError("skill_name or skill must be provided")
            if allowed_tools is None:
                raise ValueError("allowed_tools or skill must be provided")
            resolved_name = skill_name
            resolved_tools = list(allowed_tools)

        if not isinstance(resolved_name, str) or not resolved_name.strip():
            raise ValueError("skill_name must be a non-empty string")
        if not resolved_tools:
            raise SkillPermissionError(
                f"Skill '{resolved_name}' must declare at least 1 allowed tool"
            )

        for tool_name in resolved_tools:
            if not isinstance(tool_name, str) or not TOOL_NAME_RE.fullmatch(tool_name):
                raise SkillPermissionError(
                    f"Skill '{resolved_name}' specifies invalid tool identifier '{tool_name}'"
                )

        effective_tools = _compute_effective_tools(
            registry=inner,
            agent_allowed_tools=agent_allowed_tools,
            agent_role=agent_role,
        )
        if effective_tools is not None:
            disallowed = [tool for tool in resolved_tools if tool not in effective_tools]
            if disallowed:
                raise SkillPermissionError(
                    f"Skill '{resolved_name}' requests disallowed or unregistered tool(s) "
                    f"{disallowed}; permitted tools: {sorted(effective_tools)}"
                )

        object.__setattr__(self, "_SkillScopedRegistry__inner", inner)
        object.__setattr__(self, "skill_name", resolved_name)
        object.__setattr__(self, "allowed_tools", frozenset(resolved_tools))
        object.__setattr__(
            self,
            "_agent_allowed_tools",
            frozenset(agent_allowed_tools) if agent_allowed_tools is not None else None,
        )
        object.__setattr__(self, "_agent_role", agent_role)

    def __getattribute__(self, item: str) -> Any:
        if item in _BLOCKED_SCOPED_ATTRS:
            raise AttributeError(
                f"SkillScopedRegistry blocks direct access to internal attribute '{item}'"
            )
        return object.__getattribute__(self, item)

    @classmethod
    def from_skill(
        cls,
        inner: Any,
        skill: LoadedSkill | SkillContract,
        *,
        agent_allowed_tools: Collection[str] | None = None,
        agent_role: str | None = None,
    ) -> SkillScopedRegistry:
        """Construct a `SkillScopedRegistry` directly from a `LoadedSkill` or `SkillContract`."""
        return cls(
            inner,
            skill,
            agent_allowed_tools=agent_allowed_tools,
            agent_role=agent_role,
        )

    def _check_allowed(self, tool_name: str) -> None:
        if tool_name not in self.allowed_tools:
            raise SkillPermissionError(
                f"Skill '{self.skill_name}' is not permitted to call tool '{tool_name}'. "
                f"Allowed tools for this skill: {sorted(self.allowed_tools)}"
            )

    def call(self, name: str, tool_input: Any, **kwargs: Any) -> Any:
        """Verify `name` is in `self.allowed_tools`, then delegate to the underlying registry."""
        self._check_allowed(name)
        return _unwrap_inner(self).call(name, tool_input, **kwargs)

    def action(self, name: str, tool_input: Any, **kwargs: Any) -> Any:
        """Verify `name` is in `self.allowed_tools`, then construct the action envelope."""
        self._check_allowed(name)
        return _unwrap_inner(self).action(name, tool_input, **kwargs)

    def build_tool_graph(self, name: str, **kwargs: Any) -> Any:
        """Verify `name` is in `self.allowed_tools`, then build the checkpointable tool graph."""
        self._check_allowed(name)
        return _unwrap_inner(self).build_tool_graph(name, **kwargs)

    def has_tool(self, name: str) -> bool:
        """Return True only if `name` is permitted for this skill and registered in the inner registry."""
        if name not in self.allowed_tools:
            return False
        inner = _unwrap_inner(self)
        if hasattr(inner, "has_tool") and callable(inner.has_tool):
            return bool(inner.has_tool(name))
        return name in extract_registry_tools(inner)

    def list_tools(self) -> list[dict[str, Any]]:
        """Return metadata only for tools permitted by this skill's `allowed_tools`."""
        inner = _unwrap_inner(self)
        if hasattr(inner, "list_tools") and callable(inner.list_tools):
            return [
                dict(entry)
                for entry in inner.list_tools()
                if isinstance(entry, Mapping) and entry.get("name") in self.allowed_tools
            ]
        return [{"name": name} for name in sorted(self.allowed_tools)]

    def for_workspace(self, workspace_root: str | Path, *, run_id: str) -> SkillScopedRegistry:
        """Bind the inner registry to `workspace_root` and preserve this skill's tool scope."""
        bound_inner = _unwrap_inner(self).for_workspace(workspace_root, run_id=run_id)
        return SkillScopedRegistry(
            bound_inner,
            skill_name=self.skill_name,
            allowed_tools=self.allowed_tools,
            agent_allowed_tools=object.__getattribute__(self, "_agent_allowed_tools"),
            agent_role=object.__getattribute__(self, "_agent_role"),
        )

    def register(self, *args: Any, **kwargs: Any) -> None:
        """Block dynamic tool registration from within a skill-scoped registry."""
        raise SkillPermissionError(
            f"Skill '{self.skill_name}' is not allowed to register tools on SkillScopedRegistry"
        )

    def __getattr__(self, item: str) -> Any:
        if item.startswith("_") or item in _BLOCKED_SCOPED_ATTRS or item == "register":
            raise AttributeError(
                f"SkillScopedRegistry blocks direct access to internal attribute '{item}'"
            )
        return getattr(_unwrap_inner(self), item)

    def __repr__(self) -> str:
        return (
            f"SkillScopedRegistry(skill_name={self.skill_name!r}, "
            f"allowed_tools={sorted(self.allowed_tools)!r})"
        )
