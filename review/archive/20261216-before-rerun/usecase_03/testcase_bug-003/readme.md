# UC-03 · bug-003

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-003/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
Backtick-quoted identifiers retain surrounding backticks in `get_real_name()` and `get_alias()`
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# Backtick-quoted identifiers retain surrounding backticks in `get_real_name()` and `get_alias()`

## Description

When parsing MySQL or SQLite queries that use backtick-quoted identifiers (e.g. ``SELECT `app_db`.`users` AS `u` ``), calling `get_real_name()`, `get_parent_name()`, or `get_alias()` on the `Identifier` leaves the surrounding backticks in the returned string instead of stripping them like double quotes.

## Steps to Reproduce

```python
import sqlparse

stmt = sqlparse.parse("SELECT `app_db`.`users` AS `u`")[0]
ident = stmt.tokens[-1]
print(ident.get_parent_name(), ident.get_real_name(), ident.get_alias())
```

## Expected Behavior

- `ident.get_parent_name()` returns `"app_db"`
- `ident.get_real_name()` returns `"users"`
- `ident.get_alias()` returns `"u"`
- `sqlparse.utils.remove_quotes("`users`")` returns `"users"`

## Actual Behavior

Backticks remain attached: `"`app_db`"`, `"`users`"`, `"`u`"`.

## Acceptance Criteria

1. `remove_quotes` strips matching surrounding double quotes (`"`), single quotes (`'`), and backticks (`` ` ``).
2. Mismatched quotes (such as `` "`foo'" ``) are left unchanged.
3. `Identifier.get_real_name()`, `get_parent_name()`, and `get_alias()` return unquoted names for backtick-quoted identifiers.
````

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-003` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
