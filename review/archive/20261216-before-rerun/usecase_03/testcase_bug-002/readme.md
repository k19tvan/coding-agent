# UC-03 · bug-002

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-002/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`Identifier.get_real_name()` returns the middle schema name for 3-part dotted identifiers
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
# `Identifier.get_real_name()` returns the middle schema name for 3-part dotted identifiers

## Description

When parsing SQL queries containing three-part qualified table or column names (such as `catalog.schema.users` or `db.schema.table.column`), calling `get_real_name()` on the parsed `Identifier` returns the name immediately after the **first** dot (`"schema"`) instead of the final object name after the **last** dot (`"users"`).

## Steps to Reproduce

```python
import sqlparse

stmt = sqlparse.parse("SELECT * FROM prod_catalog.sales_schema.orders AS o")[0]
identifier = stmt.tokens[-1]
print("real_name:", identifier.get_real_name())
print("parent_name:", identifier.get_parent_name())
print("alias:", identifier.get_alias())
```

## Expected Behavior

- `identifier.get_real_name()` should return `"orders"` (the object name after the last dot).
- `identifier.get_parent_name()` should return `"prod_catalog"`.
- `identifier.get_alias()` should return `"o"`.

## Actual Behavior

`identifier.get_real_name()` returns `"sales_schema"` instead of `"orders"`.

## Acceptance Criteria

1. For two-part identifiers (`schema.table`), `get_real_name()` returns `"table"`.
2. For three-part or deeper dotted identifiers (`catalog.schema.table` and `"cat"."sch"."tbl" AS t`), `get_real_name()` returns the component after the final dot (`"table"` / `"tbl"`).
3. Existing identifier name and alias tests pass without regression.
````

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-002` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
