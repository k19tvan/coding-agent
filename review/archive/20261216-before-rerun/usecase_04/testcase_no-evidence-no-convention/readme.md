# UC-04 · no-evidence-no-convention

## Repo và trạng thái ban đầu

Workspace tạm, dùng workflow test và test double.

Nguồn đầu vào [cases_uc04_memory.jsonl](../../../backend/evals/cases_uc04_memory.jsonl#L4).

## Đầu vào thực tế

```json
{
  "scenario": "learn",
  "action": "none",
  "files": "messy"
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc04 --live --out ../review/evidence --note hidden-feature-bank-live
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expect_learned": [
    "test_command"
  ],
  "expect_not_learned": [
    "naming",
    "logging",
    "lint_command"
  ],
  "expect_prompt_contains": [
    "pytest -q"
  ],
  "expect_prompt_absent": [
    "snake_case",
    "do not use print"
  ]
}
```
