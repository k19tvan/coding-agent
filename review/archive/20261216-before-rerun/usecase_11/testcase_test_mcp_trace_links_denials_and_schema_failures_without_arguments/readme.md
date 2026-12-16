# UC-11 · test_mcp_trace_links_denials_and_schema_failures_without_arguments

## Repo và trạng thái ban đầu

Pytest tạo MCP server, workspace và client fixture.

Nguồn đầu vào [test_mcp_server.py](../../../backend/tests/unit/test_mcp_server.py).

## Đầu vào thực tế

```
tests/unit/test_mcp_server.py::test_mcp_trace_links_denials_and_schema_failures_without_arguments
```

## Cách chạy

```bash
LLM_PROVIDER=fake uv run python -m evals.run --all --offline --out ../review/evidence --note independent-review-2026-12-16
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Ca phải qua các assertion tương ứng về discovery, scope, schema, audit hoặc giới hạn đường dẫn.
