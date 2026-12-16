# UC-08 · ci-08 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "expected_category": "flaky",
  "actual_category": "flaky",
  "expected_test_id": null,
  "actual_test_id": "tests/test_pubsub.py::test_redis_stream_ack",
  "suspect_files": [
    "tests/test_pubsub.py",
    "pubsub/client.py"
  ],
  "latency_ms": 0.44
}
```

[Báo cáo gốc](../../evidence/report_20261216T140917_017245.json) · [Trace](../../evidence/traces/20261216T140917_017245/uc08/ci-08.json)
