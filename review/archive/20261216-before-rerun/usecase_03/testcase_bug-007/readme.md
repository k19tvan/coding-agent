# UC-03 · bug-007

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-007/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`sqlparse.format(..., reindent=True, compact=True)` fails to keep `CASE ... END` expressions compact
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# `sqlparse.format(..., reindent=True, compact=True)` fails to keep `CASE ... END` expressions compact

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

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-007` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
