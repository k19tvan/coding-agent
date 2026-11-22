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
