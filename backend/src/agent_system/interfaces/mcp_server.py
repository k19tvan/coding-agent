"""Model Context Protocol (MCP) server exposing repository tools.

Provides:
- Tools:
    - list_files (scope: read)
    - search_code (scope: read)
    - read_file   (scope: read, strict path traversal and denylist policy)
    - run_tests   (scope: execute, offline sandboxed test runner)
- Resources:
    - repo://tree         (directory tree overview)
    - repo://agents_rule  (repository instructions / AGENTS.md)
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from agent_system.core.contracts import ListFilesInput, ReadFileInput, RunTestsInput, SearchCodeInput
from agent_system.core.security.audit_logger import AuditLogger, redact_payload
from agent_system.core.security.policy import SecurityPolicy
from agent_system.core.trace import TraceRecorder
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


def create_mcp_server(
    workspace_root: str | Path = ".",
    *,
    token_scopes: dict[str, dict[str, Any]] | None = None,
    audit_logger: AuditLogger | None = None,
) -> MCPServer:
    """Create and configure an MCPServer instance for repository tools."""
    root = Path(workspace_root).resolve()
    policy = SecurityPolicy(root)
    audit = audit_logger if audit_logger is not None else AuditLogger(root / "audit_log.jsonl")

    class AuditedServer(MCPServer):
        async def call_tool(self, name, arguments, context=None):
            try:
                return await super().call_tool(name, arguments, context)
            except MCPSecurityError:
                # Authorization failures already have a scoped decision.
                raise
            except Exception as exc:
                if isinstance(exc.__cause__, MCPSecurityError):
                    raise
                # A schema error can occur before the handler runs. Never
                # return validation details that could echo submitted values.
                known = {"list_files", "read_file", "search_code", "run_tests"}
                _record_audit("unknown", set(), name if name in known else "unknown",
                              {}, "failed", "invalid_request")
                raise ToolError("Tool validation error or execution failure") from None

    server = AuditedServer(
        name="repo-tools",
        version="0.1.0",
        description="Authorized repository tools: search_code, read_file, run_tests, and repository resources.",
    )

    def _record_audit(
        client_id: str,
        scopes: set[str],
        tool_name: str,
        args: dict[str, Any],
        status: str,
        decision: str = "authorized",
    ) -> None:
        run_id = f"mcp-{uuid4().hex}"
        audit.append(
            run_id=run_id, action_type=f"mcp:{tool_name}",
            requester=client_id, scope=",".join(sorted(scopes)),
            payload={"client_id": client_id, "scopes": sorted(scopes),
                     "tool": tool_name, "arguments": redact_payload(args)},
            user_decision=decision, executed_status=status,
        )
        trace = TraceRecorder(run_id)
        trace.add("mcp_call", tool=tool_name, client_id=client_id,
                  scopes=sorted(scopes), decision=decision, status=status)
        trace.finish_run(status)
        trace.write()

    def _authorize(token: str | None, name: str, args: dict[str, Any]) -> tuple[str, set[str]]:
        try:
            client, scopes = resolve_client_auth(token, token_scopes)
        except MCPSecurityError:
            _record_audit("unknown", set(), name, {}, "denied", "invalid_token")
            raise
        try:
            check_scope("execute" if name == "run_tests" else "read", client, scopes, name)
            repo = args["repo_path"] or "."
            if policy.check_path(repo):
                raise MCPSecurityError("Security policy denial: invalid workspace")
            for key in ("file_path", "subdirectory"):
                if args.get(key) and policy.check_path(Path(repo) / args[key]):
                    raise MCPSecurityError("Security policy denial: invalid path")
        except MCPSecurityError:
            _record_audit(client, scopes, name, args, "denied", "prohibited")
            raise
        return client, scopes

    @server.tool(
        name="search_code",
        description="Search for symbols or regex patterns in repository source code.",
    )
    def search_code(
        query: str,
        repo_path: str = ".",
        max_results: int = 50,
        file_extension: str | None = None,
        is_regex: bool = False,
        case_sensitive: bool = False,
        context_lines: int = 2,
        client_token: str | None = None,
    ) -> dict[str, Any]:
        args_dict = {
            "query": query,
            "repo_path": repo_path,
            "max_results": max_results,
            "file_extension": file_extension,
            "is_regex": is_regex,
            "case_sensitive": case_sensitive,
            "context_lines": context_lines,
        }
        client_id, scopes = _authorize(client_token, "search_code", args_dict)
        resolved_repo = (root if repo_path in (".", "") else (root / repo_path).resolve())
        inp = SearchCodeInput(
            query=query,
            repo_path=str(resolved_repo),
            max_results=max_results,
            file_extension=file_extension,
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
        args_dict = {
            "repo_path": repo_path,
            "subdirectory": subdirectory,
            "extensions": extensions,
            "max_results": max_results,
        }
        client_id, scopes = _authorize(client_token, "list_files", args_dict)
        resolved_repo = (root if repo_path in (".", "") else (root / repo_path).resolve())
        inp = ListFilesInput(
            repo_path=str(resolved_repo),
            subdirectory=subdirectory,
            extensions=extensions,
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
        args_dict = {
            "file_path": file_path,
            "repo_path": repo_path,
            "start_line": start_line,
            "end_line": end_line,
            "max_chars": max_chars,
        }
        client_id, scopes = _authorize(client_token, "read_file", args_dict)
        resolved_repo = (root if repo_path in (".", "") else (root / repo_path).resolve())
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
        timeout: int = 120,
        repo_path: str = ".",
        client_token: str | None = None,
    ) -> dict[str, Any]:
        normalized_selector = (
            None if selector in (None, "", []) else (selector if isinstance(selector, list) else [selector])
        )
        args_dict = {"selector": normalized_selector, "timeout": timeout, "repo_path": repo_path}
        client_id, scopes = _authorize(client_token, "run_tests", args_dict)
        resolved_repo = (root if repo_path in (".", "") else (root / repo_path).resolve())
        inp = RunTestsInput(
            selector=normalized_selector,
            timeout=timeout,
            repo_path=str(resolved_repo),
        )
        out = tool_run_tests(inp)
        res = out.model_dump(mode="json")
        _record_audit(client_id, scopes, "run_tests", args_dict, "succeeded" if res.get("success") else "failed")
        return res

    @server.resource("repo://tree")
    def get_repo_tree() -> str:
        """Return directory tree structure of the repository workspace."""
        lines = []
        ignored = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules", "dist", "build"}
        for p in sorted(root.rglob("*")):
            if any(part in ignored for part in p.parts):
                continue
            rel = p.relative_to(root)
            if p.is_symlink() or policy.check_path(rel) or p == audit.path:
                continue
            prefix = "📁 " if p.is_dir() else "📄 "
            lines.append(f"{prefix}{rel.as_posix()}")
        _record_audit("anonymous", {"read"}, "repo://tree", {}, "succeeded")
        return "\n".join(lines) if lines else "(empty repository)"

    @server.resource("repo://agents_rule")
    def get_agents_rule() -> str:
        """Return repository guidelines from AGENTS.md or README.md."""
        for candidate in ["AGENTS.md", "README.md", "CONTRIBUTING.md"]:
            target = root / candidate
            if target.is_file() and not policy.check_path(candidate):
                content = target.read_text(encoding="utf-8", errors="replace")
                _record_audit("anonymous", {"read"}, "repo://agents_rule", {}, "succeeded")
                return content
        _record_audit("anonymous", {"read"}, "repo://agents_rule", {}, "not_found")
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

    # CLI transports never accept the in-process demonstration credentials.
    server = create_mcp_server(workspace_root=args.repo_path, token_scopes={},
                               audit_logger=AuditLogger())
    if args.transport == "stdio":
        asyncio.run(server.run_stdio_async())
    else:
        import uvicorn
        uvicorn.run(server.streamable_http_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
