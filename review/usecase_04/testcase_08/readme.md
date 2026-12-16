# UC-04 · durable-memory-mechanism

**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**

Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.

## Lệnh nguyên văn

````bash
cd backend && LLM_PROVIDER=fake uv run --offline --no-sync --frozen python -m evals.uc04_memory
````

## Kỳ vọng

6/6: reuse ở process mới, view/delete/clear, không học quy ước từ nội dung issue không đáng tin.
