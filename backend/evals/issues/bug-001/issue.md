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
