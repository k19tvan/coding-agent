# UC-03 · bug-005 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "id": "bug-005",
  "provider": "openai_compatible",
  "model": "gemma-4-26b",
  "agent_status": "success",
  "stop_reason": "verified",
  "run_id": "7f5bcfe2289c",
  "resolved": true,
  "regressions": [],
  "integrity_violations": [],
  "iterations": 1
}
```

## Đối chiếu kỳ vọng

Lượt đầu bị chặn do provider rate limit. Lượt chạy lại với cùng model đã qua bộ chấm.

## Kết quả lượt trước

```json
{
  "resolved": false,
  "stop_reason": "provider_rate_limited",
  "regressions": [],
  "run_id": "b46f8b2bdc81"
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140901_35f544.json)

[Báo cáo gốc](../../evidence/uc03-bug-005-live-retry.json)
