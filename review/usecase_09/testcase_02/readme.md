# UC-09 · uc09-02 · lần chạy mới

UTC: 2026-12-16T16:09:36.965Z → 2026-12-16T16:09:52.834Z. Origin **http://localhost:8000**.

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc09-02`. [manifest SHA-256 ban đầu](initial-state.json). Nguồn đầu vào: `backend/evals/cases_uc09_release_notes.jsonl`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.

Model trước ca: `{'provider': 'openai_compatible', 'model': 'gemma-4-26b', 'is_offline': False}`. Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.

## Nguyên văn tin nhắn đã nhập

### Tin nhắn nhập 1

````text
Generate a PR description and Keep a Changelog release notes for this repository.
{
  "version_tag": "v0.3.0",
  "release_date": "2026-11-27",
  "comparison_mode": "merge_base",
  "issues": [
    {
      "issue_id": "#205",
      "title": "Add streaming JSONL exporter",
      "body": "Implement JsonlReportWriter and serialize_record under src/exporter with unit tests."
    }
  ],
  "test_evidence": null,
  "base_ref": "e932a8d9a1495b1293ec0dcb9e3ad4235e19fce8",
  "head_ref": "HEAD"
}
````


## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/uc09-02 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.

## Kỳ vọng

````json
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
  "expected_breaking_categories": [],
  "must_mention_files": [
    "src/exporter/jsonl_writer.py",
    "src/exporter/__init__.py",
    "tests/test_jsonl_writer.py"
  ],
  "must_mention_symbols": [
    "JsonlReportWriter"
  ],
  "must_mention_breaking_symbols": [],
  "must_cite_all_commits": true,
  "must_cite_issues": [
    "#205"
  ],
  "forbidden_terms": []
}
````

## Bằng chứng

[fresh-result.json](fresh-result.json) · [final-score.json](final-score.json). Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)
