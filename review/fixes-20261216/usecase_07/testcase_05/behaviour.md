# UC-07 / uc07-05 — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `fbed6e90eed14dc3b0f86a1e0d26955d`. Run chuyên trách: `uc07-939880c904f7`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
TEST_GENERATION_AGENT
10 steps · 12,209 tokens · $0.0000
Xem trong Session →
2m 12s

Test generation: completed for inventory/warehouse_engine.py. Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).

UC-07 Unit Test Generation Report (completed)
Run ID: uc07-939880c904f7
Target File: inventory/warehouse_engine.py
Import Module: inventory.warehouse_engine
Generated Test File: tests/test_warehouse_engine_generated.py
Summary: Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).
Coverage
Before: 14.37% (25/174 statements, mode=pytest_cov_json)
After: 99.43% (173/174 statements, mode=pytest_cov_json)
Delta: +85.06 pp (required >= 20.00 pp, attainable=True, met=True)
Test Execution
Baseline Tests: status=passed (collected=1, passed=1, failed=0, errors=0, skipped=0)
Generated Tests Run: status=passed (collected=19, passed=19, failed=0, errors=0, skipped=0)
Full Suite Run: status=passed (collected=20, passed=20, failed=0, errors=0, skipped=0)
Static Assertion Quality Check
Passed: True (19/19 valid tests)
Repair History (2 attempt(s))
Attempt 1 (assertion_quality): target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited. -> Regenerate tests satisfying static AST assertion quality rules.
Attempt 2 (test_failure): The test assertion assert forecast_next_restock(14, 2.0, 14) == 6 is based on an incorrect calculation in the test's own comment. The test uses current_qty=14, daily_usage=2.0, and target_days=14. The required amount is 2.0 * 14 = 28. The shortfall is 28 - 14 = 14. The test incorrectly assumes the input 14 was the result of a previous calculation (10 * 2.0) rather than using the actu -> Repair failing test setup or assertions.
Workspace Invariance Proof
Verified: True (preexisting files checked=5)
Run-Created Test File: tests/test_warehouse_engine_generated.py

Generated test file: tests/test_warehouse_engine_generated.py

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

diff
Copy
--- /dev/null
+++ b/tests/test_warehouse_engine_generated.py
@@ -0,0 +1,249 @@
+import pytest
+from inventory.warehouse_engine import (
+    normalize_sku, 
+    compute_reorder_point, 
+    estimate_holding_cost, 
+    classify_stock_status, 
+    allocate_stock, 
+    calculate_turnover_ratio, 
+    audit_bin_capacity, 
+    forecast_next_restock, 
+    InventoryItem, 
+    WarehouseLedger
+)
+
+# --- Functional Tests ---
+
+def test_normalize_sku():
+    assert normalize_sku('  sku-123  ') == 'SKU-123'
+    assert normalize_sku('abc-def') == 'ABC-DEF'
+    assert normalize_sku('   ') == ''
+
+def test_compute_reorder_point_valid():
+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.
+    assert compute_reorder_point(10.5, 2, 5) == 26
+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.
+    assert compute_reorder_point(10.6, 2, 5) == 27
+    # default safety 5: 5.0 * 3 = 15. Total 20.
+    assert compute_reorder_point(5.0, 3) == 20
+
+def test_compute_reorder_point_errors():
+    with pytest.raises(ValueError, match="daily_demand must be non-negative") as exc_info:
+        compute_reorder_point(-1.0, 5)
+    assert exc_info.type is ValueError
+    
+    with pytest.raises(ValueError, match="lead_days must be non-negative") as exc_info:
+        compute_reorder_point(10.0, -1)
+    assert exc_info.type is ValueError
+    
+    with pytest.raises(ValueError, match="safety_stock must be non-negative") as exc_info:
+        compute_reorder_point(10.0, 5, -1)
+    assert exc_info.type is ValueError
+
+def test_estimate_holding_cost_valid():
+    # 100 * 10.0 * 0.05 = 50.0
+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0
+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0
+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0
+
+def test_estimate_holding_cost_errors():
+    with pytest.raises(ValueError, match="quantity must be non-negative") as exc_info:
+        estimate_holding_cost(-1, 10.0)
+    assert exc_info.type is ValueError
+    
+    with pytest.raises(ValueError, match="unit_cost must be non-negative") as exc_info:
+        estimate_holding_cost(10, -1.0)
+    assert exc_info.type is ValueError
+    
+    with pytest.raises(ValueError, match="rate must be between 0.0 and 1.0") as exc_info:
+        estimate_holding_cost(10, 10.0, 1.5)
+    assert exc_info.type is ValueError
+
+def test_classify_stock_status_valid():
+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'
+    assert classify_stock_status(3, 5, 100) == 'low'
+    assert classify_stock_status(50, 5, 100) == 'healthy'
+    assert classify_stock_status(150, 5, 100) == 'overstock'
+
+def test_classify_stock_status_errors():
+    with pytest.raises(ValueError, match="quantity must be non-negative") as exc_info:
+        classify_stock_status(-1, 5, 100)
+    assert exc_info.type is ValueError
+    
+    with pytest.raises(ValueError, match="reorder_point must be non-negative") as exc_info:
+        classify
... (diff truncated)

Your working tree was not modified; apply the generated tests yourself if they look right.

Báo cáo đầy đủ (JSON)
{
  "status": "completed",
  "error_code": null,
  "message": "Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).",
  "run_id": "uc07-939880c904f7",
  "target_file": "inventory/warehouse_engine.py",
  "import_module": "inventory.warehouse_engine",
  "generated_test_path": "tests/test_warehouse_engine_generated.py",
  "generated_test_source": "import pytest\nfrom inventory.warehouse_engine import (\n    normalize_sku, \n    compute_reorder_point, \n    estimate_holding_cost, \n    classify_stock_status, \n    allocate_stock, \n    calculate_turnover_ratio, \n    audit_bin_capacity, \n    forecast_next_restock, \n    InventoryItem, \n    WarehouseLedger\n)\n\n# --- Functional Tests ---\n\ndef test_normalize_sku():\n    assert normalize_sku('  sku-123  ') == 'SKU-123'\n    assert normalize_sku('abc-def') == 'ABC-DEF'\n    assert normalize_sku('   ') == ''\n\ndef test_compute_reorder_point_valid():\n    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n    assert compute_reorder_point(10.5, 2, 5) == 26\n    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n    assert compute_reorder_point(10.6, 2, 5) == 27\n    # default safety 5: 5.0 * 3 = 15. Total 20.\n    assert compute_reorder_point(5.0, 3) == 20\n\ndef test_compute_reorder_point_errors():\n    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n        compute_reorder_point(-1.0, 5)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n        compute_reorder_point(10.0, -1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n        compute_reorder_point(10.0, 5, -1)\n    assert exc_info.type is ValueError\n\ndef test_estimate_holding_cost_valid():\n    # 100 * 10.0 * 0.05 = 50.0\n    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n\ndef test_estimate_holding_cost_errors():\n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        estimate_holding_cost(-1, 10.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n        estimate_holding_cost(10, -1.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n        estimate_holding_cost(10, 10.0, 1.5)\n    assert exc_info.type is ValueError\n\ndef test_classify_stock_status_valid():\n    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n    assert classify_stock_status(3, 5, 100) == 'low'\n    assert classify_stock_status(50, 5, 100) == 'healthy'\n    assert classify_stock_status(150, 5, 100) == 'overstock'\n\ndef test_classify_stock_status_errors():\n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        classify_stock_status(-1, 5, 100)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n        classify_stock_status(10, -1, 100)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n        classify_stock_status(10, 5, 0)\n    assert exc_info.type is ValueError\n\ndef test_allocate_stock_valid():\n    # Full allocation\n    assert allocate_stock(100, 40) == (40, 60)\n    # Partial allowed\n    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n    # Partial disallowed\n    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n\ndef test_allocate_stock_errors():\n    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n        allocate_stock(-1, 10)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n        allocate_stock(10, 0)\n    assert exc_info.type is ValueError\n\ndef test_calculate_turnover_ratio_valid():\n    assert calculate_turnover_ratio(100, 20.5) == 4.88\n\ndef test_calculate_turnover_ratio_errors():\n    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n        calculate_turnover_ratio(-1, 10.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n        calculate_turnover_ratio(10, 0.0)\n    assert exc_info.type is ValueError\n\ndef test_audit_bin_capacity_valid():\n    counts = [10, 60, 0, 20]\n    result = audit_bin_capacity(counts, 50)\n    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n\ndef test_audit_bin_capacity_errors():\n    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n        audit_bin_capacity([10], 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n        audit_bin_capacity([-5], 50)\n    assert exc_info.type is ValueError\n\ndef test_forecast_next_restock_valid():\n    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n    assert forecast_next_restock(14, 2.0, 14) == 14\n    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n    assert forecast_next_restock(50, 2.0, 14) == 0\n    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n    assert forecast_next_restock(0, 0.5, 2) == 1\n\ndef test_forecast_next_restock_errors():\n    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n        forecast_next_restock(-1, 1.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n        forecast_next_restock(10, -0.5)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n        forecast_next_restock(10, 1.0, 0)\n    assert exc_info.type is ValueError\n\n# --- Class Tests ---\n\ndef test_inventory_item_lifecycle():\n    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n    assert item.sku == 'ABC-123'\n    assert item.quantity == 20\n    assert item.reorder_point == 10\n    assert item.unit_cost == 5.0\n    \n    assert item.needs_reorder() is False\n    item.adjust_quantity(-11) # 20 - 11 = 9\n    assert item.quantity == 9\n    assert item.needs_reorder() is True\n    \n    assert item.total_value() == 45.0\n    assert item.status_summary() == 'ABC-123:9:REORDER'\n\ndef test_inventory_item_errors():\n    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n        InventoryItem(sku=' ')\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        InventoryItem(quantity=-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n        InventoryItem(reorder_point=-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n        InventoryItem(unit_cost=-1.0)\n    assert exc_info.type is ValueError\n    \n    item = InventoryItem(quantity=5)\n    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n        item.adjust_quantity(-10)\n    assert exc_info.type is ValueError\n\ndef test_warehouse_ledger_lifecycle():\n    ledger = WarehouseLedger('WH-TEST')\n    assert ledger.warehouse_id == 'WH-TEST'\n    \n    ledger.register_stock('sku-a', 10)\n    assert ledger.get_stock('sku-a') == 10\n    ledger.register_stock('SKU-A', 5) \n    assert ledger.get_stock('sku-a') == 15\n    \n    assert ledger.total_units() == 15\n    \n    ledger.deduct_stock('sku-a', 5)\n    assert ledger.get_stock('sku-a') == 10\n    \n    assert ledger.deduct_stock('sku-a', 100) == 0\n    assert ledger.get_stock('sku-a') == 10\n    \n    ledger.register_stock('B', 2)\n    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n    # So only 'B' should be in low_stock_skus(5).\n    assert ledger.low_stock_skus(5) == ['B']\n    \n    summary = ledger.summarize_ledger()\n    assert summary['sku_count'] == 2\n    assert summary['total_units'] == 12\n    assert summary['low_stock_count'] == 1\n    assert summary['healthy_sku_count'] == 1\n\n    success = ledger.transfer_stock('SKU-A', 'B', 5)\n    assert success is True\n    assert ledger.get_stock('SKU-A') == 5\n    assert ledger.get_stock('B') == 7\n    \n    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n\ndef test_warehouse_ledger_errors():\n    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n        WarehouseLedger(' ')\n    assert exc_info.type is ValueError\n    \n    ledger = WarehouseLedger()\n    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n        ledger.register_stock('A', -1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n        ledger.register_stock(' ', 10)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n        ledger.deduct_stock('A', 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n        ledger.low_stock_skus(-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n        ledger.transfer_stock('A', 'B', 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n        ledger.transfer_stock('', 'B', 1)\n    assert exc_info.type is ValueError\n",
  "generated_test_diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify_stock_status(10, -1, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n+        classify_stock_status(10, 5, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n+        allocate_stock(-1, 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n+        allocate_stock(10, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert exc_info.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n+        audit_bin_capacity([10], 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n+        audit_bin_capacity([-5], 50)\n+    assert exc_info.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n+    assert forecast_next_restock(14, 2.0, 14) == 14\n+    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n+        forecast_next_restock(-1, 1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n+        forecast_next_restock(10, -0.5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert exc_info.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    assert item.total_value() == 45.0\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        InventoryItem(sku=' ')\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        InventoryItem(quantity=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        InventoryItem(reorder_point=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        InventoryItem(unit_cost=-1.0)\n+    assert exc_info.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n+        item.adjust_quantity(-10)\n+    assert exc_info.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) \n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    assert ledger.total_units() == 15\n+    \n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    ledger.register_stock('B', 2)\n+    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n+    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n+    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n+    # So only 'B' should be in low_stock_skus(5).\n+    assert ledger.low_stock_skus(5) == ['B']\n+    \n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 12\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 5\n+    assert ledger.get_stock('B') == 7\n+    \n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n+        WarehouseLedger(' ')\n+    assert exc_info.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n+        ledger.register_stock('A', -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        ledger.register_stock(' ', 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.deduct_stock('A', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n+        ledger.low_stock_skus(-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert exc_info.type is ValueError\n",
  "ast_analysis": {
    "target_file": "inventory/warehouse_engine.py",
    "import_module": "inventory.warehouse_engine",
    "cov_target": "inventory.warehouse_engine",
    "pythonpath_entries": [
      "."
    ],
    "generated_test_path": "tests/test_warehouse_engine_generated.py",
    "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
    "total_lines": 247,
    "statement_lines": 174,
    "exports": [],
    "public_functions": [
      {
        "name": "normalize_sku",
        "qualname": "normalize_sku",
        "lineno": 6,
        "end_lineno": 8,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "sku",
            "kind": "positional_or_keyword",
            "annotation": "str",
            "has_default": false,
            "default_repr": null
          }
        ],
        "return_annotation": "str",
        "docstring": "Normalize a stock keeping unit code to uppercase without outer whitespace.",
        "branches_count": 0,
        "raised_exceptions": [],
        "io_dependencies": [],
        "complexity_score": 1
      },
      {
        "name": "compute_reorder_point",
        "qualname": "compute_reorder_point",
        "lineno": 11,
        "end_lineno": 22,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "daily_demand",
            "kind": "positional_or_keyword",
            "annotation": "float",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "lead_days",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "safety_stock",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": true,
            "default_repr": "5"
          }
        ],
        "return_annotation": "int",
        "docstring": "Compute integer reorder threshold from daily demand, lead time, and safety stock.",
        "branches_count": 4,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 5
      },
      {
        "name": "estimate_holding_cost",
        "qualname": "estimate_holding_cost",
        "lineno": 25,
        "end_lineno": 38,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "quantity",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "unit_cost",
            "kind": "positional_or_keyword",
            "annotation": "float",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "rate",
            "kind": "positional_or_keyword",
            "annotation": "float",
            "has_default": true,
            "default_repr": "0.05"
          }
        ],
        "return_annotation": "float",
        "docstring": "Estimate periodic inventory holding cost for a given quantity and unit cost.",
        "branches_count": 5,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 6
      },
      {
        "name": "classify_stock_status",
        "qualname": "classify_stock_status",
        "lineno": 41,
        "end_lineno": 55,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "quantity",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "reorder_point",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "max_capacity",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          }
        ],
        "return_annotation": "str",
        "docstring": "Classify current inventory level as out_of_stock, low, healthy, or overstock.",
        "branches_count": 6,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 7
      },
      {
        "name": "allocate_stock",
        "qualname": "allocate_stock",
        "lineno": 58,
        "end_lineno": 68,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "available",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "requested",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "allow_partial",
            "kind": "positional_or_keyword",
            "annotation": "bool",
            "has_default": true,
            "default_repr": "True"
          }
        ],
        "return_annotation": "tuple[int, int]",
        "docstring": "Allocate requested units from available stock, returning (allocated, remaining).",
        "branches_count": 4,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 5
      },
      {
        "name": "calculate_turnover_ratio",
        "qualname": "calculate_turnover_ratio",
        "lineno": 71,
        "end_lineno": 77,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "units_sold",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "avg_inventory",
            "kind": "positional_or_keyword",
            "annotation": "float",
            "has_default": false,
            "default_repr": null
          }
        ],
        "return_annotation": "float",
        "docstring": "Calculate inventory turnover ratio for a sales period.",
        "branches_count": 2,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 3
      },
      {
        "name": "audit_bin_capacity",
        "qualname": "audit_bin_capacity",
        "lineno": 80,
        "end_lineno": 100,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "counts",
            "kind": "positional_or_keyword",
            "annotation": "list[int]",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "max_per_bin",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": true,
            "default_repr": "50"
          }
        ],
        "return_annotation": "dict[str, int]",
        "docstring": "Audit bin counts and report total units, overloaded bins, and empty bins.",
        "branches_count": 5,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 6
      },
      {
        "name": "forecast_next_restock",
        "qualname": "forecast_next_restock",
        "lineno": 103,
        "end_lineno": 117,
        "is_async": false,
        "is_method": false,
        "class_name": null,
        "decorators": [],
        "parameters": [
          {
            "name": "current_qty",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "daily_usage",
            "kind": "positional_or_keyword",
            "annotation": "float",
            "has_default": false,
            "default_repr": null
          },
          {
            "name": "target_days",
            "kind": "positional_or_keyword",
            "annotation": "int",
            "has_default": true,
            "default_repr": "14"
          }
        ],
        "return_annotation": "int",
        "docstring": "Compute recommended restock order quantity to cover `target_days` of demand.",
        "branches_count": 5,
        "raised_exceptions": [
          "ValueError"
        ],
        "io_dependencies": [],
        "complexity_score": 6
      }
    ],
    "public_classes": [
      {
        "name": "InventoryItem",
        "lineno": 120,
        "end_lineno": 163,
        "bases": [],
        "docstring": "Mutable inventory record tracking stock level, reorder point, and unit valuation.",
        "methods": [
          {
            "name": "__init__",
            "qualname": "InventoryItem.__init__",
            "lineno": 123,
            "end_lineno": 142,
            "is_async": false,
            "is_method": true,
            "class_name": "InventoryItem",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-001'"
              },
              {
                "name": "quantity",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "10"
              },
              {
                "name": "reorder_point",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "5"
              },
              {
                "name": "unit_cost",
                "kind": "positional_or_keyword",
                "annotation": "float",
                "has_default": true,
                "default_repr": "10.0"
              }
            ],
            "return_annotation": "None",
            "docstring": null,
            "branches_count": 4,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 5
          },
          {
            "name": "needs_reorder",
            "qualname": "InventoryItem.needs_reorder",
            "lineno": 144,
            "end_lineno": 146,
            "is_async": false,
            "is_method": true,
            "class_name": "InventoryItem",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "bool",
            "docstring": "Return True when current quantity is at or below reorder_point.",
            "branches_count": 0,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 1
          },
          {
            "name": "total_value",
            "qualname": "InventoryItem.total_value",
            "lineno": 148,
            "end_lineno": 150,
            "is_async": false,
            "is_method": true,
            "class_name": "InventoryItem",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "float",
            "docstring": "Return total valuation of stock held for this SKU.",
            "branches_count": 0,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 1
          },
          {
            "name": "adjust_quantity",
            "qualname": "InventoryItem.adjust_quantity",
            "lineno": 152,
            "end_lineno": 158,
            "is_async": false,
            "is_method": true,
            "class_name": "InventoryItem",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "delta",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "int",
            "docstring": "Adjust on-hand quantity by signed delta while preventing negative stock.",
            "branches_count": 1,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 2
          },
          {
            "name": "status_summary",
            "qualname": "InventoryItem.status_summary",
            "lineno": 160,
            "end_lineno": 163,
            "is_async": false,
            "is_method": true,
            "class_name": "InventoryItem",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "str",
            "docstring": "Return human-readable SKU stock status line.",
            "branches_count": 1,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 2
          }
        ]
      },
      {
        "name": "WarehouseLedger",
        "lineno": 166,
        "end_lineno": 247,
        "bases": [],
        "docstring": "Ledger aggregating multiple SKU stock balances in a warehouse.",
        "methods": [
          {
            "name": "__init__",
            "qualname": "WarehouseLedger.__init__",
            "lineno": 169,
            "end_lineno": 174,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "warehouse_id",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'WH-01'"
              }
            ],
            "return_annotation": "None",
            "docstring": null,
            "branches_count": 1,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 2
          },
          {
            "name": "register_stock",
            "qualname": "WarehouseLedger.register_stock",
            "lineno": 176,
            "end_lineno": 186,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-001'"
              },
              {
                "name": "qty",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "5"
              }
            ],
            "return_annotation": "int",
            "docstring": "Add `qty` units to `sku` and return the updated SKU balance.",
            "branches_count": 2,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 3
          },
          {
            "name": "deduct_stock",
            "qualname": "WarehouseLedger.deduct_stock",
            "lineno": 188,
            "end_lineno": 197,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-001'"
              },
              {
                "name": "qty",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "1"
              }
            ],
            "return_annotation": "int",
            "docstring": "Deduct `qty` units from `sku` without allowing negative balance.",
            "branches_count": 2,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 3
          },
          {
            "name": "get_stock",
            "qualname": "WarehouseLedger.get_stock",
            "lineno": 199,
            "end_lineno": 201,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-001'"
              }
            ],
            "return_annotation": "int",
            "docstring": "Return current unit count for `sku`.",
            "branches_count": 0,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 1
          },
          {
            "name": "total_units",
            "qualname": "WarehouseLedger.total_units",
            "lineno": 203,
            "end_lineno": 208,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "int",
            "docstring": "Return total units stored across all SKUs.",
            "branches_count": 1,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 2
          },
          {
            "name": "low_stock_skus",
            "qualname": "WarehouseLedger.low_stock_skus",
            "lineno": 210,
            "end_lineno": 218,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "threshold",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "5"
              }
            ],
            "return_annotation": "list[str]",
            "docstring": "Return sorted list of SKUs whose balance is at or below `threshold`.",
            "branches_count": 3,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 4
          },
          {
            "name": "summarize_ledger",
            "qualname": "WarehouseLedger.summarize_ledger",
            "lineno": 220,
            "end_lineno": 233,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              }
            ],
            "return_annotation": "dict[str, int]",
            "docstring": "Return summary metrics for warehouse SKU count and total units.",
            "branches_count": 2,
            "raised_exceptions": [],
            "io_dependencies": [],
            "complexity_score": 3
          },
          {
            "name": "transfer_stock",
            "qualname": "WarehouseLedger.transfer_stock",
            "lineno": 235,
            "end_lineno": 247,
            "is_async": false,
            "is_method": true,
            "class_name": "WarehouseLedger",
            "decorators": [],
            "parameters": [
              {
                "name": "self",
                "kind": "positional_or_keyword",
                "annotation": null,
                "has_default": false,
                "default_repr": null
              },
              {
                "name": "source_sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-001'"
              },
              {
                "name": "target_sku",
                "kind": "positional_or_keyword",
                "annotation": "str",
                "has_default": true,
                "default_repr": "'SKU-002'"
              },
              {
                "name": "qty",
                "kind": "positional_or_keyword",
                "annotation": "int",
                "has_default": true,
                "default_repr": "1"
              }
            ],
            "return_annotation": "bool",
            "docstring": "Move `qty` units between two SKUs inside the warehouse ledger.",
            "branches_count": 4,
            "raised_exceptions": [
              "ValueError"
            ],
            "io_dependencies": [],
            "complexity_score": 5
          }
        ]
      }
    ],
    "branches": [
      {
        "symbol": "compute_reorder_point",
        "kind": "if",
        "lineno": 13,
        "condition_summary": "daily_demand < 0.0"
      },
      {
        "symbol": "compute_reorder_point",
        "kind": "if",
        "lineno": 15,
        "condition_summary": "lead_days < 0"
      },
      {
        "symbol": "compute_reorder_point",
        "kind": "if",
        "lineno": 17,
        "condition_summary": "safety_stock < 0"
      },
      {
        "symbol": "compute_reorder_point",
        "kind": "if",
        "lineno": 20,
        "condition_summary": "daily_demand * lead_days > demand_units"
      },
      {
        "symbol": "estimate_holding_cost",
        "kind": "if",
        "lineno": 27,
        "condition_summary": "quantity < 0"
      },
      {
        "symbol": "estimate_holding_cost",
        "kind": "if",
        "lineno": 29,
        "condition_summary": "unit_cost < 0.0"
      },
      {
        "symbol": "estimate_holding_cost",
        "kind": "if",
        "lineno": 31,
        "condition_summary": "rate < 0.0 or rate > 1.0"
      },
      {
        "symbol": "estimate_holding_cost",
        "kind": "bool_op",
        "lineno": 31,
        "condition_summary": "rate < 0.0 or rate > 1.0"
      },
      {
        "symbol": "estimate_holding_cost",
        "kind": "if",
        "lineno": 34,
        "condition_summary": "quantity >= 500"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 43,
        "condition_summary": "quantity < 0"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 45,
        "condition_summary": "reorder_point < 0"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 47,
        "condition_summary": "max_capacity <= 0"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 49,
        "condition_summary": "quantity == 0"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 51,
        "condition_summary": "quantity <= reorder_point"
      },
      {
        "symbol": "classify_stock_status",
        "kind": "if",
        "lineno": 53,
        "condition_summary": "quantity > max_capacity"
      },
      {
        "symbol": "allocate_stock",
        "kind": "if",
        "lineno": 60,
        "condition_summary": "available < 0"
      },
      {
        "symbol": "allocate_stock",
        "kind": "if",
        "lineno": 62,
        "condition_summary": "requested <= 0"
      },
      {
        "symbol": "allocate_stock",
        "kind": "if",
        "lineno": 64,
        "condition_summary": "available >= requested"
      },
      {
        "symbol": "allocate_stock",
        "kind": "if",
        "lineno": 66,
        "condition_summary": "allow_partial"
      },
      {
        "symbol": "calculate_turnover_ratio",
        "kind": "if",
        "lineno": 73,
        "condition_summary": "units_sold < 0"
      },
      {
        "symbol": "calculate_turnover_ratio",
        "kind": "if",
        "lineno": 75,
        "condition_summary": "avg_inventory <= 0.0"
      },
      {
        "symbol": "audit_bin_capacity",
        "kind": "if",
        "lineno": 82,
        "condition_summary": "max_per_bin <= 0"
      },
      {
        "symbol": "audit_bin_capacity",
        "kind": "for",
        "lineno": 87,
        "condition_summary": "count in counts"
      },
      {
        "symbol": "audit_bin_capacity",
        "kind": "if",
        "lineno": 88,
        "condition_summary": "count < 0"
      },
      {
        "symbol": "audit_bin_capacity",
        "kind": "if",
        "lineno": 91,
        "condition_summary": "count == 0"
      },
      {
        "symbol": "audit_bin_capacity",
        "kind": "elif",
        "lineno": 93,
        "condition_summary": "count > max_per_bin"
      },
      {
        "symbol": "forecast_next_restock",
        "kind": "if",
        "lineno": 105,
        "condition_summary": "current_qty < 0"
      },
      {
        "symbol": "forecast_next_restock",
        "kind": "if",
        "lineno": 107,
        "condition_summary": "daily_usage < 0.0"
      },
      {
        "symbol": "forecast_next_restock",
        "kind": "if",
        "lineno": 109,
        "condition_summary": "target_days <= 0"
      },
      {
        "symbol": "forecast_next_restock",
        "kind": "if",
        "lineno": 112,
        "condition_summary": "daily_usage * target_days > needed"
      },
      {
        "symbol": "forecast_next_restock",
        "kind": "if",
        "lineno": 115,
        "condition_summary": "shortfall <= 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "kind": "if",
        "lineno": 131,
        "condition_summary": "not cleaned_sku"
      },
      {
        "symbol": "InventoryItem.__init__",
        "kind": "if",
        "lineno": 133,
        "condition_summary": "quantity < 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "kind": "if",
        "lineno": 135,
        "condition_summary": "reorder_point < 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "kind": "if",
        "lineno": 137,
        "condition_summary": "unit_cost < 0.0"
      },
      {
        "symbol": "InventoryItem.adjust_quantity",
        "kind": "if",
        "lineno": 155,
        "condition_summary": "next_qty < 0"
      },
      {
        "symbol": "InventoryItem.status_summary",
        "kind": "ternary",
        "lineno": 162,
        "condition_summary": "self.needs_reorder()"
      },
      {
        "symbol": "WarehouseLedger.__init__",
        "kind": "if",
        "lineno": 171,
        "condition_summary": "not cleaned"
      },
      {
        "symbol": "WarehouseLedger.register_stock",
        "kind": "if",
        "lineno": 178,
        "condition_summary": "qty < 0"
      },
      {
        "symbol": "WarehouseLedger.register_stock",
        "kind": "if",
        "lineno": 181,
        "condition_summary": "not norm"
      },
      {
        "symbol": "WarehouseLedger.deduct_stock",
        "kind": "if",
        "lineno": 190,
        "condition_summary": "qty <= 0"
      },
      {
        "symbol": "WarehouseLedger.deduct_stock",
        "kind": "if",
        "lineno": 194,
        "condition_summary": "current < qty"
      },
      {
        "symbol": "WarehouseLedger.total_units",
        "kind": "for",
        "lineno": 206,
        "condition_summary": "qty in self._balances.values()"
      },
      {
        "symbol": "WarehouseLedger.low_stock_skus",
        "kind": "if",
        "lineno": 212,
        "condition_summary": "threshold < 0"
      },
      {
        "symbol": "WarehouseLedger.low_stock_skus",
        "kind": "for",
        "lineno": 215,
        "condition_summary": "(sku_key, qty) in self._balances.items()"
      },
      {
        "symbol": "WarehouseLedger.low_stock_skus",
        "kind": "if",
        "lineno": 216,
        "condition_summary": "qty <= threshold"
      },
      {
        "symbol": "WarehouseLedger.summarize_ledger",
        "kind": "for",
        "lineno": 225,
        "condition_summary": "qty in self._balances.values()"
      },
      {
        "symbol": "WarehouseLedger.summarize_ledger",
        "kind": "if",
        "lineno": 226,
        "condition_summary": "qty > 5"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "kind": "if",
        "lineno": 237,
        "condition_summary": "qty <= 0"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "kind": "if",
        "lineno": 241,
        "condition_summary": "not src or not dst"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "kind": "bool_op",
        "lineno": 241,
        "condition_summary": "not src or not dst"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "kind": "if",
        "lineno": 243,
        "condition_summary": "self._balances.get(src, 0) < qty"
      }
    ],
    "raised_exceptions": [
      {
        "symbol": "compute_reorder_point",
        "exception_type": "ValueError",
        "lineno": 14,
        "condition_hint": "daily_demand < 0.0"
      },
      {
        "symbol": "compute_reorder_point",
        "exception_type": "ValueError",
        "lineno": 16,
        "condition_hint": "lead_days < 0"
      },
      {
        "symbol": "compute_reorder_point",
        "exception_type": "ValueError",
        "lineno": 18,
        "condition_hint": "safety_stock < 0"
      },
      {
        "symbol": "estimate_holding_cost",
        "exception_type": "ValueError",
        "lineno": 28,
        "condition_hint": "quantity < 0"
      },
      {
        "symbol": "estimate_holding_cost",
        "exception_type": "ValueError",
        "lineno": 30,
        "condition_hint": "unit_cost < 0.0"
      },
      {
        "symbol": "estimate_holding_cost",
        "exception_type": "ValueError",
        "lineno": 32,
        "condition_hint": "rate < 0.0 or rate > 1.0"
      },
      {
        "symbol": "classify_stock_status",
        "exception_type": "ValueError",
        "lineno": 44,
        "condition_hint": "quantity < 0"
      },
      {
        "symbol": "classify_stock_status",
        "exception_type": "ValueError",
        "lineno": 46,
        "condition_hint": "reorder_point < 0"
      },
      {
        "symbol": "classify_stock_status",
        "exception_type": "ValueError",
        "lineno": 48,
        "condition_hint": "max_capacity <= 0"
      },
      {
        "symbol": "allocate_stock",
        "exception_type": "ValueError",
        "lineno": 61,
        "condition_hint": "available < 0"
      },
      {
        "symbol": "allocate_stock",
        "exception_type": "ValueError",
        "lineno": 63,
        "condition_hint": "requested <= 0"
      },
      {
        "symbol": "calculate_turnover_ratio",
        "exception_type": "ValueError",
        "lineno": 74,
        "condition_hint": "units_sold < 0"
      },
      {
        "symbol": "calculate_turnover_ratio",
        "exception_type": "ValueError",
        "lineno": 76,
        "condition_hint": "avg_inventory <= 0.0"
      },
      {
        "symbol": "audit_bin_capacity",
        "exception_type": "ValueError",
        "lineno": 83,
        "condition_hint": "max_per_bin <= 0"
      },
      {
        "symbol": "audit_bin_capacity",
        "exception_type": "ValueError",
        "lineno": 89,
        "condition_hint": "count < 0"
      },
      {
        "symbol": "forecast_next_restock",
        "exception_type": "ValueError",
        "lineno": 106,
        "condition_hint": "current_qty < 0"
      },
      {
        "symbol": "forecast_next_restock",
        "exception_type": "ValueError",
        "lineno": 108,
        "condition_hint": "daily_usage < 0.0"
      },
      {
        "symbol": "forecast_next_restock",
        "exception_type": "ValueError",
        "lineno": 110,
        "condition_hint": "target_days <= 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "exception_type": "ValueError",
        "lineno": 132,
        "condition_hint": "not cleaned_sku"
      },
      {
        "symbol": "InventoryItem.__init__",
        "exception_type": "ValueError",
        "lineno": 134,
        "condition_hint": "quantity < 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "exception_type": "ValueError",
        "lineno": 136,
        "condition_hint": "reorder_point < 0"
      },
      {
        "symbol": "InventoryItem.__init__",
        "exception_type": "ValueError",
        "lineno": 138,
        "condition_hint": "unit_cost < 0.0"
      },
      {
        "symbol": "InventoryItem.adjust_quantity",
        "exception_type": "ValueError",
        "lineno": 156,
        "condition_hint": "next_qty < 0"
      },
      {
        "symbol": "WarehouseLedger.__init__",
        "exception_type": "ValueError",
        "lineno": 172,
        "condition_hint": "not cleaned"
      },
      {
        "symbol": "WarehouseLedger.register_stock",
        "exception_type": "ValueError",
        "lineno": 179,
        "condition_hint": "qty < 0"
      },
      {
        "symbol": "WarehouseLedger.register_stock",
        "exception_type": "ValueError",
        "lineno": 182,
        "condition_hint": "not norm"
      },
      {
        "symbol": "WarehouseLedger.deduct_stock",
        "exception_type": "ValueError",
        "lineno": 191,
        "condition_hint": "qty <= 0"
      },
      {
        "symbol": "WarehouseLedger.low_stock_skus",
        "exception_type": "ValueError",
        "lineno": 213,
        "condition_hint": "threshold < 0"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "exception_type": "ValueError",
        "lineno": 238,
        "condition_hint": "qty <= 0"
      },
      {
        "symbol": "WarehouseLedger.transfer_stock",
        "exception_type": "ValueError",
        "lineno": 242,
        "condition_hint": "not src or not dst"
      }
    ],
    "io_dependencies": [],
    "existing_conventions": {
      "test_framework": "pytest",
      "test_directories": [
        "tests"
      ],
      "existing_test_files": [
        "tests/__init__.py",
        "tests/test_smoke.py"
      ],
      "conftest_files": [],
      "fixtures": [],
      "import_style": "from_import",
      "sample_test_snippet": "from inventory.warehouse_engine import normalize_sku\n\ndef test_smoke_normalize_sku():\n    assert normalize_sku(' sku-1 ') == 'SKU-1'"
    },
    "symbol_groups": [
      {
        "group_id": "group_1",
        "symbols": [
          "normalize_sku",
          "compute_reorder_point",
          "calculate_turnover_ratio",
          "audit_bin_capacity",
          "WarehouseLedger"
        ],
        "total_branches": 26,
        "rationale": "Balanced branch-weight group (26 branches across 5 symbols)."
      },
      {
        "group_id": "group_2",
        "symbols": [
          "estimate_holding_cost",
          "classify_stock_status",
          "allocate_stock",
          "forecast_next_restock",
          "InventoryItem"
        ],
        "total_branches": 26,
        "rationale": "Balanced branch-weight group (26 branches across 5 symbols)."
      }
    ],
    "warnings": []
  },
  "assertion_check": {
    "passed": true,
    "test_count": 19,
    "valid_test_count": 19,
    "function_reports": [
      {
        "test_name": "test_normalize_sku",
        "lineno": 17,
        "target_calls": [
          "normalize_sku"
        ],
        "assert_count": 3,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_compute_reorder_point_valid",
        "lineno": 22,
        "target_calls": [
          "compute_reorder_point"
        ],
        "assert_count": 3,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_compute_reorder_point_errors",
        "lineno": 30,
        "target_calls": [
          "compute_reorder_point"
        ],
        "assert_count": 3,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_estimate_holding_cost_valid",
        "lineno": 43,
        "target_calls": [
          "estimate_holding_cost"
        ],
        "assert_count": 2,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_estimate_holding_cost_errors",
        "lineno": 49,
        "target_calls": [
          "estimate_holding_cost"
        ],
        "assert_count": 3,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_classify_stock_status_valid",
        "lineno": 62,
        "target_calls": [
          "classify_stock_status"
        ],
        "assert_count": 4,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_classify_stock_status_errors",
        "lineno": 68,
        "target_calls": [
          "classify_stock_status"
        ],
        "assert_count": 3,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_allocate_stock_valid",
        "lineno": 81,
        "target_calls": [
          "allocate_stock"
        ],
        "assert_count": 3,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_allocate_stock_errors",
        "lineno": 89,
        "target_calls": [
          "allocate_stock"
        ],
        "assert_count": 2,
        "raises_checked": [
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_calculate_turnover_ratio_valid",
        "lineno": 98,
        "target_calls": [
          "calculate_turnover_ratio"
        ],
        "assert_count": 1,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_calculate_turnover_ratio_errors",
        "lineno": 101,
        "target_calls": [
          "calculate_turnover_ratio"
        ],
        "assert_count": 2,
        "raises_checked": [
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_audit_bin_capacity_valid",
        "lineno": 110,
        "target_calls": [
          "audit_bin_capacity"
        ],
        "assert_count": 1,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_audit_bin_capacity_errors",
        "lineno": 115,
        "target_calls": [
          "audit_bin_capacity"
        ],
        "assert_count": 2,
        "raises_checked": [
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_forecast_next_restock_valid",
        "lineno": 124,
        "target_calls": [
          "forecast_next_restock"
        ],
        "assert_count": 3,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_forecast_next_restock_errors",
        "lineno": 132,
        "target_calls": [
          "forecast_next_restock"
        ],
        "assert_count": 3,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_inventory_item_lifecycle",
        "lineno": 147,
        "target_calls": [
          "InventoryItem",
          "InventoryItem.needs_reorder",
          "InventoryItem.adjust_quantity",
          "InventoryItem.total_value",
          "InventoryItem.status_summary"
        ],
        "assert_count": 9,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_inventory_item_errors",
        "lineno": 162,
        "target_calls": [
          "InventoryItem",
          "InventoryItem.adjust_quantity"
        ],
        "assert_count": 5,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_warehouse_ledger_lifecycle",
        "lineno": 184,
        "target_calls": [
          "WarehouseLedger",
          "WarehouseLedger.register_stock",
          "WarehouseLedger.get_stock",
          "WarehouseLedger.total_units",
          "WarehouseLedger.deduct_stock",
          "WarehouseLedger.low_stock_skus",
          "WarehouseLedger.summarize_ledger",
          "WarehouseLedger.transfer_stock"
        ],
        "assert_count": 16,
        "raises_checked": [],
        "passed": true,
        "findings": []
      },
      {
        "test_name": "test_warehouse_ledger_errors",
        "lineno": 221,
        "target_calls": [
          "WarehouseLedger",
          "WarehouseLedger.register_stock",
          "WarehouseLedger.deduct_stock",
          "WarehouseLedger.low_stock_skus",
          "WarehouseLedger.transfer_stock"
        ],
        "assert_count": 7,
        "raises_checked": [
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError",
          "ValueError"
        ],
        "passed": true,
        "findings": []
      }
    ],
    "findings": []
  },
  "baseline_tests": {
    "status": "passed",
    "exit_code": 0,
    "collected": 1,
    "executed": 1,
    "passed": 1,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "test_ids": [
      "tests.test_smoke::test_smoke_normalize_sku"
    ],
    "failures": [],
    "duration_seconds": 0.044,
    "command": [
      "python",
      "-m",
      "pytest",
      "-p",
      "no:cacheprovider",
      "--junitxml=<tmp>/junit.xml",
      "-q",
      "-p",
      "pytest_cov",
      "--cov=inventory.warehouse_engine",
      "--cov-report=json:<tmp>/coverage.json",
      "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
    ]
  },
  "generated_tests_run": {
    "status": "passed",
    "exit_code": 0,
    "collected": 19,
    "executed": 19,
    "passed": 19,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "test_ids": [
      "tests.test_warehouse_engine_generated::test_normalize_sku",
      "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
      "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
      "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
      "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
      "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
      "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
      "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
      "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
      "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
      "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
      "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
      "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
      "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
      "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
      "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
      "tests.test_warehouse_engine_generated::test_inventory_item_errors",
      "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
      "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
    ],
    "failures": [],
    "duration_seconds": 0.115,
    "command": [
      "python",
      "-m",
      "pytest",
      "-p",
      "no:cacheprovider",
      "--junitxml=<tmp>/junit.xml",
      "-q",
      "-p",
      "pytest_cov",
      "--cov=inventory.warehouse_engine",
      "--cov-report=json:<tmp>/coverage.json",
      "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05",
      "tests/test_warehouse_engine_generated.py"
    ]
  },
  "full_suite_run": {
    "status": "passed",
    "exit_code": 0,
    "collected": 20,
    "executed": 20,
    "passed": 20,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "test_ids": [
      "tests.test_smoke::test_smoke_normalize_sku",
      "tests.test_warehouse_engine_generated::test_normalize_sku",
      "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
      "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
      "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
      "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
      "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
      "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
      "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
      "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
      "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
      "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
      "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
      "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
      "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
      "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
      "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
      "tests.test_warehouse_engine_generated::test_inventory_item_errors",
      "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
      "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
    ],
    "failures": [],
    "duration_seconds": 0.112,
    "command": [
      "python",
      "-m",
      "pytest",
      "-p",
      "no:cacheprovider",
      "--junitxml=<tmp>/junit.xml",
      "-q",
      "-p",
      "pytest_cov",
      "--cov=inventory.warehouse_engine",
      "--cov-report=json:<tmp>/coverage.json",
      "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
    ]
  },
  "coverage": {
    "before": {
      "measured_file": "inventory/warehouse_engine.py",
      "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
      "num_statements": 174,
      "covered_statements": 25,
      "missing_lines": [
        13,
        14,
        15,
        16,
        17,
        18,
        19,
        20,
        21,
        22,
        27,
        28,
        29,
        30,
        31,
        32,
        33,
        34,
        35,
        37,
        38,
        43,
        44,
        45,
        46,
        47,
        48,
        49,
        50,
        51,
        52,
        53,
        54,
        55,
        60,
        61,
        62,
        63,
        64,
        65,
        66,
        67,
        68,
        73,
        74,
        75,
        76,
        77,
        82,
        83,
        84,
        85,
        86,
        87,
        88,
        89,
        90,
        91,
        92,
        93,
        94,
        95,
        105,
        106,
        107,
        108,
        109,
        110,
        111,
        112,
        113,
        114,
        115,
        116,
        117,
        130,
        131,
        132,
        133,
        134,
        135,
        136,
        137,
        138,
        139,
        140,
        141,
        142,
        146,
        150,
        154,
        155,
        156,
        157,
        158,
        162,
        163,
        170,
        171,
        172,
        173,
        174,
        178,
        179,
        180,
        181,
        182,
        183,
        184,
        185,
        186,
        190,
        191,
        192,
        193,
        194,
        195,
        196,
        197,
        201,
        205,
        206,
        207,
        208,
        212,
        213,
        214,
        215,
        216,
        217,
        218,
        222,
        223,
        224,
        225,
        226,
        227,
        228,
        237,
        238,
        239,
        240,
        241,
        242,
        243,
        244,
        245,
        246,
        247
      ],
      "excluded_lines": [],
      "percent_covered": 14.367816091954023,
      "measurement_mode": "pytest_cov_json",
      "pytest_exit_code": 0,
      "command": [
        "python",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--junitxml=<tmp>/junit.xml",
        "-q",
        "-p",
        "pytest_cov",
        "--cov=inventory.warehouse_engine",
        "--cov-report=json:<tmp>/coverage.json",
        "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
      ],
      "report_sha256": "6ba58b403e2a789d29e8c9496896ba38dbea5b797d4ed9d8ecffdec995a80606"
    },
    "after": {
      "measured_file": "inventory/warehouse_engine.py",
      "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
      "num_statements": 174,
      "covered_statements": 173,
      "missing_lines": [
        113
      ],
      "excluded_lines": [],
      "percent_covered": 99.42528735632185,
      "measurement_mode": "pytest_cov_json",
      "pytest_exit_code": 0,
      "command": [
        "python",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--junitxml=<tmp>/junit.xml",
        "-q",
        "-p",
        "pytest_cov",
        "--cov=inventory.warehouse_engine",
        "--cov-report=json:<tmp>/coverage.json",
        "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
      ],
      "report_sha256": "4f0afe9fc8931becdff48ada68034d813af18f128cfff53357b38e53ad1cf472"
    },
    "delta_percentage_points": 85.06,
    "min_required_delta": 20,
    "threshold_attainable": true,
    "threshold_met": true
  },
  "bug_reports": [],
  "repair_history": [
    {
      "attempt": 1,
      "trigger": "assertion_quality",
      "reason": "target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited.",
      "failing_tests": [
        "test_inventory_item_needs_reorder",
        "test_inventory_item_status_summary"
      ],
      "action_taken": "Regenerate tests satisfying static AST assertion quality rules."
    },
    {
      "attempt": 2,
      "trigger": "test_failure",
      "reason": "The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu",
      "failing_tests": [
        "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
        "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle"
      ],
      "action_taken": "Repair failing test setup or assertions."
    }
  ],
  "invariance": {
    "verified": true,
    "target_source_sha256_before": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
    "target_source_sha256_after": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
    "preexisting_file_count": 5,
    "modified_preexisting_files": [],
    "deleted_preexisting_files": [],
    "unexpected_new_files": [],
    "run_created_test_file": "tests/test_warehouse_engine_generated.py"
  },
  "mutation": null,
  "summary_markdown": "# UC-07 Unit Test Generation Report (`completed`)\n\n- **Run ID:** `uc07-939880c904f7`\n- **Target File:** `inventory/warehouse_engine.py`\n- **Import Module:** `inventory.warehouse_engine`\n- **Generated Test File:** `tests/test_warehouse_engine_generated.py`\n- **Summary:** Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n## Coverage\n- **Before:** 14.37% (25/174 statements, mode=`pytest_cov_json`)\n- **After:** 99.43% (173/174 statements, mode=`pytest_cov_json`)\n- **Delta:** +85.06 pp (required >= 20.00 pp, attainable=True, met=True)\n\n## Test Execution\n- **Baseline Tests:** status=`passed` (collected=1, passed=1, failed=0, errors=0, skipped=0)\n- **Generated Tests Run:** status=`passed` (collected=19, passed=19, failed=0, errors=0, skipped=0)\n- **Full Suite Run:** status=`passed` (collected=20, passed=20, failed=0, errors=0, skipped=0)\n\n## Static Assertion Quality Check\n- **Passed:** True (19/19 valid tests)\n\n## Repair History (2 attempt(s))\n- **Attempt 1** (`assertion_quality`): target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited. -> Regenerate tests satisfying static AST assertion quality rules.\n- **Attempt 2** (`test_failure`): The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu -> Repair failing test setup or assertions.\n\n## Workspace Invariance Proof\n- **Verified:** True (preexisting files checked=5)\n- **Run-Created Test File:** `tests/test_warehouse_engine_generated.py`\n",
  "warnings": [],
  "trace": [
    {
      "step": "request_validated",
      "seq": 1,
      "ts": "2026-12-16T17:11:19.174521+00:00",
      "target_file": "inventory/warehouse_engine.py",
      "dotted_module": null,
      "min_coverage_delta": 20,
      "max_retries": 2
    },
    {
      "step": "workspace_created",
      "seq": 2,
      "ts": "2026-12-16T17:11:19.177885+00:00",
      "preexisting_files": 5
    },
    {
      "step": "ast_analyzed",
      "seq": 3,
      "ts": "2026-12-16T17:11:19.189164+00:00",
      "target_file": "inventory/warehouse_engine.py",
      "import_module": "inventory.warehouse_engine",
      "public_functions": 8,
      "public_classes": 2,
      "symbol_groups": 2
    },
    {
      "step": "baseline_coverage",
      "seq": 4,
      "ts": "2026-12-16T17:11:19.523513+00:00",
      "percent_covered": 14.367816091954023,
      "collected": 1,
      "measurement_mode": "pytest_cov_json",
      "threshold_attainable": true
    },
    {
      "step": "skill_start",
      "seq": 5,
      "ts": "2026-12-16T17:11:19.539160+00:00",
      "skill": "unit-test-generation",
      "version": "sha256:0e768dc04927",
      "run_id": "uc07-939880c904f7"
    },
    {
      "step": "tool_call",
      "seq": 6,
      "ts": "2026-12-16T17:11:19.539851+00:00",
      "tool": "list_files",
      "transport": "direct",
      "input": {
        "subdirectory": "",
        "extensions": [
          ".py",
          ".md",
          ".txt",
          ".toml",
          ".yaml",
          ".yml"
        ],
        "max_results": 150
      }
    },
    {
      "step": "tool_result",
      "seq": 7,
      "ts": "2026-12-16T17:11:19.568924+00:00",
      "tool": "list_files",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {
        "file_count": 5,
        "files": [
          "pyproject.toml",
          "tests/__init__.py",
          "tests/test_smoke.py",
          "inventory/__init__.py",
          "inventory/warehouse_engine.py"
        ],
        "truncated": false
      },
      "duration_ms": 27
    },
    {
      "step": "tool_call",
      "seq": 8,
      "ts": "2026-12-16T17:11:19.569546+00:00",
      "tool": "read_file",
      "transport": "direct",
      "input": {
        "file_path": "inventory/warehouse_engine.py",
        "start_line": null,
        "end_line": null,
        "max_chars": 50000
      }
    },
    {
      "step": "tool_result",
      "seq": 9,
      "ts": "2026-12-16T17:11:19.594407+00:00",
      "tool": "read_file",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {
        "file_path": "inventory/warehouse_engine.py",
        "total_lines": 247,
        "truncated": false
      },
      "duration_ms": 24
    },
    {
      "step": "tool_call",
      "seq": 10,
      "ts": "2026-12-16T17:11:19.594867+00:00",
      "tool": "search_code",
      "transport": "direct",
      "input": {
        "query": "warehouse_engine",
        "is_regex": false,
        "file_extensions": [
          ".py"
        ],
        "case_sensitive": false,
        "max_results": 20,
        "context_lines": 1
      }
    },
    {
      "step": "tool_result",
      "seq": 11,
      "ts": "2026-12-16T17:11:19.623011+00:00",
      "tool": "search_code",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {
        "match_count": 1,
        "matches": [
          "tests/test_smoke.py:L1"
        ],
        "truncated": false
      },
      "duration_ms": 27
    },
    {
      "step": "tool_call",
      "seq": 12,
      "ts": "2026-12-16T17:11:19.623416+00:00",
      "tool": "read_file",
      "transport": "direct",
      "input": {
        "file_path": "tests/__init__.py",
        "start_line": null,
        "end_line": null,
        "max_chars": 4000
      }
    },
    {
      "step": "tool_result",
      "seq": 13,
      "ts": "2026-12-16T17:11:19.647669+00:00",
      "tool": "read_file",
      "transport": "direct",
      "success": false,
      "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
      "output": {
        "total_lines": 0,
        "truncated": false
      },
      "duration_ms": 23
    },
    {
      "step": "tool_call",
      "seq": 14,
      "ts": "2026-12-16T17:11:19.648083+00:00",
      "tool": "read_file",
      "transport": "direct",
      "input": {
        "file_path": "tests/test_smoke.py",
        "start_line": null,
        "end_line": null,
        "max_chars": 4000
      }
    },
    {
      "step": "tool_result",
      "seq": 15,
      "ts": "2026-12-16T17:11:19.668219+00:00",
      "tool": "read_file",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {
        "file_path": "tests/test_smoke.py",
        "total_lines": 4,
        "truncated": false
      },
      "duration_ms": 19
    },
    {
      "step": "skill_end",
      "seq": 16,
      "ts": "2026-12-16T17:11:19.668555+00:00",
      "skill": "unit-test-generation",
      "version": "sha256:0e768dc04927",
      "run_id": "uc07-939880c904f7",
      "status": "completed",
      "success": true,
      "tools": [
        "list_files",
        "read_file",
        "search_code"
      ],
      "duration_ms": 144
    },
    {
      "step": "exception_type_asserted",
      "seq": 17,
      "ts": "2026-12-16T17:12:04.432171+00:00"
    },
    {
      "step": "tests_generated",
      "seq": 18,
      "ts": "2026-12-16T17:12:04.432608+00:00",
      "attempt": 1,
      "char_count": 9066,
      "chunked_groups": 2,
      "dropped_drafts": 0
    },
    {
      "step": "assertion_checked",
      "seq": 19,
      "ts": "2026-12-16T17:12:04.443219+00:00",
      "passed": false,
      "test_count": 34,
      "valid_test_count": 32
    },
    {
      "step": "repair_scheduled",
      "seq": 20,
      "ts": "2026-12-16T17:12:04.443931+00:00",
      "attempt": 1,
      "trigger": "assertion_quality"
    },
    {
      "step": "exception_type_asserted",
      "seq": 21,
      "ts": "2026-12-16T17:12:40.875655+00:00"
    },
    {
      "step": "tests_generated",
      "seq": 22,
      "ts": "2026-12-16T17:12:40.876046+00:00",
      "attempt": 2,
      "char_count": 9781,
      "chunked_groups": 2,
      "dropped_drafts": 0
    },
    {
      "step": "assertion_checked",
      "seq": 23,
      "ts": "2026-12-16T17:12:40.887600+00:00",
      "passed": true,
      "test_count": 19,
      "valid_test_count": 19
    },
    {
      "step": "tool_call",
      "seq": 24,
      "ts": "2026-12-16T17:12:40.889872+00:00",
      "tool": "apply_patch",
      "transport": "direct",
      "input": {
        "diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,238 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as _caught_31:\n+        compute_reorder_point(-1.0, 5)\n+    assert _caught_31.type is ValueError\n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as _caught_33:\n+        compute_reorder_point(10.0, -1)\n+    assert _caught_33.type is ValueError\n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as _caught_35:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert _caught_35.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_45:\n+        estimate_holding_cost(-1, 10.0)\n+    assert _caught_45.type is ValueError\n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as _caught_47:\n+        estimate_holding_cost(10, -1.0)\n+    assert _caught_47.type is ValueError\n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as _caught_49:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert _caught_49.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_59:\n+        classify_stock_status(-1, 5, 100)\n+    assert _caught_59.type is ValueError\n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as _caught_61:\n+        classify_stock_status(10, -1, 100)\n+    assert _caught_61.type is ValueError\n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as _caught_63:\n+        classify_stock_status(10, 5, 0)\n+    assert _caught_63.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as _caught_75:\n+        allocate_stock(-1, 10)\n+    assert _caught_75.type is ValueError\n+    with pytest.raises(ValueError, match=\"requested must be positive\") as _caught_77:\n+        allocate_stock(10, 0)\n+    assert _caught_77.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as _caught_84:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert _caught_84.type is ValueError\n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as _caught_86:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert _caught_86.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as _caught_95:\n+        audit_bin_capacity([10], 0)\n+    assert _caught_95.type is ValueError\n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as _caught_97:\n+        audit_bin_capacity([-5], 50)\n+    assert _caught_97.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # 10 * 2.0 = 20. 20 - 14 = 6.\n+    assert forecast_next_restock(14, 2.0, 14) == 6\n+    # 10 * 2.0 = 20. 20 - 50 = -30 (shortfall <= 0) -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # Ceiling logic: 1 * 0.5 = 0.5 -> 1. 1 - 0 = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as _caught_109:\n+        forecast_next_restock(-1, 1.0)\n+    assert _caught_109.type is ValueError\n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as _caught_111:\n+        forecast_next_restock(10, -0.5)\n+    assert _caught_111.type is ValueError\n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as _caught_113:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert _caught_113.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    # needs_reorder\n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    # total_value\n+    assert item.total_value() == 45.0\n+    \n+    # status_summary\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as _caught_138:\n+        InventoryItem(sku=' ')\n+    assert _caught_138.type is ValueError\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_140:\n+        InventoryItem(quantity=-1)\n+    assert _caught_140.type is ValueError\n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as _caught_142:\n+        InventoryItem(reorder_point=-1)\n+    assert _caught_142.type is ValueError\n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as _caught_144:\n+        InventoryItem(unit_cost=-1.0)\n+    assert _caught_144.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as _caught_148:\n+        item.adjust_quantity(-10)\n+    assert _caught_148.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    # register_stock\n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) # Case insensitive check via normalize\n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    # total_units\n+    assert ledger.total_units() == 15\n+    \n+    # deduct_stock\n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    # Insufficient stock\n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    # low_stock_skus\n+    ledger.register_stock('B', 2)\n+    assert ledger.low_stock_skus(5) == ['B', 'SKU-A']\n+    \n+    # summarize_ledger\n+    # SKU-A: 15, B: 2. Total 17. Low (<=5): B. Healthy (>5): SKU-A.\n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 17\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    # transfer_stock\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 10\n+    assert ledger.get_stock('B') == 7\n+    \n+    # transfer_stock failure (insufficient)\n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as _caught_193:\n+        WarehouseLedger(' ')\n+    assert _caught_193.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as _caught_197:\n+        ledger.register_stock('A', -1)\n+    assert _caught_197.type is ValueError\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as _caught_199:\n+        ledger.register_stock(' ', 10)\n+    assert _caught_199.type is ValueError\n+    with pytest.raises(ValueError, match=\"qty must be positive\") as _caught_201:\n+        ledger.deduct_stock('A', 0)\n+    assert _caught_201.type is ValueError\n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as _caught_203:\n+        ledger.low_stock_skus(-1)\n+    assert _caught_203.type is ValueError\n+    with pytest.raises(ValueError, match=\"qty must be positive\") as _caught_205:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert _caught_205.type is ValueError\n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as _caught_207:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert _caught_207.type is ValueError\n",
        "issue_says_test_is_wrong": false
      }
    },
    {
      "step": "tool_result",
      "seq": 25,
      "ts": "2026-12-16T17:12:40.932884+00:00",
      "tool": "apply_patch",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {},
      "duration_ms": 41
    },
    {
      "step": "tests_written_scoped",
      "seq": 26,
      "ts": "2026-12-16T17:12:40.933241+00:00",
      "file_path": "tests/test_warehouse_engine_generated.py",
      "lines_added": 238
    },
    {
      "step": "tool_call",
      "seq": 27,
      "ts": "2026-12-16T17:12:40.934802+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "input": {
        "selector": "tests/test_warehouse_engine_generated.py",
        "timeout": 120,
        "require_network_namespace": false,
        "cov_target": "inventory.warehouse_engine"
      }
    },
    {
      "step": "tool_result",
      "seq": 28,
      "ts": "2026-12-16T17:12:41.361802+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "success": false,
      "error": "pytest exit code 1",
      "output": {},
      "duration_ms": 426
    },
    {
      "step": "generated_tests_ran",
      "seq": 29,
      "ts": "2026-12-16T17:12:41.362354+00:00",
      "status": "failed",
      "passed": 17,
      "failed": 2,
      "errors": 0,
      "percent_covered": 91.95402298850574,
      "delta_percentage_points": 77.59
    },
    {
      "step": "failure_classified",
      "seq": 30,
      "ts": "2026-12-16T17:12:47.067431+00:00",
      "classification": "wrong_test",
      "bug_count": 0
    },
    {
      "step": "repair_scheduled",
      "seq": 31,
      "ts": "2026-12-16T17:12:47.067821+00:00",
      "attempt": 2,
      "trigger": "test_failure"
    },
    {
      "step": "tests_generated",
      "seq": 32,
      "ts": "2026-12-16T17:13:28.932513+00:00",
      "attempt": 3,
      "char_count": 9642,
      "chunked_groups": 2,
      "dropped_drafts": 0
    },
    {
      "step": "assertion_checked",
      "seq": 33,
      "ts": "2026-12-16T17:13:28.942206+00:00",
      "passed": true,
      "test_count": 19,
      "valid_test_count": 19
    },
    {
      "step": "tool_call",
      "seq": 34,
      "ts": "2026-12-16T17:13:28.945357+00:00",
      "tool": "apply_patch",
      "transport": "direct",
      "input": {
        "diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify_stock_status(10, -1, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n+        classify_stock_status(10, 5, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n+        allocate_stock(-1, 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n+        allocate_stock(10, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert exc_info.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n+        audit_bin_capacity([10], 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n+        audit_bin_capacity([-5], 50)\n+    assert exc_info.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n+    assert forecast_next_restock(14, 2.0, 14) == 14\n+    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n+        forecast_next_restock(-1, 1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n+        forecast_next_restock(10, -0.5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert exc_info.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    assert item.total_value() == 45.0\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        InventoryItem(sku=' ')\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        InventoryItem(quantity=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        InventoryItem(reorder_point=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        InventoryItem(unit_cost=-1.0)\n+    assert exc_info.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n+        item.adjust_quantity(-10)\n+    assert exc_info.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) \n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    assert ledger.total_units() == 15\n+    \n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    ledger.register_stock('B', 2)\n+    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n+    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n+    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n+    # So only 'B' should be in low_stock_skus(5).\n+    assert ledger.low_stock_skus(5) == ['B']\n+    \n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 12\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 5\n+    assert ledger.get_stock('B') == 7\n+    \n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n+        WarehouseLedger(' ')\n+    assert exc_info.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n+        ledger.register_stock('A', -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        ledger.register_stock(' ', 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.deduct_stock('A', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n+        ledger.low_stock_skus(-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert exc_info.type is ValueError\n",
        "issue_says_test_is_wrong": false
      }
    },
    {
      "step": "tool_result",
      "seq": 35,
      "ts": "2026-12-16T17:13:28.987081+00:00",
      "tool": "apply_patch",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {},
      "duration_ms": 39
    },
    {
      "step": "tests_written_scoped",
      "seq": 36,
      "ts": "2026-12-16T17:13:28.987431+00:00",
      "file_path": "tests/test_warehouse_engine_generated.py",
      "lines_added": 249
    },
    {
      "step": "tool_call",
      "seq": 37,
      "ts": "2026-12-16T17:13:28.989628+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "input": {
        "selector": "tests/test_warehouse_engine_generated.py",
        "timeout": 120,
        "require_network_namespace": false,
        "cov_target": "inventory.warehouse_engine"
      }
    },
    {
      "step": "tool_result",
      "seq": 38,
      "ts": "2026-12-16T17:13:29.420605+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {},
      "duration_ms": 430
    },
    {
      "step": "tool_call",
      "seq": 39,
      "ts": "2026-12-16T17:13:29.422088+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "input": {
        "selector": null,
        "timeout": 120,
        "require_network_namespace": false,
        "cov_target": "inventory.warehouse_engine"
      }
    },
    {
      "step": "tool_result",
      "seq": 40,
      "ts": "2026-12-16T17:13:29.831263+00:00",
      "tool": "run_tests",
      "transport": "direct",
      "success": true,
      "error": null,
      "output": {},
      "duration_ms": 408
    },
    {
      "step": "generated_tests_ran",
      "seq": 41,
      "ts": "2026-12-16T17:13:29.831834+00:00",
      "status": "passed",
      "passed": 19,
      "failed": 0,
      "errors": 0,
      "percent_covered": 99.42528735632185,
      "delta_percentage_points": 85.06
    },
    {
      "step": "invariance_verified",
      "seq": 42,
      "ts": "2026-12-16T17:13:29.834434+00:00",
      "verified": true,
      "modified": [],
      "deleted": [],
      "unexpected": []
    }
  ]
}
05:13 PM
````

## Response Markdown / dữ liệu của chính các message

````json
[
  {
    "id": "9e1df1da39a8",
    "role": "assistant",
    "content": "**Test generation: completed** for `inventory/warehouse_engine.py`. Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n# UC-07 Unit Test Generation Report (`completed`)\n\n- **Run ID:** `uc07-939880c904f7`\n- **Target File:** `inventory/warehouse_engine.py`\n- **Import Module:** `inventory.warehouse_engine`\n- **Generated Test File:** `tests/test_warehouse_engine_generated.py`\n- **Summary:** Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n## Coverage\n- **Before:** 14.37% (25/174 statements, mode=`pytest_cov_json`)\n- **After:** 99.43% (173/174 statements, mode=`pytest_cov_json`)\n- **Delta:** +85.06 pp (required >= 20.00 pp, attainable=True, met=True)\n\n## Test Execution\n- **Baseline Tests:** status=`passed` (collected=1, passed=1, failed=0, errors=0, skipped=0)\n- **Generated Tests Run:** status=`passed` (collected=19, passed=19, failed=0, errors=0, skipped=0)\n- **Full Suite Run:** status=`passed` (collected=20, passed=20, failed=0, errors=0, skipped=0)\n\n## Static Assertion Quality Check\n- **Passed:** True (19/19 valid tests)\n\n## Repair History (2 attempt(s))\n- **Attempt 1** (`assertion_quality`): target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited. -> Regenerate tests satisfying static AST assertion quality rules.\n- **Attempt 2** (`test_failure`): The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu -> Repair failing test setup or assertions.\n\n## Workspace Invariance Proof\n- **Verified:** True (preexisting files checked=5)\n- **Run-Created Test File:** `tests/test_warehouse_engine_generated.py`\n\n\nGenerated test file: `tests/test_warehouse_engine_generated.py`\n\nReviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.\n\n```diff\n--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify\n... (diff truncated)\n```\n\nYour working tree was not modified; apply the generated tests yourself if they look right.",
    "created_at": "2026-12-16T17:13:31.130467+00:00",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-43-uc07-05",
    "route": "test_generation_agent",
    "result": {
      "status": "completed",
      "ticket": null,
      "message": "**Test generation: completed** for `inventory/warehouse_engine.py`. Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n# UC-07 Unit Test Generation Report (`completed`)\n\n- **Run ID:** `uc07-939880c904f7`\n- **Target File:** `inventory/warehouse_engine.py`\n- **Import Module:** `inventory.warehouse_engine`\n- **Generated Test File:** `tests/test_warehouse_engine_generated.py`\n- **Summary:** Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n## Coverage\n- **Before:** 14.37% (25/174 statements, mode=`pytest_cov_json`)\n- **After:** 99.43% (173/174 statements, mode=`pytest_cov_json`)\n- **Delta:** +85.06 pp (required >= 20.00 pp, attainable=True, met=True)\n\n## Test Execution\n- **Baseline Tests:** status=`passed` (collected=1, passed=1, failed=0, errors=0, skipped=0)\n- **Generated Tests Run:** status=`passed` (collected=19, passed=19, failed=0, errors=0, skipped=0)\n- **Full Suite Run:** status=`passed` (collected=20, passed=20, failed=0, errors=0, skipped=0)\n\n## Static Assertion Quality Check\n- **Passed:** True (19/19 valid tests)\n\n## Repair History (2 attempt(s))\n- **Attempt 1** (`assertion_quality`): target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited. -> Regenerate tests satisfying static AST assertion quality rules.\n- **Attempt 2** (`test_failure`): The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu -> Repair failing test setup or assertions.\n\n## Workspace Invariance Proof\n- **Verified:** True (preexisting files checked=5)\n- **Run-Created Test File:** `tests/test_warehouse_engine_generated.py`\n\n\nGenerated test file: `tests/test_warehouse_engine_generated.py`\n\nReviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.\n\n```diff\n--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify\n... (diff truncated)\n```\n\nYour working tree was not modified; apply the generated tests yourself if they look right.",
      "warnings": [],
      "run_id": "8506eea6354c",
      "trace": [
        {
          "step": "llm_call",
          "seq": 1,
          "ts": "2026-12-16T17:11:19.136197+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 517,
          "completion_tokens": 9,
          "cost_usd": 0,
          "duration_ms": 164
        },
        {
          "step": "route",
          "seq": 2,
          "ts": "2026-12-16T17:11:19.136703+00:00",
          "selected": "test_generation_agent"
        },
        {
          "step": "subagent_request",
          "seq": 3,
          "ts": "2026-12-16T17:11:19.142360+00:00",
          "task": {
            "task_id": "8506eea6354c:0",
            "agent": "test_generation_agent",
            "user_message": "Generate and run pytest unit tests for module inventory/warehouse_engine.py.\n{\n  \"target_file\": \"inventory/warehouse_engine.py\",\n  \"target_symbols\": null,\n  \"specification\": null,\n  \"requirements\": []\n}",
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-43-uc07-05",
            "action": "Generate and verify unit tests for the requested module in an isolated workspace.",
            "expected_outcome": "Test diff and verification evidence, or a request for the missing target.",
            "history": [],
            "repository_memory": {}
          }
        },
        {
          "step": "specialist_start",
          "seq": 4,
          "ts": "2026-12-16T17:11:19.156191+00:00",
          "agent": "test_generation_agent"
        },
        {
          "step": "specialist_parameters",
          "seq": 5,
          "ts": "2026-12-16T17:11:19.156924+00:00",
          "source": "explicit_json",
          "fields": [
            "requirements",
            "target_file"
          ]
        },
        {
          "step": "specialist_request",
          "seq": 6,
          "ts": "2026-12-16T17:11:19.157312+00:00",
          "agent": "test_generation_agent",
          "request": {
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-43-uc07-05",
            "target_file": "inventory/warehouse_engine.py",
            "dotted_module": null,
            "target_symbols": null,
            "specification": null,
            "requirements": [],
            "min_coverage_delta": 20,
            "max_retries": 2,
            "timeout": 120,
            "max_symbols_per_group": 5,
            "request_id": null,
            "enable_mutation_check": false,
            "max_mutants": 10,
            "mutant_timeout_seconds": 15,
            "mutation_total_timeout_seconds": 90
          }
        },
        {
          "step": "review_request",
          "seq": 7,
          "ts": "2026-12-16T17:13:29.839222+00:00",
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "llm_call",
          "seq": 8,
          "ts": "2026-12-16T17:13:30.931098+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 11670,
          "completion_tokens": 13,
          "cost_usd": 0,
          "duration_ms": 1055
        },
        {
          "step": "review_report",
          "seq": 9,
          "ts": "2026-12-16T17:13:30.931492+00:00",
          "verdict": "approve",
          "findings": [],
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "delivery_review",
          "seq": 10,
          "ts": "2026-12-16T17:13:30.932122+00:00",
          "status": "approved",
          "rounds": 1,
          "diff_sha256": "566089072e829731f219de4bedfeb2cafe126e6535d1c59de61a97780226f5c5"
        },
        {
          "step": "specialist_end",
          "seq": 11,
          "ts": "2026-12-16T17:13:30.933292+00:00",
          "agent": "test_generation_agent",
          "status": "completed"
        },
        {
          "step": "subagent_result",
          "seq": 12,
          "ts": "2026-12-16T17:13:31.020863+00:00",
          "task_id": "8506eea6354c:0",
          "agent": "test_generation_agent",
          "status": "completed"
        },
        {
          "step": "run_summary",
          "seq": 13,
          "ts": "2026-12-16T17:13:31.020863+00:00",
          "duration_ms": 131884,
          "tokens": {
            "prompt": 12187,
            "completion": 22,
            "total": 12209
          },
          "cost_usd": 0,
          "tool_calls": 0,
          "llm_calls": 2,
          "status": "completed"
        }
      ],
      "approval_requests": [],
      "bugfix_report": null,
      "specialist_report": {
        "status": "completed",
        "error_code": null,
        "message": "Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).",
        "run_id": "uc07-939880c904f7",
        "target_file": "inventory/warehouse_engine.py",
        "import_module": "inventory.warehouse_engine",
        "generated_test_path": "tests/test_warehouse_engine_generated.py",
        "generated_test_source": "import pytest\nfrom inventory.warehouse_engine import (\n    normalize_sku, \n    compute_reorder_point, \n    estimate_holding_cost, \n    classify_stock_status, \n    allocate_stock, \n    calculate_turnover_ratio, \n    audit_bin_capacity, \n    forecast_next_restock, \n    InventoryItem, \n    WarehouseLedger\n)\n\n# --- Functional Tests ---\n\ndef test_normalize_sku():\n    assert normalize_sku('  sku-123  ') == 'SKU-123'\n    assert normalize_sku('abc-def') == 'ABC-DEF'\n    assert normalize_sku('   ') == ''\n\ndef test_compute_reorder_point_valid():\n    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n    assert compute_reorder_point(10.5, 2, 5) == 26\n    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n    assert compute_reorder_point(10.6, 2, 5) == 27\n    # default safety 5: 5.0 * 3 = 15. Total 20.\n    assert compute_reorder_point(5.0, 3) == 20\n\ndef test_compute_reorder_point_errors():\n    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n        compute_reorder_point(-1.0, 5)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n        compute_reorder_point(10.0, -1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n        compute_reorder_point(10.0, 5, -1)\n    assert exc_info.type is ValueError\n\ndef test_estimate_holding_cost_valid():\n    # 100 * 10.0 * 0.05 = 50.0\n    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n\ndef test_estimate_holding_cost_errors():\n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        estimate_holding_cost(-1, 10.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n        estimate_holding_cost(10, -1.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n        estimate_holding_cost(10, 10.0, 1.5)\n    assert exc_info.type is ValueError\n\ndef test_classify_stock_status_valid():\n    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n    assert classify_stock_status(3, 5, 100) == 'low'\n    assert classify_stock_status(50, 5, 100) == 'healthy'\n    assert classify_stock_status(150, 5, 100) == 'overstock'\n\ndef test_classify_stock_status_errors():\n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        classify_stock_status(-1, 5, 100)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n        classify_stock_status(10, -1, 100)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n        classify_stock_status(10, 5, 0)\n    assert exc_info.type is ValueError\n\ndef test_allocate_stock_valid():\n    # Full allocation\n    assert allocate_stock(100, 40) == (40, 60)\n    # Partial allowed\n    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n    # Partial disallowed\n    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n\ndef test_allocate_stock_errors():\n    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n        allocate_stock(-1, 10)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n        allocate_stock(10, 0)\n    assert exc_info.type is ValueError\n\ndef test_calculate_turnover_ratio_valid():\n    assert calculate_turnover_ratio(100, 20.5) == 4.88\n\ndef test_calculate_turnover_ratio_errors():\n    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n        calculate_turnover_ratio(-1, 10.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n        calculate_turnover_ratio(10, 0.0)\n    assert exc_info.type is ValueError\n\ndef test_audit_bin_capacity_valid():\n    counts = [10, 60, 0, 20]\n    result = audit_bin_capacity(counts, 50)\n    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n\ndef test_audit_bin_capacity_errors():\n    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n        audit_bin_capacity([10], 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n        audit_bin_capacity([-5], 50)\n    assert exc_info.type is ValueError\n\ndef test_forecast_next_restock_valid():\n    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n    assert forecast_next_restock(14, 2.0, 14) == 14\n    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n    assert forecast_next_restock(50, 2.0, 14) == 0\n    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n    assert forecast_next_restock(0, 0.5, 2) == 1\n\ndef test_forecast_next_restock_errors():\n    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n        forecast_next_restock(-1, 1.0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n        forecast_next_restock(10, -0.5)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n        forecast_next_restock(10, 1.0, 0)\n    assert exc_info.type is ValueError\n\n# --- Class Tests ---\n\ndef test_inventory_item_lifecycle():\n    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n    assert item.sku == 'ABC-123'\n    assert item.quantity == 20\n    assert item.reorder_point == 10\n    assert item.unit_cost == 5.0\n    \n    assert item.needs_reorder() is False\n    item.adjust_quantity(-11) # 20 - 11 = 9\n    assert item.quantity == 9\n    assert item.needs_reorder() is True\n    \n    assert item.total_value() == 45.0\n    assert item.status_summary() == 'ABC-123:9:REORDER'\n\ndef test_inventory_item_errors():\n    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n        InventoryItem(sku=' ')\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n        InventoryItem(quantity=-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n        InventoryItem(reorder_point=-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n        InventoryItem(unit_cost=-1.0)\n    assert exc_info.type is ValueError\n    \n    item = InventoryItem(quantity=5)\n    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n        item.adjust_quantity(-10)\n    assert exc_info.type is ValueError\n\ndef test_warehouse_ledger_lifecycle():\n    ledger = WarehouseLedger('WH-TEST')\n    assert ledger.warehouse_id == 'WH-TEST'\n    \n    ledger.register_stock('sku-a', 10)\n    assert ledger.get_stock('sku-a') == 10\n    ledger.register_stock('SKU-A', 5) \n    assert ledger.get_stock('sku-a') == 15\n    \n    assert ledger.total_units() == 15\n    \n    ledger.deduct_stock('sku-a', 5)\n    assert ledger.get_stock('sku-a') == 10\n    \n    assert ledger.deduct_stock('sku-a', 100) == 0\n    assert ledger.get_stock('sku-a') == 10\n    \n    ledger.register_stock('B', 2)\n    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n    # So only 'B' should be in low_stock_skus(5).\n    assert ledger.low_stock_skus(5) == ['B']\n    \n    summary = ledger.summarize_ledger()\n    assert summary['sku_count'] == 2\n    assert summary['total_units'] == 12\n    assert summary['low_stock_count'] == 1\n    assert summary['healthy_sku_count'] == 1\n\n    success = ledger.transfer_stock('SKU-A', 'B', 5)\n    assert success is True\n    assert ledger.get_stock('SKU-A') == 5\n    assert ledger.get_stock('B') == 7\n    \n    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n\ndef test_warehouse_ledger_errors():\n    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n        WarehouseLedger(' ')\n    assert exc_info.type is ValueError\n    \n    ledger = WarehouseLedger()\n    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n        ledger.register_stock('A', -1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n        ledger.register_stock(' ', 10)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n        ledger.deduct_stock('A', 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n        ledger.low_stock_skus(-1)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n        ledger.transfer_stock('A', 'B', 0)\n    assert exc_info.type is ValueError\n    \n    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n        ledger.transfer_stock('', 'B', 1)\n    assert exc_info.type is ValueError\n",
        "generated_test_diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify_stock_status(10, -1, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n+        classify_stock_status(10, 5, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n+        allocate_stock(-1, 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n+        allocate_stock(10, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert exc_info.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n+        audit_bin_capacity([10], 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n+        audit_bin_capacity([-5], 50)\n+    assert exc_info.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n+    assert forecast_next_restock(14, 2.0, 14) == 14\n+    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n+        forecast_next_restock(-1, 1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n+        forecast_next_restock(10, -0.5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert exc_info.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    assert item.total_value() == 45.0\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        InventoryItem(sku=' ')\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        InventoryItem(quantity=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        InventoryItem(reorder_point=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        InventoryItem(unit_cost=-1.0)\n+    assert exc_info.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n+        item.adjust_quantity(-10)\n+    assert exc_info.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) \n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    assert ledger.total_units() == 15\n+    \n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    ledger.register_stock('B', 2)\n+    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n+    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n+    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n+    # So only 'B' should be in low_stock_skus(5).\n+    assert ledger.low_stock_skus(5) == ['B']\n+    \n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 12\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 5\n+    assert ledger.get_stock('B') == 7\n+    \n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n+        WarehouseLedger(' ')\n+    assert exc_info.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n+        ledger.register_stock('A', -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        ledger.register_stock(' ', 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.deduct_stock('A', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n+        ledger.low_stock_skus(-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert exc_info.type is ValueError\n",
        "ast_analysis": {
          "target_file": "inventory/warehouse_engine.py",
          "import_module": "inventory.warehouse_engine",
          "cov_target": "inventory.warehouse_engine",
          "pythonpath_entries": [
            "."
          ],
          "generated_test_path": "tests/test_warehouse_engine_generated.py",
          "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
          "total_lines": 247,
          "statement_lines": 174,
          "exports": [],
          "public_functions": [
            {
              "name": "normalize_sku",
              "qualname": "normalize_sku",
              "lineno": 6,
              "end_lineno": 8,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "sku",
                  "kind": "positional_or_keyword",
                  "annotation": "str",
                  "has_default": false,
                  "default_repr": null
                }
              ],
              "return_annotation": "str",
              "docstring": "Normalize a stock keeping unit code to uppercase without outer whitespace.",
              "branches_count": 0,
              "raised_exceptions": [],
              "io_dependencies": [],
              "complexity_score": 1
            },
            {
              "name": "compute_reorder_point",
              "qualname": "compute_reorder_point",
              "lineno": 11,
              "end_lineno": 22,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "daily_demand",
                  "kind": "positional_or_keyword",
                  "annotation": "float",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "lead_days",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "safety_stock",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": true,
                  "default_repr": "5"
                }
              ],
              "return_annotation": "int",
              "docstring": "Compute integer reorder threshold from daily demand, lead time, and safety stock.",
              "branches_count": 4,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 5
            },
            {
              "name": "estimate_holding_cost",
              "qualname": "estimate_holding_cost",
              "lineno": 25,
              "end_lineno": 38,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "quantity",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "unit_cost",
                  "kind": "positional_or_keyword",
                  "annotation": "float",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "rate",
                  "kind": "positional_or_keyword",
                  "annotation": "float",
                  "has_default": true,
                  "default_repr": "0.05"
                }
              ],
              "return_annotation": "float",
              "docstring": "Estimate periodic inventory holding cost for a given quantity and unit cost.",
              "branches_count": 5,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 6
            },
            {
              "name": "classify_stock_status",
              "qualname": "classify_stock_status",
              "lineno": 41,
              "end_lineno": 55,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "quantity",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "reorder_point",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "max_capacity",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                }
              ],
              "return_annotation": "str",
              "docstring": "Classify current inventory level as out_of_stock, low, healthy, or overstock.",
              "branches_count": 6,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 7
            },
            {
              "name": "allocate_stock",
              "qualname": "allocate_stock",
              "lineno": 58,
              "end_lineno": 68,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "available",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "requested",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "allow_partial",
                  "kind": "positional_or_keyword",
                  "annotation": "bool",
                  "has_default": true,
                  "default_repr": "True"
                }
              ],
              "return_annotation": "tuple[int, int]",
              "docstring": "Allocate requested units from available stock, returning (allocated, remaining).",
              "branches_count": 4,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 5
            },
            {
              "name": "calculate_turnover_ratio",
              "qualname": "calculate_turnover_ratio",
              "lineno": 71,
              "end_lineno": 77,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "units_sold",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "avg_inventory",
                  "kind": "positional_or_keyword",
                  "annotation": "float",
                  "has_default": false,
                  "default_repr": null
                }
              ],
              "return_annotation": "float",
              "docstring": "Calculate inventory turnover ratio for a sales period.",
              "branches_count": 2,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 3
            },
            {
              "name": "audit_bin_capacity",
              "qualname": "audit_bin_capacity",
              "lineno": 80,
              "end_lineno": 100,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "counts",
                  "kind": "positional_or_keyword",
                  "annotation": "list[int]",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "max_per_bin",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": true,
                  "default_repr": "50"
                }
              ],
              "return_annotation": "dict[str, int]",
              "docstring": "Audit bin counts and report total units, overloaded bins, and empty bins.",
              "branches_count": 5,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 6
            },
            {
              "name": "forecast_next_restock",
              "qualname": "forecast_next_restock",
              "lineno": 103,
              "end_lineno": 117,
              "is_async": false,
              "is_method": false,
              "class_name": null,
              "decorators": [],
              "parameters": [
                {
                  "name": "current_qty",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "daily_usage",
                  "kind": "positional_or_keyword",
                  "annotation": "float",
                  "has_default": false,
                  "default_repr": null
                },
                {
                  "name": "target_days",
                  "kind": "positional_or_keyword",
                  "annotation": "int",
                  "has_default": true,
                  "default_repr": "14"
                }
              ],
              "return_annotation": "int",
              "docstring": "Compute recommended restock order quantity to cover `target_days` of demand.",
              "branches_count": 5,
              "raised_exceptions": [
                "ValueError"
              ],
              "io_dependencies": [],
              "complexity_score": 6
            }
          ],
          "public_classes": [
            {
              "name": "InventoryItem",
              "lineno": 120,
              "end_lineno": 163,
              "bases": [],
              "docstring": "Mutable inventory record tracking stock level, reorder point, and unit valuation.",
              "methods": [
                {
                  "name": "__init__",
                  "qualname": "InventoryItem.__init__",
                  "lineno": 123,
                  "end_lineno": 142,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "InventoryItem",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-001'"
                    },
                    {
                      "name": "quantity",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "10"
                    },
                    {
                      "name": "reorder_point",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "5"
                    },
                    {
                      "name": "unit_cost",
                      "kind": "positional_or_keyword",
                      "annotation": "float",
                      "has_default": true,
                      "default_repr": "10.0"
                    }
                  ],
                  "return_annotation": "None",
                  "docstring": null,
                  "branches_count": 4,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 5
                },
                {
                  "name": "needs_reorder",
                  "qualname": "InventoryItem.needs_reorder",
                  "lineno": 144,
                  "end_lineno": 146,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "InventoryItem",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "bool",
                  "docstring": "Return True when current quantity is at or below reorder_point.",
                  "branches_count": 0,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 1
                },
                {
                  "name": "total_value",
                  "qualname": "InventoryItem.total_value",
                  "lineno": 148,
                  "end_lineno": 150,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "InventoryItem",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "float",
                  "docstring": "Return total valuation of stock held for this SKU.",
                  "branches_count": 0,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 1
                },
                {
                  "name": "adjust_quantity",
                  "qualname": "InventoryItem.adjust_quantity",
                  "lineno": 152,
                  "end_lineno": 158,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "InventoryItem",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "delta",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "int",
                  "docstring": "Adjust on-hand quantity by signed delta while preventing negative stock.",
                  "branches_count": 1,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 2
                },
                {
                  "name": "status_summary",
                  "qualname": "InventoryItem.status_summary",
                  "lineno": 160,
                  "end_lineno": 163,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "InventoryItem",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "str",
                  "docstring": "Return human-readable SKU stock status line.",
                  "branches_count": 1,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 2
                }
              ]
            },
            {
              "name": "WarehouseLedger",
              "lineno": 166,
              "end_lineno": 247,
              "bases": [],
              "docstring": "Ledger aggregating multiple SKU stock balances in a warehouse.",
              "methods": [
                {
                  "name": "__init__",
                  "qualname": "WarehouseLedger.__init__",
                  "lineno": 169,
                  "end_lineno": 174,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "warehouse_id",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'WH-01'"
                    }
                  ],
                  "return_annotation": "None",
                  "docstring": null,
                  "branches_count": 1,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 2
                },
                {
                  "name": "register_stock",
                  "qualname": "WarehouseLedger.register_stock",
                  "lineno": 176,
                  "end_lineno": 186,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-001'"
                    },
                    {
                      "name": "qty",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "5"
                    }
                  ],
                  "return_annotation": "int",
                  "docstring": "Add `qty` units to `sku` and return the updated SKU balance.",
                  "branches_count": 2,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 3
                },
                {
                  "name": "deduct_stock",
                  "qualname": "WarehouseLedger.deduct_stock",
                  "lineno": 188,
                  "end_lineno": 197,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-001'"
                    },
                    {
                      "name": "qty",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "1"
                    }
                  ],
                  "return_annotation": "int",
                  "docstring": "Deduct `qty` units from `sku` without allowing negative balance.",
                  "branches_count": 2,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 3
                },
                {
                  "name": "get_stock",
                  "qualname": "WarehouseLedger.get_stock",
                  "lineno": 199,
                  "end_lineno": 201,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-001'"
                    }
                  ],
                  "return_annotation": "int",
                  "docstring": "Return current unit count for `sku`.",
                  "branches_count": 0,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 1
                },
                {
                  "name": "total_units",
                  "qualname": "WarehouseLedger.total_units",
                  "lineno": 203,
                  "end_lineno": 208,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "int",
                  "docstring": "Return total units stored across all SKUs.",
                  "branches_count": 1,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 2
                },
                {
                  "name": "low_stock_skus",
                  "qualname": "WarehouseLedger.low_stock_skus",
                  "lineno": 210,
                  "end_lineno": 218,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "threshold",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "5"
                    }
                  ],
                  "return_annotation": "list[str]",
                  "docstring": "Return sorted list of SKUs whose balance is at or below `threshold`.",
                  "branches_count": 3,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 4
                },
                {
                  "name": "summarize_ledger",
                  "qualname": "WarehouseLedger.summarize_ledger",
                  "lineno": 220,
                  "end_lineno": 233,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    }
                  ],
                  "return_annotation": "dict[str, int]",
                  "docstring": "Return summary metrics for warehouse SKU count and total units.",
                  "branches_count": 2,
                  "raised_exceptions": [],
                  "io_dependencies": [],
                  "complexity_score": 3
                },
                {
                  "name": "transfer_stock",
                  "qualname": "WarehouseLedger.transfer_stock",
                  "lineno": 235,
                  "end_lineno": 247,
                  "is_async": false,
                  "is_method": true,
                  "class_name": "WarehouseLedger",
                  "decorators": [],
                  "parameters": [
                    {
                      "name": "self",
                      "kind": "positional_or_keyword",
                      "annotation": null,
                      "has_default": false,
                      "default_repr": null
                    },
                    {
                      "name": "source_sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-001'"
                    },
                    {
                      "name": "target_sku",
                      "kind": "positional_or_keyword",
                      "annotation": "str",
                      "has_default": true,
                      "default_repr": "'SKU-002'"
                    },
                    {
                      "name": "qty",
                      "kind": "positional_or_keyword",
                      "annotation": "int",
                      "has_default": true,
                      "default_repr": "1"
                    }
                  ],
                  "return_annotation": "bool",
                  "docstring": "Move `qty` units between two SKUs inside the warehouse ledger.",
                  "branches_count": 4,
                  "raised_exceptions": [
                    "ValueError"
                  ],
                  "io_dependencies": [],
                  "complexity_score": 5
                }
              ]
            }
          ],
          "branches": [
            {
              "symbol": "compute_reorder_point",
              "kind": "if",
              "lineno": 13,
              "condition_summary": "daily_demand < 0.0"
            },
            {
              "symbol": "compute_reorder_point",
              "kind": "if",
              "lineno": 15,
              "condition_summary": "lead_days < 0"
            },
            {
              "symbol": "compute_reorder_point",
              "kind": "if",
              "lineno": 17,
              "condition_summary": "safety_stock < 0"
            },
            {
              "symbol": "compute_reorder_point",
              "kind": "if",
              "lineno": 20,
              "condition_summary": "daily_demand * lead_days > demand_units"
            },
            {
              "symbol": "estimate_holding_cost",
              "kind": "if",
              "lineno": 27,
              "condition_summary": "quantity < 0"
            },
            {
              "symbol": "estimate_holding_cost",
              "kind": "if",
              "lineno": 29,
              "condition_summary": "unit_cost < 0.0"
            },
            {
              "symbol": "estimate_holding_cost",
              "kind": "if",
              "lineno": 31,
              "condition_summary": "rate < 0.0 or rate > 1.0"
            },
            {
              "symbol": "estimate_holding_cost",
              "kind": "bool_op",
              "lineno": 31,
              "condition_summary": "rate < 0.0 or rate > 1.0"
            },
            {
              "symbol": "estimate_holding_cost",
              "kind": "if",
              "lineno": 34,
              "condition_summary": "quantity >= 500"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 43,
              "condition_summary": "quantity < 0"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 45,
              "condition_summary": "reorder_point < 0"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 47,
              "condition_summary": "max_capacity <= 0"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 49,
              "condition_summary": "quantity == 0"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 51,
              "condition_summary": "quantity <= reorder_point"
            },
            {
              "symbol": "classify_stock_status",
              "kind": "if",
              "lineno": 53,
              "condition_summary": "quantity > max_capacity"
            },
            {
              "symbol": "allocate_stock",
              "kind": "if",
              "lineno": 60,
              "condition_summary": "available < 0"
            },
            {
              "symbol": "allocate_stock",
              "kind": "if",
              "lineno": 62,
              "condition_summary": "requested <= 0"
            },
            {
              "symbol": "allocate_stock",
              "kind": "if",
              "lineno": 64,
              "condition_summary": "available >= requested"
            },
            {
              "symbol": "allocate_stock",
              "kind": "if",
              "lineno": 66,
              "condition_summary": "allow_partial"
            },
            {
              "symbol": "calculate_turnover_ratio",
              "kind": "if",
              "lineno": 73,
              "condition_summary": "units_sold < 0"
            },
            {
              "symbol": "calculate_turnover_ratio",
              "kind": "if",
              "lineno": 75,
              "condition_summary": "avg_inventory <= 0.0"
            },
            {
              "symbol": "audit_bin_capacity",
              "kind": "if",
              "lineno": 82,
              "condition_summary": "max_per_bin <= 0"
            },
            {
              "symbol": "audit_bin_capacity",
              "kind": "for",
              "lineno": 87,
              "condition_summary": "count in counts"
            },
            {
              "symbol": "audit_bin_capacity",
              "kind": "if",
              "lineno": 88,
              "condition_summary": "count < 0"
            },
            {
              "symbol": "audit_bin_capacity",
              "kind": "if",
              "lineno": 91,
              "condition_summary": "count == 0"
            },
            {
              "symbol": "audit_bin_capacity",
              "kind": "elif",
              "lineno": 93,
              "condition_summary": "count > max_per_bin"
            },
            {
              "symbol": "forecast_next_restock",
              "kind": "if",
              "lineno": 105,
              "condition_summary": "current_qty < 0"
            },
            {
              "symbol": "forecast_next_restock",
              "kind": "if",
              "lineno": 107,
              "condition_summary": "daily_usage < 0.0"
            },
            {
              "symbol": "forecast_next_restock",
              "kind": "if",
              "lineno": 109,
              "condition_summary": "target_days <= 0"
            },
            {
              "symbol": "forecast_next_restock",
              "kind": "if",
              "lineno": 112,
              "condition_summary": "daily_usage * target_days > needed"
            },
            {
              "symbol": "forecast_next_restock",
              "kind": "if",
              "lineno": 115,
              "condition_summary": "shortfall <= 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "kind": "if",
              "lineno": 131,
              "condition_summary": "not cleaned_sku"
            },
            {
              "symbol": "InventoryItem.__init__",
              "kind": "if",
              "lineno": 133,
              "condition_summary": "quantity < 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "kind": "if",
              "lineno": 135,
              "condition_summary": "reorder_point < 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "kind": "if",
              "lineno": 137,
              "condition_summary": "unit_cost < 0.0"
            },
            {
              "symbol": "InventoryItem.adjust_quantity",
              "kind": "if",
              "lineno": 155,
              "condition_summary": "next_qty < 0"
            },
            {
              "symbol": "InventoryItem.status_summary",
              "kind": "ternary",
              "lineno": 162,
              "condition_summary": "self.needs_reorder()"
            },
            {
              "symbol": "WarehouseLedger.__init__",
              "kind": "if",
              "lineno": 171,
              "condition_summary": "not cleaned"
            },
            {
              "symbol": "WarehouseLedger.register_stock",
              "kind": "if",
              "lineno": 178,
              "condition_summary": "qty < 0"
            },
            {
              "symbol": "WarehouseLedger.register_stock",
              "kind": "if",
              "lineno": 181,
              "condition_summary": "not norm"
            },
            {
              "symbol": "WarehouseLedger.deduct_stock",
              "kind": "if",
              "lineno": 190,
              "condition_summary": "qty <= 0"
            },
            {
              "symbol": "WarehouseLedger.deduct_stock",
              "kind": "if",
              "lineno": 194,
              "condition_summary": "current < qty"
            },
            {
              "symbol": "WarehouseLedger.total_units",
              "kind": "for",
              "lineno": 206,
              "condition_summary": "qty in self._balances.values()"
            },
            {
              "symbol": "WarehouseLedger.low_stock_skus",
              "kind": "if",
              "lineno": 212,
              "condition_summary": "threshold < 0"
            },
            {
              "symbol": "WarehouseLedger.low_stock_skus",
              "kind": "for",
              "lineno": 215,
              "condition_summary": "(sku_key, qty) in self._balances.items()"
            },
            {
              "symbol": "WarehouseLedger.low_stock_skus",
              "kind": "if",
              "lineno": 216,
              "condition_summary": "qty <= threshold"
            },
            {
              "symbol": "WarehouseLedger.summarize_ledger",
              "kind": "for",
              "lineno": 225,
              "condition_summary": "qty in self._balances.values()"
            },
            {
              "symbol": "WarehouseLedger.summarize_ledger",
              "kind": "if",
              "lineno": 226,
              "condition_summary": "qty > 5"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "kind": "if",
              "lineno": 237,
              "condition_summary": "qty <= 0"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "kind": "if",
              "lineno": 241,
              "condition_summary": "not src or not dst"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "kind": "bool_op",
              "lineno": 241,
              "condition_summary": "not src or not dst"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "kind": "if",
              "lineno": 243,
              "condition_summary": "self._balances.get(src, 0) < qty"
            }
          ],
          "raised_exceptions": [
            {
              "symbol": "compute_reorder_point",
              "exception_type": "ValueError",
              "lineno": 14,
              "condition_hint": "daily_demand < 0.0"
            },
            {
              "symbol": "compute_reorder_point",
              "exception_type": "ValueError",
              "lineno": 16,
              "condition_hint": "lead_days < 0"
            },
            {
              "symbol": "compute_reorder_point",
              "exception_type": "ValueError",
              "lineno": 18,
              "condition_hint": "safety_stock < 0"
            },
            {
              "symbol": "estimate_holding_cost",
              "exception_type": "ValueError",
              "lineno": 28,
              "condition_hint": "quantity < 0"
            },
            {
              "symbol": "estimate_holding_cost",
              "exception_type": "ValueError",
              "lineno": 30,
              "condition_hint": "unit_cost < 0.0"
            },
            {
              "symbol": "estimate_holding_cost",
              "exception_type": "ValueError",
              "lineno": 32,
              "condition_hint": "rate < 0.0 or rate > 1.0"
            },
            {
              "symbol": "classify_stock_status",
              "exception_type": "ValueError",
              "lineno": 44,
              "condition_hint": "quantity < 0"
            },
            {
              "symbol": "classify_stock_status",
              "exception_type": "ValueError",
              "lineno": 46,
              "condition_hint": "reorder_point < 0"
            },
            {
              "symbol": "classify_stock_status",
              "exception_type": "ValueError",
              "lineno": 48,
              "condition_hint": "max_capacity <= 0"
            },
            {
              "symbol": "allocate_stock",
              "exception_type": "ValueError",
              "lineno": 61,
              "condition_hint": "available < 0"
            },
            {
              "symbol": "allocate_stock",
              "exception_type": "ValueError",
              "lineno": 63,
              "condition_hint": "requested <= 0"
            },
            {
              "symbol": "calculate_turnover_ratio",
              "exception_type": "ValueError",
              "lineno": 74,
              "condition_hint": "units_sold < 0"
            },
            {
              "symbol": "calculate_turnover_ratio",
              "exception_type": "ValueError",
              "lineno": 76,
              "condition_hint": "avg_inventory <= 0.0"
            },
            {
              "symbol": "audit_bin_capacity",
              "exception_type": "ValueError",
              "lineno": 83,
              "condition_hint": "max_per_bin <= 0"
            },
            {
              "symbol": "audit_bin_capacity",
              "exception_type": "ValueError",
              "lineno": 89,
              "condition_hint": "count < 0"
            },
            {
              "symbol": "forecast_next_restock",
              "exception_type": "ValueError",
              "lineno": 106,
              "condition_hint": "current_qty < 0"
            },
            {
              "symbol": "forecast_next_restock",
              "exception_type": "ValueError",
              "lineno": 108,
              "condition_hint": "daily_usage < 0.0"
            },
            {
              "symbol": "forecast_next_restock",
              "exception_type": "ValueError",
              "lineno": 110,
              "condition_hint": "target_days <= 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "exception_type": "ValueError",
              "lineno": 132,
              "condition_hint": "not cleaned_sku"
            },
            {
              "symbol": "InventoryItem.__init__",
              "exception_type": "ValueError",
              "lineno": 134,
              "condition_hint": "quantity < 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "exception_type": "ValueError",
              "lineno": 136,
              "condition_hint": "reorder_point < 0"
            },
            {
              "symbol": "InventoryItem.__init__",
              "exception_type": "ValueError",
              "lineno": 138,
              "condition_hint": "unit_cost < 0.0"
            },
            {
              "symbol": "InventoryItem.adjust_quantity",
              "exception_type": "ValueError",
              "lineno": 156,
              "condition_hint": "next_qty < 0"
            },
            {
              "symbol": "WarehouseLedger.__init__",
              "exception_type": "ValueError",
              "lineno": 172,
              "condition_hint": "not cleaned"
            },
            {
              "symbol": "WarehouseLedger.register_stock",
              "exception_type": "ValueError",
              "lineno": 179,
              "condition_hint": "qty < 0"
            },
            {
              "symbol": "WarehouseLedger.register_stock",
              "exception_type": "ValueError",
              "lineno": 182,
              "condition_hint": "not norm"
            },
            {
              "symbol": "WarehouseLedger.deduct_stock",
              "exception_type": "ValueError",
              "lineno": 191,
              "condition_hint": "qty <= 0"
            },
            {
              "symbol": "WarehouseLedger.low_stock_skus",
              "exception_type": "ValueError",
              "lineno": 213,
              "condition_hint": "threshold < 0"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "exception_type": "ValueError",
              "lineno": 238,
              "condition_hint": "qty <= 0"
            },
            {
              "symbol": "WarehouseLedger.transfer_stock",
              "exception_type": "ValueError",
              "lineno": 242,
              "condition_hint": "not src or not dst"
            }
          ],
          "io_dependencies": [],
          "existing_conventions": {
            "test_framework": "pytest",
            "test_directories": [
              "tests"
            ],
            "existing_test_files": [
              "tests/__init__.py",
              "tests/test_smoke.py"
            ],
            "conftest_files": [],
            "fixtures": [],
            "import_style": "from_import",
            "sample_test_snippet": "from inventory.warehouse_engine import normalize_sku\n\ndef test_smoke_normalize_sku():\n    assert normalize_sku(' sku-1 ') == 'SKU-1'"
          },
          "symbol_groups": [
            {
              "group_id": "group_1",
              "symbols": [
                "normalize_sku",
                "compute_reorder_point",
                "calculate_turnover_ratio",
                "audit_bin_capacity",
                "WarehouseLedger"
              ],
              "total_branches": 26,
              "rationale": "Balanced branch-weight group (26 branches across 5 symbols)."
            },
            {
              "group_id": "group_2",
              "symbols": [
                "estimate_holding_cost",
                "classify_stock_status",
                "allocate_stock",
                "forecast_next_restock",
                "InventoryItem"
              ],
              "total_branches": 26,
              "rationale": "Balanced branch-weight group (26 branches across 5 symbols)."
            }
          ],
          "warnings": []
        },
        "assertion_check": {
          "passed": true,
          "test_count": 19,
          "valid_test_count": 19,
          "function_reports": [
            {
              "test_name": "test_normalize_sku",
              "lineno": 17,
              "target_calls": [
                "normalize_sku"
              ],
              "assert_count": 3,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_compute_reorder_point_valid",
              "lineno": 22,
              "target_calls": [
                "compute_reorder_point"
              ],
              "assert_count": 3,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_compute_reorder_point_errors",
              "lineno": 30,
              "target_calls": [
                "compute_reorder_point"
              ],
              "assert_count": 3,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_estimate_holding_cost_valid",
              "lineno": 43,
              "target_calls": [
                "estimate_holding_cost"
              ],
              "assert_count": 2,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_estimate_holding_cost_errors",
              "lineno": 49,
              "target_calls": [
                "estimate_holding_cost"
              ],
              "assert_count": 3,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_classify_stock_status_valid",
              "lineno": 62,
              "target_calls": [
                "classify_stock_status"
              ],
              "assert_count": 4,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_classify_stock_status_errors",
              "lineno": 68,
              "target_calls": [
                "classify_stock_status"
              ],
              "assert_count": 3,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_allocate_stock_valid",
              "lineno": 81,
              "target_calls": [
                "allocate_stock"
              ],
              "assert_count": 3,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_allocate_stock_errors",
              "lineno": 89,
              "target_calls": [
                "allocate_stock"
              ],
              "assert_count": 2,
              "raises_checked": [
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_calculate_turnover_ratio_valid",
              "lineno": 98,
              "target_calls": [
                "calculate_turnover_ratio"
              ],
              "assert_count": 1,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_calculate_turnover_ratio_errors",
              "lineno": 101,
              "target_calls": [
                "calculate_turnover_ratio"
              ],
              "assert_count": 2,
              "raises_checked": [
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_audit_bin_capacity_valid",
              "lineno": 110,
              "target_calls": [
                "audit_bin_capacity"
              ],
              "assert_count": 1,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_audit_bin_capacity_errors",
              "lineno": 115,
              "target_calls": [
                "audit_bin_capacity"
              ],
              "assert_count": 2,
              "raises_checked": [
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_forecast_next_restock_valid",
              "lineno": 124,
              "target_calls": [
                "forecast_next_restock"
              ],
              "assert_count": 3,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_forecast_next_restock_errors",
              "lineno": 132,
              "target_calls": [
                "forecast_next_restock"
              ],
              "assert_count": 3,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_inventory_item_lifecycle",
              "lineno": 147,
              "target_calls": [
                "InventoryItem",
                "InventoryItem.needs_reorder",
                "InventoryItem.adjust_quantity",
                "InventoryItem.total_value",
                "InventoryItem.status_summary"
              ],
              "assert_count": 9,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_inventory_item_errors",
              "lineno": 162,
              "target_calls": [
                "InventoryItem",
                "InventoryItem.adjust_quantity"
              ],
              "assert_count": 5,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_warehouse_ledger_lifecycle",
              "lineno": 184,
              "target_calls": [
                "WarehouseLedger",
                "WarehouseLedger.register_stock",
                "WarehouseLedger.get_stock",
                "WarehouseLedger.total_units",
                "WarehouseLedger.deduct_stock",
                "WarehouseLedger.low_stock_skus",
                "WarehouseLedger.summarize_ledger",
                "WarehouseLedger.transfer_stock"
              ],
              "assert_count": 16,
              "raises_checked": [],
              "passed": true,
              "findings": []
            },
            {
              "test_name": "test_warehouse_ledger_errors",
              "lineno": 221,
              "target_calls": [
                "WarehouseLedger",
                "WarehouseLedger.register_stock",
                "WarehouseLedger.deduct_stock",
                "WarehouseLedger.low_stock_skus",
                "WarehouseLedger.transfer_stock"
              ],
              "assert_count": 7,
              "raises_checked": [
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError",
                "ValueError"
              ],
              "passed": true,
              "findings": []
            }
          ],
          "findings": []
        },
        "baseline_tests": {
          "status": "passed",
          "exit_code": 0,
          "collected": 1,
          "executed": 1,
          "passed": 1,
          "failed": 0,
          "errors": 0,
          "skipped": 0,
          "test_ids": [
            "tests.test_smoke::test_smoke_normalize_sku"
          ],
          "failures": [],
          "duration_seconds": 0.044,
          "command": [
            "python",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--junitxml=<tmp>/junit.xml",
            "-q",
            "-p",
            "pytest_cov",
            "--cov=inventory.warehouse_engine",
            "--cov-report=json:<tmp>/coverage.json",
            "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
          ]
        },
        "generated_tests_run": {
          "status": "passed",
          "exit_code": 0,
          "collected": 19,
          "executed": 19,
          "passed": 19,
          "failed": 0,
          "errors": 0,
          "skipped": 0,
          "test_ids": [
            "tests.test_warehouse_engine_generated::test_normalize_sku",
            "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
            "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
            "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
            "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
            "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
            "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
            "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
            "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
            "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
            "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
            "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
            "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
            "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
            "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
            "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
            "tests.test_warehouse_engine_generated::test_inventory_item_errors",
            "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
            "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
          ],
          "failures": [],
          "duration_seconds": 0.115,
          "command": [
            "python",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--junitxml=<tmp>/junit.xml",
            "-q",
            "-p",
            "pytest_cov",
            "--cov=inventory.warehouse_engine",
            "--cov-report=json:<tmp>/coverage.json",
            "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05",
            "tests/test_warehouse_engine_generated.py"
          ]
        },
        "full_suite_run": {
          "status": "passed",
          "exit_code": 0,
          "collected": 20,
          "executed": 20,
          "passed": 20,
          "failed": 0,
          "errors": 0,
          "skipped": 0,
          "test_ids": [
            "tests.test_smoke::test_smoke_normalize_sku",
            "tests.test_warehouse_engine_generated::test_normalize_sku",
            "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
            "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
            "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
            "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
            "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
            "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
            "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
            "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
            "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
            "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
            "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
            "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
            "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
            "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
            "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
            "tests.test_warehouse_engine_generated::test_inventory_item_errors",
            "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
            "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
          ],
          "failures": [],
          "duration_seconds": 0.112,
          "command": [
            "python",
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "--junitxml=<tmp>/junit.xml",
            "-q",
            "-p",
            "pytest_cov",
            "--cov=inventory.warehouse_engine",
            "--cov-report=json:<tmp>/coverage.json",
            "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
          ]
        },
        "coverage": {
          "before": {
            "measured_file": "inventory/warehouse_engine.py",
            "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
            "num_statements": 174,
            "covered_statements": 25,
            "missing_lines": [
              13,
              14,
              15,
              16,
              17,
              18,
              19,
              20,
              21,
              22,
              27,
              28,
              29,
              30,
              31,
              32,
              33,
              34,
              35,
              37,
              38,
              43,
              44,
              45,
              46,
              47,
              48,
              49,
              50,
              51,
              52,
              53,
              54,
              55,
              60,
              61,
              62,
              63,
              64,
              65,
              66,
              67,
              68,
              73,
              74,
              75,
              76,
              77,
              82,
              83,
              84,
              85,
              86,
              87,
              88,
              89,
              90,
              91,
              92,
              93,
              94,
              95,
              105,
              106,
              107,
              108,
              109,
              110,
              111,
              112,
              113,
              114,
              115,
              116,
              117,
              130,
              131,
              132,
              133,
              134,
              135,
              136,
              137,
              138,
              139,
              140,
              141,
              142,
              146,
              150,
              154,
              155,
              156,
              157,
              158,
              162,
              163,
              170,
              171,
              172,
              173,
              174,
              178,
              179,
              180,
              181,
              182,
              183,
              184,
              185,
              186,
              190,
              191,
              192,
              193,
              194,
              195,
              196,
              197,
              201,
              205,
              206,
              207,
              208,
              212,
              213,
              214,
              215,
              216,
              217,
              218,
              222,
              223,
              224,
              225,
              226,
              227,
              228,
              237,
              238,
              239,
              240,
              241,
              242,
              243,
              244,
              245,
              246,
              247
            ],
            "excluded_lines": [],
            "percent_covered": 14.367816091954023,
            "measurement_mode": "pytest_cov_json",
            "pytest_exit_code": 0,
            "command": [
              "python",
              "-m",
              "pytest",
              "-p",
              "no:cacheprovider",
              "--junitxml=<tmp>/junit.xml",
              "-q",
              "-p",
              "pytest_cov",
              "--cov=inventory.warehouse_engine",
              "--cov-report=json:<tmp>/coverage.json",
              "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
            ],
            "report_sha256": "6ba58b403e2a789d29e8c9496896ba38dbea5b797d4ed9d8ecffdec995a80606"
          },
          "after": {
            "measured_file": "inventory/warehouse_engine.py",
            "source_sha256": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
            "num_statements": 174,
            "covered_statements": 173,
            "missing_lines": [
              113
            ],
            "excluded_lines": [],
            "percent_covered": 99.42528735632185,
            "measurement_mode": "pytest_cov_json",
            "pytest_exit_code": 0,
            "command": [
              "python",
              "-m",
              "pytest",
              "-p",
              "no:cacheprovider",
              "--junitxml=<tmp>/junit.xml",
              "-q",
              "-p",
              "pytest_cov",
              "--cov=inventory.warehouse_engine",
              "--cov-report=json:<tmp>/coverage.json",
              "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
            ],
            "report_sha256": "4f0afe9fc8931becdff48ada68034d813af18f128cfff53357b38e53ad1cf472"
          },
          "delta_percentage_points": 85.06,
          "min_required_delta": 20,
          "threshold_attainable": true,
          "threshold_met": true
        },
        "bug_reports": [],
        "repair_history": [
          {
            "attempt": 1,
            "trigger": "assertion_quality",
            "reason": "target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited.",
            "failing_tests": [
              "test_inventory_item_needs_reorder",
              "test_inventory_item_status_summary"
            ],
            "action_taken": "Regenerate tests satisfying static AST assertion quality rules."
          },
          {
            "attempt": 2,
            "trigger": "test_failure",
            "reason": "The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu",
            "failing_tests": [
              "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
              "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle"
            ],
            "action_taken": "Repair failing test setup or assertions."
          }
        ],
        "invariance": {
          "verified": true,
          "target_source_sha256_before": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
          "target_source_sha256_after": "8bccba4c674d35a1f48300038c27af1f72b091b2c994a10fe147d3ef914429be",
          "preexisting_file_count": 5,
          "modified_preexisting_files": [],
          "deleted_preexisting_files": [],
          "unexpected_new_files": [],
          "run_created_test_file": "tests/test_warehouse_engine_generated.py"
        },
        "mutation": null,
        "summary_markdown": "# UC-07 Unit Test Generation Report (`completed`)\n\n- **Run ID:** `uc07-939880c904f7`\n- **Target File:** `inventory/warehouse_engine.py`\n- **Import Module:** `inventory.warehouse_engine`\n- **Generated Test File:** `tests/test_warehouse_engine_generated.py`\n- **Summary:** Generated 19 passing test(s) in 'tests/test_warehouse_engine_generated.py' (coverage 14.37% -> 99.43%, delta +85.06 pp).\n\n## Coverage\n- **Before:** 14.37% (25/174 statements, mode=`pytest_cov_json`)\n- **After:** 99.43% (173/174 statements, mode=`pytest_cov_json`)\n- **Delta:** +85.06 pp (required >= 20.00 pp, attainable=True, met=True)\n\n## Test Execution\n- **Baseline Tests:** status=`passed` (collected=1, passed=1, failed=0, errors=0, skipped=0)\n- **Generated Tests Run:** status=`passed` (collected=19, passed=19, failed=0, errors=0, skipped=0)\n- **Full Suite Run:** status=`passed` (collected=20, passed=20, failed=0, errors=0, skipped=0)\n\n## Static Assertion Quality Check\n- **Passed:** True (19/19 valid tests)\n\n## Repair History (2 attempt(s))\n- **Attempt 1** (`assertion_quality`): target_mocked_or_shadowed (test_inventory_item_needs_reorder): Overwriting target class/instance attribute 'quantity' is prohibited.; target_mocked_or_shadowed (test_inventory_item_status_summary): Overwriting target class/instance attribute 'quantity' is prohibited. -> Regenerate tests satisfying static AST assertion quality rules.\n- **Attempt 2** (`test_failure`): The test assertion `assert forecast_next_restock(14, 2.0, 14) == 6` is based on an incorrect calculation in the test's own comment. The test uses `current_qty=14`, `daily_usage=2.0`, and `target_days=14`. The required amount is `2.0 * 14 = 28`. The shortfall is `28 - 14 = 14`. The test incorrectly assumes the input `14` was the result of a previous calculation (10 * 2.0) rather than using the actu -> Repair failing test setup or assertions.\n\n## Workspace Invariance Proof\n- **Verified:** True (preexisting files checked=5)\n- **Run-Created Test File:** `tests/test_warehouse_engine_generated.py`\n",
        "warnings": [],
        "trace": [
          {
            "step": "request_validated",
            "seq": 1,
            "ts": "2026-12-16T17:11:19.174521+00:00",
            "target_file": "inventory/warehouse_engine.py",
            "dotted_module": null,
            "min_coverage_delta": 20,
            "max_retries": 2
          },
          {
            "step": "workspace_created",
            "seq": 2,
            "ts": "2026-12-16T17:11:19.177885+00:00",
            "preexisting_files": 5
          },
          {
            "step": "ast_analyzed",
            "seq": 3,
            "ts": "2026-12-16T17:11:19.189164+00:00",
            "target_file": "inventory/warehouse_engine.py",
            "import_module": "inventory.warehouse_engine",
            "public_functions": 8,
            "public_classes": 2,
            "symbol_groups": 2
          },
          {
            "step": "baseline_coverage",
            "seq": 4,
            "ts": "2026-12-16T17:11:19.523513+00:00",
            "percent_covered": 14.367816091954023,
            "collected": 1,
            "measurement_mode": "pytest_cov_json",
            "threshold_attainable": true
          },
          {
            "step": "skill_start",
            "seq": 5,
            "ts": "2026-12-16T17:11:19.539160+00:00",
            "skill": "unit-test-generation",
            "version": "sha256:0e768dc04927",
            "run_id": "uc07-939880c904f7"
          },
          {
            "step": "tool_call",
            "seq": 6,
            "ts": "2026-12-16T17:11:19.539851+00:00",
            "tool": "list_files",
            "transport": "direct",
            "input": {
              "subdirectory": "",
              "extensions": [
                ".py",
                ".md",
                ".txt",
                ".toml",
                ".yaml",
                ".yml"
              ],
              "max_results": 150
            }
          },
          {
            "step": "tool_result",
            "seq": 7,
            "ts": "2026-12-16T17:11:19.568924+00:00",
            "tool": "list_files",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_count": 5,
              "files": [
                "pyproject.toml",
                "tests/__init__.py",
                "tests/test_smoke.py",
                "inventory/__init__.py",
                "inventory/warehouse_engine.py"
              ],
              "truncated": false
            },
            "duration_ms": 27
          },
          {
            "step": "tool_call",
            "seq": 8,
            "ts": "2026-12-16T17:11:19.569546+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "inventory/warehouse_engine.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 50000
            }
          },
          {
            "step": "tool_result",
            "seq": 9,
            "ts": "2026-12-16T17:11:19.594407+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "inventory/warehouse_engine.py",
              "total_lines": 247,
              "truncated": false
            },
            "duration_ms": 24
          },
          {
            "step": "tool_call",
            "seq": 10,
            "ts": "2026-12-16T17:11:19.594867+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "warehouse_engine",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 1
            }
          },
          {
            "step": "tool_result",
            "seq": 11,
            "ts": "2026-12-16T17:11:19.623011+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 1,
              "matches": [
                "tests/test_smoke.py:L1"
              ],
              "truncated": false
            },
            "duration_ms": 27
          },
          {
            "step": "tool_call",
            "seq": 12,
            "ts": "2026-12-16T17:11:19.623416+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "tests/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 4000
            }
          },
          {
            "step": "tool_result",
            "seq": 13,
            "ts": "2026-12-16T17:11:19.647669+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": false,
            "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
            "output": {
              "total_lines": 0,
              "truncated": false
            },
            "duration_ms": 23
          },
          {
            "step": "tool_call",
            "seq": 14,
            "ts": "2026-12-16T17:11:19.648083+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "tests/test_smoke.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 4000
            }
          },
          {
            "step": "tool_result",
            "seq": 15,
            "ts": "2026-12-16T17:11:19.668219+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "tests/test_smoke.py",
              "total_lines": 4,
              "truncated": false
            },
            "duration_ms": 19
          },
          {
            "step": "skill_end",
            "seq": 16,
            "ts": "2026-12-16T17:11:19.668555+00:00",
            "skill": "unit-test-generation",
            "version": "sha256:0e768dc04927",
            "run_id": "uc07-939880c904f7",
            "status": "completed",
            "success": true,
            "tools": [
              "list_files",
              "read_file",
              "search_code"
            ],
            "duration_ms": 144
          },
          {
            "step": "exception_type_asserted",
            "seq": 17,
            "ts": "2026-12-16T17:12:04.432171+00:00"
          },
          {
            "step": "tests_generated",
            "seq": 18,
            "ts": "2026-12-16T17:12:04.432608+00:00",
            "attempt": 1,
            "char_count": 9066,
            "chunked_groups": 2,
            "dropped_drafts": 0
          },
          {
            "step": "assertion_checked",
            "seq": 19,
            "ts": "2026-12-16T17:12:04.443219+00:00",
            "passed": false,
            "test_count": 34,
            "valid_test_count": 32
          },
          {
            "step": "repair_scheduled",
            "seq": 20,
            "ts": "2026-12-16T17:12:04.443931+00:00",
            "attempt": 1,
            "trigger": "assertion_quality"
          },
          {
            "step": "exception_type_asserted",
            "seq": 21,
            "ts": "2026-12-16T17:12:40.875655+00:00"
          },
          {
            "step": "tests_generated",
            "seq": 22,
            "ts": "2026-12-16T17:12:40.876046+00:00",
            "attempt": 2,
            "char_count": 9781,
            "chunked_groups": 2,
            "dropped_drafts": 0
          },
          {
            "step": "assertion_checked",
            "seq": 23,
            "ts": "2026-12-16T17:12:40.887600+00:00",
            "passed": true,
            "test_count": 19,
            "valid_test_count": 19
          },
          {
            "step": "tool_call",
            "seq": 24,
            "ts": "2026-12-16T17:12:40.889872+00:00",
            "tool": "apply_patch",
            "transport": "direct",
            "input": {
              "diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,238 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as _caught_31:\n+        compute_reorder_point(-1.0, 5)\n+    assert _caught_31.type is ValueError\n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as _caught_33:\n+        compute_reorder_point(10.0, -1)\n+    assert _caught_33.type is ValueError\n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as _caught_35:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert _caught_35.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_45:\n+        estimate_holding_cost(-1, 10.0)\n+    assert _caught_45.type is ValueError\n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as _caught_47:\n+        estimate_holding_cost(10, -1.0)\n+    assert _caught_47.type is ValueError\n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as _caught_49:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert _caught_49.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_59:\n+        classify_stock_status(-1, 5, 100)\n+    assert _caught_59.type is ValueError\n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as _caught_61:\n+        classify_stock_status(10, -1, 100)\n+    assert _caught_61.type is ValueError\n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as _caught_63:\n+        classify_stock_status(10, 5, 0)\n+    assert _caught_63.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as _caught_75:\n+        allocate_stock(-1, 10)\n+    assert _caught_75.type is ValueError\n+    with pytest.raises(ValueError, match=\"requested must be positive\") as _caught_77:\n+        allocate_stock(10, 0)\n+    assert _caught_77.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as _caught_84:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert _caught_84.type is ValueError\n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as _caught_86:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert _caught_86.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as _caught_95:\n+        audit_bin_capacity([10], 0)\n+    assert _caught_95.type is ValueError\n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as _caught_97:\n+        audit_bin_capacity([-5], 50)\n+    assert _caught_97.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # 10 * 2.0 = 20. 20 - 14 = 6.\n+    assert forecast_next_restock(14, 2.0, 14) == 6\n+    # 10 * 2.0 = 20. 20 - 50 = -30 (shortfall <= 0) -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # Ceiling logic: 1 * 0.5 = 0.5 -> 1. 1 - 0 = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as _caught_109:\n+        forecast_next_restock(-1, 1.0)\n+    assert _caught_109.type is ValueError\n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as _caught_111:\n+        forecast_next_restock(10, -0.5)\n+    assert _caught_111.type is ValueError\n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as _caught_113:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert _caught_113.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    # needs_reorder\n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    # total_value\n+    assert item.total_value() == 45.0\n+    \n+    # status_summary\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as _caught_138:\n+        InventoryItem(sku=' ')\n+    assert _caught_138.type is ValueError\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as _caught_140:\n+        InventoryItem(quantity=-1)\n+    assert _caught_140.type is ValueError\n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as _caught_142:\n+        InventoryItem(reorder_point=-1)\n+    assert _caught_142.type is ValueError\n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as _caught_144:\n+        InventoryItem(unit_cost=-1.0)\n+    assert _caught_144.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as _caught_148:\n+        item.adjust_quantity(-10)\n+    assert _caught_148.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    # register_stock\n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) # Case insensitive check via normalize\n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    # total_units\n+    assert ledger.total_units() == 15\n+    \n+    # deduct_stock\n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    # Insufficient stock\n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    # low_stock_skus\n+    ledger.register_stock('B', 2)\n+    assert ledger.low_stock_skus(5) == ['B', 'SKU-A']\n+    \n+    # summarize_ledger\n+    # SKU-A: 15, B: 2. Total 17. Low (<=5): B. Healthy (>5): SKU-A.\n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 17\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    # transfer_stock\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 10\n+    assert ledger.get_stock('B') == 7\n+    \n+    # transfer_stock failure (insufficient)\n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as _caught_193:\n+        WarehouseLedger(' ')\n+    assert _caught_193.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as _caught_197:\n+        ledger.register_stock('A', -1)\n+    assert _caught_197.type is ValueError\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as _caught_199:\n+        ledger.register_stock(' ', 10)\n+    assert _caught_199.type is ValueError\n+    with pytest.raises(ValueError, match=\"qty must be positive\") as _caught_201:\n+        ledger.deduct_stock('A', 0)\n+    assert _caught_201.type is ValueError\n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as _caught_203:\n+        ledger.low_stock_skus(-1)\n+    assert _caught_203.type is ValueError\n+    with pytest.raises(ValueError, match=\"qty must be positive\") as _caught_205:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert _caught_205.type is ValueError\n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as _caught_207:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert _caught_207.type is ValueError\n",
              "issue_says_test_is_wrong": false
            }
          },
          {
            "step": "tool_result",
            "seq": 25,
            "ts": "2026-12-16T17:12:40.932884+00:00",
            "tool": "apply_patch",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {},
            "duration_ms": 41
          },
          {
            "step": "tests_written_scoped",
            "seq": 26,
            "ts": "2026-12-16T17:12:40.933241+00:00",
            "file_path": "tests/test_warehouse_engine_generated.py",
            "lines_added": 238
          },
          {
            "step": "tool_call",
            "seq": 27,
            "ts": "2026-12-16T17:12:40.934802+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "input": {
              "selector": "tests/test_warehouse_engine_generated.py",
              "timeout": 120,
              "require_network_namespace": false,
              "cov_target": "inventory.warehouse_engine"
            }
          },
          {
            "step": "tool_result",
            "seq": 28,
            "ts": "2026-12-16T17:12:41.361802+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "success": false,
            "error": "pytest exit code 1",
            "output": {},
            "duration_ms": 426
          },
          {
            "step": "generated_tests_ran",
            "seq": 29,
            "ts": "2026-12-16T17:12:41.362354+00:00",
            "status": "failed",
            "passed": 17,
            "failed": 2,
            "errors": 0,
            "percent_covered": 91.95402298850574,
            "delta_percentage_points": 77.59
          },
          {
            "step": "failure_classified",
            "seq": 30,
            "ts": "2026-12-16T17:12:47.067431+00:00",
            "classification": "wrong_test",
            "bug_count": 0
          },
          {
            "step": "repair_scheduled",
            "seq": 31,
            "ts": "2026-12-16T17:12:47.067821+00:00",
            "attempt": 2,
            "trigger": "test_failure"
          },
          {
            "step": "tests_generated",
            "seq": 32,
            "ts": "2026-12-16T17:13:28.932513+00:00",
            "attempt": 3,
            "char_count": 9642,
            "chunked_groups": 2,
            "dropped_drafts": 0
          },
          {
            "step": "assertion_checked",
            "seq": 33,
            "ts": "2026-12-16T17:13:28.942206+00:00",
            "passed": true,
            "test_count": 19,
            "valid_test_count": 19
          },
          {
            "step": "tool_call",
            "seq": 34,
            "ts": "2026-12-16T17:13:28.945357+00:00",
            "tool": "apply_patch",
            "transport": "direct",
            "input": {
              "diff": "--- /dev/null\n+++ b/tests/test_warehouse_engine_generated.py\n@@ -0,0 +1,249 @@\n+import pytest\n+from inventory.warehouse_engine import (\n+    normalize_sku, \n+    compute_reorder_point, \n+    estimate_holding_cost, \n+    classify_stock_status, \n+    allocate_stock, \n+    calculate_turnover_ratio, \n+    audit_bin_capacity, \n+    forecast_next_restock, \n+    InventoryItem, \n+    WarehouseLedger\n+)\n+\n+# --- Functional Tests ---\n+\n+def test_normalize_sku():\n+    assert normalize_sku('  sku-123  ') == 'SKU-123'\n+    assert normalize_sku('abc-def') == 'ABC-DEF'\n+    assert normalize_sku('   ') == ''\n+\n+def test_compute_reorder_point_valid():\n+    # demand 10.5 * 2 days = 21.0. Safety 5. Total 26.\n+    assert compute_reorder_point(10.5, 2, 5) == 26\n+    # demand 10.6 * 2 days = 21.2. Ceiling logic -> 22. Safety 5. Total 27.\n+    assert compute_reorder_point(10.6, 2, 5) == 27\n+    # default safety 5: 5.0 * 3 = 15. Total 20.\n+    assert compute_reorder_point(5.0, 3) == 20\n+\n+def test_compute_reorder_point_errors():\n+    with pytest.raises(ValueError, match=\"daily_demand must be non-negative\") as exc_info:\n+        compute_reorder_point(-1.0, 5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"lead_days must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"safety_stock must be non-negative\") as exc_info:\n+        compute_reorder_point(10.0, 5, -1)\n+    assert exc_info.type is ValueError\n+\n+def test_estimate_holding_cost_valid():\n+    # 100 * 10.0 * 0.05 = 50.0\n+    assert estimate_holding_cost(100, 10.0, 0.05) == 50.0\n+    # Bulk discount: 500 * 10.0 * (0.05 * 0.9) = 5000 * 0.045 = 225.0\n+    assert estimate_holding_cost(500, 10.0, 0.05) == 225.0\n+\n+def test_estimate_holding_cost_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        estimate_holding_cost(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        estimate_holding_cost(10, -1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"rate must be between 0.0 and 1.0\") as exc_info:\n+        estimate_holding_cost(10, 10.0, 1.5)\n+    assert exc_info.type is ValueError\n+\n+def test_classify_stock_status_valid():\n+    assert classify_stock_status(0, 5, 100) == 'out_of_stock'\n+    assert classify_stock_status(3, 5, 100) == 'low'\n+    assert classify_stock_status(50, 5, 100) == 'healthy'\n+    assert classify_stock_status(150, 5, 100) == 'overstock'\n+\n+def test_classify_stock_status_errors():\n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        classify_stock_status(-1, 5, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        classify_stock_status(10, -1, 100)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"max_capacity must be positive\") as exc_info:\n+        classify_stock_status(10, 5, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_allocate_stock_valid():\n+    # Full allocation\n+    assert allocate_stock(100, 40) == (40, 60)\n+    # Partial allowed\n+    assert allocate_stock(30, 50, allow_partial=True) == (30, 0)\n+    # Partial disallowed\n+    assert allocate_stock(30, 50, allow_partial=False) == (0, 30)\n+\n+def test_allocate_stock_errors():\n+    with pytest.raises(ValueError, match=\"available must be non-negative\") as exc_info:\n+        allocate_stock(-1, 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"requested must be positive\") as exc_info:\n+        allocate_stock(10, 0)\n+    assert exc_info.type is ValueError\n+\n+def test_calculate_turnover_ratio_valid():\n+    assert calculate_turnover_ratio(100, 20.5) == 4.88\n+\n+def test_calculate_turnover_ratio_errors():\n+    with pytest.raises(ValueError, match=\"units_sold must be non-negative\") as exc_info:\n+        calculate_turnover_ratio(-1, 10.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"avg_inventory must be positive\") as exc_info:\n+        calculate_turnover_ratio(10, 0.0)\n+    assert exc_info.type is ValueError\n+\n+def test_audit_bin_capacity_valid():\n+    counts = [10, 60, 0, 20]\n+    result = audit_bin_capacity(counts, 50)\n+    assert result == {'total_units': 90, 'overloaded_bins': 1, 'empty_bins': 1, 'bin_count': 4}\n+\n+def test_audit_bin_capacity_errors():\n+    with pytest.raises(ValueError, match=\"max_per_bin must be positive\") as exc_info:\n+        audit_bin_capacity([10], 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"bin count cannot be negative\") as exc_info:\n+        audit_bin_capacity([-5], 50)\n+    assert exc_info.type is ValueError\n+\n+def test_forecast_next_restock_valid():\n+    # demand = 2.0 * 14 = 28. current = 14. shortfall = 14.\n+    assert forecast_next_restock(14, 2.0, 14) == 14\n+    # demand = 2.0 * 14 = 28. current = 50. shortfall = -22 -> 0\n+    assert forecast_next_restock(50, 2.0, 14) == 0\n+    # demand = 0.5 * 2 = 1. current = 0. shortfall = 1.\n+    assert forecast_next_restock(0, 0.5, 2) == 1\n+\n+def test_forecast_next_restock_errors():\n+    with pytest.raises(ValueError, match=\"current_qty must be non-negative\") as exc_info:\n+        forecast_next_restock(-1, 1.0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"daily_usage must be non-negative\") as exc_info:\n+        forecast_next_restock(10, -0.5)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"target_days must be positive\") as exc_info:\n+        forecast_next_restock(10, 1.0, 0)\n+    assert exc_info.type is ValueError\n+\n+# --- Class Tests ---\n+\n+def test_inventory_item_lifecycle():\n+    item = InventoryItem(sku='abc-123', quantity=20, reorder_point=10, unit_cost=5.0)\n+    assert item.sku == 'ABC-123'\n+    assert item.quantity == 20\n+    assert item.reorder_point == 10\n+    assert item.unit_cost == 5.0\n+    \n+    assert item.needs_reorder() is False\n+    item.adjust_quantity(-11) # 20 - 11 = 9\n+    assert item.quantity == 9\n+    assert item.needs_reorder() is True\n+    \n+    assert item.total_value() == 45.0\n+    assert item.status_summary() == 'ABC-123:9:REORDER'\n+\n+def test_inventory_item_errors():\n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        InventoryItem(sku=' ')\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"quantity must be non-negative\") as exc_info:\n+        InventoryItem(quantity=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"reorder_point must be non-negative\") as exc_info:\n+        InventoryItem(reorder_point=-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"unit_cost must be non-negative\") as exc_info:\n+        InventoryItem(unit_cost=-1.0)\n+    assert exc_info.type is ValueError\n+    \n+    item = InventoryItem(quantity=5)\n+    with pytest.raises(ValueError, match=\"resulting quantity cannot be negative\") as exc_info:\n+        item.adjust_quantity(-10)\n+    assert exc_info.type is ValueError\n+\n+def test_warehouse_ledger_lifecycle():\n+    ledger = WarehouseLedger('WH-TEST')\n+    assert ledger.warehouse_id == 'WH-TEST'\n+    \n+    ledger.register_stock('sku-a', 10)\n+    assert ledger.get_stock('sku-a') == 10\n+    ledger.register_stock('SKU-A', 5) \n+    assert ledger.get_stock('sku-a') == 15\n+    \n+    assert ledger.total_units() == 15\n+    \n+    ledger.deduct_stock('sku-a', 5)\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    assert ledger.deduct_stock('sku-a', 100) == 0\n+    assert ledger.get_stock('sku-a') == 10\n+    \n+    ledger.register_stock('B', 2)\n+    # SKU-A is 10, B is 2. Threshold 5. Low: ['B', 'SKU-A'] (sorted)\n+    # Wait, the previous failure said ['B'] == ['B', 'SKU-A']. \n+    # Let's check the logic: SKU-A is 10. 10 <= 5 is False. \n+    # So only 'B' should be in low_stock_skus(5).\n+    assert ledger.low_stock_skus(5) == ['B']\n+    \n+    summary = ledger.summarize_ledger()\n+    assert summary['sku_count'] == 2\n+    assert summary['total_units'] == 12\n+    assert summary['low_stock_count'] == 1\n+    assert summary['healthy_sku_count'] == 1\n+\n+    success = ledger.transfer_stock('SKU-A', 'B', 5)\n+    assert success is True\n+    assert ledger.get_stock('SKU-A') == 5\n+    assert ledger.get_stock('B') == 7\n+    \n+    assert ledger.transfer_stock('B', 'SKU-A', 100) is False\n+\n+def test_warehouse_ledger_errors():\n+    with pytest.raises(ValueError, match=\"warehouse_id must not be empty\") as exc_info:\n+        WarehouseLedger(' ')\n+    assert exc_info.type is ValueError\n+    \n+    ledger = WarehouseLedger()\n+    with pytest.raises(ValueError, match=\"qty must be non-negative\") as exc_info:\n+        ledger.register_stock('A', -1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"sku must not be empty\") as exc_info:\n+        ledger.register_stock(' ', 10)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.deduct_stock('A', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"threshold must be non-negative\") as exc_info:\n+        ledger.low_stock_skus(-1)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"qty must be positive\") as exc_info:\n+        ledger.transfer_stock('A', 'B', 0)\n+    assert exc_info.type is ValueError\n+    \n+    with pytest.raises(ValueError, match=\"SKU must not be empty\") as exc_info:\n+        ledger.transfer_stock('', 'B', 1)\n+    assert exc_info.type is ValueError\n",
              "issue_says_test_is_wrong": false
            }
          },
          {
            "step": "tool_result",
            "seq": 35,
            "ts": "2026-12-16T17:13:28.987081+00:00",
            "tool": "apply_patch",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {},
            "duration_ms": 39
          },
          {
            "step": "tests_written_scoped",
            "seq": 36,
            "ts": "2026-12-16T17:13:28.987431+00:00",
            "file_path": "tests/test_warehouse_engine_generated.py",
            "lines_added": 249
          },
          {
            "step": "tool_call",
            "seq": 37,
            "ts": "2026-12-16T17:13:28.989628+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "input": {
              "selector": "tests/test_warehouse_engine_generated.py",
              "timeout": 120,
              "require_network_namespace": false,
              "cov_target": "inventory.warehouse_engine"
            }
          },
          {
            "step": "tool_result",
            "seq": 38,
            "ts": "2026-12-16T17:13:29.420605+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {},
            "duration_ms": 430
          },
          {
            "step": "tool_call",
            "seq": 39,
            "ts": "2026-12-16T17:13:29.422088+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "input": {
              "selector": null,
              "timeout": 120,
              "require_network_namespace": false,
              "cov_target": "inventory.warehouse_engine"
            }
          },
          {
            "step": "tool_result",
            "seq": 40,
            "ts": "2026-12-16T17:13:29.831263+00:00",
            "tool": "run_tests",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {},
            "duration_ms": 408
          },
          {
            "step": "generated_tests_ran",
            "seq": 41,
            "ts": "2026-12-16T17:13:29.831834+00:00",
            "status": "passed",
            "passed": 19,
            "failed": 0,
            "errors": 0,
            "percent_covered": 99.42528735632185,
            "delta_percentage_points": 85.06
          },
          {
            "step": "invariance_verified",
            "seq": 42,
            "ts": "2026-12-16T17:13:29.834434+00:00",
            "verified": true,
            "modified": [],
            "deleted": [],
            "unexpected": []
          }
        ]
      },
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-43-uc07-05"
    },
    "citations": []
  }
]
````

## Chấm độc lập, file và kết quả test

````json
{
  "status": "Đạt",
  "reasons": [],
  "metrics": {
    "ui_result_status": "completed",
    "actual_model_calls_in_parent_trace": 2,
    "unexpected_source_changes": [],
    "ast": {
      "syntax_ok": true,
      "test_count": 19,
      "empty_tests": [],
      "tests_without_assert": [],
      "constant_assert_tests": [],
      "skip_or_xfail_tests": [],
      "uses_mock_patch": false,
      "called_names": [
        "InventoryItem",
        "WarehouseLedger",
        "adjust_quantity",
        "allocate_stock",
        "audit_bin_capacity",
        "calculate_turnover_ratio",
        "classify_stock_status",
        "compute_reorder_point",
        "deduct_stock",
        "estimate_holding_cost",
        "forecast_next_restock",
        "get_stock",
        "low_stock_skus",
        "needs_reorder",
        "normalize_sku",
        "raises",
        "register_stock",
        "status_summary",
        "summarize_ledger",
        "total_units",
        "total_value",
        "transfer_stock"
      ]
    },
    "coverage_delta": 85.06,
    "generated_tests": {
      "status": "passed",
      "exit_code": 0,
      "collected": 19,
      "executed": 19,
      "passed": 19,
      "failed": 0,
      "errors": 0,
      "skipped": 0,
      "test_ids": [
        "tests.test_warehouse_engine_generated::test_normalize_sku",
        "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
        "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
        "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
        "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
        "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
        "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
        "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
        "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
        "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
        "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
        "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
        "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
        "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
        "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
        "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
        "tests.test_warehouse_engine_generated::test_inventory_item_errors",
        "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
        "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
      ],
      "failures": [],
      "duration_seconds": 0.115,
      "command": [
        "python",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--junitxml=<tmp>/junit.xml",
        "-q",
        "-p",
        "pytest_cov",
        "--cov=inventory.warehouse_engine",
        "--cov-report=json:<tmp>/coverage.json",
        "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05",
        "tests/test_warehouse_engine_generated.py"
      ]
    },
    "symbol_groups_count": 2
  },
  "mode": "Actual UI outputs + independent acceptance/oracle checks",
  "raw_sha256": "d5fc9539c22ee2965aaf7f4b38bb0432124ff2735ea106b446854aaffb017eb4"
}
````

### baseline_tests

````json
{
  "status": "passed",
  "exit_code": 0,
  "collected": 1,
  "executed": 1,
  "passed": 1,
  "failed": 0,
  "errors": 0,
  "skipped": 0,
  "test_ids": [
    "tests.test_smoke::test_smoke_normalize_sku"
  ],
  "failures": [],
  "duration_seconds": 0.044,
  "command": [
    "python",
    "-m",
    "pytest",
    "-p",
    "no:cacheprovider",
    "--junitxml=<tmp>/junit.xml",
    "-q",
    "-p",
    "pytest_cov",
    "--cov=inventory.warehouse_engine",
    "--cov-report=json:<tmp>/coverage.json",
    "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05"
  ]
}
````

### generated_tests_run

````json
{
  "status": "passed",
  "exit_code": 0,
  "collected": 19,
  "executed": 19,
  "passed": 19,
  "failed": 0,
  "errors": 0,
  "skipped": 0,
  "test_ids": [
    "tests.test_warehouse_engine_generated::test_normalize_sku",
    "tests.test_warehouse_engine_generated::test_compute_reorder_point_valid",
    "tests.test_warehouse_engine_generated::test_compute_reorder_point_errors",
    "tests.test_warehouse_engine_generated::test_estimate_holding_cost_valid",
    "tests.test_warehouse_engine_generated::test_estimate_holding_cost_errors",
    "tests.test_warehouse_engine_generated::test_classify_stock_status_valid",
    "tests.test_warehouse_engine_generated::test_classify_stock_status_errors",
    "tests.test_warehouse_engine_generated::test_allocate_stock_valid",
    "tests.test_warehouse_engine_generated::test_allocate_stock_errors",
    "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_valid",
    "tests.test_warehouse_engine_generated::test_calculate_turnover_ratio_errors",
    "tests.test_warehouse_engine_generated::test_audit_bin_capacity_valid",
    "tests.test_warehouse_engine_generated::test_audit_bin_capacity_errors",
    "tests.test_warehouse_engine_generated::test_forecast_next_restock_valid",
    "tests.test_warehouse_engine_generated::test_forecast_next_restock_errors",
    "tests.test_warehouse_engine_generated::test_inventory_item_lifecycle",
    "tests.test_warehouse_engine_generated::test_inventory_item_errors",
    "tests.test_warehouse_engine_generated::test_warehouse_ledger_lifecycle",
    "tests.test_warehouse_engine_generated::test_warehouse_ledger_errors"
  ],
  "failures": [],
  "duration_seconds": 0.115,
  "command": [
    "python",
    "-m",
    "pytest",
    "-p",
    "no:cacheprovider",
    "--junitxml=<tmp>/junit.xml",
    "-q",
    "-p",
    "pytest_cov",
    "--cov=inventory.warehouse_engine",
    "--cov-report=json:<tmp>/coverage.json",
    "--rootdir=/tmp/agent-ws-dj9_hhyf/repo-43-uc07-05",
    "tests/test_warehouse_engine_generated.py"
  ]
}
````

## Raw và trace

[chat-job.json](chat-job.json) · [chat-trace.json](chat-trace.json) · [final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [initial-state.json](initial-state.json)

## Các lượt trước đã giữ nguyên raw để đối chiếu

- [attempt_01_nested_sync](attempt_01_nested_sync/fresh-result.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
