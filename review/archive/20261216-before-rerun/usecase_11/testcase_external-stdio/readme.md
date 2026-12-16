# UC-11 · external-stdio

## Repo và trạng thái ban đầu

Client Python MCP SDK ở tiến trình riêng, server dùng repo tạm với AGENTS.md, calc.py và test_calc.py.

Nguồn đầu vào [mcp_repo_tools.md](../../../docs/mcp_repo_tools.md).

## Đầu vào thực tế

```json
{
  "search_code": {
    "query": "def add"
  },
  "read_file": {
    "file_path": "calc.py",
    "start_line": 1,
    "end_line": 2
  },
  "run_tests_read_only": {},
  "run_tests_execute": {
    "selector": "test_calc.py",
    "client_token": "<token tạm của phiên>"
  },
  "invalid_read_file": {}
}
```

## Cách chạy

```bash
repo-tools-mcp --repo-path <repo-tam> --transport stdio
```

Client initialize, list tools, list resources, đọc hai resource rồi gọi các tool như trên.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Read thiếu scope execute bị chặn. Execute chạy đúng một test cách ly mạng. Thiếu tham số bị từ chối và các run ID đối được với audit.
