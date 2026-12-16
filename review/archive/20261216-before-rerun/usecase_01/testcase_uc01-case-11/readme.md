# UC-01 · UC01-CASE-11

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L11).

## Đầu vào thực tế

Tham số `IssueRequest`.

```json
{
  "title": "Query discount calculation rules in user_service and calculator",
  "description": "Find references to get_discount_rate across calculator.py and user_service.py to document discount calculation rules.",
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
  "type": "tool_error",
  "tool": "search_code",
  "error": "IOError: Simulating permission denied"
}
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "handled_gracefully": true
}
```
