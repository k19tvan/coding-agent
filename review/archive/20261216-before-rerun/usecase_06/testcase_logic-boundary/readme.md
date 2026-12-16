# UC-06 · logic-boundary

## Repo và trạng thái ban đầu

Workspace fixture riêng. Model thật gemma-4-26b, reviewer chỉ đọc.

Nguồn đầu vào [cases_uc06_review.jsonl](../../../backend/evals/cases_uc06_review.jsonl#L2).

## Đầu vào thực tế

Diff truyền cho reviewer.

```diff
--- a/series.py
+++ b/series.py
@@ -9,3 +9,3 @@
 def total(items):
-    for i in range(len(items)):
+    for i in range(len(items) + 1):
         consume(items[i])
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
      "series.py",
      10,
      "index-bound"
    ]
  ]
}
```
