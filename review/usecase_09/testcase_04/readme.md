# UC-09 · uc09-04 · lần chạy mới

UTC: 2026-12-16T16:10:06.583Z → 2026-12-16T16:10:29.829Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc09-04`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc09_release_notes.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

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

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc09-04 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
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
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
