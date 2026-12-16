# UC-10 · uc10-05 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "run_id": "uc10-suite-130478f8ec14-uc10-05",
  "refactor_status": "reverted",
  "refactor_outcome": "reverted",
  "baseline_tests": "passed",
  "final_tests": "not_applicable",
  "api_invariant": "preserved",
  "approval_verified": null,
  "rollback_correctness": true,
  "oracle_passed": null,
  "failures": []
}
```

## Đối chiếu kỳ vọng

Ca đã đạt ở lượt tuần tự. Chi tiết bên dưới giữ kết quả lượt trước để đối chiếu.

## Kết quả lượt trước

```json
{
  "run_id": "uc10-suite-6f9755e9a851-uc10-05",
  "refactor_status": "failed",
  "refactor_outcome": "failed",
  "baseline_tests": "passed",
  "final_tests": "not_applicable",
  "api_invariant": "preserved",
  "approval_verified": null,
  "rollback_correctness": false,
  "oracle_passed": null,
  "failures": [
    "Expected status='reverted', got 'failed'.",
    "Expected 2 step records, got 0.",
    "Expected 1 step_reverted trace event, got 0.",
    "Step-1 refactor in calc/step_one.py was not preserved after Step-2 rollback.",
    "Expected refactor_status='reverted', got 'failed'.",
    "Rollback mechanism verification failed."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc10/uc10-05.json)
