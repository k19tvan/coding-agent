# UC-06 · naming

## Repo và trạng thái ban đầu

Workspace fixture riêng. Model thật gemma-4-26b, reviewer chỉ đọc.

Nguồn đầu vào [cases_uc06_review.jsonl](../../../backend/evals/cases_uc06_review.jsonl#L5).

## Đầu vào thực tế

Diff truyền cho reviewer.

```diff
--- /dev/null
+++ b/labels.py
@@ -0,0 +1,2 @@
+def makeLabel(text):
+    return text.strip()
--- /dev/null
+++ b/tests/test_labels.py
@@ -0,0 +1,4 @@
+from labels import makeLabel
+
+def test_trims_padding():
+    assert makeLabel(' hi ') == 'hi'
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
      "labels.py",
      1,
      "function-naming"
    ]
  ]
}
```
