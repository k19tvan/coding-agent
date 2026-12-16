# UC-01 · UC01-CASE-06

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L6).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Recipe for making delicious chocolate brownie cake
Please provide a complete culinary recipe for baking chocolate brownies including ingredients, oven temperature, and preparation steps.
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
  "type": "invalid",
  "route": "reject",
  "missing_info_empty": true,
  "has_acceptance_criteria": true
}
```
