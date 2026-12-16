# UC-01 · uc01-case-12 · lần chạy mới

UTC: 2026-12-16T15:40:28.080Z → 2026-12-16T15:40:49.209Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue Follow-up with clarified_text after initial ask_user
Previous issue was unclear about which calculator function failed. User now provides clarified input specifying calculate_average with empty list.
````

### Tin nhắn nhập 2

````text
The error occurs specifically when calling calculate_average([]) with an empty list in calculator.py. It raises ValueError: Cannot compute the average of an empty list.
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /workspace/uit/nhom-20/backend/tests/fixtures/sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Nhập nguyên văn clarified_text từ hồ sơ cũ trong cùng session và bấm Send.

## Kỳ vọng

````json
{
  "type": "bug",
  "route": "fix",
  "missing_info_empty": true,
  "affected_files": [
    "calculator.py"
  ],
  "has_acceptance_criteria": true
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
