# UC-02 · after-edit · lần chạy mới

UTC: 2026-12-16T15:44:46.261Z → 2026-12-16T15:45:25.177Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-after-edit`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/datasets/uc02_sqlparse.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/ask Where is khoi_refresh_marker and what string does it return?
````

### Tin nhắn nhập 2

````text
/ask Where is khoi_refresh_marker and what string does it return?
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-after-edit → Enter.
2. Nhập câu hỏi trước khi sửa file và bấm Send.
3. Chỉ trong fixture riêng: thêm khoi_refresh_marker trả về "KHOI_REFRESH_SENTINEL" vào sqlparse/__init__.py; hỏi lại cùng câu.
4. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
[
  {
    "path": "sqlparse/__init__.py",
    "start_line": 0,
    "end_line": 0
  }
]
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
