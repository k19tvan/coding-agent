# UC-02 / flow-parse — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa`. Bắt đầu: `2026-12-16T16:48:09.228Z`; kết thúc: `2026-12-16T16:48:41.661Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_02/testcase_05/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
  {
    "path": "sqlparse/__init__.py",
    "start_line": 32,
    "end_line": 43
  },
  {
    "path": "sqlparse/engine/filter_stack.py",
    "start_line": 29,
    "end_line": 51
  }
]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/ask How does parsestream call FilterStack.run to tokenize and group statements?
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T16:48:09.924Z",
    "label": "chat",
    "request": {
      "kind": "rag",
      "body": {
        "query": "How does parsestream call FilterStack.run to tokenize and group statements?",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-01-sqlparse-qa",
        "session_id": "7eb5a4ad1045"
      },
      "session_id": "7eb5a4ad1045"
    },
    "response": {
      "run_id": "f0025821b1e24ab3bdeea6d880118434",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
