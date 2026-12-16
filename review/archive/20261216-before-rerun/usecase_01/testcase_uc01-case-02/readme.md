# UC-01 · UC01-CASE-02

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L2).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Implement power exponentiation function in calculator
Please implement power(base: float, exponent: float) -> float in calculator.py. It should support positive, negative, and zero exponents, and raise ValueError if base == 0 and exponent < 0.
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
  "type": "feature",
  "route": "implement",
  "priority": [
    "P2",
    "P3"
  ],
  "affected_files": [
    "calculator.py"
  ],
  "missing_info_empty": true,
  "has_acceptance_criteria": true,
  "max_affected_files": 5,
  "affected_files_exist": true
}
```
