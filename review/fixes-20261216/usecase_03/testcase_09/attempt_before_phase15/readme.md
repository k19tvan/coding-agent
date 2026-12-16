# UC-03 · bug-009 · chạy mới

Thời điểm UTC: 2026-12-16T18:55:31.211Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-12-bug-009`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/issues/bug-009/issue.md`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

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

## Kết quả kỳ vọng

```json
"Hidden acceptance tests pass with no baseline regressions."
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
