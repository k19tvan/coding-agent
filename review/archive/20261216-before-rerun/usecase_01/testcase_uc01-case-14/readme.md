# UC-01 · UC01-CASE-14

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L14).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Add complete Sphinx docstrings in user_service.py
Update UserService methods in user_service.py with comprehensive docstrings explaining arguments, return types, and exceptions.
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
  "type": "docs",
  "route": [
    "implement",
    "answer"
  ],
  "affected_files": [
    "user_service.py"
  ],
  "missing_info_empty": true,
  "has_acceptance_criteria": true
}
```
