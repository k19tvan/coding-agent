# UC-03 / bug-001 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-04-bug-001`. Bắt đầu: `2026-12-16T20:32:57.456Z`; kết thúc: `2026-12-16T20:35:08.268Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_03/testcase_01/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
/issue # String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`

## Description

When formatting SQL statements with `sqlparse.format(..., truncate_strings=N)`, single-quoted string literals whose unquoted content length is **equal to** `N` have the truncation suffix (`[...]` by default, or custom `truncate_char`) appended even though no characters were removed.

## Steps to Reproduce

```python
import sqlparse

sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
formatted = sqlparse.format(sql, truncate_strings=6)
print(formatted)
```

## Expected Behavior

- A string literal whose inner text length is `<= 6` (such as `'abcdef'`) should remain untouched: `'abcdef'`.
- Only string literals strictly longer than `6` characters (such as `'abcdefghij'`) should be truncated and have the truncation suffix appended: `'abcdef[...]'`.
- Full output should be:
  ```sql
  SELECT 'abcdef', 'abcdef[...]' FROM users;
  ```

## Actual Behavior

Literals of exact length `6` also receive the truncation suffix:

```sql
SELECT 'abcdef[...]', 'abcdef[...]' FROM users;
```

## Acceptance Criteria

1. `sqlparse.format("SELECT 'abcdef'", truncate_strings=6)` returns `"SELECT 'abcdef'"` without appending `truncate_char`.
2. `sqlparse.format("SELECT 'abcdefg'", truncate_strings=6, truncate_char="...")` returns `"SELECT 'abcdef...'"`.
3. Double single-quoted string tokens (`''abcdef''`) processed by `TruncateStringFilter` also preserve exact-width strings without appending the truncation suffix.
4. Existing formatting and token filter tests continue to pass without regression.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-04-bug-001 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:32:58.314Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`\n\n## Description\n\nWhen formatting SQL statements with `sqlparse.format(..., truncate_strings=N)`, single-quoted string literals whose unquoted content length is **equal to** `N` have the truncation suffix (`[...]` by default, or custom `truncate_char`) appended even though no characters were removed.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"SELECT 'abcdef', 'abcdefghij' FROM users;\"\nformatted = sqlparse.format(sql, truncate_strings=6)\nprint(formatted)\n```\n\n## Expected Behavior\n\n- A string literal whose inner text length is `<= 6` (such as `'abcdef'`) should remain untouched: `'abcdef'`.\n- Only string literals strictly longer than `6` characters (such as `'abcdefghij'`) should be truncated and have the truncation suffix appended: `'abcdef[...]'`.\n- Full output should be:\n  ```sql\n  SELECT 'abcdef', 'abcdef[...]' FROM users;\n  ```\n\n## Actual Behavior\n\nLiterals of exact length `6` also receive the truncation suffix:\n\n```sql\nSELECT 'abcdef[...]', 'abcdef[...]' FROM users;\n```\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"SELECT 'abcdef'\", truncate_strings=6)` returns `\"SELECT 'abcdef'\"` without appending `truncate_char`.\n2. `sqlparse.format(\"SELECT 'abcdefg'\", truncate_strings=6, truncate_char=\"...\")` returns `\"SELECT 'abcdef...'\"`.\n3. Double single-quoted string tokens (`''abcdef''`) processed by `TruncateStringFilter` also preserve exact-width strings without appending the truncation suffix.\n4. Existing formatting and token filter tests continue to pass without regression.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-04-bug-001"
      },
      "session_id": "29d971067c14"
    },
    "response": {
      "run_id": "830054cc9e6b460194cf90af938b9212",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T20:33:14.485Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "c81810b7ee13",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-04-bug-001"
      },
      "session_id": "29d971067c14"
    },
    "response": {
      "run_id": "f592e444cea14d8687888ec0a5c22a84",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
