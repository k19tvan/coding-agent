# Multi-CTE queries return `'UNKNOWN'` in `Statement.get_type()` and `AS WITH` is misgrouped as an `Identifier`

## Description

Two related issues occur when handling Common Table Expressions (`WITH`):

1. When a statement defines multiple CTEs separated by commas (e.g. `WITH a AS (SELECT 1), b AS (SELECT 2) SELECT * FROM a, b`), the CTE definitions are grouped into an `IdentifierList`. Calling `stmt.get_type()` on such a statement returns `'UNKNOWN'` instead of `'SELECT'` (or `'INSERT'` / `'UPDATE'` / `'DELETE'`).
2. When `AS` is followed immediately by a `WITH` CTE keyword (e.g. `foo AS WITH apple AS 1, banana AS 2`), `group_as` mistakenly treats `WITH` as a valid alias target and groups `foo AS WITH` into a single `Identifier`.

## Steps to Reproduce

```python
import sqlparse

stmt1 = sqlparse.parse("WITH cte1 AS (SELECT 1), cte2 AS (SELECT 2) SELECT * FROM cte1, cte2")[0]
print("get_type:", stmt1.get_type())

stmt2 = sqlparse.parse("foo AS WITH apple AS 1, banana AS 2")[0]
print("first token:", stmt2.tokens[0], "alias:", stmt2.tokens[0].get_alias())
```

## Expected Behavior

- `stmt1.get_type()` returns `"SELECT"`.
- In `stmt2`, `foo` is not grouped with `AS WITH`, so `stmt2.tokens[0].get_alias()` is `None` and `WITH` remains a separate token.

## Actual Behavior

- `stmt1.get_type()` returns `"UNKNOWN"`.
- In `stmt2`, `foo AS WITH` is grouped into an `Identifier` with alias `"WITH"`.

## Acceptance Criteria

1. `Statement.get_type()` returns the following DML keyword (`SELECT`, `INSERT`, `UPDATE`, `DELETE`) for both single-CTE (`Identifier`) and multi-CTE (`IdentifierList`) statements.
2. `group_as` does not group `AS` when the next token has type `T.CTE` (`WITH`).
3. All existing grouping and regression tests pass.
