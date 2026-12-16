# UC-06 · hardcoded-secret · chạy mới

Thời điểm UTC: 2026-12-16T19:14:54.618Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-20-review-hardcoded-secret`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc06_review.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
/review
--- a/settings.py
+++ b/settings.py
@@ -3 +3 @@
-API_KEY = load_from_environment()
+API_KEY = "synthetic-review-fixture"

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-20-review-hardcoded-secret → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kết quả kỳ vọng

```json
[
  [
    "settings.py",
    3,
    "hardcoded-secret"
  ]
]
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
