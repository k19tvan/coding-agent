# UC-01 / uc01-case-01 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo`. Bắt đầu: `2026-12-16T17:25:30.639Z`; kết thúc: `2026-12-16T17:25:41.424Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_01/testcase_07/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
  "route": "fix",
  "priority": [
    "P0",
    "P1"
  ],
  "affected_files": [
    "calculator.py"
  ],
  "missing_info_empty": true,
  "has_acceptance_criteria": true,
  "max_affected_files": 5,
  "affected_files_exist": true
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue ZeroDivisionError in Calculator.divide when b is zero
Calling divide(10, 0) raises ZeroDivisionError in calculator.py:25. Stacktrace:
Traceback (most recent call last):
  File 'calculator.py', line 25, in divide
    raise ZeroDivisionError('Cannot divide by zero')
ZeroDivisionError: Cannot divide by zero
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:25:31.288Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "ZeroDivisionError in Calculator.divide when b is zero\nCalling divide(10, 0) raises ZeroDivisionError in calculator.py:25. Stacktrace:\nTraceback (most recent call last):\n  File 'calculator.py', line 25, in divide\n    raise ZeroDivisionError('Cannot divide by zero')\nZeroDivisionError: Cannot divide by zero",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-02-sample_repo"
      },
      "session_id": "3b3cf4610df1"
    },
    "response": {
      "run_id": "988c3cd5cff1400d89b12e418286f622",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
