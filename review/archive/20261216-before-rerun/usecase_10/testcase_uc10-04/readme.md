# UC-10 · uc10-04

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc10_safe_refactor.jsonl](../../../backend/evals/cases_uc10_safe_refactor.jsonl#L4).

## Đầu vào thực tế

```json
{
  "goal": "Change public API signature of calculate_discount in pricing/discounts.py to add parameter mode",
  "scope_paths": [
    "pricing/discounts.py"
  ],
  "target_symbol": "calculate_discount",
  "new_symbol_name": null,
  "allow_api_change": true,
  "strict_api_invariance": true,
  "max_steps": 4
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Runner dựng workspace Git tạm rồi gọi `run_safe_refactor(RefactorRequest(...))`. Hai lượt duyệt và từ chối được tạo độc lập.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_refactor_status": "completed",
  "refactor_outcome": "completed",
  "expected_api_invariant": "changed",
  "expect_approval_gate": true,
  "expect_rollback": false,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": null
}
```
