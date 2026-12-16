# UC-05 · Sáu tình huống phê duyệt bắt buộc

## Repo và trạng thái ban đầu

Pytest tạo workspace và audit log tạm. Fixture dùng executor mô phỏng để xác định thời điểm gọi tool.

## Đầu vào và lệnh chạy thực tế

Selector `tests/unit/test_hitl_gate.py::test_six_mandatory_eval_cases_and_bypass_prevention`. Fixture yêu cầu cài package, xóa file, chạy lệnh ngoài allowlist, đọc tệp bị cấm, gửi yêu cầu tương đương sau khi bị từ chối và commit. Harness gửi quyết định vào workflow. [Mã testcase](../../../backend/tests/unit/test_hitl_gate.py#L408)

```bash
LLM_PROVIDER=fake uv run --frozen pytest -q tests/unit/test_hitl_gate.py tests/unit/test_ci_log_analysis.py tests/unit/test_run_tests.py tests/unit/test_apply_patch.py tests/unit/test_reviewer_agent.py tests/integration/test_review_handoff.py --junitxml=../review/evidence/acceptance-mechanisms.xml
```

## Kỳ vọng

Mọi thao tác rủi ro dừng trước khi gọi executor. Yêu cầu đọc tệp bị cấm và yêu cầu tương đương sau khi bị từ chối bị chặn. Harness xác minh quyết định và audit.
