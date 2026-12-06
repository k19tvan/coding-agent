"""Tool registry for the issue agent.

The registry gives a single interface for calling tools; the agent calls tools through it instead
of importing each one directly.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from pydantic import BaseModel

from agent_system.core.config import config
from agent_system.core.contracts import ToolInput, ToolOutput
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.hitl_gate import ApprovalRequired, HITLGate
from agent_system.core.security.policy import Action, SecurityPolicy

logger = logging.getLogger(__name__)

# A tool takes a ToolInput (or subclass) and returns a ToolOutput (or subclass)
ToolFn = Callable[[Any], Any]


class ToolRegistry:
    """
    Registry of all tools in the system.

    Usage:
        registry = ToolRegistry()
        registry.register("list_files", list_files_fn, description="List files in the repo")
        result = registry.call("list_files", ListFilesInput(...))
    """

    def __init__(self, workspace_root: str | Path | None = None, *,
                 run_id: str | None = None, audit_logger: AuditLogger | None = None) -> None:
        self._tools: dict[str, dict[str, Any]] = {}
        self.workspace_root = Path(workspace_root).resolve() if workspace_root is not None else None
        self.run_id = run_id or str(uuid4())
        self.audit_logger = audit_logger if audit_logger is not None else AuditLogger()

    def for_workspace(self, workspace_root: str | Path, *, run_id: str) -> ToolRegistry:
        """Bind the host-selected root/run once, before accepting model tool input."""
        from agent_system.interfaces.bridge import (
            active_bridge_session_id,
            create_bridge_tool_fn,
            is_bridge_repo_path,
        )

        bridge_sid = active_bridge_session_id.get()
        if bridge_sid and is_bridge_repo_path(str(workspace_root)):
            registry = ToolRegistry(None, run_id=run_id, audit_logger=self.audit_logger)
            registry._tools = {name: dict(entry) for name, entry in self._tools.items()}
            for name, entry in registry._tools.items():
                if name in ("list_files", "search_code", "read_file") and entry.get("output_schema") is not None:
                    entry["fn"] = create_bridge_tool_fn(name, bridge_sid, entry["output_schema"])
            return registry

        root = Path(workspace_root).resolve()
        if self.workspace_root is not None and root != self.workspace_root:
            raise ValueError("A bound registry cannot be moved to another workspace")
        registry = ToolRegistry(root, run_id=run_id, audit_logger=self.audit_logger)
        registry._tools = {name: dict(entry) for name, entry in self._tools.items()}
        if config.TOOLS_TRANSPORT == "mcp":
            from agent_system.interfaces.mcp_client import (
                MCP_SUPPORTED_TOOLS,
                MCPClientAdapter,
                create_mcp_tool_fn,
            )
            from agent_system.interfaces.mcp_server import create_mcp_server

            mcp_server = create_mcp_server(workspace_root=root, audit_logger=self.audit_logger)
            read_adapter = MCPClientAdapter(mcp_server, token="token-read-only")
            exec_adapter = MCPClientAdapter(mcp_server, token="token-executor")
            for name, entry in registry._tools.items():
                if name in MCP_SUPPORTED_TOOLS and entry.get("output_schema") is not None:
                    adapter = exec_adapter if name == "run_tests" else read_adapter
                    entry["fn"] = create_mcp_tool_fn(name, adapter, entry["output_schema"])
        return registry

    def register(
        self,
        name: str,
        fn: ToolFn,
        description: str = "",
        input_schema: type[ToolInput] | None = None,
        output_schema: type[ToolOutput] | None = None,
        *,
        action_type: str | None = None,
    ) -> None:
        """Register a tool under a unique name; re-registering a name overwrites it."""
        if name in self._tools:
            logger.warning("Tool '%s' already exists in the registry, overwriting.", name)
        self._tools[name] = {
            "fn": fn,
            "description": description,
            "input_schema": input_schema,
            "output_schema": output_schema,
            "action_type": action_type or name,
        }
        logger.debug("Registered tool: %s", name)

    def call(self, name: str, tool_input: Any, **kwargs: Any) -> Any:
        """Intercept every call. Unknown actions require approval, never auto-run.

        Standalone repository calls retain the original host-supplied repo_path
        API. Agent workflows must use for_workspace() to pin this trust boundary.
        Risky standalone calls raise ApprovalRequired without executing anything;
        use build_tool_graph(checkpointer=...) for an interactive workflow.
        """
        action = self.action(name, tool_input, **kwargs)
        from agent_system.interfaces.bridge import (
            active_bridge_session_id,
            create_bridge_tool_fn,
            is_bridge_repo_path,
        )

        bridge_sid = active_bridge_session_id.get()
        data = action.payload.get("input") if isinstance(action.payload, dict) else None
        raw_repo = data.get("repo_path") if isinstance(data, dict) else None
        if bridge_sid and (
            is_bridge_repo_path(raw_repo) or is_bridge_repo_path(str(self.workspace_root or ""))
        ):
            if name in ("list_files", "search_code", "read_file"):
                output_schema = self._tools[name]["output_schema"] or ToolOutput
                return create_bridge_tool_fn(name, bridge_sid, output_schema)(tool_input)

        root = self.workspace_root
        if root is None:
            data = action.payload["input"]
            root = Path(data.get("repo_path", Path.cwd())) if isinstance(data, dict) else Path.cwd()
        graph = self._tool_graph(name, SecurityPolicy(root), input_type=type(tool_input))
        state = graph.invoke({"action": action.model_dump(mode="json"), "run_id": self.run_id})
        if state.get("__interrupt__"):
            raise ApprovalRequired(state["__interrupt__"][0].value)
        result = state["result"]
        if state.get("approved_action") is None:
            output_schema = self._tools[name]["output_schema"] or ToolOutput
            return output_schema.model_validate(result)
        return result

    def action(self, name: str, tool_input: Any, **kwargs: Any) -> Action:
        """Construct the JSON action envelope used by build_tool_graph()."""
        if name not in self._tools:
            available = list(self._tools.keys())
            raise KeyError(
                f"Tool '{name}' does not exist. Available tools: {available}"
            )

        value = tool_input.model_dump(mode="json") if isinstance(tool_input, BaseModel) else tool_input
        # Snapshot JSON input; caller-owned dictionaries cannot change after review.
        payload = json.loads(json.dumps({"input": value, "kwargs": kwargs}, allow_nan=False))
        return Action(action_type=self._tools[name]["action_type"], tool_name=name, payload=payload)

    def build_tool_graph(self, name: str, *, checkpointer=None):
        """Checkpointable graph accepting {action: registry.action(...), run_id}.

        The host must bind a root. Tool identity/risk metadata comes from the
        registration, so incoming action_type/tool_name cannot downgrade risk.
        """
        if self.workspace_root is None:
            raise ValueError("Bind a workspace_root before building a tool graph")
        return self._tool_graph(name, SecurityPolicy(self.workspace_root), checkpointer=checkpointer)

    def _tool_graph(self, name: str, policy: SecurityPolicy, *, checkpointer=None,
                    input_type: type | None = None):
        entry = self._tools[name]
        schema = entry["input_schema"]
        if schema is None and input_type is not None and issubclass(input_type, BaseModel):
            schema = input_type

        def prepare(action: Action) -> Action:
            if set(action.payload) != {"input", "kwargs"} or not isinstance(action.payload["kwargs"], dict):
                raise ValueError("Tool payload must contain input and kwargs")
            value = action.payload["input"]
            if schema is not None:
                value = schema.model_validate(value, by_name=True).model_dump(mode="json")
            return Action(action_type=entry["action_type"], tool_name=name,
                          payload={"input": value, "kwargs": action.payload["kwargs"]})

        def execute(action: Action) -> Any:
            value = action.payload["input"]
            if schema is not None:
                value = schema.model_validate(value, by_name=True)
                if value.model_dump(mode="json") != action.payload["input"]:
                    raise ValueError("Tool input changed during validation; execution is blocked")
            logger.debug("Executing policy-checked tool '%s'", name)
            return entry["fn"](value, **action.payload["kwargs"])

        return HITLGate(policy, self.audit_logger).build_graph(
            execute, checkpointer=checkpointer, prepare_action=prepare,
        )

    def list_tools(self) -> list[dict[str, Any]]:
        """Return all registered tools as dicts with keys: name, description, input_schema, output_schema."""
        return [
            {
                "name": name,
                "description": entry["description"],
                "input_schema": entry["input_schema"],
                "output_schema": entry["output_schema"],
            }
            for name, entry in self._tools.items()
        ]

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def __repr__(self) -> str:
        return f"ToolRegistry(tools={list(self._tools.keys())})"


def _register_write_exec_tools(registry: ToolRegistry) -> None:
    """Write/exec tools; every call goes through SecurityPolicy + HITLGate like any other tool."""
    from agent_system.core import contracts as c
    from agent_system.subagents.issue_agent.tools import git_tools
    from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch
    from agent_system.subagents.issue_agent.tools.run_command import run_command
    from agent_system.subagents.issue_agent.tools.run_tests import run_tests

    specs = [
        ("apply_patch", apply_patch, c.ApplyPatchInput, c.ApplyPatchOutput,
         "Apply a unified diff atomically inside the workspace. Blocks patches that delete or weaken "
         "existing test assertions."),
        ("run_tests", run_tests, c.RunTestsInput, c.RunTestsOutput,
         "Run pytest in the workspace (offline, time-limited) and return structured results."),
        ("run_command", run_command, c.RunCommandInput, c.RunCommandOutput,
         "Run one command without a shell. pytest, ruff, mypy and read-only git run automatically; "
         "anything else needs approval."),
        ("git_status", git_tools.git_status, c.GitReadInput, c.GitOutput, "Show git status."),
        ("git_diff", git_tools.git_diff, c.GitReadInput, c.GitOutput, "Show the git diff."),
        ("git_log", git_tools.git_log, c.GitReadInput, c.GitOutput, "Show recent commits."),
        ("git_commit", git_tools.git_commit, c.GitCommitInput, c.GitOutput,
         "Commit changes in the workspace (requires approval)."),
        ("git_push", git_tools.git_push, c.GitPushInput, c.GitOutput,
         "Push a branch (requires approval; main/master are prohibited)."),
    ]
    for name, fn, input_schema, output_schema, description in specs:
        registry.register(name=name, fn=fn, description=description,
                          input_schema=input_schema, output_schema=output_schema)


def _build_default_registry() -> ToolRegistry:
    """Build a ToolRegistry with the three default tools registered."""
    from agent_system.subagents.issue_agent.tools.list_files import list_files
    from agent_system.subagents.issue_agent.tools.read_file import read_file
    from agent_system.subagents.issue_agent.tools.search_code import search_code
    from agent_system.core.contracts import (
        ListFilesInput,
        ListFilesOutput,
        ReadFileInput,
        ReadFileOutput,
        SearchCodeInput,
        SearchCodeOutput,
    )

    registry = ToolRegistry()

    registry.register(
        name="list_files",
        fn=list_files,
        description=(
            "List files in a repo/directory. "
            "Skips cache and virtualenv directories and binary files. "
            "Returns paths relative to repo_path."
        ),
        input_schema=ListFilesInput,
        output_schema=ListFilesOutput,
    )

    registry.register(
        name="read_file",
        fn=read_file,
        description=(
            "Read the contents of a file in the repo. "
            "Only reads files inside repo_path and blocks path traversal. "
            "Limits the size and handles encoding automatically."
        ),
        input_schema=ReadFileInput,
        output_schema=ReadFileOutput,
    )

    registry.register(
        name="search_code",
        fn=search_code,
        description=(
            "Search for strings/symbols in the repo. "
            "Returns path, line number and an excerpt for each match. "
            "Supports plain and regex search."
        ),
        input_schema=SearchCodeInput,
        output_schema=SearchCodeOutput,
    )

    _register_write_exec_tools(registry)

    logger.info("Default ToolRegistry initialised with %d tool(s).", len(registry.list_tools()))
    return registry


default_registry = _build_default_registry()
