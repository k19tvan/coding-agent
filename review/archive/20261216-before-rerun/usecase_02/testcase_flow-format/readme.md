# UC-02 · flow-format

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32`. Model thật `gemma-4-26b`. `top_k=5`.

Nguồn đầu vào [uc02_sqlparse.jsonl](../../../backend/evals/datasets/uc02_sqlparse.jsonl#L6).

## Đầu vào thực tế

```
How does sqlparse.format call formatter.build_filter_stack?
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
    "path": "sqlparse/__init__.py",
    "start_line": 46,
    "end_line": 60
  },
  {
    "path": "sqlparse/formatter.py",
    "start_line": 137,
    "end_line": 155
  }
]
```
