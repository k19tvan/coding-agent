# UC-01 / uc01-case-04 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo`. Bắt đầu: `2026-12-16T17:26:07.753Z`; kết thúc: `2026-12-16T17:26:18.609Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_01/testcase_10/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
  "type": "bug",
  "route": "ask_user",
  "missing_info_empty": false,
  "clarification_questions_required": true,
  "has_acceptance_criteria": true
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue Calculation failed with error in production
A calculation function threw an error on my server, but I don't remember which function was called or which input data was passed.
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:26:08.490Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Calculation failed with error in production\nA calculation function threw an error on my server, but I don't remember which function was called or which input data was passed.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo"
      },
      "session_id": "d80c6d1cd979"
    },
    "response": {
      "run_id": "2aba83a2b0784f309caeb60978d694c8",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
