# UC-03 · bug-001

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-001/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`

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

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-001` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
