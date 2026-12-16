# UC-06 / clean — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-18-review-clean`. Bắt đầu: `2026-12-16T20:29:48.995Z`; kết thúc: `2026-12-16T20:29:56.575Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_06/testcase_01/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
--- a/math_ops.py
+++ b/math_ops.py
@@ -1,2 +1,2 @@
 def doubled(value):
-    return value + value
+    return 2 * value

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-18-review-clean → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:29:49.947Z",
    "label": "chat",
    "request": {
      "kind": "review",
      "body": {
        "diff": "--- a/math_ops.py\n+++ b/math_ops.py\n@@ -1,2 +1,2 @@\n def doubled(value):\n-    return value + value\n+    return 2 * value\n",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-18-review-clean"
      },
      "session_id": "c0e2898492a4"
    },
    "response": {
      "run_id": "2c5352b472ac47cab76b493294096db3",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
