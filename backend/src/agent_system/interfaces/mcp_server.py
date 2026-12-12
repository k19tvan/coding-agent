"""Model Context Protocol (MCP) server exposing repository tools.

Provides:
- Tools:
    - list_files, search_code (scope: read)
    - read_file   (scope: read, strict path traversal and denylist policy)
    - run_tests   (scope: execute, offline sandboxed test runner)
- Resources:
    - repo://tree         (directory tree overview)
    - repo://agents_rule  (repository instructions / AGENTS.md)
"""

from __future__ import annotations

import argparse
import asyncio
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from agent_system.core.contracts import ListFilesInput, ReadFileInput, RunTestsInput, SearchCodeInput
from agent_system.core.security.audit_logger import AuditLogger, redact_payload
from agent_system.core.security.policy import SecurityPolicy
from agent_system.core.redaction import redact_secrets
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.subagents.issue_agent.tools.list_files import list_files as tool_list_files
from agent_system.subagents.issue_agent.tools.read_file import read_file as tool_read_file
from agent_system.subagents.issue_agent.tools.run_tests import run_tests as tool_run_tests
from agent_system.subagents.issue_agent.tools.search_code import search_code as tool_search_code


DEFAULT_TOKEN_SCOPES: dict[str, dict[str, Any]] = {
    "token-read-only": {"client_id": "client-reader", "scopes": {"read"}},
    "token-executor": {"client_id": "client-executor", "scopes": {"read", "execute"}},
    "token-full": {"client_id": "client-full", "scopes": {"read", "execute"}},
}


class MCPSecurityError(ToolError):
    """Raised when an MCP client lacks required scope or violates security policy."""


def resolve_client_auth(
    token: str | None,
    token_scopes: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, set[str]]:
    """Resolve token to client_id and assigned scopes."""
    token_map = token_scopes if token_scopes is not None else DEFAULT_TOKEN_SCOPES
    if token is None or not token.strip():
        # Default unauthenticated client has read-only access
        return "anonymous", {"read"}

    clean_token = token.strip()
    if clean_token in token_map:
        info = token_map[clean_token]
        return info["client_id"], set(info.get("scopes", set()))

    raise MCPSecurityError("Invalid authentication token")


def check_scope(
    required_scope: str,
    client_id: str,
    scopes: set[str],
    operation_name: str,
) -> None:
    """Ensure client has the required scope; raise MCPSecurityError otherwise."""
    if required_scope not in scopes:
        raise MCPSecurityError(
            f"Permission denied: client '{client_id}' with scopes {sorted(scopes)} "
            f"lacks required scope '{required_scope}' for '{operation_name}'"
        )


_current_call: ContextVar[TraceRecorder | None] = ContextVar("mcp_call", default=None)
_TOOLS = {"read_file", "search_code", "list_files", "run_tests"}
_RESOURCES = {"repo://tree": "tree", "repo://agents_rule": "agents_rule"}


class _AuditedServer(MCPServer):
    """Observe dispatch before SDK argument validation, for both local and transport calls."""

    def __init__(self, audit: AuditLogger, **kwargs):
        self._audit = audit
        super().__init__(**kwargs)

    @contextmanager
    def _operation(self, kind, name):
        trace = TraceRecorder("mcp-" + uuid4().hex)
        token = _current_call.set(trace)
        started = time.perf_counter()
        status = "failed"
        try:
            trace.add("mcp_start", operation=kind, tool=name)
            try:
                yield
                status = "succeeded"
            finally:
                # The callback supplies the decision for validated calls. Unknown tools,
                # invalid parameters and authentication errors can fail before that point.
                decisions = [s["status"] for s in trace.steps if s["step"] == "mcp_decision"]
                if decisions and decisions[-1] != "started":
                    status = decisions[-1]
                else:
                    try:
                        self._audit.append(
                            run_id=trace.run_id, action_type=f"mcp:{name}",
                            payload={"operation": kind}, user_decision="observed" if status == "succeeded" else "not_executed",
                            executed_status=status,
                        )
                    except Exception as exc:
                        status = "failed"
                        raise MCPSecurityError("MCP audit log unavailable") from exc
        finally:
            _current_call.reset(token)
            trace.add("mcp_end", tool=name, status=status, duration_ms=ms_since(started))
            trace.finish_run(status)
            trace.write()

    async def call_tool(self, name, arguments, context=None):
        with self._operation("tools/call", name if name in _TOOLS else "unknown"):
            return await super().call_tool(name, arguments, context)

    async def read_resource(self, uri, context=None):
        with self._operation("resources/read", _RESOURCES.get(str(uri), "unknown")):
            return await super().read_resource(uri, context)

    async def list_tools(self):
        with self._operation("tools/list", "list_tools"):
            return await super().list_tools()

    async def list_resources(self):
        with self._operation("resources/list", "list_resources"):
            return await super().list_resources()


def create_mcp_server(
    workspace_root: str | Path = ".",
    *,
    token_scopes: dict[str, dict[str, Any]] | None = None,
    audit_logger: AuditLogger | None = None,
    enforce_network_namespace: bool = False,
) -> MCPServer:
    """Create and configure an MCPServer instance for repository tools."""
    root = Path(workspace_root).resolve()
    policy = SecurityPolicy(root)
    audit = audit_logger if audit_logger is not None else AuditLogger(root / "audit_log.jsonl")

    server = _AuditedServer(
        audit=audit,
        name="repo-tools",
        version="0.1.0",
        description="Authorized repository tools: search_code, list_files, read_file, run_tests, and repository resources.",
    )

    def _record_audit(
        client_id: str,
        scopes: set[str],
        tool_name: str,
        args: dict[str, Any],
        status: str,
        decision: str = "authorized",
    ) -> None:
        trace = _current_call.get()
        try:
            audit.append(
                run_id=trace.run_id if trace else "mcp-" + uuid4().hex,
                action_type=f"mcp:{tool_name}",
                requester=client_id, scope=",".join(sorted(scopes)),
                payload={
                    "client_id": client_id,
                    "scopes": sorted(scopes),
                    "tool": tool_name,
                    "arguments": redact_payload(args),
                },
                user_decision=decision,
                executed_status=status,
            )
            if trace is not None:
                trace.add("mcp_decision", tool=tool_name, status=status, decision=decision,
                          scopes=sorted(scopes), argument_names=sorted(args))
        except Exception as exc:
            raise MCPSecurityError("MCP audit log unavailable") from exc

    def _scope_root(client_id: str, scopes: set[str], tool: str, args: dict[str, Any]) -> Path:
        raw = args["repo_path"] or "."
        try:
            if ".." in Path(raw.replace("\\", "/")).parts or policy.check_path(raw):
                raise ValueError
            resolved = (root / raw).resolve(strict=True)
            if not resolved.is_relative_to(root) or not resolved.is_dir():
                raise ValueError
        except (OSError, ValueError, RuntimeError):
            _record_audit(client_id, scopes, tool, {}, "denied", decision="prohibited")
            raise MCPSecurityError("Repository must be inside the configured workspace") from None
        _record_audit(client_id, scopes, tool, args, "started")
        return resolved

    @server.tool(
        name="search_code",
        description="Search for symbols or regex patterns in repository source code.",
    )
    def search_code(
        query: str,
        repo_path: str = ".",
        max_results: int = 50,
        file_extension: str | None = None,
        file_extensions: list[str] | None = None,
        is_regex: bool = False,
        case_sensitive: bool = False,
        context_lines: int = 2,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        client_id, scopes = resolve_client_auth(client_token, token_scopes)
        args_dict = {
            "query": query,
            "repo_path": repo_path,
            "max_results": max_results,
            "file_extension": file_extension,
            "file_extensions": file_extensions,
            "is_regex": is_regex,
            "case_sensitive": case_sensitive,
            "context_lines": context_lines,
        }
        check_scope("read", client_id, scopes, "search_code")

        resolved_repo = _scope_root(client_id, scopes, "search_code", args_dict)
        inp = SearchCodeInput(
            query=query,
            repo_path=str(resolved_repo),
            max_results=max_results,
            file_extensions=file_extensions or ([file_extension] if file_extension else []),
            is_regex=is_regex,
            case_sensitive=case_sensitive,
            context_lines=context_lines,
        )
        out = tool_search_code(inp)
        res = out.model_dump(mode="json")
        _record_audit(client_id, scopes, "search_code", args_dict, "succeeded" if res.get("success") else "failed")
        return res

    @server.tool(
        name="list_files",
        description="List repository files with optional subdirectory and extension filters.",
    )
    def list_files(
        repo_path: str = ".",
        subdirectory: str = "",
        extensions: list[str] | None = None,
        max_results: int = 50,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        client_id, scopes = resolve_client_auth(client_token, token_scopes)
        args_dict = {
            "repo_path": repo_path,
            "subdirectory": subdirectory,
            "extensions": extensions,
            "max_results": max_results,
        }
        check_scope("read", client_id, scopes, "list_files")

        if subdirectory:
            denial = policy.check_path(subdirectory)
            if denial:
                _record_audit(client_id, scopes, "list_files", args_dict, "denied", decision="prohibited")
                raise MCPSecurityError(f"Security policy denial: {denial}")

        resolved_repo = _scope_root(client_id, scopes, "list_files", args_dict)
        inp = ListFilesInput(
            repo_path=str(resolved_repo),
            subdirectory=subdirectory,
            extensions=extensions or [],
            max_results=max_results,
        )
        out = tool_list_files(inp)
        res = out.model_dump(mode="json")
        _record_audit(client_id, scopes, "list_files", args_dict, "succeeded" if res.get("success") else "failed")
        return res

    @server.tool(
        name="read_file",
        description="Read file contents from the repository with path traversal protection.",
    )
    def read_file(
        file_path: str,
        repo_path: str = ".",
        start_line: int | None = None,
        end_line: int | None = None,
        max_chars: int = 20000,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        client_id, scopes = resolve_client_auth(client_token, token_scopes)
        args_dict = {
            "file_path": file_path,
            "repo_path": repo_path,
            "start_line": start_line,
            "end_line": end_line,
            "max_chars": max_chars,
        }
        check_scope("read", client_id, scopes, "read_file")

        # Security check: denylist and path traversal
        denial = policy.check_path(file_path)
        if denial:
            _record_audit(client_id, scopes, "read_file", args_dict, "denied", decision="prohibited")
            raise MCPSecurityError(f"Security policy denial: {denial}")

        resolved_repo = _scope_root(client_id, scopes, "read_file", args_dict)
        inp = ReadFileInput(
            file_path=file_path,
            repo_path=str(resolved_repo),
            start_line=start_line,
            end_line=end_line,
            max_chars=max_chars,
        )
        out = tool_read_file(inp)
        res = out.model_dump(mode="json")
        _record_audit(client_id, scopes, "read_file", args_dict, "succeeded" if res.get("success") else "failed")
        return res

    @server.tool(
        name="run_tests",
        description="Run pytest suite in offline isolated sandbox with timeout.",
    )
    def run_tests(
        selector: str | list[str] | None = None,
        timeout: float = 120,
        require_network_namespace: bool = False,
        cov_target: str | None = None,
        repo_path: str = ".",
        client_token: str | None = None,
    ) -> dict[str, Any]:
        client_id, scopes = resolve_client_auth(client_token, token_scopes)
        normalized_selector = (
            None if selector in (None, "", []) else (selector if isinstance(selector, list) else [selector])
        )
        isolated = enforce_network_namespace or require_network_namespace
        args_dict = {
            "selector": normalized_selector, "timeout": timeout, "repo_path": repo_path,
            "require_network_namespace": isolated, "cov_target": cov_target,
        }
        # Scope requirement: execute
        if "execute" not in scopes:
            _record_audit(client_id, scopes, "run_tests", args_dict, "denied", decision="rejected")
            raise MCPSecurityError(
                f"Scope 'execute' required for tool 'run_tests'. Client '{client_id}' has scopes: {sorted(scopes)}"
            )

        resolved_repo = _scope_root(client_id, scopes, "run_tests", args_dict)
        inp = RunTestsInput(
            selector=normalized_selector,
            timeout=timeout,
            require_network_namespace=isolated,
            cov_target=cov_target,
            repo_path=str(resolved_repo),
        )
        out = tool_run_tests(inp)
        res = out.model_dump(mode="json")
        _record_audit(client_id, scopes, "run_tests", args_dict, "succeeded" if res.get("success") else "failed")
        return res

    @server.resource("repo://tree")
    def get_repo_tree() -> str:
        """Return directory tree structure of the repository workspace."""
        _record_audit("anonymous", {"read"}, "tree", {}, "started")
        lines = []
        ignored = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", "dist", "build"}
        for p in sorted(root.rglob("*")):
            if any(part in ignored for part in p.parts):
                continue
            if policy.check_path(str(p)):
                continue
            rel = p.relative_to(root)
            prefix = "📁 " if p.is_dir() else "📄 "
            lines.append(f"{prefix}{rel.as_posix()}")
        _record_audit("anonymous", {"read"}, "tree", {}, "succeeded")
        return "\n".join(lines) if lines else "(empty repository)"

    @server.resource("repo://agents_rule")
    def get_agents_rule() -> str:
        """Return repository guidelines from AGENTS.md or README.md."""
        for candidate in ["AGENTS.md", "README.md", "CONTRIBUTING.md"]:
            target = root / candidate
            if target.is_file() and not policy.check_path(candidate):
                _record_audit("anonymous", {"read"}, "agents_rule", {"file": candidate}, "started")
                result = tool_read_file(ReadFileInput(repo_path=str(root), file_path=candidate))
                if result.success:
                    _record_audit("anonymous", {"read"}, "agents_rule", {"file": candidate}, "succeeded")
                    return redact_secrets(result.content)
        _record_audit("anonymous", {"read"}, "agents_rule", {}, "failed")
        return "# Repository Guidelines\nNo AGENTS.md or README.md found in workspace root."

    return server


def main() -> None:
    """CLI entrypoint for running the repo-tools MCP server."""
    parser = argparse.ArgumentParser(description="Run the repo-tools MCP server.")
    parser.add_argument("--repo-path", default=".", help="Workspace root directory (default: .)")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio", help="Transport mode")
    parser.add_argument("--host", default="127.0.0.1", help="HTTP host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port (default: 8000)")
    args = parser.parse_args()

    # The adapter's fixture identities must never grant execution to an external client.
    if args.transport == "http" and args.host not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("HTTP transport is loopback-only")
    scopes = {}
    if token := os.getenv("MCP_EXECUTOR_TOKEN", "").strip():
        scopes[token] = {"client_id": "operator", "scopes": {"read", "execute"}}
    server = create_mcp_server(
        workspace_root=args.repo_path, token_scopes=scopes,
        audit_logger=AuditLogger(), enforce_network_namespace=True,
    )
    if args.transport == "stdio":
        asyncio.run(server.run_stdio_async())
    else:
        import uvicorn
        uvicorn.run(server.streamable_http_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
