# UC-06 / missing-test — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-21-review-missing-test`. Bắt đầu: `2026-12-16T20:30:16.134Z`; kết thúc: `2026-12-16T20:30:21.110Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_06/testcase_04/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
    "spans.py",
    1,
    "missing-test"
  ]
]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/review
--- /dev/null
+++ b/spans.py
@@ -0,0 +1,2 @@
+def span(start, stop):
+    return max(0, stop - start)

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-21-review-missing-test → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:30:16.978Z",
    "label": "chat",
    "request": {
      "kind": "review",
      "body": {
        "diff": "--- /dev/null\n+++ b/spans.py\n@@ -0,0 +1,2 @@\n+def span(start, stop):\n+    return max(0, stop - start)\n",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-21-review-missing-test"
      },
      "session_id": "c0e42e2a3978"
    },
    "response": {
      "run_id": "d9cb1dac35e5415980781eddab29d7ed",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
