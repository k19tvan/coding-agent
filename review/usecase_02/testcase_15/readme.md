# UC-02 · top-five-offline

**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**

Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.

## Lệnh nguyên văn

````bash
LLM_PROVIDER=fake RAG_EMBEDDER=hash PYTHONPATH=.:src uv run --no-sync python -m evals.uc02_retrieval --out ../review/evidence/fresh-mechanisms-parent/uc02-offline-retrieval.json
````

## Kỳ vọng

Đo top-five thật của ranker offline; không lấy citations của câu trả lời làm Recall@5 live.
