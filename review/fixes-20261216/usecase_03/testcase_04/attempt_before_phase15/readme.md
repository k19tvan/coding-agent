# UC-03 · bug-004 · chạy mới

Thời điểm UTC: 2026-12-16T17:32:05.060Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-07-bug-004`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/issues/bug-004/issue.md`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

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

## Kết quả kỳ vọng

```json
"Hidden acceptance tests pass with no baseline regressions."
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
