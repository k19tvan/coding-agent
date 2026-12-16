# UC-01 · UC01-CASE-03

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L3).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
How does calculate_average handle an empty list?
I want to know how calculate_average in calculator.py handles an empty list argument. Does it return 0.0 or raise ValueError? Please cite the exact line in code.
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
  "type": "question",
  "route": "answer",
  "priority": [
    "P3"
  ],
  "missing_info_empty": true,
  "has_acceptance_criteria": true,
  "max_affected_files": 5,
  "affected_files_exist": true
}
```
