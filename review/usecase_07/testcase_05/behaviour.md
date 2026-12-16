# Kết quả mới · uc07-05

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=failed.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
TEST_GENERATION_AGENT
5 steps · 1,013 tokens · $0.0000
Xem trong Session →
2 errors
383ms

Test generation: failed for inventory/warehouse_engine.py. TypeError: Type is not msgpack serializable: _RunRuntime

UC-07 Unit Test Generation Report (failed)
Run ID: uc07-a8394ae5913f
Target File: inventory/warehouse_engine.py
Error Code: unexpected_error
Summary: TypeError: Type is not msgpack serializable: _RunRuntime
04:08 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:08:41.236Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Generate and run pytest unit tests for module inventory/warehouse_engine.py.\n{\n  \"target_file\": \"inventory/warehouse_engine.py\",\n  \"target_symbols\": null,\n  \"specification\": null,\n  \"requirements\": []\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc07-05"
      },
      "session_id": "085c3fcdf134"
    },
    "response": {
      "run_id": "8ac9d0a9f405441295cb72bee34b869d",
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
    "case_run_id": "uc07-case-UC07-05-3d1675ba",
    "case_id": "UC07-05",
    "scenario": "large_module",
    "title": "Large warehouse engine module split across >= 2 symbol groups",
    "target_file": "inventory/warehouse_engine.py",
    "expected_status": "completed",
    "actual_status": "completed",
    "case_passed": true,
    "generated_test_count": 52,
    "collected": 52,
    "executed": 52,
    "passed": 52,
    "failed": 0,
    "skipped": 0,
    "coverage_before": 14.367816091954023,
    "coverage_after": 100.0,
    "coverage_delta": 85.63,
    "bug_report_count": 0,
    "oracle_fix_verified": "",
    "assertion_findings_count": 0,
    "invariance_verified": true,
    "symbol_groups_count": 3,
    "duration_ms": 55254.14,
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

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc07-05](../../archive/20261216-before-rerun/usecase_07/testcase_uc07-05).
