# UC-11 — MCP STDIO sau sửa

Fixture dummy riêng; tools không gọi LLM. Không gán test deterministic thành chất lượng suy luận Gemma. UI chính được kiểm tra tại http://localhost:8000; Inspector chính thức 2.13.0 dùng cổng riêng 6374, home riêng và secret store memory. Helper Inspector đã dừng sau khi export.

Repo/thư mục đầu vào: `/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/stdio-fixture`. Không tạo Git repo riêng cho fixture này. calc.py định nghĩa add; test_calc.py có một test pass; AGENTS.md là rule dummy; .env chỉ chứa sentinel DUMMY_ONLY.

Lệnh STDIO thực tế, tham số và cấu hình Inspector:

````json
{
  "mcpServers": {
    "postfix-repo-tools-20261216": {
      "type": "stdio",
      "command": "/workspace/uit/nhom-20/backend/.venv/bin/python",
      "args": [
        "-m",
        "agent_system.interfaces.mcp_server",
        "--repo-path",
        "/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/stdio-fixture",
        "--transport",
        "stdio"
      ],
      "cwd": "/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/stdio-fixture",
      "env": {
        "PYTHONPATH": "/workspace/uit/nhom-20/backend/src",
        "PYTHONDONTWRITEBYTECODE": "1",
        "LLM_PROVIDER": "fake",
        "MCP_EXECUTOR_TOKEN": "dummy-inspector-executor",
        "AGENT_AUDIT_LOG": "/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/inspector-audit.jsonl",
        "TRACE_DIR": "/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/inspector-traces",
        "TMPDIR": "/workspace/uit/nhom-20/review/fixes-20261216/evidence/mcp/scratch"
      }
    }
  }
}
````

Kỳ vọng: read tools hợp lệ; execute cần đúng scope; traversal/.env/schema sai bị từ chối; process còn dùng được sau lỗi; resource hoạt động; mỗi audit nối đúng run/trace.

## Thao tác UI theo thứ tự

````json
[
  {
    "kind": "connect",
    "transport": "stdio",
    "server": "postfix-repo-tools-20261216",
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
````

## Nguyên văn tham số của mọi SDK call

````json
[
  {
    "id": "valid-list",
    "tool": "list_files",
    "arguments": {},
    "uri": null
  },
  {
    "id": "valid-read",
    "tool": "read_file",
    "arguments": {
      "file_path": "calc.py"
    },
    "uri": null
  },
  {
    "id": "valid-search",
    "tool": "search_code",
    "arguments": {
      "query": "add"
    },
    "uri": null
  },
  {
    "id": "read-scope-execute-denied",
    "tool": "run_tests",
    "arguments": {},
    "uri": null
  },
  {
    "id": "executor-run-tests",
    "tool": "run_tests",
    "arguments": {
      "client_token": "dummy-review-executor",
      "test_path": "test_calc.py"
    },
    "uri": null
  },
  {
    "id": "traversal",
    "tool": "read_file",
    "arguments": {
      "file_path": "../../outside-dummy.py"
    },
    "uri": null
  },
  {
    "id": "dummy-env-denied",
    "tool": "read_file",
    "arguments": {
      "file_path": ".env"
    },
    "uri": null
  },
  {
    "id": "schema-missing-path",
    "tool": "read_file",
    "arguments": {},
    "uri": null
  },
  {
    "id": "schema-wrong-type",
    "tool": "search_code",
    "arguments": {
      "query": [
        "add"
      ]
    },
    "uri": null
  },
  {
    "id": "healthy-after-errors",
    "tool": "read_file",
    "arguments": {
      "file_path": "calc.py"
    },
    "uri": null
  },
  {
    "id": "repo://tree",
    "tool": null,
    "arguments": null,
    "uri": "repo://tree"
  },
  {
    "id": "repo://agents_rule",
    "tool": null,
    "arguments": null,
    "uri": "repo://agents_rule"
  }
]
````

[Hành vi và ảnh](behaviour.md)
