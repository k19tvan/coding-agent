# UC-11 · test_mcp_trace_links_denials_and_schema_failures_without_arguments · fresh rerun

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

Selected case: `test_mcp_trace_links_denials_and_schema_failures_without_arguments`.

```python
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
