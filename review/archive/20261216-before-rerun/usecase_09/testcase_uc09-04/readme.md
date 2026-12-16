# UC-09 · UC09-04

## Repo và trạng thái ban đầu

Kho nguồn hoặc log được dựng lại từ fixture. Lượt live ghi provider gemma-4-26b trong report.

Nguồn đầu vào [cases_uc09_release_notes.jsonl](../../../backend/evals/cases_uc09_release_notes.jsonl#L4).

## Đầu vào thực tế

```json
{
  "version_tag": "v2.0.0",
  "release_date": "2026-11-27",
  "issues": [
    {
      "issue_id": "AUTH-42",
      "title": "Retire verify_legacy_token and enforce audience in TokenValidator.decode_token",
      "body": "Remove deprecated verify_legacy_token helper and require audience parameter in TokenValidator.decode_token."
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
    "changed",
    "removed"
  ],
  "expected_empty_categories": [
    "added",
    "fixed",
    "deprecated",
    "security"
  ],
  "expected_category_files": {
    "changed": [
      "src/auth/tokens.py"
    ],
    "removed": [
      "src/auth/tokens.py"
    ]
  },
  "expected_testing_status": "not_verified",
  "expected_motivation_status": "grounded",
  "expect_breaking": true,
  "expected_breaking_categories": [
    "changed",
    "removed"
  ],
  "must_mention_files": [
    "src/auth/tokens.py"
  ],
  "must_mention_symbols": [
    "verify_legacy_token",
    "decode_token"
  ],
  "must_mention_breaking_symbols": [
    "verify_legacy_token",
    "decode_token"
  ],
  "must_cite_all_commits": true,
  "must_cite_issues": [
    "AUTH-42"
  ]
}
```
