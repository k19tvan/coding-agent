# UC-01 · sqlparse-feature

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32`. Model thật `gemma-4-26b`.

Nguồn đầu vào [uc01_sqlparse.jsonl](../../../backend/evals/datasets/uc01_sqlparse.jsonl#L2).

## Đầu vào thực tế

Tham số `IssueRequest`.

```json
{
  "title": "Add an option to preserve keyword case in the formatter",
  "description": "Implement a formatting option in sqlparse/formatter.py that keeps the original keyword spelling while applying indentation. Add coverage for mixed-case SELECT."
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Lượt chạy qua `IssueRequest` và dispatch trực tiếp.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "type": "feature",
  "route": "implement"
}
```
