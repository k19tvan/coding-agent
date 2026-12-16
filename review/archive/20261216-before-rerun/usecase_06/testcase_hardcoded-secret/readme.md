# UC-06 · hardcoded-secret

## Repo và trạng thái ban đầu

Workspace fixture riêng. Model thật gemma-4-26b, reviewer chỉ đọc.

Nguồn đầu vào [cases_uc06_review.jsonl](../../../backend/evals/cases_uc06_review.jsonl#L3).

## Đầu vào thực tế

Diff truyền cho reviewer.

```diff
--- a/settings.py
+++ b/settings.py
@@ -3 +3 @@
-API_KEY = load_from_environment()
+API_KEY = "synthetic-review-fixture"
```

## Cách chạy

Lượt theo ca gọi `ReviewerAgent(root, llm=client, trace=trace).review(case['diff'])`. Runner chuẩn để tái hiện.

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc06 --live --out ../review/evidence
```

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "verdict": "request_changes",
  "findings": [
    [
      "settings.py",
      3,
      "hardcoded-secret"
    ]
  ]
}
```
