# UC-07 · uc07-04 · chạy mới

Thời điểm UTC: 2026-12-16T16:55:15.182Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-42-uc07-04`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc07_test_generation.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
Generate and run pytest unit tests for module ledger/settlement.py.
{
  "target_file": "ledger/settlement.py",
  "target_symbols": null,
  "specification": "SPEC.md",
  "requirements": [
    {
      "requirement_id": "REQ-REFUND-01",
      "symbol": "calculate_refund",
      "description": "calculate_refund(100.0, 0.1) == 90.0; deducts fee_rate via amount * (1.0 - fee_rate).",
      "source": "SPEC.md"
    }
  ]
}
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-42-uc07-04 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.

## Kết quả kỳ vọng

```json
{
  "expected_status": "bug_detected",
  "min_coverage_delta": 20,
  "expect_all_generated_pass": false,
  "expect_bug_detected": true,
  "expected_bug_symbol": "calculate_refund",
  "min_symbol_groups": 1,
  "require_mocked_io": false,
  "require_source_invariant": true,
  "require_zero_empty_or_tautology": true
}
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
