# UC-01 · UC01-CASE-10

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L10).

## Đầu vào thực tế

Tham số `IssueRequest`.

```json
{
  "title": "Add batch matrix multiplication support to calculator",
  "description": "Implement batch matrix multiplication function in calculator.py for 2D lists of floats.",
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
  "type": "schema_exhaustion",
  "attempts": 3,
  "error": "repeated_schema_error"
}
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "status": "failed",
  "max_attempts": 3
}
```
