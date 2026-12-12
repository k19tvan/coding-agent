"""MCP client adapter for interacting with repo-tools MCP server."""

from __future__ import annotations

import asyncio
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from agent_system.interfaces.mcp_server import MCPSecurityError, create_mcp_server


class MCPClientAdapter:
    """Client for calling tools and resources exposed by repo-tools MCPServer."""

    def __init__(self, server: MCPServer | None = None, token: str | None = None) -> None:
        self.server = server or create_mcp_server()
        self.token = token

    async def list_tools(self) -> list[dict[str, Any]]:
        """List all available tools with their names and descriptions."""
        tools = await self.server.list_tools()
        return [
            {
                "name": t.name,
                "description": t.description,
            }
            for t in tools
        ]

    async def list_resources(self) -> list[str]:
        """List all available resource URIs."""
        resources = await self.server.list_resources()
        return [str(r.uri) for r in resources]

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        """Execute an MCP tool with token authentication."""
        args = dict(arguments or {})
        args.pop("client_token", None)
        if self.token:
            args["client_token"] = self.token
        res = await self.server.call_tool(name, args)
        if getattr(res, "is_error", False):
            raise ToolError(f"MCP tool error for '{name}': {res}")
        if hasattr(res, "structured_content") and res.structured_content:
            return res.structured_content.get("result", res.structured_content)
        if hasattr(res, "content") and res.content:
            return res.content[0].text
        return res

    async def read_resource(self, uri: str) -> str:
        """Read an MCP resource by URI."""
        res = await self.server.read_resource(uri)
        return str(res)

    def call_sync(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        """Synchronously execute an MCP tool."""
        return asyncio.run(self.call_tool(name, arguments))


MCP_SUPPORTED_TOOLS = frozenset({"list_files", "search_code", "read_file", "run_tests"})


def create_mcp_tool_fn(
    tool_name: str,
    adapter: MCPClientAdapter,
    output_schema: type[Any],
):
    """Wrap an MCPClientAdapter tool call into a synchronous ToolFn returning output_schema."""

    def _mcp_tool(tool_input: Any) -> Any:
        payload = tool_input.model_dump(mode="json") if hasattr(tool_input, "model_dump") else dict(tool_input)
        payload["repo_path"] = "."
        raw_result = adapter.call_sync(tool_name, payload)
        return output_schema.model_validate(raw_result)

    return _mcp_tool
