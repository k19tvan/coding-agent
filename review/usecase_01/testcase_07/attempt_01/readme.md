# UC-01 · uc01-case-01 · chạy mới

Thời điểm UTC: 2026-12-16T15:36:42.393Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

Không nhập được; xem bước bị chặn.

## Thao tác theo thứ tự



## Kết quả kỳ vọng

```json
{
  "type": "bug",
  "route": "fix",
  "priority": [
    "P0",
    "P1"
  ],
  "affected_files": [
    "calculator.py"
  ],
  "missing_info_empty": true,
  "has_acceptance_criteria": true,
  "max_affected_files": 5,
  "affected_files_exist": true
}
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
