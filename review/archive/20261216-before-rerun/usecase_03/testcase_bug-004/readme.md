# UC-03 · bug-004

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-004/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`Case.get_cases()` and `sqlparse.format(..., reindent=True)` raise `IndexError` on simple `CASE <expr> WHEN ...` statements
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# `Case.get_cases()` and `sqlparse.format(..., reindent=True)` raise `IndexError` on simple `CASE <expr> WHEN ...` statements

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

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-004` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
