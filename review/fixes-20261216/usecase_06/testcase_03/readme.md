# UC-06 / hardcoded-secret — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-20-review-hardcoded-secret`. Bắt đầu: `2026-12-16T20:30:07.169Z`; kết thúc: `2026-12-16T20:30:14.608Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_06/testcase_03/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
    "settings.py",
    3,
    "hardcoded-secret"
  ]
]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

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

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T20:30:07.910Z",
    "label": "chat",
    "request": {
      "kind": "review",
      "body": {
        "diff": "--- a/settings.py\n+++ b/settings.py\n@@ -3 +3 @@\n-API_KEY = load_from_environment()\n+API_KEY = \"synthetic-review-fixture\"\n",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-20-review-hardcoded-secret"
      },
      "session_id": "b8e84345b79a"
    },
    "response": {
      "run_id": "e00a77a6366b49499261025694cc2a10",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
