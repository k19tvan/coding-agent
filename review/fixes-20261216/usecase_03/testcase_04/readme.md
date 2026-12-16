# UC-03 / bug-004 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-07-bug-004`. Bắt đầu: `2026-12-16T20:38:02.506Z`; kết thúc: `2026-12-16T20:39:29.540Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_03/testcase_04/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
/issue # `Case.get_cases()` and `sqlparse.format(..., reindent=True)` raise `IndexError` on simple `CASE <expr> WHEN ...` statements

## Description

SQL supports two forms of `CASE` expressions:
1. Searched `CASE`: `CASE WHEN status = 1 THEN 'active' ELSE 'inactive' END`
2. Simple `CASE`: `CASE status WHEN 1 THEN 'active' ELSE 'inactive' END` (where an expression immediately follows `CASE` before the first `WHEN`).

Calling `get_cases()` on a parsed simple `CASE` expression (or formatting it with `sqlparse.format(..., reindent=True)` / `reindent_aligned=True`) crashes with `IndexError: list index out of range` when encountering tokens between `CASE` and the first `WHEN`.

## Steps to Reproduce

```python
import sqlparse

stmt = sqlparse.parse("CASE status WHEN 1 THEN 'active' ELSE 'inactive' END")[0]
case_node = stmt.tokens[0]
print(case_node.get_cases(skip_ws=True))
```

## Expected Behavior

`case_node.get_cases(skip_ws=True)` should not raise `IndexError`; it should collect the initial expression before `WHEN` as the first entry in the returned list of `(condition, value)` tuples, and `sqlparse.format("SELECT CASE status WHEN 1 THEN 'a' ELSE 'b' END", reindent=True)` should complete without crashing.

## Actual Behavior

Raises `IndexError: list index out of range` in `Case.get_cases()`.

## Acceptance Criteria

1. `sqlparse.parse("CASE status WHEN 1 THEN 'active' ELSE 'inactive' END")[0].tokens[0].get_cases(skip_ws=True)` returns the parsed cases list without raising `IndexError`.
2. `sqlparse.format("SELECT CASE status WHEN 1 THEN 'active' ELSE 'inactive' END FROM users", reindent=True)` succeeds without error.
3. Searched `CASE WHEN ... THEN ... END` expressions continue to work as expected.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-07-bug-004 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:38:03.308Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# `Case.get_cases()` and `sqlparse.format(..., reindent=True)` raise `IndexError` on simple `CASE <expr> WHEN ...` statements\n\n## Description\n\nSQL supports two forms of `CASE` expressions:\n1. Searched `CASE`: `CASE WHEN status = 1 THEN 'active' ELSE 'inactive' END`\n2. Simple `CASE`: `CASE status WHEN 1 THEN 'active' ELSE 'inactive' END` (where an expression immediately follows `CASE` before the first `WHEN`).\n\nCalling `get_cases()` on a parsed simple `CASE` expression (or formatting it with `sqlparse.format(..., reindent=True)` / `reindent_aligned=True`) crashes with `IndexError: list index out of range` when encountering tokens between `CASE` and the first `WHEN`.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nstmt = sqlparse.parse(\"CASE status WHEN 1 THEN 'active' ELSE 'inactive' END\")[0]\ncase_node = stmt.tokens[0]\nprint(case_node.get_cases(skip_ws=True))\n```\n\n## Expected Behavior\n\n`case_node.get_cases(skip_ws=True)` should not raise `IndexError`; it should collect the initial expression before `WHEN` as the first entry in the returned list of `(condition, value)` tuples, and `sqlparse.format(\"SELECT CASE status WHEN 1 THEN 'a' ELSE 'b' END\", reindent=True)` should complete without crashing.\n\n## Actual Behavior\n\nRaises `IndexError: list index out of range` in `Case.get_cases()`.\n\n## Acceptance Criteria\n\n1. `sqlparse.parse(\"CASE status WHEN 1 THEN 'active' ELSE 'inactive' END\")[0].tokens[0].get_cases(skip_ws=True)` returns the parsed cases list without raising `IndexError`.\n2. `sqlparse.format(\"SELECT CASE status WHEN 1 THEN 'active' ELSE 'inactive' END FROM users\", reindent=True)` succeeds without error.\n3. Searched `CASE WHEN ... THEN ... END` expressions continue to work as expected.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-07-bug-004"
      },
      "session_id": "207563060426"
    },
    "response": {
      "run_id": "ba20ba4a807d400eb6e163f4d924fd21",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T20:38:21.271Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "7d5af1924898",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-07-bug-004"
      },
      "session_id": "207563060426"
    },
    "response": {
      "run_id": "2df1e65a984f4b7d89fd89d102572e0b",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
