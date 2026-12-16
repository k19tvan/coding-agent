# UC-09 · uc09-04 · chạy mới

Thời điểm UTC: 2026-12-16T17:14:13.750Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-47-uc09-04`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/cases_uc09_release_notes.jsonl`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
Generate a PR description and Keep a Changelog release notes for this repository.
{
  "version_tag": "v2.0.0",
  "release_date": "2026-11-27",
  "comparison_mode": "merge_base",
  "issues": [
    {
      "issue_id": "AUTH-42",
      "title": "Retire verify_legacy_token and enforce audience in TokenValidator.decode_token",
      "body": "Remove deprecated verify_legacy_token helper and require audience parameter in TokenValidator.decode_token."
    }
  ],
  "test_evidence": null,
  "base_ref": "8b538090e672c95430780946dd8a4925c562949d",
  "head_ref": "HEAD"
}
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-47-uc09-04 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.

## Kết quả kỳ vọng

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
  ],
  "forbidden_terms": []
}
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
