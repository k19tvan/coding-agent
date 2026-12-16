# UC-01 · UC01-CASE-12

## Repo và trạng thái ban đầu

Repo `tests/fixtures/sample_repo`. Model thật `gemma-4-26b`.

Nguồn đầu vào [cases.jsonl](../../../backend/evals/cases.jsonl#L12).

## Đầu vào thực tế

Tin nhắn thứ nhất truyền nguyên văn vào `run_chat_turn`.

```
Follow-up with clarified_text after initial ask_user
Previous issue was unclear about which calculator function failed. User now provides clarified input specifying calculate_average with empty list.
```

Tin nhắn làm rõ từ fixture, gửi khi agent ở trạng thái chờ.

```
The error occurs specifically when calling calculate_average([]) with an empty list in calculator.py. It raises ValueError: Cannot compute the average of an empty list.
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
  "missing_info_empty": true,
  "affected_files": [
    "calculator.py"
  ],
  "has_acceptance_criteria": true
}
```
