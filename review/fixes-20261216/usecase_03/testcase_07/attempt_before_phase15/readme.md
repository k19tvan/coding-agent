# UC-03 · bug-007 · chạy mới

Thời điểm UTC: 2026-12-16T17:35:54.812Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/issues/bug-007/issue.md`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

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

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-10-bug-007 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Bấm Có, thực hiện trong Xác nhận xử lý phiếu issue để chạy BugFixAgent trong sandbox.

## Kết quả kỳ vọng

```json
"Hidden acceptance tests pass with no baseline regressions."
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
