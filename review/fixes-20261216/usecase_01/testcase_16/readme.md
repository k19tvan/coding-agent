# UC-01 / uc01-case-10 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo`. Bắt đầu: `2026-12-16T17:27:17.100Z`; kết thúc: `2026-12-16T17:27:25.672Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_01/testcase_16/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
  "status": "failed",
  "max_attempts": 3
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue Add batch matrix multiplication support to calculator
Implement batch matrix multiplication function in calculator.py for 2D lists of floats.
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:27:17.800Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Add batch matrix multiplication support to calculator\nImplement batch matrix multiplication function in calculator.py for 2D lists of floats.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo"
      },
      "session_id": "1ee562ecf9e8"
    },
    "response": {
      "run_id": "69d9a5818420406b9beb95920dbaa43e",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
