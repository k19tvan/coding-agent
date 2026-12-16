# UC-08 · ci-03 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "expected_category": "flaky",
  "actual_category": "flaky",
  "expected_test_id": null,
  "actual_test_id": "tests/test_async_worker.py::test_worker_channel_drain",
  "suspect_files": [
    "tests/test_async_worker.py",
    "worker.py"
  ],
  "latency_ms": 0.25
}
```

[Báo cáo gốc](../../evidence/report_20261216T140917_017245.json) · [Trace](../../evidence/traces/20261216T140917_017245/uc08/ci-03.json)
