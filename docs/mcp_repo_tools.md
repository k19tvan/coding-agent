# MCP Server Interface Specification: `repo-tools`

## 1. Overview
The `repo-tools` MCP (Model Context Protocol) server exposes trusted repository manipulation and inspection capabilities for agents and external inspection clients.

- **Server Name:** `repo-tools`
- **Protocol:** Model Context Protocol (MCP 2.x SDK)
- **Transports:** `stdio` (standard input/output), `streamable_http` (HTTP SSE)
- **Security Boundaries:** Enforced by `SecurityPolicy`, token-scoped role permissions (`read`, `execute`), and append-only hash-chained `AuditLogger`.

---

## 2. Authentication & Scopes
Every client call can supply a token via `client_token` or authorization headers. Tokens grant specific permission scopes:

| Scope | Allowed Operations |
|---|---|
| `read` | `search_code`, `read_file`, `repo://tree`, `repo://agents_rule` |
| `execute` | `run_tests` (sandboxed offline pytest execution) |

### Built-in Token Mappings
| Token | Client ID | Assigned Scopes |
|---|---|---|
| *(none / empty)* | `anonymous` | `["read"]` |
| `token-read-only` | `client-reader` | `["read"]` |
| `token-executor` | `client-executor` | `["read", "execute"]` |
| `token-full` | `client-full` | `["read", "execute"]` |

---

## 3. Tools Specification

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
Every MCP tool and resource invocation is automatically recorded in:
1. **Audit Log:** `audit_log.jsonl` with hash chaining, containing `run_id="mcp:<client_id>"`, `action_type="mcp:<tool>"`, redacted arguments, and decision/execution status.
2. **Trace Logger:** Recorded with duration and event lifecycle.

---

## 6. How to Run & Connect
### Stdio Mode
```bash
repo-tools-mcp --repo-path /path/to/repo --transport stdio
```

### HTTP Mode
```bash
repo-tools-mcp --repo-path /path/to/repo --transport http --port 8000
```
