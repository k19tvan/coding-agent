# UC-07 · UC07-05 · Chưa đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "case_run_id": "uc07-case-UC07-05-39d15b09",
  "actual_status": "bug_detected",
  "generated_test_count": 19,
  "collected": 19,
  "passed": 18,
  "failed": 1,
  "coverage_before": 14.367816091954023,
  "coverage_after": 87.93103448275862,
  "coverage_delta": 73.56,
  "bug_report_count": 1,
  "failures": [
    "Expected status 'completed', got 'bug_detected' (Genuine source defect detected in WarehouseLedger.deduct_stock; reproduction test preserved in 'tests/test_warehouse_engine_generated.py'.).",
    "Expected 100% passing generated tests, got passed=18, failed=1, collected=19."
  ]
}
```

## Đối chiếu kỳ vọng

Agent trả `bug_detected`, còn bộ chấm kỳ vọng kết thúc `completed`. Hồ sơ không có bằng chứng bộ chấm xác nhận đây là lỗi thật.

## Kết quả lượt trước

```json
{
  "case_run_id": "uc07-case-UC07-05-53547c03",
  "actual_status": "completed",
  "generated_test_count": 37,
  "collected": 37,
  "passed": 37,
  "failed": 0,
  "coverage_before": 14.367816091954023,
  "coverage_after": 70.6896551724138,
  "coverage_delta": 56.32,
  "bug_report_count": 0,
  "failures": [
    "Symbol group 'group_3' (['compute_reorder_point', 'calculate_turnover_ratio', 'audit_bin_capacity', 'InventoryItem']) was not exercised in generated tests."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

## Ghi chú của lượt review trước

Trong lượt đầu model thật, 37 test sinh ra đều pass, coverage tăng từ 14,37% lên 70,69%. Bộ chấm không tìm thấy test thực thi nhóm gồm `compute_reorder_point`, `calculate_turnover_ratio`, `audit_bin_capacity` và `InventoryItem`. Mức tăng coverage đạt ngưỡng của đề tài, còn yêu cầu bao phủ nhóm của ca eval chưa đạt. [Trace lượt đầu](../../evidence/traces/20261216T140917_017245/uc07/UC07-05.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc07/UC07-05.json)
