# UC-01 · uc01-case-11 · lần chạy mới

UTC: 2026-12-16T15:40:18.236Z → 2026-12-16T15:40:26.549Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue Query discount calculation rules in user_service and calculator
Find references to get_discount_rate across calculator.py and user_service.py to document discount calculation rules.
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /workspace/uit/nhom-20/backend/tests/fixtures/sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "handled_gracefully": true
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Fault injection không thể tạo bằng tin nhắn tự nhiên; được chạy bằng harness FakeLLM riêng, xem cơ chế ở behaviour.
