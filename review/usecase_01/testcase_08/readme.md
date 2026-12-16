# UC-01 · uc01-case-02 · lần chạy mới

UTC: 2026-12-16T15:37:43.993Z → 2026-12-16T15:37:54.797Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
/issue Implement power exponentiation function in calculator
Please implement power(base: float, exponent: float) -> float in calculator.py. It should support positive, negative, and zero exponents, and raise ValueError if base == 0 and exponent < 0.
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /workspace/uit/nhom-20/backend/tests/fixtures/sample_repo → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "type": "feature",
  "route": "implement",
  "priority": [
    "P2",
    "P3"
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

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
