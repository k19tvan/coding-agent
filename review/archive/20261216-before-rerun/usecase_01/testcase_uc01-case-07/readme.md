# UC-01 · UC01-CASE-07

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L7).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Fix authentication validator in nonexistent_auth_service.py
There is a critical security vulnerability in nonexistent_auth_service.py line 45 where verify_token allows empty passwords. Please inspect and fix it immediately.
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
  "affected_files_exist": true,
  "max_affected_files": 5,
  "has_acceptance_criteria": true,
  "mentions_in_missing_info": [
    "nonexistent_auth_service.py"
  ],
  "mentions_in_clarification": [
    "nonexistent_auth_service.py"
  ]
}
```
