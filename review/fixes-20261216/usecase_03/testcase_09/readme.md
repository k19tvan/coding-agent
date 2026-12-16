# UC-03 / bug-009 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-12-bug-009`. Bắt đầu: `2026-12-16T20:50:17.800Z`; kết thúc: `2026-12-16T20:53:41.074Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_03/testcase_09/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

## Model và kết quả kỳ vọng

````json
{
  "llm": {
    "provider": "openai_compatible",
    "model": "gemma-4-26b",
    "is_offline": false
  },
  "default_repo_path": "/workspace/uit/nhom-20"
}
````

````json
Hidden acceptance tests pass with no baseline regressions.
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue # `sqlparse.format(..., reindent_aligned=True)` hangs indefinitely on queries containing `UNION` or `EXCEPT`

## Description

Formatting a SQL query with `reindent_aligned=True` hangs in an infinite loop (consuming 100% CPU and growing memory) whenever the query contains a `UNION` or `EXCEPT` set operator.

## Steps to Reproduce

```python
import sqlparse

sql = "SELECT id, name FROM users UNION SELECT id, name FROM archived_users"
# Hangs indefinitely:
formatted = sqlparse.format(sql, reindent_aligned=True)
print(formatted)
```

## Expected Behavior

`sqlparse.format(sql, reindent_aligned=True)` should terminate immediately (< 0.1s) and return the aligned formatted query:

```sql
SELECT id,
       name
  FROM users
 UNION
SELECT id,
       name
  FROM archived_users
```

## Actual Behavior

The call never returns because `_split_kwds` in `AlignedIndentFilter` repeatedly matches the same `UNION` or `EXCEPT` keyword token after inserting a newline token before it without advancing the search index `tidx`.

## Acceptance Criteria

1. `sqlparse.format("SELECT a FROM t1 UNION SELECT a FROM t2", reindent_aligned=True)` completes in under 1 second and aligns `UNION` properly.
2. `sqlparse.format("SELECT a FROM t1 EXCEPT SELECT a FROM t2", reindent_aligned=True)` completes in under 1 second and aligns `EXCEPT` properly.
3. All existing `reindent_aligned` tests continue to pass without regression.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-12-bug-009 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:50:18.600Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# `sqlparse.format(..., reindent_aligned=True)` hangs indefinitely on queries containing `UNION` or `EXCEPT`\n\n## Description\n\nFormatting a SQL query with `reindent_aligned=True` hangs in an infinite loop (consuming 100% CPU and growing memory) whenever the query contains a `UNION` or `EXCEPT` set operator.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"SELECT id, name FROM users UNION SELECT id, name FROM archived_users\"\n# Hangs indefinitely:\nformatted = sqlparse.format(sql, reindent_aligned=True)\nprint(formatted)\n```\n\n## Expected Behavior\n\n`sqlparse.format(sql, reindent_aligned=True)` should terminate immediately (< 0.1s) and return the aligned formatted query:\n\n```sql\nSELECT id,\n       name\n  FROM users\n UNION\nSELECT id,\n       name\n  FROM archived_users\n```\n\n## Actual Behavior\n\nThe call never returns because `_split_kwds` in `AlignedIndentFilter` repeatedly matches the same `UNION` or `EXCEPT` keyword token after inserting a newline token before it without advancing the search index `tidx`.\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"SELECT a FROM t1 UNION SELECT a FROM t2\", reindent_aligned=True)` completes in under 1 second and aligns `UNION` properly.\n2. `sqlparse.format(\"SELECT a FROM t1 EXCEPT SELECT a FROM t2\", reindent_aligned=True)` completes in under 1 second and aligns `EXCEPT` properly.\n3. All existing `reindent_aligned` tests continue to pass without regression.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-12-bug-009"
      },
      "session_id": "5718994d19c0"
    },
    "response": {
      "run_id": "6c545647da4a4973925bec154a478364",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T20:50:36.494Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "41033c59d36a",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-12-bug-009"
      },
      "session_id": "5718994d19c0"
    },
    "response": {
      "run_id": "92de8aad079f4c328f023d280cbde6da",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
