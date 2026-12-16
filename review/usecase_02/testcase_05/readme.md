# UC-02 · flow-parse · lần chạy mới

UTC: 2026-12-16T15:42:41.435Z → 2026-12-16T15:43:03.697Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-qa`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/datasets/uc02_sqlparse.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/ask How does parsestream call FilterStack.run to tokenize and group statements?
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-qa → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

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

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
