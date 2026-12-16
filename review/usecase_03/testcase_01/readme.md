# UC-03 · bug-001 · lần chạy mới

UTC: 2026-12-16T15:45:54.255Z → 2026-12-16T15:47:00.691Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-001`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/issues/bug-001/issue.md`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue # String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`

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


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-001 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

## Kỳ vọng

````json
"Hidden acceptance tests pass with no baseline regressions."
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
