# UC-02 · setup-cli

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32`. Model thật `gemma-4-26b`. `top_k=5`.

Nguồn đầu vào [uc02_sqlparse.jsonl](../../../backend/evals/datasets/uc02_sqlparse.jsonl#L8).

## Đầu vào thực tế

```
How do I run sqlformat with reindent and keywords upper?
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc02 --live --out ../review/evidence --note pinned-target-live
```

Runner gọi `query_codebase(query, repo_path, top_k=5)`. Lượt bổ sung dùng cùng hàm để ghi trường `answer` khi có.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
[
  {
    "path": "README.md",
    "start_line": 99,
    "end_line": 109
  }
]
```
