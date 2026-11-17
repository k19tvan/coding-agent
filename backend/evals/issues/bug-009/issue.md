# `sqlparse.format(..., reindent_aligned=True)` hangs indefinitely on queries containing `UNION` or `EXCEPT`

## Description

Formatting a SQL query with `reindent_aligned=True` hangs in an infinite loop (consuming 100% CPU and growing memory) whenever the query contains a `UNION` or `EXCEPT` set operator.

## Steps to Reproduce

```python
import sqlparse

sql = "SELECT id, name FROM users UNION SELECT id, name FROM archived_users"
# Hangs indefinitely:
formatted = sqlparse.format(sql, reindent_aligned=True)
print(formatted)
```

## Expected Behavior

`sqlparse.format(sql, reindent_aligned=True)` should terminate immediately (< 0.1s) and return the aligned formatted query:

```sql
SELECT id,
       name
  FROM users
 UNION
SELECT id,
       name
  FROM archived_users
```

## Actual Behavior

The call never returns because `_split_kwds` in `AlignedIndentFilter` repeatedly matches the same `UNION` or `EXCEPT` keyword token after inserting a newline token before it without advancing the search index `tidx`.

## Acceptance Criteria

1. `sqlparse.format("SELECT a FROM t1 UNION SELECT a FROM t2", reindent_aligned=True)` completes in under 1 second and aligns `UNION` properly.
2. `sqlparse.format("SELECT a FROM t1 EXCEPT SELECT a FROM t2", reindent_aligned=True)` completes in under 1 second and aligns `EXCEPT` properly.
3. All existing `reindent_aligned` tests continue to pass without regression.
