# UC-06 · naming · chạy mới

Thời điểm UTC: 2026-12-16T16:52:37.098Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-22-review-naming`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc06_review.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
/review
--- /dev/null
+++ b/labels.py
@@ -0,0 +1,2 @@
+def makeLabel(text):
+    return text.strip()
--- /dev/null
+++ b/tests/test_labels.py
@@ -0,0 +1,4 @@
+from labels import makeLabel
+
+def test_trims_padding():
+    assert makeLabel(' hi ') == 'hi'

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-22-review-naming → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kết quả kỳ vọng

```json
[
  [
    "labels.py",
    1,
    "function-naming"
  ]
]
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
