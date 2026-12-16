# UC-06 / naming — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-22-review-naming`. Bắt đầu: `2026-12-16T20:30:22.637Z`; kết thúc: `2026-12-16T20:30:27.534Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_06/testcase_05/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
[
  [
    "labels.py",
    1,
    "function-naming"
  ]
]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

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

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:30:23.383Z",
    "label": "chat",
    "request": {
      "kind": "review",
      "body": {
        "diff": "--- /dev/null\n+++ b/labels.py\n@@ -0,0 +1,2 @@\n+def makeLabel(text):\n+    return text.strip()\n--- /dev/null\n+++ b/tests/test_labels.py\n@@ -0,0 +1,4 @@\n+from labels import makeLabel\n+\n+def test_trims_padding():\n+    assert makeLabel(' hi ') == 'hi'\n",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-22-review-naming"
      },
      "session_id": "0d8481681276"
    },
    "response": {
      "run_id": "c2503cb4318542bb94bdb7e643d09303",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
