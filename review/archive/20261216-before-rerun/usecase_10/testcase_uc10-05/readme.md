# UC-10 · uc10-05

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc10_safe_refactor.jsonl](../../../backend/evals/cases_uc10_safe_refactor.jsonl#L5).

## Đầu vào thực tế

```json
{
  "goal": "Multi-step refactor of calc/step_one.py and calc/step_two.py to extract private helpers.",
  "scope_paths": [
    "calc"
  ],
  "target_symbol": null,
  "new_symbol_name": null,
  "allow_api_change": false,
  "strict_api_invariance": true,
  "max_steps": 4
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Runner dựng workspace Git tạm rồi gọi `run_safe_refactor(RefactorRequest(...))`. Bộ chấm chủ động gây test lỗi ở bước 2 để xác minh rollback.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_refactor_status": "reverted",
  "refactor_outcome": "reverted",
  "expected_api_invariant": "preserved",
  "expect_approval_gate": false,
  "expect_rollback": true,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": null
}
```
