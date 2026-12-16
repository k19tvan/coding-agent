# UC-07 · UC07-03 · Chưa đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "case_run_id": "uc07-case-UC07-03-5835458f",
  "actual_status": "invalid_tests",
  "generated_test_count": 0,
  "collected": 0,
  "passed": 0,
  "failed": 0,
  "coverage_before": 13.924050632911392,
  "coverage_after": 13.924050632911392,
  "coverage_delta": 0.0,
  "bug_report_count": 0,
  "failures": [
    "Expected status 'completed', got 'invalid_tests' (assertion_quality_failed).",
    "Independent check_generated_test_source failed with 1 error(s).",
    "Generated test source has syntax error or zero test_* functions.",
    "Coverage delta 0.0 is below required minimum 20.0 pp.",
    "Expected 100% passing generated tests, got passed=0, failed=0, collected=0.",
    "Expected mocked I/O via unittest.mock.patch, none found in AST."
  ]
}
```

## Kết quả lượt trước

```json
{
  "case_run_id": "uc07-case-UC07-03-a6a78b4c",
  "actual_status": "failed",
  "generated_test_count": 0,
  "collected": 0,
  "passed": 0,
  "failed": 0,
  "coverage_before": 13.924050632911392,
  "coverage_after": 13.924050632911392,
  "coverage_delta": 0.0,
  "bug_report_count": 0,
  "failures": [
    "Expected status 'completed', got 'failed' (llm_api_error).",
    "Missing ast_analysis or generated_test_source.",
    "Generated test source has syntax error or zero test_* functions.",
    "Coverage delta 0.0 is below required minimum 20.0 pp.",
    "Expected 100% passing generated tests, got passed=0, failed=0, collected=0.",
    "Expected mocked I/O via unittest.mock.patch, none found in AST."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc07/UC07-03.json)
