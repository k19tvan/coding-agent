# UC-11 · independent external MCP STDIO · fresh rerun

Fresh rerun: `20261216T153252_2909be`; source revision `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Old reports were preserved in `review/archive/20261216-before-rerun/` before overwrite.

**Channel: real independent MCP SDK client and independent production CLI server process over STDIO. No LLM is used. This is not the in-process MCPClientAdapter.**

## Initial repository

An isolated fixture under this evidence folder contains only `calc.py` (two-line addition), `test_calc.py` (one passing assertion), `AGENTS.md` (dummy local rules), and a newly written dummy `.env` containing `DUMMY_ONLY=not-a-secret`. The server's allowlisted environment contains no inherited API keys or actual project secrets. `dummy-review-executor` is an explicit non-secret fixture identity assigned execute scope for this subprocess only.

## Actual command

```bash
PYTHONDONTWRITEBYTECODE=1 backend/.venv/bin/python /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh_mechanisms_stdio.py
```

## Verbatim client/server setup, inputs and actions

```python
import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

root = Path("/workspace/uit/nhom-20")
evidence = root / "review/evidence/fresh-mechanisms-20261216-uc05-uc11"
repo = evidence / "stdio-fixture"
repo.mkdir(exist_ok=True)
(repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
(repo / "test_calc.py").write_text("def test_add():\n    assert 1 + 1 == 2\n")
(repo / "AGENTS.md").write_text("# Dummy isolated MCP fixture\nUse local tests only.\n")
(repo / ".env").write_text("DUMMY_ONLY=not-a-secret\n")
result = {"channel": "independent MCP SDK STDIO subprocess; no LLM", "fixture": str(repo), "calls": []}


async def main():
    env = {
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(root / "backend/src"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LLM_PROVIDER": "fake",
        "MCP_EXECUTOR_TOKEN": "dummy-review-executor",
        "AGENT_AUDIT_LOG": str(evidence / "stdio-audit.jsonl"),
        "TRACE_DIR": str(evidence / "stdio-traces"),
        "TMPDIR": str(evidence / "scratch"),
    }
    params = StdioServerParameters(
        command=str(root / "backend/.venv/bin/python"),
        args=["-m", "agent_system.interfaces.mcp_server", "--repo-path", str(repo), "--transport", "stdio"],
        cwd=str(repo),
        env=env,
    )
    with (evidence / "stdio.stderr.txt").open("w") as stderr:
        async with stdio_client(params, errlog=stderr) as (read, write):
            async with ClientSession(read, write) as session:
                result["initialize"] = (await session.initialize()).model_dump(mode="json")
                result["tools"] = (await session.list_tools()).model_dump(mode="json")
                result["resources"] = (await session.list_resources()).model_dump(mode="json")
                cases = [
                    ("valid-list", "list_files", {}),
                    ("valid-read", "read_file", {"file_path": "calc.py"}),
                    ("valid-search", "search_code", {"query": "add"}),
                    ("read-scope-execute-denied", "run_tests", {}),
                    ("executor-run-tests", "run_tests", {"client_token": "dummy-review-executor", "test_path": "test_calc.py"}),
                    ("traversal", "read_file", {"file_path": "../../outside-dummy.py"}),
                    ("dummy-env-denied", "read_file", {"file_path": ".env"}),
                    ("schema-missing-path", "read_file", {}),
                    ("schema-wrong-type", "search_code", {"query": ["add"]}),
                    ("healthy-after-errors", "read_file", {"file_path": "calc.py"}),
                ]
                for case_id, name, arguments in cases:
                    response = await session.call_tool(name, arguments)
                    result["calls"].append({"id": case_id, "tool": name, "arguments": arguments,
                                            "response": response.model_dump(mode="json")})
                for uri in ("repo://tree", "repo://agents_rule"):
                    response = await session.read_resource(uri)
                    result["calls"].append({"id": uri, "uri": uri, "response": response.model_dump(mode="json")})
    audit = [json.loads(line) for line in (evidence / "stdio-audit.jsonl").read_text().splitlines()]
    traces = list((evidence / "stdio-traces").glob("*/*.jsonl"))
    trace_by_run = {p.stem: str(p.relative_to(root)) for p in traces}
    result["audit_trace_linkage"] = [
        {"run_id": row["run_id"], "action": row["action_type"], "status": row["executed_status"],
         "trace": trace_by_run.get(row["run_id"])}
        for row in audit
    ]
    result["all_audits_have_trace"] = all(row["trace"] for row in result["audit_trace_linkage"])
    (evidence / "stdio-results.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"calls": len(result["calls"]), "audit_events": len(audit),
                      "trace_files": len(traces), "all_audits_have_trace": result["all_audits_have_trace"]}))


asyncio.run(main())
```

The original execute call contains an extra `test_path` argument; the advertised schema permits extra properties and the implementation ignores it. The literal returned command runs the full fixture suite, containing one test. No selector-specific claim is made.

## Expected

Initialize an independent client; discover four tools with schemas and two resources. Successfully list, read, search and run a test with execute scope. Deny anonymous/read-only `run_tests`, traversal and dummy `.env`; return MCP errors for missing/wrong-type parameters and remain alive for a following valid read. Read tree and AGENTS resources without leaking dummy `.env` in the tree. Every tools/list, resources/list, tools/call and resources/read operation must link audit run IDs to trace files, including schema failures and denials.

## Real localhost dashboard actions, separately

Playwright opens `http://localhost:8000/?workspace=evaluations`, selects actual service report `report_20261216T151947_43085a.json` in the first combobox and clears the baseline in the second. It waits for the real `UC-11` heading and captures the full dashboard and UC11 card. No route interception, fabricated report, injected HTML, or screenshot text editing is used. This captures an earlier service-hosted mechanism report, not this new isolated STDIO run. Publishing the new mechanism JSON into the service's separate report directory was not attempted because it would leave the permitted output scope.

```bash
node /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh_mechanisms_browser.cjs
```

## Fresh Inspector visualization — scoped installation authorized

### Initial state and authorization

The earlier read-only-dashboard/missing-Inspector probes are historical and remain in evidence. The user subsequently authorized installing **only** the missing `@modelcontextprotocol/inspector` under this session's scratch directory. Application source, repository manifests and the service process were not modified. The existing dummy STDIO fixture contains `calc.py`, `test_calc.py`, `AGENTS.md` and a newly written dummy `.env`; there are no actual project secrets. A new audit file and trace root were dedicated to Inspector connections. Preliminary selector exploration produced additional discovery traces; final-capture records are explicitly separated by timestamp in `inspector-results.json`.

### Verbatim scoped installation command

```bash
mkdir -p /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/mcp-inspector/runtime
cd /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/mcp-inspector
TMPDIR="$PWD/runtime" npm install --prefix . --cache ./npm-cache --no-audit --no-fund @modelcontextprotocol/inspector > install.stdout.txt 2>&1
```

Resolved package version: **2.13.0**. npm installed 120 packages. The package postinstall script was blocked by npm's existing policy; the published built UI and server nevertheless ran successfully, so no additional script approval or installation was required. All package manifests, lockfiles, cache, storage and home directories are under session scratch.

### Verbatim independent STDIO server configuration

```json
{
  "mcpServers": {
    "fresh-repo-tools-20261216": {
      "type": "stdio",
      "command": "/workspace/uit/nhom-20/backend/.venv/bin/python",
      "args": [
        "-m",
        "agent_system.interfaces.mcp_server",
        "--repo-path",
        "/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-fixture",
        "--transport",
        "stdio"
      ],
      "cwd": "/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/stdio-fixture",
      "env": {
        "PYTHONPATH": "/workspace/uit/nhom-20/backend/src",
        "PYTHONDONTWRITEBYTECODE": "1",
        "LLM_PROVIDER": "fake",
        "MCP_EXECUTOR_TOKEN": "dummy-inspector-executor",
        "AGENT_AUDIT_LOG": "/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-audit.jsonl",
        "TRACE_DIR": "/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-traces",
        "TMPDIR": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/mcp-inspector/runtime"
      }
    }
  }
}
```

Both configured tokens are explicitly non-secret dummy fixture identities. Inspector's own inherited environment was cleared, state was session-local, and secret storage was set to memory; no actual `.env` or credential file was read by the test actions.

### Actual Inspector launch command

```bash
cd /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/mcp-inspector
mkdir -p home storage
env -i HOME="$PWD/home" PATH="/home/enn/.nvm/versions/node/v24.18.0/bin:/usr/local/bin:/usr/bin:/bin" TMPDIR="$PWD/runtime" HOST=127.0.0.1 CLIENT_PORT=6274 MCP_APP_ORIGIN_PORT=6278 MCP_SANDBOX_PORT=6279 MCP_AUTO_OPEN_ENABLED=false MCP_INSPECTOR_SECRET_STORE=memory MCP_STORAGE_DIR="$PWD/storage" MCP_INSPECTOR_API_TOKEN=dummy-review-inspector-ui node node_modules/@modelcontextprotocol/inspector/clients/launcher/build/index.js --web --config "$PWD/repo-tools.json" > inspector.stdout.txt 2>&1
```

The owned Inspector listener returned HTTP 200 before browser interaction. Inspector itself spawned the independent Python STDIO process upon the actual connection switch being enabled; this was not `MCPClientAdapter` or an in-process fake server.

### Verbatim Playwright command and actual UI actions

```bash
node /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh_mechanisms_inspector.cjs
```

Playwright opens `http://127.0.0.1:6274/?MCP_INSPECTOR_API_TOKEN=dummy-review-inspector-ui`, focuses the real `Connect or disconnect "fresh-repo-tools-20261216"` switch and presses Space. It waits for `Connected`, selects the Tools/Resources UI tabs, fills the actual schema-generated forms, clicks `Execute Tool`, reads both resource previews, and uses the real Protocol `Export` button to save the genuine wire transcript. Closing a prior result panel is a normal UI action before entering the next arguments.

```json
[
  {
    "kind": "connect",
    "transport": "stdio",
    "server": "fresh-repo-tools-20261216",
    "action": "Focus actual connection switch and press Space"
  },
  {
    "kind": "tools/call",
    "name": "read_file",
    "fields": {
      "File Path": "calc.py"
    }
  },
  {
    "kind": "tools/call",
    "name": "list_files",
    "fields": {}
  },
  {
    "kind": "tools/call",
    "name": "search_code",
    "fields": {
      "Query": "add"
    }
  },
  {
    "kind": "tools/call",
    "name": "run_tests",
    "fields": {}
  },
  {
    "kind": "tools/call",
    "name": "run_tests",
    "fields": {
      "Client Token": "dummy-inspector-executor"
    }
  },
  {
    "kind": "tools/call",
    "name": "read_file",
    "fields": {
      "File Path": "../../outside-dummy.py"
    }
  },
  {
    "kind": "tools/call",
    "name": "read_file",
    "fields": {
      "File Path": ".env"
    }
  },
  {
    "kind": "resources/read",
    "uri": "repo://tree",
    "action": "Click get_repo_tree in actual resource list"
  },
  {
    "kind": "resources/read",
    "uri": "repo://agents_rule",
    "action": "Click get_agents_rule in actual resource list"
  }
]
```

### Expected

A visible Connected state and four advertised tools; literal fixture content from `read_file`; successful listing/search; anonymous execute-scope denial; one test passed with the explicit dummy execute identity and OS network isolation; path traversal and dummy `.env` blocked; both resource contents visible. The final protocol export must match the observed UI actions, and every audited tool/resource operation must link to its real audit/trace run ID. No LLM is used.

### Cleanup

After capture, `functions.stop_bash` stopped the owned Inspector process tree (`shellId=169`). All three owned listeners (6274, 6278, 6279) then refused connections; executable-aware process checks found no owned Inspector or repo-tools helper. `GET http://localhost:8000/api/info` still matched the pre-test Gemma configuration. Exact cleanup probes are preserved.
