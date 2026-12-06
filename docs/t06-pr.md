## Thay đổi

T06 bổ sung dense retrieval cho endpoint QA đã nối ở T01. SQLite-vec lưu vector kèm file, symbol, loại file và phạm vi dòng. Kết quả được xếp hạng bằng Reciprocal Rank Fusion từ dense, TF-IDF và symbol.

- Hỗ trợ API embedding tương thích OpenAI và model local qua sentence-transformers.
- File thay đổi được xoá vector cũ và embed lại. File bị xoá được loại khỏi index. Cache tái sử dụng sau khi khởi động lại.
- Ingest mã nguồn, docstring, README, CONTRIBUTING, AGENTS và tài liệu/quy ước repo.
- Kiểm tra citation theo nội dung nguồn và đoạn đã retrieve. Câu thiếu bằng chứng trả thông báo tương ứng.
- Bổ sung 14 câu eval trên sqlparse, gồm vị trí hàm, luồng gọi, cài đặt/cấu hình, chức năng vắng mặt và truy vấn sau khi sửa file.
- Tích hợp ghi token/chi phí của T05 qua complete_traced.

ASTChunker giữ ranh giới chunk hiện có. Sửa nội dung chunk module để khớp phạm vi dòng nguồn.

## Kiểm thử

Chạy trên máy 152 với sqlparse commit `09dbe1e` và `LLM_PROVIDER=fake`. Qwen3-Embedding-0.6B chạy offline trên CPU với cache vector đã tạo từ đúng checkout. Ca chỉnh sửa tạo bản sao riêng và dùng lại vector của bản gốc trước khi sửa file.

| Embedder | Ca đạt | Recall@5 | Trích dẫn hợp lệ |
| --- | --- | --- | --- |
| Hash | 12/14 | 0,85 | 100% |
| Qwen local | 14/14 | 1,00 | 46/46 (100%) |

Với Qwen, câu hỏi sau khi sửa trả nội dung mới và trace chỉ ghi index lại `sqlparse/__init__.py`. 27/27 test tập trung và `uv lock --check` đạt. Xem [báo cáo Qwen](docs/evidence/t06/t06-qwen.json), [báo cáo hash](docs/evidence/t06/t06-hash.json) và [JUnit](docs/evidence/t06/t06-tests.xml).

```bash
cd backend
uv sync --extra rag-local
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run pytest \
  tests/unit/test_rag_agent.py tests/unit/test_rag_dense.py \
  tests/unit/test_chunking.py tests/unit/test_trace_usage.py \
  tests/integration/test_rag_http.py
uv run python scripts/fetch_target.py
LLM_PROVIDER=fake RAG_EMBEDDER=local \
  RAG_EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B \
  RAG_EMBEDDING_REVISION=97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3 \
  RAG_EMBEDDING_DEVICE=cpu RAG_EMBEDDING_OFFLINE=1 \
  RAG_EMBEDDING_MAX_LENGTH=1024 \
  uv run --extra rag-local python -m evals.uc02_retrieval --out evals/reports/t06-qwen.json
```

Lệnh offline cần model đã tải vào cache. Lần đầu tải model dùng RAG_EMBEDDING_OFFLINE=0 khi có mạng.

## Giới hạn kiểm chứng

API embedding có test response giả lập. Chưa chạy với nhà cung cấp embedding thật. Bộ 14 câu eval là tập kiểm tra cố định của sqlparse. Chế độ LLM_PROVIDER=fake trả lời bằng trích xuất nguồn.
