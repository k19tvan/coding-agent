# UC-11 · test_client_scope_read_calling_run_tests_is_rejected · fresh rerun

Fresh rerun: `20261216T153252_2909be`; source revision `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Old reports were preserved in `review/archive/20261216-before-rerun/` before overwrite.

**Channel: deterministic in-process MCP unit/integration mechanism test. No live LLM is called.** The actual independent external STDIO transport is tested separately in [external-stdio](../testcase_21/readme.md). Mocks/monkeypatches shown below are part of this test and are not represented as a live server or OS result.

## Initial repository and fixture, verbatim

All `tmp_path` directories are inside this rerun's evidence folder. The `.env` below is a newly created dummy fixture, not an actual project environment file. Default fixture client identities are test-only, not production credentials.

```python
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
```

## Verbatim selected input/actions/expected assertions

Selected case: `test_client_scope_read_calling_run_tests_is_rejected`.

```python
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
```

## Actual commands

```bash
cd backend
TMPDIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/scratch" TRACE_DIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/traces-runtime" AGENT_AUDIT_LOG="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/runtime-audit.jsonl" LLM_PROVIDER=fake .venv/bin/python -m evals.run --suite uc05,uc11 --offline --out ../review/evidence/fresh-mechanisms-20261216-uc05-uc11 --note fresh-independent-mechanisms-20261216
```

For literal per-case stdout, the same test file was also executed with:

```bash
cd backend
PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/scratch" TRACE_DIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/traces-mcp-pytest" AGENT_AUDIT_LOG="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/mcp-pytest-default-audit.jsonl" LLM_PROVIDER=fake .venv/bin/python -m pytest -vv -p no:cacheprovider tests/unit/test_mcp_server.py --basetemp=../review/evidence/fresh-mechanisms-20261216-uc05-uc11/mcp-pytest-work --junitxml=../review/evidence/fresh-mechanisms-20261216-uc05-uc11/mcp.xml
```

## Expected

All literal assertions in the selected function must pass. Scope and policy denials must precede execution; invalid schemas must be returned without crashing; successful operations and refusals must preserve their tested audit/trace contract. The selected parameter ID above identifies which row of a parametrized test was run.
