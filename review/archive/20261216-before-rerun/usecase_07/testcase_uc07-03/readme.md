# UC-07 · UC07-03

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc07_test_generation.jsonl](../../../backend/evals/cases_uc07_test_generation.jsonl#L3).

## Đầu vào thực tế

```json
{
  "target_file": "integrations/weather_client.py",
  "dotted_module": null,
  "target_symbols": null,
  "specification": null,
  "requirements": [],
  "min_coverage_delta": 20.0,
  "max_retries": 2,
  "max_symbols_per_group": 5
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Runner gọi `generate_unit_tests(TestGenerationRequest(...), llm=llm)`.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_status": "completed",
  "min_coverage_delta": 20.0,
  "expect_all_generated_pass": true,
  "expect_bug_detected": false,
  "expected_bug_symbol": null,
  "min_symbol_groups": 1,
  "require_mocked_io": true,
  "require_source_invariant": true,
  "require_zero_empty_or_tautology": true
}
```
