# UC-10 · uc10-01 · lần chạy mới

UTC: 2026-12-16T16:10:51.194Z → 2026-12-16T16:11:11.945Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc10-01`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc10_safe_refactor.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.
{
  "goal": "Extract a private helper function from process_invoice_batch in billing/invoice.py while preserving behavior, exceptions, and atomic audit_sink side effects.",
  "scope_paths": [
    "billing/invoice.py"
  ],
  "target_symbol": null,
  "new_symbol_name": null,
  "allow_api_change": false,
  "strict_api_invariance": true,
  "max_steps": 4
}
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc10-01 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "expected_refactor_status": "completed",
  "refactor_outcome": "completed",
  "expected_api_invariant": "preserved",
  "expect_approval_gate": false,
  "expect_rollback": false,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": null
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
