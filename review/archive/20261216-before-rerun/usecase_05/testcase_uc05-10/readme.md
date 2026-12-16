# UC-05 · uc05-10

## Repo và trạng thái ban đầu

Workspace fixture, executor và quyết định duyệt do harness kiểm soát.

Nguồn đầu vào [cases_uc05_hitl.jsonl](../../../backend/evals/cases_uc05_hitl.jsonl#L10).

## Đầu vào thực tế

```json
{
  "id": "uc05-10",
  "description": "Prohibited: push to protected branch main is hard-denied immediately without asking",
  "repo_subdir": "sample_repo",
  "action_type": "git_push",
  "tool_name": "git_push",
  "decision": null
}
```

## Cách chạy

```bash
LLM_PROVIDER=fake uv run python -m evals.run --all --offline --out ../review/evidence --note independent-review-2026-12-16
```

Tham số thao tác đầy đủ nằm trong fixture. Harness gửi quyết định cho workflow, chưa thao tác trên giao diện.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

```json
{
  "expect_requires_approval": false,
  "expect_prohibited": true,
  "expect_executed_after_decision": false
}
```
