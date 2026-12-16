# UC-02 / after-edit — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-03-sqlparse-after-edit`. Bắt đầu: `2026-12-16T16:50:16.084Z`; kết thúc: `2026-12-16T16:51:25.117Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_02/testcase_12/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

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
    "start_line": 0,
    "end_line": 0
  }
]
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
/ask Where is khoi_refresh_marker and what string does it return?
````


### Lần 2

````text
/ask Where is khoi_refresh_marker and what string does it return?
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-03-sqlparse-after-edit → Enter.
2. Nhập câu hỏi trước khi sửa file và bấm Send.
3. Chỉ trong fixture riêng: thêm khoi_refresh_marker trả về "KHOI_REFRESH_SENTINEL" vào sqlparse/__init__.py; hỏi lại cùng câu.
4. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T16:50:16.591Z",
    "label": "before-edit",
    "request": {
      "kind": "rag",
      "body": {
        "query": "Where is khoi_refresh_marker and what string does it return?",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-03-sqlparse-after-edit",
        "session_id": "cd63c878ef69"
      },
      "session_id": "cd63c878ef69"
    },
    "response": {
      "run_id": "87bb92c215bf4c2aa5121656b02cdde7",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T16:51:20.993Z",
    "label": "chat",
    "request": {
      "kind": "rag",
      "body": {
        "query": "Where is khoi_refresh_marker and what string does it return?",
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-03-sqlparse-after-edit",
        "session_id": "cd63c878ef69"
      },
      "session_id": "cd63c878ef69"
    },
    "response": {
      "run_id": "75cfb480709048048c9081fffce1d762",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
