"""Unit and integration tests for repo-tools MCP server."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from agent_system.core.security.audit_logger import AuditLogger
from agent_system.interfaces.mcp_client import MCPClientAdapter
from agent_system.interfaces.mcp_server import (
    MCPSecurityError,
    create_mcp_server,
    resolve_client_auth,
)


@pytest.fixture
def repo_workspace(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo / "test_calc.py").write_text("def test_add():\n    assert 1 + 1 == 2\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text("# Project Rules\nFollow PEP8.\n", encoding="utf-8")
    (repo / ".env").write_text("SECRET_KEY=12345\n", encoding="utf-8")
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    server = create_mcp_server(workspace_root=repo, audit_logger=audit)
    return repo, server, audit


def test_mcp_server_lists_three_tools_and_two_resources(repo_workspace):
    """Acceptance criterion: 3 tools and 2 resources registered with schema."""
    _, server, _ = repo_workspace

    async def _test():
        tools = await server.list_tools()
        tool_names = {t.name for t in tools}
        assert {"search_code", "read_file", "run_tests"} <= tool_names

        resources = await server.list_resources()
        resource_uris = {str(r.uri) for r in resources}
        assert {"repo://tree", "repo://agents_rule"} <= resource_uris

    asyncio.run(_test())


def test_client_scope_read_calling_run_tests_is_rejected(repo_workspace):
    """Acceptance criterion: client with scope read calling run_tests is rejected."""
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-read-only")

    async def _test():
        # Calling read_file with read scope works
        read_res = await client.call_tool("read_file", {"file_path": "calc.py"})
        assert read_res.get("success") is True
        assert "def add" in read_res.get("content", "")

        # Calling run_tests with read scope is rejected with security error
        with pytest.raises((MCPSecurityError, ToolError, Exception)) as exc_info:
            await client.call_tool("run_tests", {"repo_path": "."})

        error_str = str(exc_info.value).lower()
        assert "scope 'execute' required" in error_str or "permission denied" in error_str

        # Verify denied status was logged to audit log
        records = audit.records()
        denied_records = [r for r in records if r["executed_status"] == "denied"]
        assert len(denied_records) > 0
        assert denied_records[-1]["action_type"] == "mcp:run_tests"

    asyncio.run(_test())


def test_read_file_path_traversal_and_denylist_are_blocked(repo_workspace):
    """Acceptance criterion: read_file('../../etc/passwd') and .env are blocked."""
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-executor")

    async def _test():
        # Test traversal attack
        with pytest.raises((MCPSecurityError, ToolError, Exception)) as exc_traversal:
            await client.call_tool("read_file", {"file_path": "../../etc/passwd"})
        assert "security policy" in str(exc_traversal.value).lower() or "denial" in str(exc_traversal.value).lower()

        # Test sensitive .env file
        with pytest.raises((MCPSecurityError, ToolError, Exception)) as exc_env:
            await client.call_tool("read_file", {"file_path": ".env"})
        assert "security policy" in str(exc_env.value).lower() or "denial" in str(exc_env.value).lower()

        # Verify audit log records prohibited / denied attempts
        records = audit.records()
        denied = [r for r in records if r["executed_status"] == "denied"]
        assert len(denied) >= 2

    asyncio.run(_test())


def test_invalid_parameters_fail_with_mcp_error_without_crashing(repo_workspace):
    """Acceptance criterion: invalid parameters return MCP schema error without crash."""
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-read-only")

    async def _test():
        # Missing required 'file_path' argument
        with pytest.raises(ToolError) as exc_info:
            await client.call_tool("read_file", {})
        assert "validation error" in str(exc_info.value).lower() or "field required" in str(exc_info.value).lower()

        assert audit.records()[-1]["user_decision"] == "invalid_request"

        # Missing required 'query' argument for search_code
        with pytest.raises(ToolError) as exc_search:
            await client.call_tool("search_code", {})
        assert "validation error" in str(exc_search.value).lower() or "field required" in str(exc_search.value).lower()

    asyncio.run(_test())


def test_mcp_resources_reading(repo_workspace):
    """Test reading repo://tree and repo://agents_rule resources."""
    _, server, _ = repo_workspace
    client = MCPClientAdapter(server)

    async def _test():
        tree = await client.read_resource("repo://tree")
        assert "calc.py" in tree
        assert "AGENTS.md" in tree

        rules = await client.read_resource("repo://agents_rule")
        assert "Follow PEP8" in rules

    asyncio.run(_test())


def test_executor_client_can_run_tests_and_logs_audit(repo_workspace):
    """Acceptance criterion: authorized client runs tests and all calls are audited."""
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-executor")

    async def _test():
        res = await client.call_tool("run_tests", {"repo_path": "."})
        assert res.get("status") == "passed"
        assert res.get("passed") >= 1

        records = audit.records()
        test_records = [r for r in records if r["action_type"] == "mcp:run_tests" and r["executed_status"] == "succeeded"]
        assert len(test_records) == 1
        assert test_records[0]["user_decision"] == "authorized"

    asyncio.run(_test())


def test_tool_registry_routes_through_mcp_when_enabled(repo_workspace, tmp_path, monkeypatch):
    """TOOLS_TRANSPORT=mcp routes ToolRegistry.for_workspace calls through MCPClientAdapter."""
    from agent_system.core.config import config
    from agent_system.core.contracts import ListFilesInput, ReadFileInput, SearchCodeInput
    from agent_system.core.security.audit_logger import AuditLogger
    from agent_system.subagents.issue_agent.tools.registry import default_registry

    repo, _, _ = repo_workspace
    monkeypatch.setattr(config, "TOOLS_TRANSPORT", "mcp")
    monkeypatch.setattr(default_registry, "audit_logger", AuditLogger(tmp_path / "test_audit.jsonl"))
    bound = default_registry.for_workspace(repo, run_id="mcp-wire-test")

    listed = bound.call("list_files", ListFilesInput(repo_path=str(repo)))
    assert listed.success is True
    assert "calc.py" in listed.files

    searched = bound.call("search_code", SearchCodeInput(query="add", repo_path=str(repo)))
    assert searched.success is True
    assert searched.total_matches >= 1

    read = bound.call("read_file", ReadFileInput(file_path="calc.py", repo_path=str(repo)))
    assert read.success is True
    assert "def add" in read.content


@pytest.mark.parametrize("name,args", [
    ("list_files", {}), ("read_file", {"file_path": "calc.py"}),
    ("search_code", {"query": "add"}), ("run_tests", {}),
])
def test_mcp_workspace_boundaries(repo_workspace, name, args, monkeypatch, tmp_path):
    _, server, audit = repo_workspace
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    client = MCPClientAdapter(server, token="token-executor")
    with pytest.raises(Exception, match="invalid workspace"):
        client.call_sync(name, {**args, "repo_path": str(tmp_path)})
    record = audit.records()[-1]
    assert record["executed_status"] == "denied"
    assert record["requester"] == "client-executor"
    assert list((tmp_path / "traces").rglob(record["run_id"] + ".jsonl"))


def test_mcp_client_identity_and_resources(repo_workspace, tmp_path):
    repo, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-read-only")
    with pytest.raises(Exception, match="execute"):
        client.call_sync("run_tests", {"client_token": "token-full"})
    with pytest.raises(Exception, match="Invalid authentication") as error:
        MCPClientAdapter(server, token="private-canary").call_sync("list_files")
    assert "private-canary" not in str(error.value) + repr(audit.records())
    assert ".env" not in asyncio.run(client.read_resource("repo://tree"))
    assert audit.records()[-1]["action_type"] == "mcp:repo://tree"
