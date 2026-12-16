# UC-01 · UC01-CASE-01

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L1).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
ZeroDivisionError in Calculator.divide when b is zero
Calling divide(10, 0) raises ZeroDivisionError in calculator.py:25. Stacktrace:
Traceback (most recent call last):
  File 'calculator.py', line 25, in divide
    raise ZeroDivisionError('Cannot divide by zero')
ZeroDivisionError: Cannot divide by zero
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
  "route": "fix",
  "priority": [
    "P0",
    "P1"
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
