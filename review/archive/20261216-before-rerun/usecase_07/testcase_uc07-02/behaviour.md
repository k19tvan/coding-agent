# UC-07 · UC07-02 · Chưa đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "case_run_id": "uc07-case-UC07-02-c3413a3b",
  "actual_status": "invalid_tests",
  "generated_test_count": 31,
  "collected": 31,
  "passed": 30,
  "failed": 1,
  "coverage_before": 13.043478260869565,
  "coverage_after": 98.55072463768116,
  "coverage_delta": 85.51,
  "bug_report_count": 0,
  "failures": [
    "Expected status 'completed', got 'invalid_tests' (tests_failed_after_retries).",
    "Expected 100% passing generated tests, got passed=30, failed=1, collected=31."
  ]
}
```

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc07/UC07-02.json)
