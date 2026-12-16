# UC-07 · uc07-03 · chạy mới

Thời điểm UTC: 2026-12-16T16:55:10.345Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-41-uc07-03`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc07_test_generation.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
Generate and run pytest unit tests for module integrations/weather_client.py.
{
  "target_file": "integrations/weather_client.py",
  "target_symbols": null,
  "specification": null,
  "requirements": []
}
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-41-uc07-03 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.

## Kết quả kỳ vọng

```json
{
  "expected_status": "completed",
  "min_coverage_delta": 20,
  "expect_all_generated_pass": true,
  "expect_bug_detected": false,
  "expected_bug_symbol": null,
  "min_symbol_groups": 1,
  "require_mocked_io": true,
  "require_source_invariant": true,
  "require_zero_empty_or_tautology": true
}
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
