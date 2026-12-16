# UC-07 · UC07-04 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "case_run_id": "uc07-case-UC07-04-c3a19b4c",
  "actual_status": "bug_detected",
  "generated_test_count": 22,
  "collected": 22,
  "passed": 21,
  "failed": 1,
  "coverage_before": 14.754098360655737,
  "coverage_after": 100.0,
  "coverage_delta": 85.25,
  "bug_report_count": 1,
  "failures": []
}
```

## Kết quả lượt trước

```json
{
  "case_run_id": "uc07-case-UC07-04-c8fcbcf4",
  "actual_status": "failed",
  "generated_test_count": 0,
  "collected": 0,
  "passed": 0,
  "failed": 0,
  "coverage_before": 14.754098360655737,
  "coverage_after": 14.754098360655737,
  "coverage_delta": 0.0,
  "bug_report_count": 0,
  "failures": [
    "Expected status 'bug_detected', got 'failed' (llm_api_error).",
    "Missing ast_analysis or generated_test_source.",
    "Generated test source has syntax error or zero test_* functions.",
    "Coverage delta 0.0 is below required minimum 20.0 pp.",
    "Expected at least one BugReport, got 0.",
    "Expected at least 1 failing reproduction test preserved for seeded bug.",
    "No generated test source produced to verify against hidden fix."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc07/UC07-04.json)
