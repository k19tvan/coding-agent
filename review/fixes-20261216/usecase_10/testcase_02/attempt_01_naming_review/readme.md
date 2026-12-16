# UC-10 · uc10-02 · chạy mới

Thời điểm UTC: 2026-12-16T17:15:19.489Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-50-uc10-02`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc10_safe_refactor.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.
{
  "goal": "Semantically rename _compute_fee to _calculate_settlement_fee across the ledger package without changing comments, string literals, or shadowed locals.",
  "scope_paths": [
    "ledger"
  ],
  "target_symbol": "_compute_fee",
  "new_symbol_name": "_calculate_settlement_fee",
  "allow_api_change": false,
  "strict_api_invariance": true,
  "max_steps": 4
}
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-50-uc10-02 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.

## Kết quả kỳ vọng

```json
{
  "expected_refactor_status": "completed",
  "refactor_outcome": "completed",
  "expected_api_invariant": "preserved",
  "expect_approval_gate": false,
  "expect_rollback": false,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": 0
}
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
