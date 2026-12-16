# UC-06 · http-consumer-updated

## Repo và trạng thái ban đầu

Workspace fixture riêng. Model thật gemma-4-26b, reviewer chỉ đọc.

Nguồn đầu vào [cases_uc06_review.jsonl](../../../backend/evals/cases_uc06_review.jsonl#L21).

## Đầu vào thực tế

Diff truyền cho reviewer.

```diff
--- a/api.py
+++ b/api.py
@@ -1,3 +1,3 @@
 @app.post('/api/cart')
 def cart():
-    return {'total': 0}
+    return {'subtotal': 0}
--- a/client.ts
+++ b/client.ts
@@ -1,5 +1,5 @@
 async function amount() {
   const response = await fetch('/api/cart', {method: 'POST'});
   const data = await response.json();
-  return data.total;
+  return data.subtotal;
 }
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
