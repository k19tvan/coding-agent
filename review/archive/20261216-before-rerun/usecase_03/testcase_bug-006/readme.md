# UC-03 · bug-006

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-006/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`sqlparse.format(..., use_space_around_operators=True)` does not insert spaces around arithmetic or comparison operators
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# `sqlparse.format(..., use_space_around_operators=True)` does not insert spaces around arithmetic or comparison operators

## Description

Calling `sqlparse.format(sql, use_space_around_operators=True)` leaves arithmetic operators (`+`, `-`, `/`) and comparison operators (`=`, `!=`, `<`, `>`, `<=`, `>=`) unspaced. Moreover, invoking `SpacesAroundOperatorsFilter` directly only spaces arithmetic operators while ignoring comparison operators.

## Steps to Reproduce

```python
import sqlparse

sql = "SELECT a+b FROM items WHERE price>=10 AND status='active'"
formatted = sqlparse.format(sql, use_space_around_operators=True)
print(formatted)
```

## Expected Behavior

Both arithmetic and comparison operators should have single spaces inserted around them:
```sql
SELECT a + b FROM items WHERE price >= 10 AND status = 'active'
```

## Actual Behavior

No spaces are added when calling `sqlparse.format(..., use_space_around_operators=True)`, and comparison operators remain unspaced even when `SpacesAroundOperatorsFilter` is enabled.

## Acceptance Criteria

1. `sqlparse.format("SELECT a+b FROM t WHERE c=1 AND d>=2", use_space_around_operators=True)` returns `"SELECT a + b FROM t WHERE c = 1 AND d >= 2"`.
2. `SpacesAroundOperatorsFilter` inserts spaces around both `T.Operator` and `T.Comparison` tokens.
3. Wildcard tokens (`SELECT * FROM t` or `SELECT t.* FROM t`) are not treated as multiplication operators.
````

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-006` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
