# UC-08 · ci-07 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "expected_category": "env_dependency",
  "actual_category": "env_dependency",
  "expected_test_id": null,
  "actual_test_id": "tests/test_media_processor.py::test_transcode_video_clip",
  "suspect_files": [
    "media/transcoder.py"
  ],
  "latency_ms": 0.32
}
```

[Báo cáo gốc](../../evidence/report_20261216T140917_017245.json) · [Trace](../../evidence/traces/20261216T140917_017245/uc08/ci-07.json)
