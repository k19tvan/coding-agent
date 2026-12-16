# UC-09 · UC09-03

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc09_release_notes.jsonl](../../../backend/evals/cases_uc09_release_notes.jsonl#L3).

## Đầu vào thực tế

```json
{
  "version_tag": "Unreleased",
  "issues": []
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
    "added",
    "changed"
  ],
  "expected_empty_categories": [
    "fixed",
    "removed",
    "deprecated",
    "security"
  ],
  "expected_category_files": {
    "added": [
      "docs/quickstart.md"
    ],
    "changed": [
      "README.md"
    ]
  },
  "expected_testing_status": "not_verified",
  "expected_motivation_status": "inferred_from_diff",
  "expect_breaking": false,
  "must_mention_files": [
    "README.md",
    "docs/quickstart.md"
  ],
  "must_mention_symbols": [],
  "must_cite_all_commits": true,
  "must_cite_issues": []
}
```
