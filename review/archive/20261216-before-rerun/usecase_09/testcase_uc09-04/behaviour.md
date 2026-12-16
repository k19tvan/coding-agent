# UC-09 · UC09-04 · Đạt

## Bằng chứng của lượt chạy

Browser Use chặn `http://localhost:8000`. Không có phản hồi quan sát trực tiếp hoặc ảnh chụp của ca này trên web.

## Đầu ra thực tế và kết quả chấm

```json
{
  "run_id": "uc09-suite-c413046dfdc5-uc09-04",
  "pipeline_status": "completed",
  "schema_valid": true,
  "actual_changed_files": [
    "src/auth/tokens.py"
  ],
  "actual_non_empty_categories": [
    "changed",
    "removed"
  ],
  "actual_breaking": true,
  "valid_claim_refs_rate": 1.0,
  "failures": []
}
```

## Đối chiếu kỳ vọng

Ca đã đạt ở lượt tuần tự. Chi tiết bên dưới giữ kết quả lượt trước để đối chiếu.

## Kết quả lượt trước

```json
{
  "run_id": "uc09-suite-27d2710ddf60-uc09-04",
  "pipeline_status": "completed",
  "schema_valid": true,
  "actual_changed_files": [
    "src/auth/tokens.py"
  ],
  "actual_non_empty_categories": [
    "removed"
  ],
  "actual_breaking": true,
  "valid_claim_refs_rate": 1.0,
  "failures": [
    "Expected Keep-a-Changelog category 'changed' to be non-empty, got [].",
    "Category 'changed' did not reference expected file 'src/auth/tokens.py'.",
    "Expected at least one breaking=True item in changelog_entry.changed."
  ]
}
```

[Báo cáo lượt trước](../../evidence/report_20261216T140917_017245.json)

## Ghi chú của lượt review trước

Báo cáo qua kiểm tra schema, nhưng `changelog_entry.changed` rỗng. Phần thay đổi chữ ký `decode_token` không được phân loại vào nhóm Changed cùng tham chiếu tệp và cờ `breaking`. Bộ chấm ghi ba lỗi cho một thiếu sót này. [Trace lượt đầu](../../evidence/traces/20261216T140917_017245/uc09/UC09-04.json)

[Báo cáo gốc](../../evidence/report_20261216T141707_aaf48f.json) · [Trace](../../evidence/traces/20261216T141707_aaf48f/uc09/UC09-04.json)
