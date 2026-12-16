# UC-07 · uc07-04 · lần chạy mới

UTC: 2026-12-16T16:08:35.612Z → 2026-12-16T16:08:39.004Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-04`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc07_test_generation.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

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

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-04 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "expected_status": "bug_detected",
  "min_coverage_delta": 20.0,
  "expect_all_generated_pass": false,
  "expect_bug_detected": true,
  "expected_bug_symbol": "calculate_refund",
  "min_symbol_groups": 1,
  "require_mocked_io": false,
  "require_source_invariant": true,
  "require_zero_empty_or_tautology": true
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
