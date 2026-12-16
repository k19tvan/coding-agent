import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

root = Path("/workspace/uit/nhom-20")
evidence = Path(os.environ.get("REVIEW_MCP_EVIDENCE", str(root / "review/evidence/fresh-mechanisms-20261216-uc05-uc11")))
evidence.mkdir(parents=True, exist_ok=True)
(evidence / "scratch").mkdir(exist_ok=True)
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
