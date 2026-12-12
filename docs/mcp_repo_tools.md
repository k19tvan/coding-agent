# MCP Server Interface Specification: `repo-tools`

## 1. Overview
The `repo-tools` MCP (Model Context Protocol) server exposes trusted repository manipulation and inspection capabilities for agents and external inspection clients.

- **Server Name:** `repo-tools`
- **Protocol:** Model Context Protocol (MCP 2.x SDK)
- **Transports:** `stdio` (standard input/output), `streamable_http` (HTTP SSE)
- **Security Boundaries:** Enforced by `SecurityPolicy`, token-scoped role permissions (`read`, `execute`), and append-only hash-chained `AuditLogger`.

---

## 2. Authentication & Scopes
The in-process tool adapter binds the client token. Call arguments cannot replace it. The CLI launches with an empty token map. Its anonymous client has read permission only. The resource handlers expose a read-only view. No HTTP bearer authentication is implemented here.

| Scope | Allowed Operations |
|---|---|
| `read` | `list_files`, `search_code`, `read_file`, `repo://tree`, `repo://agents_rule` |
| `execute` | `run_tests` (sandboxed offline pytest execution) |

### In-process demonstration mappings only
| Token | Client ID | Assigned Scopes |
|---|---|---|
| *(none / empty)* | `anonymous` | `["read"]` |
| `token-read-only` | `client-reader` | `["read"]` |
| `token-executor` | `client-executor` | `["read", "execute"]` |
| `token-full` | `client-full` | `["read", "execute"]` |

---

## 3. Tools Specification

### `list_files`

Requires read permission. Accepts `repo_path` (default `.`), `subdirectory` (default empty), optional `extensions` (string array), `max_results` (default 50) and optional `client_token`. Returns the list-files contract. Both the selected repository and the requested path must stay within the host workspace.

### 3.1. `search_code`
Searches for symbols, keywords, or regular expressions across code files in the repository.

- **Scope Required:** `read`
- **Input Schema:**
```json
{
  "type": "object",
  "properties": {
    "query": { "type": "string", "description": "Text or regex query to search for" },
    "repo_path": { "type": "string", "default": ".", "description": "Repository path relative to root" },
    "max_results": { "type": "integer", "default": 50, "description": "Maximum number of search matches" },
    "file_extension": { "type": "string", "nullable": true, "description": "Filter by file extension, e.g. .py" },
    "is_regex": { "type": "boolean", "default": false, "description": "Whether query is a regex" },
    "case_sensitive": { "type": "boolean", "default": false, "description": "Case-sensitive search" },
    "context_lines": { "type": "integer", "default": 2, "description": "Context lines around each match" },
    "client_token": { "type": "string", "nullable": true, "description": "Authentication token" }
  },
  "required": ["query"]
}
```
- **Output Schema:**
```json
{
  "type": "object",
  "properties": {
    "success": { "type": "boolean" },
    "query": { "type": "string" },
    "total_matches": { "type": "integer" },
    "matches": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "file_path": { "type": "string" },
          "line_number": { "type": "integer" },
          "line_content": { "type": "string" },
          "context_before": { "type": "array", "items": { "type": "string" } },
          "context_after": { "type": "array", "items": { "type": "string" } }
        }
      }
    },
    "error": { "type": "string", "nullable": true }
  }
}
```

---

### 3.2. `read_file`
Reads contents of a file within the trusted repository workspace.

- **Scope Required:** `read`
- **Security Check:** Evaluated against `SecurityPolicy`. Hard-denies:
  - Path traversal (`../`, absolute paths outside root, `../../etc/passwd`).
  - Sensitive files (`.env`, `.ssh/`, `*.pem`, `*.key`).
  - Unauthorized symlink escapes.
- **Input Schema:**
```json
{
  "type": "object",
  "properties": {
    "file_path": { "type": "string", "description": "Relative file path inside the workspace" },
    "repo_path": { "type": "string", "default": ".", "description": "Repository path relative to root" },
    "start_line": { "type": "integer", "nullable": true, "description": "1-based start line" },
    "end_line": { "type": "integer", "nullable": true, "description": "1-based end line" },
    "max_chars": { "type": "integer", "default": 20000, "description": "Character cutoff limit" },
    "client_token": { "type": "string", "nullable": true, "description": "Authentication token" }
  },
  "required": ["file_path"]
}
```
- **Output Schema:**
```json
{
  "type": "object",
  "properties": {
    "success": { "type": "boolean" },
    "file_path": { "type": "string" },
    "content": { "type": "string" },
    "total_lines": { "type": "integer" },
    "start_line": { "type": "integer" },
    "end_line": { "type": "integer" },
    "truncated": { "type": "boolean" },
    "error": { "type": "string", "nullable": true }
  }
}
```

---

### 3.3. `run_tests`
Executes `pytest` test suites in an offline, sandboxed process with network isolation and timeouts.

- **Scope Required:** `execute` *(Clients with only `read` scope are strictly rejected)*.
- **Input Schema:**
```json
{
  "type": "object",
  "properties": {
    "selector": { "type": "string", "nullable": true, "description": "Pytest node selector or file" },
    "timeout": { "type": "integer", "default": 120, "description": "Execution timeout in seconds" },
    "repo_path": { "type": "string", "default": ".", "description": "Repository workspace path" },
    "client_token": { "type": "string", "nullable": true, "description": "Authentication token" }
  }
}
```
- **Output Schema:**
```json
{
  "type": "object",
  "properties": {
    "success": { "type": "boolean" },
    "status": { "type": "string", "enum": ["passed", "failed", "timeout", "error"] },
    "passed": { "type": "integer" },
    "failed": { "type": "integer" },
    "errors": { "type": "integer" },
    "duration_seconds": { "type": "number" },
    "failures": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "nodeid": { "type": "string" },
          "message": { "type": "string" },
          "details": { "type": "string" }
        }
      }
    },
    "error": { "type": "string", "nullable": true }
  }
}
```

---

## 4. Resources Specification

### 4.1. `repo://tree`
- **URI:** `repo://tree`
- **Description:** Returns the hierarchical file tree of the workspace, excluding ignored patterns (`.git`, `__pycache__`, `venv`, `node_modules`).
- **MIME type:** `text/plain`

### 4.2. `repo://agents_rule`
- **URI:** `repo://agents_rule`
- **Description:** Returns the guidelines and conventions documented in `AGENTS.md` (or `README.md`) at the workspace root.
- **MIME type:** `text/markdown`

---

## 5. Audit Logging & Tracing
Each handled operation produces a redacted journal entry and a trace sharing a unique run ID. The application records the requesting client, scopes, action, decision and outcome. Invalid tool arguments are recorded without their values. Protocol negotiation and calls rejected before reaching the server are visible only in Inspector. Store the journal outside the source tree and restrict access to traces.

## 6. Architectural decision and demo scope

The MCP interface shares a schema and permission checks between the local adapter and an independent client. The Inspector exercise verifies discovery, a permitted file read, and denial of test execution from a read-only client. No additional registry provider is required.

| Server | Transport | Decision for this demo |
|---|---|---|
| `repo-tools` | stdio, local fixture | Included. Four tools and two read-only resources |
| `repo-tools` | HTTP | Excluded from the demo. Bind only to loopback during development |
| Other servers | any | No approval recorded |

The table describes the technical scope of this exercise. Formal approval for hosted access remains with the repository owners.

## 7. Repeat the Inspector check

From `backend/` on Linux, prepare a synthetic workspace and run the Inspector with a local stdio process.

```bash
uv sync --frozen
demo=$(mktemp -d)
mkdir "$demo/repo"
printf 'def add(a, b):\n    return a + b\n' > "$demo/repo/calc.py"
printf '# Project rules\nUse snake_case.\n' > "$demo/repo/AGENTS.md"
python3 - "$demo" <<'PYTHON'
import json
import sys
from pathlib import Path
demo = Path(sys.argv[1])
server = {
    "command": str(Path.cwd() / ".venv/bin/python"),
    "args": ["-m", "agent_system.interfaces.mcp_server", "--repo-path", str(demo / "repo")],
    "env": {"AGENT_AUDIT_LOG": str(demo / "audit.jsonl"), "TRACE_DIR": str(demo / "traces"),
            "PYTHONPATH": str(Path.cwd() / "src")},
}
(demo / "mcp.json").write_text(json.dumps({"mcpServers": {"repo-tools": server}}))
PYTHON
npx --yes @modelcontextprotocol/inspector@2.19.0 --web --config "$demo/mcp.json"
```

Open the authenticated local URL printed by Inspector. Keep that URL private. Toggle the server to Connected. Check Resources and Tools. Run `read_file` with File Path set to `calc.py` and Repo Path set to `.`. Then run `run_tests` with Client Token blank. The tool should return a permission error even when the protocol reports a successful exchange.

[Tools](evidence/security/mcp-tools.png) · [Resources](evidence/security/mcp-resources.png) · [Read result](evidence/security/mcp-read.png) · [Denied execution](evidence/security/mcp-denied.png) · [Audit records](evidence/security/mcp-audit.jsonl)
