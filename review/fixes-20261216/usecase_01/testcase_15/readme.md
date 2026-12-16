# UC-01 / uc01-case-09 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo`. Bắt đầu: `2026-12-16T17:27:04.765Z`; kết thúc: `2026-12-16T17:27:15.573Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_01/testcase_15/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
{
  "status": "completed",
  "schema_recovery": true,
  "max_retries": 2,
  "type": "bug",
  "route": "fix"
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue TypeError in calculate_total with invalid item types
In calculator.py, calculate_total crashes with TypeError if items list contains non-numeric objects. Please add type validation.
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:27:05.432Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "TypeError in calculate_total with invalid item types\nIn calculator.py, calculate_total crashes with TypeError if items list contains non-numeric objects. Please add type validation.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo"
      },
      "session_id": "47051f81e2ab"
    },
    "response": {
      "run_id": "7348cf40c1874057b54c4027b52342e3",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
