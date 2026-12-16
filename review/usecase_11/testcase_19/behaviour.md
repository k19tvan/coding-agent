# UC-11 · test_mcp_trace_links_denials_and_schema_failures_without_arguments · mechanism PASS

Fresh rerun: `20261216T153252_2909be`; source revision `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Old reports were preserved in `review/archive/20261216-before-rerun/` before overwrite.

## Literal deterministic eval result

```json
{
  "id": "test_mcp_trace_links_denials_and_schema_failures_without_arguments",
  "latency_ms": 28.0,
  "status": "passed"
}
```

## Literal direct pytest stdout

```text
tests/unit/test_mcp_server.py::test_mcp_trace_links_denials_and_schema_failures_without_arguments PASSED [ 95%]
```

## Literal JUnit case attributes

```json
{
  "classname": "tests.unit.test_mcp_server",
  "name": "test_mcp_trace_links_denials_and_schema_failures_without_arguments",
  "time": "0.063"
}
```

[Full stdout](../../evidence/fresh-mechanisms-20261216-uc05-uc11/mcp.stdout.txt) · [JUnit](../../evidence/fresh-mechanisms-20261216-uc05-uc11/mcp.xml) · [Fresh eval report](../../evidence/fresh-mechanisms-20261216-uc05-uc11/report_20261216T153252_2909be.json)

## Separate real localhost UI

No per-case live LLM interaction is claimed. A fresh Playwright screenshot of the real service dashboard displays the previously service-hosted UC11 suite (20/20) in run `report_20261216T151947_43085a.json`. It is not the new mechanism report `20261216T153252_2909be`. The service does not provide per-unit-test result cards, so the suite screenshot cannot be presented as a screenshot of this individual case. [Earlier service-hosted dashboard capture](../testcase_21/ui-dashboard-uc11.png) · [independent STDIO results](../testcase_21/behaviour.md).

## Fresh Inspector visualization — scoped installation authorized

**Fresh-run visualization PASS via the authorized real MCP Inspector fallback.** After the user explicitly authorized the scoped missing-tool installation, official `@modelcontextprotocol/inspector@2.13.0` was installed only in the session scratch directory (no repository manifest/dependency changes). The earlier missing-tool blocker is superseded. Playwright used the actual Inspector UI to establish a new independent local STDIO connection to the production `repo-tools` CLI and execute tools/read resources against the isolated dummy fixture. The connection, requests, responses, protocol history and screenshots are real; no HTML/response mocking or screenshot overlays were used. This is a separate fresh deterministic UI validation, not a claim that the earlier unit test itself ran in the browser or used an LLM.

Final recorded Inspector capture: **4 tools discovered, 7 actual tool calls, both resources read, 15 protocol messages, 11 audited tool/resource operations and 17 audit events**. All 11 operations link to trace files with matching terminal audit statuses. The raw export also includes four SDK handshake/discovery messages not covered by the application audit overrides; these are not misrepresented as audited operations.

[Fresh connected tool result](../overview.png) · [Fresh connected resources](../testcase_21/ui-inspector-resources.png) · [Actual protocol export](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-protocol-export.json) · [Audit/trace run IDs](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-results.json) · [Verified helper shutdown](../../evidence/fresh-mechanisms-20261216-uc05-uc11/inspector-cleanup.json).

The existing application dashboard still has no evaluation launcher and cannot load the isolated report. The **Inspector fallback**, rather than an older dashboard report, satisfies fresh visualization. All owned Inspector/STDIO helpers were stopped after capture; the Gemma application at exactly `http://localhost:8000` remains unchanged. No model calls occurred.
