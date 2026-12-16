# UC-03 / bug-007 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007`. Bắt đầu: `2026-12-16T21:13:50.942Z`; kết thúc: `2026-12-16T21:17:45.297Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_03/testcase_07/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
/issue # `sqlparse.format(..., reindent=True, compact=True)` fails to keep `CASE ... END` expressions compact

## Description

When formatting SQL containing a `CASE ... WHEN ... THEN ... ELSE ... END` expression with both `reindent=True` and `compact=True`, the output still expands the `CASE` branches onto multiple lines and inserts a line break before `END`.

## Steps to Reproduce

```python
import sqlparse

sql = "case when foo then 1 else bar end"
formatted = sqlparse.format(sql, reindent=True, compact=True)
print(repr(formatted))
```

## Expected Behavior

With `reindent=True, compact=True`, the `CASE` expression should remain on a single compact line:
```sql
case when foo then 1 else bar end
```

## Actual Behavior

Line breaks are inserted before `else` and before `end`:
```sql
case
    when foo then 1
    else bar
end
```

## Acceptance Criteria

1. `sqlparse.format("case when foo then 1 else bar end", reindent=True, compact=True)` returns `"case when foo then 1 else bar end"`.
2. `ReindentFilter(compact=True)` suppresses both intermediate branch line breaks and the closing `END` line break in `_process_case`.
3. `sqlparse.format("case when foo then 1 else bar end", reindent=True, compact=False)` still produces the multi-line indented `CASE` block.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T21:13:52.215Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# `sqlparse.format(..., reindent=True, compact=True)` fails to keep `CASE ... END` expressions compact\n\n## Description\n\nWhen formatting SQL containing a `CASE ... WHEN ... THEN ... ELSE ... END` expression with both `reindent=True` and `compact=True`, the output still expands the `CASE` branches onto multiple lines and inserts a line break before `END`.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"case when foo then 1 else bar end\"\nformatted = sqlparse.format(sql, reindent=True, compact=True)\nprint(repr(formatted))\n```\n\n## Expected Behavior\n\nWith `reindent=True, compact=True`, the `CASE` expression should remain on a single compact line:\n```sql\ncase when foo then 1 else bar end\n```\n\n## Actual Behavior\n\nLine breaks are inserted before `else` and before `end`:\n```sql\ncase\n    when foo then 1\n    else bar\nend\n```\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"case when foo then 1 else bar end\", reindent=True, compact=True)` returns `\"case when foo then 1 else bar end\"`.\n2. `ReindentFilter(compact=True)` suppresses both intermediate branch line breaks and the closing `END` line break in `_process_case`.\n3. `sqlparse.format(\"case when foo then 1 else bar end\", reindent=True, compact=False)` still produces the multi-line indented `CASE` block.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007"
      },
      "session_id": "7c429a5f4352"
    },
    "response": {
      "run_id": "069306dcfba34cbfa93b6be1c6195f40",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T21:14:20.557Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "457b75e52ef3",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007"
      },
      "session_id": "7c429a5f4352"
    },
    "response": {
      "run_id": "a1d7a7b53ca049089aba8bd484b269da",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
