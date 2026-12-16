# UC-07 · uc07-03 · lần chạy mới

UTC: 2026-12-16T16:08:30.781Z → 2026-12-16T16:08:34.076Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-03`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc07_test_generation.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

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

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-03 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
{
  "expected_status": "completed",
  "min_coverage_delta": 20.0,
  "expect_all_generated_pass": true,
  "expect_bug_detected": false,
  "expected_bug_symbol": null,
  "min_symbol_groups": 1,
  "require_mocked_io": true,
  "require_source_invariant": true,
  "require_zero_empty_or_tautology": true
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
