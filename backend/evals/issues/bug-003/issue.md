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
