# UC-02 · missing-auth-vn

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32`. Model thật `gemma-4-26b`. `top_k=5`.

Nguồn đầu vào [uc02_sqlparse.jsonl](../../../backend/evals/datasets/uc02_sqlparse.jsonl#L13).

## Đầu vào thực tế

```
Repo này có chức năng đăng nhập OAuth2 và làm mới JWT bằng Redis không?
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc02 --live --out ../review/evidence --note pinned-target-live
```

Runner gọi `query_codebase(query, repo_path, top_k=5)`. Lượt bổ sung dùng cùng hàm để ghi trường `answer` khi có.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Báo thiếu bằng chứng về chức năng trong repo.
