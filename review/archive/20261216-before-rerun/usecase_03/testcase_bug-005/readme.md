# UC-03 · bug-005

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-005/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`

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

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-005` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
