# UC-01 · sqlparse-feature · lần chạy mới

UTC: 2026-12-16T15:35:44.568Z → 2026-12-16T15:35:56.166Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-qa`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/datasets/uc01_sqlparse.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue Add an option to preserve keyword case in the formatter
Implement a formatting option in sqlparse/formatter.py that keeps the original keyword spelling while applying indentation. Add coverage for mixed-case SELECT.
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-qa → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "type": "feature",
  "route": "implement"
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
