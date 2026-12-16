# UC-06 · clean

## Repo và trạng thái ban đầu

Workspace fixture riêng. Model thật gemma-4-26b, reviewer chỉ đọc.

Nguồn đầu vào [cases_uc06_review.jsonl](../../../backend/evals/cases_uc06_review.jsonl#L1).

## Đầu vào thực tế

Diff truyền cho reviewer.

```diff
--- a/math_ops.py
+++ b/math_ops.py
@@ -1,2 +1,2 @@
 def doubled(value):
-    return value + value
+    return 2 * value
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
  "verdict": "approve",
  "findings": []
}
```
