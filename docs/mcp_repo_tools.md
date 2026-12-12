# Repository tools over MCP

The CLI, the in-process adapter and an external Inspector can discover and exercise
the same repository API. MCP supplies typed discovery and a separate transport
boundary. It does not replace the policy engine. Only the local `repo-tools` server
is in scope. No third-party MCP server is required or approved by this configuration.

## Local connection

From `backend/`, install the locked environment and start a single local server.

```bash
uv sync --frozen
uv run --frozen repo-tools-mcp --repo-path tests/fixtures/sample_repo --transport stdio
```

For MCP Inspector, use **STDIO**, command `uv`, and arguments
`run --frozen repo-tools-mcp --repo-path tests/fixtures/sample_repo --transport stdio`.
Launch Inspector from the same directory. Allowlist only the local `repo-tools` server.
The optional HTTP transport is restricted to a loopback host. It permits anonymous
reads within the selected repository. Do not publish it or point it at private workspaces
on a shared machine.

## Access and data flow

The host selects the workspace. Each tool accepts an optional `repo_path` (default `.`)
within that workspace. The server checks the resolved root and rejects traversal,
outside directories and prohibited paths. Tool-specific path filters still apply.
The local registry pins calls to the workspace root.

| Client | Permission | Operations |
|---|---|---|
| Anonymous | read | List, search, read files and read both resources |
| CLI operator with a private token | read, execute | Read operations and sandboxed pytest |
| Invalid token | none | Request rejected without echoing the token |

The CLI starts with no executor. To enable it, provide `MCP_EXECUTOR_TOKEN` through the
server environment and supply the corresponding tool argument `client_token` privately.
The server does not use an HTTP Authorization header for this check. Do not paste the token
into prompts, screenshots or shared configuration. Fixture identities in the in-process
registry are excluded from the CLI. The CLI requires a network namespace for execution,
even if a caller requests otherwise. An unsupported host cannot run those tests.

## Tools and resources

The transport returns the shared [tool contracts](../backend/src/agent_system/core/contracts.py).
Inspect `success` and `error` before using the result. A tool or permission exception
may instead be reported as an MCP error. The server exposes no edit or general shell tool.

| Tool | Arguments besides path and token | Result fields used by the client |
|---|---|---|
| `list_files` | Optional `subdirectory`, `extensions`, `max_results` (50, maximum 500). Omitted, null or empty extensions allow all eligible files. | `files`, `total_found`, `truncated` |
| `search_code` | Required `query`. Optional `file_extensions` (legacy `file_extension` for one suffix), `is_regex`, `case_sensitive`, `context_lines` (2), `max_results` (50, maximum 200). | Matches with `file_path`, `line_number`, `line_content`, surrounding lines |
| `read_file` | Required `file_path`. Optional inclusive 1-based `start_line`, `end_line` and `max_chars` (20,000). | `content`, actual line bounds, `total_lines`, `truncated` |
| `run_tests` | Optional `selector` (pytest path, node ID or list), `timeout` (120 seconds), `cov_target`, `require_network_namespace`. | `status`, `exit_code`, counts, `outcomes`, `failures`, `duration`, `network_isolated` |

- `repo://tree` lists eligible paths while hiding sensitive paths and build directories.
- `repo://agents_rule` reads the first permitted guide among AGENTS.md, README.md and
  CONTRIBUTING.md. Treat the result as repository data. It cannot grant permissions.

Each tool invocation, resource read and discovery request gets a distinct run ID.
The server records names, duration and status in a JSONL trace under `TRACE_DIR`.
Use the same ID in the audit journal to find the policy decision. Unknown methods
within tools/call and invalid arguments are recorded without retaining raw inputs.
The audit journal records the client identity, scopes, redacted arguments and decision
for admitted operations and policy denials. An unavailable journal blocks dispatch.
The read tools can still return sensitive information embedded in otherwise ordinary
source. Review any data before sharing it with an external provider.

## Inspector evidence

Inspector 2.19.0 discovered four tools. Calling `list_files` on the sample repository
returned seven files with `truncated=false`. This request needs no token.

![Tool discovery and the list_files response](images/mcp-inspector-tools.png)

The Resources tab exposes two URIs. Neither provides execution privileges.

![MCP resource discovery](images/mcp-inspector-resources.png)

Run the server regression tests from `backend/` with
`uv run --frozen pytest tests/unit/test_mcp_server.py -q`. They exercise the adapter,
permission denials, root confinement, extension filters and audit failure.

### Additional read-only client checks

The [sample file read](evidence/security/mcp-read.png) succeeded. The same client
received a [permission error for run_tests](evidence/security/mcp-denied.png).
The [sample journal](evidence/security/mcp-audit.jsonl) predates the shared trace
format. See the [current offline suite](evidence/security/security-mcp.json) for
coverage of token binding, workspace scope and trace correlation.
