# UC-08 · ci-01 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "expected_category": "code_bug",
  "actual_category": "code_bug",
  "expected_test_id": null,
  "actual_test_id": "tests/test_calculator.py::test_divide_by_zero",
  "suspect_files": [
    "calculator.py"
  ],
  "latency_ms": 0.96
}
```

[Báo cáo gốc](../../evidence/report_20261216T140917_017245.json) · [Trace](../../evidence/traces/20261216T140917_017245/uc08/ci-01.json)
