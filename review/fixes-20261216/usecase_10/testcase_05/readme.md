# UC-10 / uc10-05 — đầu vào sau sửa

Repo: `/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-53-uc10-05`. Bắt đầu: `2026-12-16T17:16:05.592Z`; kết thúc: `2026-12-16T17:16:21.524Z`.

Trạng thái ban đầu: [initial-state.json](initial-state.json). HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file. Đây là fixture riêng; không apply patch vào repo nguồn.

Nguồn so sánh: [hồ sơ trước sửa](../../../usecase_10/testcase_05/readme.md). Không tính ảnh hoặc execution cũ cho lượt này.

## Model và kết quả kỳ vọng

````json
{
  "llm": {
    "provider": "openai_compatible",
    "model": "gemma-4-26b",
    "is_offline": false
  },
  "default_repo_path": "/workspace/uit/nhom-20"
}
````

````json
{
  "expected_refactor_status": "reverted",
  "refactor_outcome": "reverted",
  "expected_api_invariant": "preserved",
  "expect_approval_gate": false,
  "expect_rollback": true,
  "expect_tests_untouched": true,
  "expected_old_symbol_refs_remaining": null
}
````

## Nguyên văn từng tin nhắn / trường đã nhập

### Lần 1

````text
Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.
{
  "goal": "Multi-step refactor of calc/step_one.py and calc/step_two.py to extract private helpers.",
  "scope_paths": [
    "calc"
  ],
  "target_symbol": null,
  "new_symbol_name": null,
  "allow_api_change": false,
  "strict_api_invariance": true,
  "max_steps": 4
}
````

## Thao tác theo thứ tự

1. Mở http://localhost:8000; Open Folder → Folder Path = /home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-53-uc10-05 → Enter.
2. Nhập nguyên văn tin nhắn bên trên vào chat; bấm Send.
3. Mở Báo cáo đầy đủ (JSON) của đúng phản hồi UI; không tạo execution mới.

Request browser thực sự gửi, tham số và response tạo run:

````json
[
  {
    "at": "2026-12-16T17:16:06.331Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Perform this behavior-preserving refactor in an isolated copy; do not modify existing tests.\n{\n  \"goal\": \"Multi-step refactor of calc/step_one.py and calc/step_two.py to extract private helpers.\",\n  \"scope_paths\": [\n    \"calc\"\n  ],\n  \"target_symbol\": null,\n  \"new_symbol_name\": null,\n  \"allow_api_change\": false,\n  \"strict_api_invariance\": true,\n  \"max_steps\": 4\n}",
        "triage_only": false,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-53-uc10-05"
      },
      "session_id": "424bd0a0f353"
    },
    "response": {
      "run_id": "dd423ef3850649c2b69d6c5c3dc596f9",
      "status": "running"
    }
  }
]
````

[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)
