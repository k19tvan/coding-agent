# Kết quả mới · uc10-05

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=needs_user.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
SAFE_REFACTOR_AGENT
8 steps · 3,166 tokens · $0.0000
Xem trong Session →
16s

Safe refactor: completed. Completed 2 verified refactor step(s); final test suite passed (2 passed).

Cần người duyệt kiểm tra bản vá trước khi áp dụng.

calc/step_one.py:4 [missing-test] New behavior has no corresponding test change in this diff.
calc/step_two.py:4 [missing-test] New behavior has no corresponding test change in this diff.
calc/step_one.py:4 [function-naming] The helper function _validate_non_empty_list is duplicated in calc/step_one.py and calc/step_two.py.
calc/step_two.py:4 [function-naming] The helper function _validate_non_empty_list is duplicated in calc/step_one.py and calc/step_two.py.
diff
Copy
diff --git a/calc/step_one.py b/calc/step_one.py
index 54b71c3..718be94 100644
--- a/calc/step_one.py
+++ b/calc/step_one.py
@@ -1,10 +1,15 @@
 """Step one calculation module."""
 
 
-def summarize_batch(values: list[int]) -> int:
-    """Validate positive integers and return weighted sum."""
+def _validate_non_empty_list(values: list[int]) -> None:
+    """Private helper to validate that values is a non-empty list."""
     if not isinstance(values, list) or not values:
         raise ValueError("values must be non-empty")
+
+
+def summarize_batch(values: list[int]) -> int:
+    """Validate positive integers and return weighted sum."""
+    _validate_non_empty_list(values)
     total = 0
     for item in values:
         if item < 0:
diff --git a/calc/step_two.py b/calc/step_two.py
index 031a168..df82aa6 100644
--- a/calc/step_two.py
+++ b/calc/step_two.py
@@ -1,10 +1,15 @@
 """Step two calculation module."""
 
 
-def apply_offset(values: list[int], offset: int = 1) -> int:
-    """Sum values after adding offset to each entry."""
+def _validate_non_empty_list(values: list[int]) -> None:
+    """Private helper to validate that values is a non-empty list."""
     if not isinstance(values, list) or not values:
         raise ValueError("values must be non-empty")
+
+
+def apply_offset(values: list[int], offset: int = 1) -> int:
+    """Sum values after adding offset to each entry."""
+    _validate_non_empty_list(values)
     total = 0
     for item in values:
         total += item + offset

Your working tree was not modified.

04:12 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:11:58.692Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.\n{\n  \"goal\": \"Multi-step refactor of calc/step_one.py and calc/step_two.py to extract private helpers.\",\n  \"scope_paths\": [\n    \"calc\"\n  ],\n  \"target_symbol\": null,\n  \"new_symbol_name\": null,\n  \"allow_api_change\": false,\n  \"strict_api_invariance\": true,\n  \"max_steps\": 4\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc10-05"
      },
      "session_id": "98c55885ae91"
    },
    "response": {
      "run_id": "a1a71277fe10453ca37581717d5c4107",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 3,
  "ui_route": "safe_refactor_agent",
  "ui_status": "needs_user",
  "separate_live_harness": {
    "case_id": "uc10-05",
    "scenario": "step_breaking_tests",
    "description": "Two-step refactor with pre-existing untracked user_notes.txt where Step 1 extracts a valid helper and Step 2 (fault-injected for rollback testing) breaks tests and creates calc/_broken_scratch.py; verifies atomic rollback to Step 1.",
    "passed": true,
    "run_id": "uc10-suite-62d065539aef-uc10-05",
    "refactor_status": "reverted",
    "refactor_outcome": "reverted",
    "baseline_tests": "passed",
    "final_tests": "not_applicable",
    "api_invariant": "preserved",
    "old_symbol_refs_remaining": null,
    "approval_verified": null,
    "rollback_correctness": true,
    "oracle_passed": null,
    "tests_untouched": true,
    "source_repo_untouched": true,
    "notes": [
      "Step 2 uses a harness fault-injected step_proposer (breaking calc/step_two.py + adding calc/_broken_scratch.py) to verify atomic rollback; eval PASS reflects verified rollback mechanism while refactor_outcome='reverted'."
    ],
    "failures": [],
    "duration_ms": 7738
  },
  "ui_full_report_available": false
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json).

Thứ tự step: route → subagent_request → specialist_start → review_request → review_report → delivery_review → specialist_end → subagent_result → run_summary.

### Harness model thật là lượt riêng

[uc10-suite.json](../../evidence/fresh-live-supplemental/uc10-suite.json). Đây KHÔNG phải patch/kết quả do lượt UI phía trên sinh ra. Full request/report/trace trong [fresh-live-supplemental](../../evidence/fresh-live-supplemental); dùng để kiểm tra các trường/schema/oracle mà chat UI không lưu, không thay thế kết quả UI.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc10-05](../../archive/20261216-before-rerun/usecase_10/testcase_uc10-05).
