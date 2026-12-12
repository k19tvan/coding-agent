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


def test_mcp_server_lists_four_tools_and_two_resources(repo_workspace):
    """Acceptance criterion: 4 tools and 2 resources registered with schema."""
    _, server, _ = repo_workspace

    async def _test():
        tools = await server.list_tools()
        tool_names = {t.name for t in tools}
        assert {"list_files", "search_code", "read_file", "run_tests"} == tool_names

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
    _, server, _ = repo_workspace
    client = MCPClientAdapter(server, token="token-read-only")

    async def _test():
        # Missing required 'file_path' argument
        with pytest.raises(ToolError) as exc_info:
            await client.call_tool("read_file", {})
        assert "validation error" in str(exc_info.value).lower() or "field required" in str(exc_info.value).lower()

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


def test_inspector_default_listing_and_hidden_paths(repo_workspace):
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server)
    for args in ({}, {"extensions": None}, {"extensions": []}):
        listing = asyncio.run(client.call_tool("list_files", args))
        assert listing["success"] and "calc.py" in listing["files"]
        assert ".env" not in listing["files"]
    tree = asyncio.run(client.read_resource("repo://tree"))
    assert ".env" not in tree
    assert any(r["action_type"] == "mcp:tree" for r in audit.records())


@pytest.mark.parametrize("tool,params", [
    ("list_files", {}), ("read_file", {"file_path": "calc.py"}),
    ("search_code", {"query": "add"}), ("run_tests", {}),
])
def test_each_mcp_tool_pins_host_root(repo_workspace, tool, params):
    repo, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-executor")
    for path in ("..", str(repo.parent)):
        with pytest.raises(ToolError):
            asyncio.run(client.call_tool(tool, {**params, "repo_path": path}))
        assert audit.records()[-1]["executed_status"] == "denied"


def test_invalid_token_is_not_echoed():
    with pytest.raises(MCPSecurityError) as caught:
        resolve_client_auth("wrong-client-value", {})
    assert "wrong-client-value" not in str(caught.value)


@pytest.mark.parametrize("filters", [{"file_extensions": [".md"]}, {"file_extension": ".md"}])
def test_search_honors_shared_and_legacy_filters(repo_workspace, filters):
    repo, server, _ = repo_workspace
    (repo / "notes.md").write_text("add", encoding="utf-8")
    client = MCPClientAdapter(server)
    result = asyncio.run(client.call_tool("search_code", {"query": "add", **filters}))
    assert [m["file_path"] for m in result["matches"]] == ["notes.md"]


@pytest.mark.parametrize("host,requested", [(True, False), (False, True)])
def test_test_options_cannot_weaken_host_policy(repo_workspace, monkeypatch, host, requested):
    from agent_system.core.contracts import RunTestsOutput
    from agent_system.interfaces import mcp_server

    repo, _, audit = repo_workspace
    server = create_mcp_server(repo, audit_logger=audit, enforce_network_namespace=host)
    client = MCPClientAdapter(server, token="token-executor")
    observed = []

    def capture(request):
        observed.append(request)
        return RunTestsOutput(success=True, status="passed")

    monkeypatch.setattr(mcp_server, "tool_run_tests", capture)
    asyncio.run(client.call_tool("run_tests", {
        "require_network_namespace": requested, "cov_target": "calc", "timeout": 5.5,
    }))
    assert observed[0].require_network_namespace
    assert observed[0].cov_target == "calc" and observed[0].timeout == 5.5


def test_audit_outage_prevents_call(repo_workspace, monkeypatch):
    from agent_system.interfaces import mcp_server

    _, server, audit = repo_workspace
    calls = []
    def unavailable(**kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "append", unavailable)
    monkeypatch.setattr(mcp_server, "tool_list_files", calls.append)
    with pytest.raises(ToolError, match="audit log unavailable"):
        asyncio.run(MCPClientAdapter(server).call_tool("list_files", {}))
    assert not calls


def test_mcp_trace_links_denials_and_schema_failures_without_arguments(repo_workspace, tmp_path, monkeypatch):
    import json

    _, server, audit = repo_workspace
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    client = MCPClientAdapter(server)
    asyncio.run(client.list_tools())
    asyncio.run(client.read_resource("repo://agents_rule"))
    for tool, arguments in [
        ("read_file", {"file_path": "calc.py", "client_token": "invalid-private-value"}),
        ("read_file", {}), ("run_tests", {}), ("unknown-private-value", {}),
    ]:
        with pytest.raises(ToolError):
            if "client_token" in arguments:
                # Exercise server authentication directly. The adapter pins its identity.
                asyncio.run(server.call_tool(tool, arguments))
            else:
                asyncio.run(client.call_tool(tool, arguments))

    paths = list((tmp_path / "traces").glob("*/*.jsonl"))
    records = audit.records()
    assert len(paths) == 6
    assert {p.stem for p in paths} == {r["run_id"] for r in records}
    assert "private-value" not in str(records)
    for path in paths:
        data = path.read_text()
        assert "private-value" not in data and "Follow PEP8" not in data
        events = [json.loads(line) for line in data.splitlines()]
        end = next(e for e in events if e["step"] == "mcp_end")
        last = [r for r in records if r["run_id"] == path.stem][-1]
        assert end["status"] == last["executed_status"]
        assert end["duration_ms"] >= 0


def test_adapter_cannot_override_read_scope(repo_workspace):
    _, server, audit = repo_workspace
    client = MCPClientAdapter(server, token="token-read-only")
    with pytest.raises(ToolError, match="execute"):
        client.call_sync("run_tests", {"client_token": "token-full"})
    row = audit.records()[-1]
    assert row["requester"] == "client-reader"
    assert row["scope"] == "read"
    assert row["executed_status"] == "denied"
