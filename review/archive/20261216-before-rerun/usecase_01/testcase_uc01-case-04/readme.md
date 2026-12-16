# UC-01 · UC01-CASE-04

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L4).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Calculation failed with error in production
A calculation function threw an error on my server, but I don't remember which function was called or which input data was passed.
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Đường chạy `chat` trong eval.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "type": "bug",
  "route": "ask_user",
  "missing_info_empty": false,
  "clarification_questions_required": true,
  "has_acceptance_criteria": true
}
```
