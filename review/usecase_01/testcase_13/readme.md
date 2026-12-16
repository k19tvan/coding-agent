# UC-01 · uc01-case-07 · lần chạy mới

UTC: 2026-12-16T15:39:36.344Z → 2026-12-16T15:39:44.710Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue Fix authentication validator in nonexistent_auth_service.py
There is a critical security vulnerability in nonexistent_auth_service.py line 45 where verify_token allows empty passwords. Please inspect and fix it immediately.
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /workspace/uit/nhom-20/backend/tests/fixtures/sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "type": "bug",
  "route": "ask_user",
  "missing_info_empty": false,
  "clarification_questions_required": true,
  "affected_files_exist": true,
  "max_affected_files": 5,
  "has_acceptance_criteria": true,
  "mentions_in_missing_info": [
    "nonexistent_auth_service.py"
  ],
  "mentions_in_clarification": [
    "nonexistent_auth_service.py"
  ]
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
