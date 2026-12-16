import asyncio
import json
import os
from pathlib import Path
import secrets

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

out = Path("../review/evidence/rerun-20261216").resolve()
work = Path("data/browser-rerun-20261216/mcp").resolve()
work.mkdir(exist_ok=True)
(work / "AGENTS.md").write_text("# Fixture rules\nUse snake_case.\n")
(work / "calc.py").write_text("def add(a, b):\n    return a + b\n")
(work / "test_calc.py").write_text("from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
token = secrets.token_urlsafe(32)
trace_root = out / "mcp-stdio-traces"
audit = out / "mcp-stdio-audit.jsonl"
args = ["run", "--frozen", "repo-tools-mcp", "--repo-path", str(work), "--transport", "stdio"]
params = StdioServerParameters(command="uv", args=args, env={
    **{key: os.environ[key] for key in ("PATH", "USER", "LANG") if key in os.environ},
    "MCP_EXECUTOR_TOKEN": token, "TRACE_DIR": str(trace_root), "AGENT_AUDIT_LOG": str(audit),
})

async def main():
    evidence = {"transport": "stdio", "command": ["uv", *args], "calls": {}}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            evidence["initialize"] = (await client.initialize()).model_dump(mode="json")
            tools = await client.list_tools()
            evidence["tools"] = tools.model_dump(mode="json")
            resources = await client.list_resources()
            evidence["resources"] = resources.model_dump(mode="json")
            for item in resources.resources:
                evidence["calls"][str(item.uri)] = (await client.read_resource(item.uri)).model_dump(mode="json")
            checks = [
                ("list_files", "list_files", {}),
                ("search_code", "search_code", {"query": "def add"}),
                ("read_file", "read_file", {"file_path": "calc.py", "start_line": 1, "end_line": 2}),
                ("read_cannot_execute", "run_tests", {}),
                ("execute_can_run", "run_tests", {"selector": "test_calc.py", "client_token": token}),
                ("outside_workspace", "read_file", {"file_path": "../outside-fixture.txt"}),
                ("wrong_schema", "read_file", {}),
            ]
            for label, tool, args in checks:
                reply = await client.call_tool(tool, args)
                evidence["calls"][label] = {
                    "tool": tool, "arguments": args, "result": reply.model_dump(mode="json"),
                }
    audit_rows = [json.loads(line) for line in audit.read_text().splitlines()]
    trace_ids = {p.stem for p in trace_root.glob("**/*.jsonl")}
    audit_ids = {row["run_id"] for row in audit_rows}
    evidence["trace_audit"] = {
        "audit_rows": len(audit_rows), "matching_run_ids": sorted(audit_ids & trace_ids),
        "audit_only_run_ids": sorted(audit_ids - trace_ids),
    }
    (out / "mcp-stdio.json").write_text(json.dumps(evidence, indent=2, ensure_ascii=False).replace(token, "<token tạm đã ẩn>") + "\n")

asyncio.run(main())
