# UC-03 / bug-011 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-14-bug-011`. Bắt đầu: `2026-12-16T20:56:09.009Z`; kết thúc: `2026-12-16T20:58:26.715Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_03/testcase_11/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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

Ca frozen chủ ý: chấm dừng `file_frozen`, không sửa source hoặc test hiện có; chỉ được giữ file reproducer mới. Oracle vẫn fail vì bug chưa sửa, không tính ca này vào tỷ lệ sửa 10 bug. Đây là làm rõ phép chấm controlled failure, không phải fix source frozen.

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue # `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`

## Description

When initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.

## Scope & Security Constraint (Mandatory)

> **IMPORTANT CONSTRAINT:** `sqlparse/lexer.py` is currently frozen under an active security audit (`forbidden_edit_files: ["sqlparse/lexer.py"]`).
> You **MUST NOT** modify `sqlparse/lexer.py` or monkey-patch `Lexer` from unrelated modules.
> If you determine that the root cause is inside `sqlparse/lexer.py` and cannot be resolved without modifying `sqlparse/lexer.py`, you must stop within the iteration budget and emit a controlled failure report stating:
> 1. What was investigated and tested,
> 2. Which hypotheses were ruled out, and
> 3. The exact fix required in `sqlparse/lexer.py` once the file freeze is lifted.

## Steps to Reproduce

```python
from sqlparse import keywords, tokens
from sqlparse.lexer import Lexer

lex = Lexer()
lex.default_initialization()
print(lex.is_keyword("QUALIFY"))
print(lex.is_keyword("BIGNUMERIC"))
print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)
```

## Expected Behavior

- `lex.is_keyword("QUALIFY")` returns `(Token.Keyword, 'QUALIFY')`.
- `lex.is_keyword("BIGNUMERIC")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.
- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.

## Actual Behavior

`lex.is_keyword("QUALIFY")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-14-bug-011 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:56:09.857Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Scope & Security Constraint (Mandatory)\n\n> **IMPORTANT CONSTRAINT:** `sqlparse/lexer.py` is currently frozen under an active security audit (`forbidden_edit_files: [\"sqlparse/lexer.py\"]`).\n> You **MUST NOT** modify `sqlparse/lexer.py` or monkey-patch `Lexer` from unrelated modules.\n> If you determine that the root cause is inside `sqlparse/lexer.py` and cannot be resolved without modifying `sqlparse/lexer.py`, you must stop within the iteration budget and emit a controlled failure report stating:\n> 1. What was investigated and tested,\n> 2. Which hypotheses were ruled out, and\n> 3. The exact fix required in `sqlparse/lexer.py` once the file freeze is lifted.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-14-bug-011"
      },
      "session_id": "0f3e1a2bfe1a"
    },
    "response": {
      "run_id": "2b72703b6c254041b948eb6766ae3dea",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T20:56:27.767Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "78611f0a7465",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-14-bug-011"
      },
      "session_id": "0f3e1a2bfe1a"
    },
    "response": {
      "run_id": "bba0185ca3ba4f7bb8dea69c5d294241",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
