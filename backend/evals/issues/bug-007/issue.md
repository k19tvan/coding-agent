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
