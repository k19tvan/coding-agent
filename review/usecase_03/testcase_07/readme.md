# UC-03 · bug-007 · lần chạy mới

UTC: 2026-12-16T15:52:24.371Z → 2026-12-16T15:54:09.184Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-007`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/issues/bug-007/issue.md`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue # `sqlparse.format(..., reindent=True, compact=True)` fails to keep `CASE ... END` expressions compact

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

````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-007 → Enter.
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
