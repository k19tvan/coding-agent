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
