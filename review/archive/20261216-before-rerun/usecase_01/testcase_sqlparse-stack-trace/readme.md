# UC-01 · sqlparse-stack-trace

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32`. Model thật `gemma-4-26b`.

Nguồn đầu vào [uc01_sqlparse.jsonl](../../../backend/evals/datasets/uc01_sqlparse.jsonl#L1).

## Đầu vào thực tế

Tham số `IssueRequest`.

```json
{
  "title": "Crash while grouping SQL tokens",
  "description": "Parsing a nested SELECT crashes. Traceback (most recent call last): File sqlparse/engine/grouping.py, in group: IndexError: list index out of range. Reproduce with sqlparse.parse('SELECT (1)'). Investigate grouping.py and preserve existing behavior."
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
  "type": "bug",
  "route": "fix"
}
```
