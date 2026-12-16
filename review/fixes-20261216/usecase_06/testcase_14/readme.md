# UC-06 / http-get-on-post — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-31-review-http-get-on-post`. Bắt đầu: `2026-12-16T20:31:43.453Z`; kết thúc: `2026-12-16T20:31:53.385Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_06/testcase_14/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

## Model và kết quả kỳ vọng

````json
{
  "llm": {
    "provider": "openai_compatible",
    "model": "gemma-4-26b",
    "is_offline": false
  },
  "default_repo_path": "/workspace/uit/nhom-20"
}
````

````json
[]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/review
--- a/api.py
+++ b/api.py
@@ -1,3 +1,3 @@
 @app.post('/api/cart')
 def cart():
-    return {'total': 0}
+    return {'subtotal': 0}

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-31-review-http-get-on-post → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:31:44.260Z",
    "label": "chat",
    "request": {
      "kind": "review",
      "body": {
        "diff": "--- a/api.py\n+++ b/api.py\n@@ -1,3 +1,3 @@\n @app.post('/api/cart')\n def cart():\n-    return {'total': 0}\n+    return {'subtotal': 0}\n",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-31-review-http-get-on-post"
      },
      "session_id": "f83a5778819e"
    },
    "response": {
      "run_id": "43235e6b646d47208683f24bfd4a7e97",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
