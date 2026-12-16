# UC-08 · ci-06

## Repo và trạng thái ban đầu

Dùng log fixture, bộ nhớ CI tạm và bộ phân loại của agent.

Nguồn đầu vào [cases_uc08_ci.jsonl](../../../backend/evals/cases_uc08_ci.jsonl#L6).

## Đầu vào thực tế

Toàn bộ nội dung file log [log_06_code_bug_attribute_error.txt](../../../backend/evals/logs/log_06_code_bug_attribute_error.txt) được truyền nguyên văn.

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc06,uc07,uc08,uc09,uc10,routing --live --out ../review/evidence --note quality-suites-live
```

Runner đọc trọn file log và gọi `diagnose_ci_log(log_text, repo_path=repo, memory=mem)`.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_category": "code_bug"
}
```
