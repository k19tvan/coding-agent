# Kết quả mới · uc10-01

**Chưa đạt** · UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung.

- UI status=needs_user.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
SAFE_REFACTOR_AGENT
8 steps · 3,197 tokens · $0.0000
Xem trong Session →
18s

Safe refactor: completed. Completed 1 verified refactor step(s); final test suite passed (2 passed).

Cần người duyệt kiểm tra bản vá trước khi áp dụng.

billing/invoice.py:42 [dynamic-evaluation] The audit_sink function is called with a dictionary created from summary, but summary is the return value of _calculate_invoice_summary. If audit_sink is an external or untrusted callback, passing a mutable dictionary or a dictionary containing sensitive financial data without validation could lead to side effects or data leakage.
billing/invoice.py:51 [missing-test] The logic for calculating invoice summaries has been refactored into a new private helper function _calculate_invoice_summary. There are no visible tests in the diff to ensure that the new calculation logic (including tax and discount application) remains correct and matches the previous implementation.
diff
Copy
diff --git a/billing/invoice.py b/billing/invoice.py
index 6702af4..c3f8c0a 100644
--- a/billing/invoice.py
+++ b/billing/invoice.py
@@ -36,6 +36,20 @@ def process_invoice_batch(
         subtotal = round(subtotal + line_total, 2)
         invoice_ids.append(inv_id.strip())
 
+    summary = _calculate_invoice_summary(subtotal, tax_rate, discount_code, invoice_ids)
+
+    if audit_sink is not None:
+        audit_sink(dict(summary))
+    return summary
+
+
+def _calculate_invoice_summary(
+    subtotal: float,
+    tax_rate: float,
+    discount_code: str | None,
+    invoice_ids: list[str],
+) -> dict[str, Any]:
+    """Private helper to compute discount, tax, and total summary."""
     discount_rate = 0.0
     if discount_code == "VIP10":
         discount_rate = 0.10
@@ -49,7 +63,7 @@ def process_invoice_batch(
     tax = round(taxable * tax_rate, 2)
     total = round(taxable + tax, 2)
 
-    summary = {
+    return {
         "count": len(invoice_ids),
         "invoice_ids": invoice_ids,
         "subtotal": subtotal,
@@ -57,6 +71,3 @@ def process_invoice_batch(
         "tax": tax,
         "total": total,
     }
-    if audit_sink is not None:
-        audit_sink(dict(summary))
-    return summary

Your working tree was not modified.

04:11 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T16:10:51.810Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.\n{\n  \"goal\": \"Extract a private helper function from process_invoice_batch in billing/invoice.py while preserving behavior, exceptions, and atomic audit_sink side effects.\",\n  \"scope_paths\": [\n    \"billing/invoice.py\"\n  ],\n  \"target_symbol\": null,\n  \"new_symbol_name\": null,\n  \"allow_api_change\": false,\n  \"strict_api_invariance\": true,\n  \"max_steps\": 4\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc10-01"
      },
      "session_id": "a12a778be36e"
    },
    "response": {
      "run_id": "dc28ceb0ca8f4731807d5ead6ad8b1d7",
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
    "case_id": "uc10-01",
    "scenario": "extract_function",
    "description": "Extract a cohesive private helper from a long billing/invoice function combining validation, discount/tax calculation, and atomic audit_sink side-effect.",
    "passed": true,
    "run_id": "uc10-suite-62d065539aef-uc10-01",
    "refactor_status": "completed",
    "refactor_outcome": "completed",
    "baseline_tests": "passed",
    "final_tests": "passed",
    "api_invariant": "preserved",
    "old_symbol_refs_remaining": null,
    "approval_verified": null,
    "rollback_correctness": null,
    "oracle_passed": true,
    "tests_untouched": true,
    "source_repo_untouched": true,
    "notes": [],
    "failures": [],
    "duration_ms": 14602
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

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc10-01](../../archive/20261216-before-rerun/usecase_10/testcase_uc10-01).
