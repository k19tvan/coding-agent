# Kết quả mới · uc07-04

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=failed.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
TEST_GENERATION_AGENT
5 steps · 1,291 tokens · $0.0000
Xem trong Session →
2 errors
396ms

Test generation: failed for ledger/settlement.py. TypeError: Type is not msgpack serializable: _RunRuntime

UC-07 Unit Test Generation Report (failed)
Run ID: uc07-b3ad3eea06f0
Target File: ledger/settlement.py
Error Code: unexpected_error
Summary: TypeError: Type is not msgpack serializable: _RunRuntime
04:08 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:08:36.346Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Generate and run pytest unit tests for module ledger/settlement.py.\n{\n  \"target_file\": \"ledger/settlement.py\",\n  \"target_symbols\": null,\n  \"specification\": \"SPEC.md\",\n  \"requirements\": [\n    {\n      \"requirement_id\": \"REQ-REFUND-01\",\n      \"symbol\": \"calculate_refund\",\n      \"description\": \"calculate_refund(100.0, 0.1) == 90.0; deducts fee_rate via amount * (1.0 - fee_rate).\",\n      \"source\": \"SPEC.md\"\n    }\n  ]\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-04"
      },
      "session_id": "a274637a20d6"
    },
    "response": {
      "run_id": "64cd07e27b50448490c25b4be0fa54db",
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
    "case_run_id": "uc07-case-UC07-04-170e8b5f",
    "case_id": "UC07-04",
    "scenario": "seeded_bug",
    "title": "Seeded arithmetic sign bug in calculate_refund caught via SPEC.md & docstring oracle",
    "target_file": "ledger/settlement.py",
    "expected_status": "bug_detected",
    "actual_status": "bug_detected",
    "case_passed": true,
    "generated_test_count": 21,
    "collected": 21,
    "executed": 21,
    "passed": 20,
    "failed": 1,
    "skipped": 0,
    "coverage_before": 14.754098360655737,
    "coverage_after": 100.0,
    "coverage_delta": 85.25,
    "bug_report_count": 1,
    "oracle_fix_verified": true,
    "assertion_findings_count": 0,
    "invariance_verified": true,
    "symbol_groups_count": 2,
    "duration_ms": 32608.11,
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

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc07-04](../../archive/20261216-before-rerun/usecase_07/testcase_uc07-04).
