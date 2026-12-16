# UC-08 · reducer-preserves-errors

**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**

Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.

## Lệnh nguyên văn

````bash
cd backend && LLM_PROVIDER=fake PYTHONPATH=.:src uv run --no-sync pytest -q tests/unit/test_issue_agent.py tests/unit/test_ci_log_analysis.py --junitxml=../review/evidence/fresh-mechanisms-parent/issue-ci-tests.xml
````

## Kỳ vọng

12 test CI: reducer giữ lỗi/stack trace, log dài, memory lặp và gợi ý flaky có kiểm soát.
