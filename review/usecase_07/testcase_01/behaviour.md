# Kết quả mới · uc07-01

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=failed.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
TEST_GENERATION_AGENT
5 steps · 1,006 tokens · $0.0000
Xem trong Session →
2 errors
444ms

Test generation: failed for pricing/discounts.py. TypeError: Type is not msgpack serializable: _RunRuntime

UC-07 Unit Test Generation Report (failed)
Run ID: uc07-969fcf6e74f8
Target File: pricing/discounts.py
Error Code: unexpected_error
Summary: TypeError: Type is not msgpack serializable: _RunRuntime
04:08 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:08:21.886Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Generate and run pytest unit tests for module pricing/discounts.py.\n{\n  \"target_file\": \"pricing/discounts.py\",\n  \"target_symbols\": null,\n  \"specification\": null,\n  \"requirements\": []\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-01"
      },
      "session_id": "599c8f161026"
    },
    "response": {
      "run_id": "4b0e44c4106a4c639b90d43d3a453876",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 2,
  "ui_route": "test_generation_agent",
  "ui_status": "failed",
  "separate_live_harness": {
    "suite_run_id": "uc07-suite-899db77ec4",
    "case_run_id": "uc07-case-UC07-01-fd28a558",
    "case_id": "UC07-01",
    "scenario": "pure_functions",
    "title": "Pricing discounts, bulk surcharges, coupons, and tax calculation",
    "target_file": "pricing/discounts.py",
    "expected_status": "completed",
    "actual_status": "completed",
    "case_passed": true,
    "generated_test_count": 20,
    "collected": 20,
    "executed": 20,
    "passed": 20,
    "failed": 0,
    "skipped": 0,
    "coverage_before": 13.461538461538462,
    "coverage_after": 100.0,
    "coverage_delta": 86.54,
    "bug_report_count": 0,
    "oracle_fix_verified": "",
    "assertion_findings_count": 0,
    "invariance_verified": true,
    "symbol_groups_count": 1,
    "duration_ms": 20468.92,
    "failures": [],
    "passed_eval": true
  },
  "ui_full_report_available": false
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json).

Thứ tự step: route → subagent_request → specialist_start → specialist_end → subagent_result → run_summary.

### Harness model thật là lượt riêng

[uc07-suite.json](../../evidence/fresh-live-supplemental/uc07-suite.json). Đây KHÔNG phải patch/kết quả do lượt UI phía trên sinh ra. Full request/report/trace trong [fresh-live-supplemental](../../evidence/fresh-live-supplemental); dùng để kiểm tra các trường/schema/oracle mà chat UI không lưu, không thay thế kết quả UI.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc07-01](../../archive/20261216-before-rerun/usecase_07/testcase_uc07-01).
