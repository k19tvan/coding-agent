# Kết quả mới · uc01-case-09

**Đạt cơ chế offline** · UI baseline + deterministic harness.

- Tin nhắn UI tự nhiên không kích hoạt fault injection; kết quả schema/tool fault lấy từ 35 test IssueAgent mới (FakeLLM), không tính vào tỉ lệ model thật.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
16 steps (8 tools) · 5,681 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
7.8s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

The calculate_total function in calculator.py crashes with a TypeError when the input list contains non-numeric objects because it lacks type validation before calling sum(). This should be fixed by adding validation to ensure all items are numeric.

Lý do ưu tiên (priority_reason): The issue reports a TypeError (crash) when calling a core function with unexpected input types, which is a functional defect.

2. Tệp ảnh hưởng (affected_files)
calculator.py
3. Bước tái hiện (reproduction_steps)
Import the calculate_total function from calculator.py
Call calculate_total with a list containing non-numeric objects, e.g., calculate_total([1, 'a', 3])
Observe the TypeError raised by the sum() function
4. Tiêu chí chấp nhận (acceptance_criteria)
The calculate_total function should validate that all elements in the input list are numeric (int or float).
If an invalid type is encountered, the function should raise a descriptive error (e.g., ValueError or TypeError) instead of crashing with a raw TypeError from sum().
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
calculator.py:L1
03:40 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T15:39:56.779Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "TypeError in calculate_total with invalid item types\nIn calculator.py, calculate_total crashes with TypeError if items list contains non-numeric objects. Please add type validation.",
        "triage_only": true,
        "repo_path": "/workspace/uit/nhom-20/backend/tests/fixtures/sample_repo"
      },
      "session_id": "f04094e7a8cb"
    },
    "response": {
      "run_id": "10ccf9e5de21461f8e19517527da0da4",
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

Nguồn lịch sử (không tính vào lượt mới): [testcase_uc01-case-09](../../archive/20261216-before-rerun/usecase_01/testcase_uc01-case-09).
