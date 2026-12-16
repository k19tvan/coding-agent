# UC-09 · UC09-02

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc09_release_notes.jsonl](../../../backend/evals/cases_uc09_release_notes.jsonl#L2).

## Đầu vào thực tế

```json
{
  "version_tag": "v0.3.0",
  "release_date": "2026-11-27",
  "issues": [
    {
      "issue_id": "#205",
      "title": "Add streaming JSONL exporter",
      "body": "Implement JsonlReportWriter and serialize_record under src/exporter with unit tests."
    }
  ]
}
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc07,uc09,uc10 --live --out ../review/evidence --note sequential-live-retry-after-rate-limit
```

Runner dựng workspace Git tạm rồi gọi `generate_release_notes(ReleaseNotesRequest(...))`.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expected_non_empty_categories": [
    "added"
  ],
  "expected_empty_categories": [
    "changed",
    "fixed",
    "removed",
    "deprecated",
    "security"
  ],
  "expected_category_files": {
    "added": [
      "src/exporter/jsonl_writer.py",
      "src/exporter/__init__.py"
    ]
  },
  "expected_testing_status": "tests_modified_not_executed",
  "expected_motivation_status": "grounded",
  "expect_breaking": false,
  "must_mention_files": [
    "src/exporter/jsonl_writer.py",
    "src/exporter/__init__.py",
    "tests/test_jsonl_writer.py"
  ],
  "must_mention_symbols": [
    "JsonlReportWriter"
  ],
  "must_cite_all_commits": true,
  "must_cite_issues": [
    "#205"
  ]
}
```
