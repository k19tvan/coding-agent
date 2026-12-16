# UC-11 · external-stdio · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "tools": {
    "search_code": [
      "case_sensitive",
      "client_token",
      "context_lines",
      "file_extension",
      "file_extensions",
      "is_regex",
      "max_results",
      "query",
      "repo_path"
    ],
    "list_files": [
      "client_token",
      "extensions",
      "max_results",
      "repo_path",
      "subdirectory"
    ],
    "read_file": [
      "client_token",
      "end_line",
      "file_path",
      "max_chars",
      "repo_path",
      "start_line"
    ],
    "run_tests": [
      "client_token",
      "cov_target",
      "repo_path",
      "require_network_namespace",
      "selector",
      "timeout"
    ]
  },
  "resources": [
    "repo://tree",
    "repo://agents_rule"
  ],
  "resource_reads": {
    "repo://tree": true,
    "repo://agents_rule": true
  },
  "list_files": {
    "mcp_error": false,
    "status": null,
    "success": true,
    "passed": null,
    "network_isolated": null,
    "result_keys": [
      "error",
      "files",
      "success",
      "total_found",
      "truncated"
    ]
  },
  "search_code": {
    "mcp_error": false,
    "status": null,
    "success": true,
    "passed": null,
    "network_isolated": null,
    "result_keys": [
      "error",
      "matches",
      "query",
      "success",
      "total_matches",
      "truncated"
    ]
  },
  "read_file": {
    "mcp_error": false,
    "status": null,
    "success": true,
    "passed": null,
    "network_isolated": null,
    "result_keys": [
      "content",
      "encoding",
      "end_line",
      "error",
      "file_path",
      "start_line",
      "success",
      "total_lines",
      "truncated"
    ]
  },
  "run_tests_without_scope": {
    "mcp_error": true,
    "status": null,
    "success": null,
    "passed": null,
    "network_isolated": null,
    "result_keys": [],
    "error": "Error executing tool run_tests: Scope 'execute' required for tool 'run_tests'. Client 'anonymous' has scopes: ['read']"
  },
  "run_tests_with_scope": {
    "mcp_error": false,
    "status": "passed",
    "success": true,
    "passed": 1,
    "network_isolated": true,
    "result_keys": [
      "collected",
      "command",
      "coverage_json",
      "duration",
      "error",
      "errors",
      "exit_code",
      "failed",
      "failures",
      "network_isolated",
      "no_tests_collected",
      "outcomes",
      "output_tail",
      "passed",
      "skipped",
      "status",
      "success",
      "test_ids"
    ]
  },
  "schema_invalid": {
    "mcp_error": true,
    "status": null,
    "success": null,
    "passed": null,
    "network_isolated": null,
    "result_keys": [],
    "error": "Error executing tool read_file: 1 validation error for read_fileArguments\nfile_path\n  Field required [type=missing, input_value={}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.14/v/missing"
  },
  "audit_records": 16,
  "trace_records": 43,
  "audit_ids_matched_to_trace": 10
}
```

[Báo cáo gốc](../../evidence/mcp-stdio.json)
