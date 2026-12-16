# UC-01 / sqlparse-stack-trace — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa`. Bắt đầu: `2026-12-16T17:24:15.264Z`; kết thúc: `2026-12-16T17:24:26.133Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_01/testcase_01/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
  "route": "fix"
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/issue Crash while grouping SQL tokens
Parsing a nested SELECT crashes. Traceback (most recent call last): File sqlparse/engine/grouping.py, in group: IndexError: list index out of range. Reproduce with sqlparse.parse('SELECT (1)'). Investigate grouping.py and preserve existing behavior.
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:24:15.962Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Crash while grouping SQL tokens\nParsing a nested SELECT crashes. Traceback (most recent call last): File sqlparse/engine/grouping.py, in group: IndexError: list index out of range. Reproduce with sqlparse.parse('SELECT (1)'). Investigate grouping.py and preserve existing behavior.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa"
      },
      "session_id": "ef81119adfbe"
    },
    "response": {
      "run_id": "14f585d4c8fd4c868ad7859bd3bb598f",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
