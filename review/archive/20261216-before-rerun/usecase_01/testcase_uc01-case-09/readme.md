# UC-01 · UC01-CASE-09

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L9).

## Đầu vào thực tế

Tham số `IssueRequest`.

```json
{
  "title": "TypeError in calculate_total with invalid item types",
  "description": "In calculator.py, calculate_total crashes with TypeError if items list contains non-numeric objects. Please add type validation.",
  "clarified_text": null
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Đường chạy `mechanism` trong eval.

Fixture tiêm lỗi với cấu hình sau.

```json
{
  "type": "schema_retry",
  "attempts": 2,
  "error": "invalid_enum_on_attempt_1"
}
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "status": "completed",
  "schema_recovery": true,
  "max_retries": 2,
  "type": "bug",
  "route": "fix"
}
```
