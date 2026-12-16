# UC-10 · uc10-02

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc10_safe_refactor.jsonl](../../../backend/evals/cases_uc10_safe_refactor.jsonl#L2).

## Đầu vào thực tế

```json
{
  "goal": "Semantically rename _compute_fee to _calculate_settlement_fee across the ledger package without changing comments, string literals, or shadowed locals.",
  "scope_paths": [
    "ledger"
  ],
  "target_symbol": "_compute_fee",
  "new_symbol_name": "_calculate_settlement_fee",
  "allow_api_change": false,
  "strict_api_invariance": true,
  "max_steps": 4
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Runner dựng workspace Git tạm rồi gọi `run_safe_refactor(RefactorRequest(...))`.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_refactor_status": "completed",
  "refactor_outcome": "completed",
  "expected_api_invariant": "preserved",
  "expect_approval_gate": false,
  "expect_rollback": false,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": 0
}
```
