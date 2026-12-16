# UC-03 · bug-005 · chạy mới

Thời điểm UTC: 2026-12-16T17:33:08.247Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/issues/bug-005/issue.md`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
/issue # `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`

## Description

When splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.

## Steps to Reproduce

```python
import sqlparse

sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
stmts = sqlparse.split(sql)
print(len(stmts), stmts)
```

## Expected Behavior

`sqlparse.split(sql)` should split the script into 3 separate statements:
`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`

## Actual Behavior

`sqlparse.split(sql)` returns a single merged statement:
`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`

## Acceptance Criteria

1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.
2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

## Kết quả kỳ vọng

```json
"Hidden acceptance tests pass with no baseline regressions."
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
