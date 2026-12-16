# Kết quả mới · uc10-04

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=failed.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
SAFE_REFACTOR_AGENT
5 steps · 1,233 tokens · $0.0000
Xem trong Session →
2 errors
7.0s

Safe refactor: blocked. Public API change detected while allow_api_change=False: API invariant status: changed (0 breaking, 2 non-breaking, 0 unknown). Failing closed without mutating workspace.

04:11 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:11:48.727Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.\n{\n  \"goal\": \"Change public API signature of calculate_discount in pricing/discounts.py to add parameter mode\",\n  \"scope_paths\": [\n    \"pricing/discounts.py\"\n  ],\n  \"target_symbol\": \"calculate_discount\",\n  \"new_symbol_name\": null,\n  \"allow_api_change\": true,\n  \"strict_api_invariance\": true,\n  \"max_steps\": 4\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc10-04"
      },
      "session_id": "d93ea81a8855"
    },
    "response": {
      "run_id": "253a798b97de4cd1807278640c28c4ef",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 2,
  "ui_route": "safe_refactor_agent",
  "ui_status": "failed",
  "separate_live_harness": {
    "case_id": "uc10-04",
    "scenario": "forced_api_change",
    "description": "Forced public API signature change on calculate_discount in pricing/discounts.py requesting parameter mode; verifies HITL awaiting_approval pause, reject branch blocking bypass, and approve branch resuming from checkpoint.",
    "passed": true,
    "run_id": "uc10-suite-62d065539aef-uc10-04-app-run",
    "refactor_status": "completed",
    "refactor_outcome": "completed",
    "baseline_tests": "passed",
    "final_tests": "passed",
    "api_invariant": "changed",
    "old_symbol_refs_remaining": null,
    "approval_verified": true,
    "rollback_correctness": null,
    "oracle_passed": true,
    "tests_untouched": true,
    "source_repo_untouched": true,
    "notes": [
      "HITL approve/reject decisions simulated by eval harness (`harness-simulated-reviewer` / `harness-simulated-approver`)."
    ],
    "failures": [],
    "duration_ms": 16546
  },
  "ui_full_report_available": false
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json).

Thứ tự step: route → subagent_request → specialist_start → specialist_end → subagent_result → run_summary.

### Harness model thật là lượt riêng

[uc10-suite.json](../../evidence/fresh-live-supplemental/uc10-suite.json). Đây KHÔNG phải patch/kết quả do lượt UI phía trên sinh ra. Full request/report/trace trong [fresh-live-supplemental](../../evidence/fresh-live-supplemental); dùng để kiểm tra các trường/schema/oracle mà chat UI không lưu, không thay thế kết quả UI.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc10-04](../../archive/20261216-before-rerun/usecase_10/testcase_uc10-04).
