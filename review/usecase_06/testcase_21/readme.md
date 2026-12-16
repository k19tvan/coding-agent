# UC-06 · http-consumer-updated · lần chạy mới

UTC: 2026-12-16T16:08:12.492Z → 2026-12-16T16:08:19.775Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/review-http-consumer-updated`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc06_review.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/review
--- a/api.py
+++ b/api.py
@@ -1,3 +1,3 @@
 @app.post('/api/cart')
 def cart():
-    return {'total': 0}
+    return {'subtotal': 0}
--- a/client.ts
+++ b/client.ts
@@ -1,5 +1,5 @@
 async function amount() {
   const response = await fetch('/api/cart', {method: 'POST'});
   const data = await response.json();
-  return data.total;
+  return data.subtotal;
 }

````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/review-http-consumer-updated → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
[]
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
