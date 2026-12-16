# UC-09 · UC09-05

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc09_release_notes.jsonl](../../../backend/evals/cases_uc09_release_notes.jsonl#L5).

## Đầu vào thực tế

```json
{
  "version_tag": "v0.5.0",
  "release_date": "2026-11-27",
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
    "added"
  ],
  "expected_empty_categories": [
    "fixed",
    "removed",
    "deprecated",
    "security"
  ],
  "expected_category_files": {
    "added": [
      "src/net/retry.py"
    ]
  },
  "expected_testing_status": "not_verified",
  "expected_motivation_status": "inferred_from_diff",
  "expect_breaking": false,
  "must_mention_files": [
    "src/net/retry.py"
  ],
  "must_mention_symbols": [
    "parse_timeout",
    "RetryConfig"
  ],
  "must_cite_all_commits": true,
  "must_cite_issues": [],
  "forbidden_terms": [
    "wip",
    "misc updates"
  ]
}
```
