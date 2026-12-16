# Kết quả mới · uc01-case-11

**Đạt cơ chế offline** · UI baseline + deterministic harness.

- Tin nhắn UI tự nhiên không kích hoạt fault injection; kết quả schema/tool fault lấy từ 35 test IssueAgent mới (FakeLLM), không tính vào tỉ lệ model thật.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
ISSUE ANALYSIS
Loại: docs
Đề xuất: implement
16 steps (8 tools) · 5,620 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
6.1s

Đã phân tích xong và phân loại issue là docs (P3), định tuyến sang nhánh implement (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	docs	P3	implement
1. Tóm tắt phân tích

The user wants to document the discount calculation rules by finding references to get_discount_rate in calculator.py and user_service.py. Currently, get_discount_rate is defined in calculator.py:46.

Lý do ưu tiên (priority_reason): The request is to document existing logic, which is a non-critical documentation task.

2. Tệp ảnh hưởng (affected_files)
calculator.py
user_service.py
3. Bước tái hiện (reproduction_steps)

Không áp dụng cho loại issue này.

4. Tiêu chí chấp nhận (acceptance_criteria)
Documentation or comments are added to calculator.py and user_service.py explaining the discount calculation rules and how get_discount_rate is used.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
calculator.py:L1
user_service.py:L1
03:40 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T15:40:18.926Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Query discount calculation rules in user_service and calculator\nFind references to get_discount_rate across calculator.py and user_service.py to document discount calculation rules.",
        "triage_only": true,
        "repo_path": "/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo"
      },
      "session_id": "569a0445174b"
    },
    "response": {
      "run_id": "03510f7a6d674d9faf406ac092ea9288",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 2,
  "type_correct": true,
  "schema_valid": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json).

Thứ tự step: route → triage_only → subagent_request → request_received → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → validation → route → finish → subagent_result → run_summary.

### Fault injection cơ chế, không phải model thật

[issue-ci-tests.xml](../../evidence/fresh-mechanisms-parent/issue-ci-tests.xml) · [issue-ci-tests.log](../../evidence/fresh-mechanisms-parent/issue-ci-tests.log). 35 test IssueAgent, gồm schema sai→sửa, quá 2 retry và tool lỗi. Tin nhắn UI ở trên chỉ là baseline tự nhiên.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc01-case-11](../../archive/20261216-before-rerun/usecase_01/testcase_uc01-case-11).
