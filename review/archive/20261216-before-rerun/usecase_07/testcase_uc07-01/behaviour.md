# UC-07 · UC07-01 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "case_run_id": "uc07-case-UC07-01-0a47c900",
  "actual_status": "completed",
  "generated_test_count": 21,
  "collected": 21,
  "passed": 21,
  "failed": 0,
  "coverage_before": 13.461538461538462,
  "coverage_after": 100.0,
  "coverage_delta": 86.54,
  "bug_report_count": 0,
  "failures": []
}
```

## Kết quả lượt trước

```json
{
  "case_run_id": "uc07-case-UC07-01-16232787",
  "actual_status": "failed",
  "generated_test_count": 0,
  "collected": 0,
  "passed": 0,
  "failed": 0,
  "coverage_before": 13.461538461538462,
  "coverage_after": 13.461538461538462,
  "coverage_delta": 0.0,
  "bug_report_count": 0,
  "failures": [
    "Expected status 'completed', got 'failed' (llm_api_error).",
    "Missing ast_analysis or generated_test_source.",
    "Generated test source has syntax error or zero test_* functions.",
    "Coverage delta 0.0 is below required minimum 20.0 pp.",
    "Expected 100% passing generated tests, got passed=0, failed=0, collected=0."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc07/UC07-01.json)
