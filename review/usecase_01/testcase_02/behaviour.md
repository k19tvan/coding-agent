# Kết quả mới · sqlparse-feature

**Đạt** · UI.



## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
ISSUE ANALYSIS
Loại: feature
Đề xuất: implement
17 steps (9 tools) · 8,587 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
8.7s

Đã phân tích xong và phân loại issue là feature (P2), định tuyến sang nhánh implement (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	feature	P2	implement
1. Tóm tắt phân tích

Add a formatting option to preserve the original case of SQL keywords during formatting, rather than normalizing them. This includes implementing the option in sqlparse/formatter.py and adding test coverage for mixed-case keywords like 'SELECT'.

Lý do ưu tiên (priority_reason): This is a request for a new formatting option to improve user control over output, which is a standard feature enhancement.

2. Tệp ảnh hưởng (affected_files)
sqlparse/formatter.py
3. Bước tái hiện (reproduction_steps)
Use sqlparse.format() on a SQL string containing mixed-case keywords (e.g., 'SeLeCt * FrOm table').
Observe that the current implementation likely normalizes keyword case (e.g., to uppercase).
Attempt to find an option to prevent this normalization.
4. Tiêu chí chấp nhận (acceptance_criteria)
A new parameter is added to the formatting function (likely in sqlparse/formatter.py) to preserve keyword case.
When the option is enabled, 'SeLeCt' remains 'SeLeCt' in the formatted output.
When the option is disabled (default), keyword case normalization continues as before.
New test cases are added to cover mixed-case keyword scenarios.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/formatter.py:L1
03:35 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T15:35:45.972Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Add an option to preserve keyword case in the formatter\nImplement a formatting option in sqlparse/formatter.py that keeps the original keyword spelling while applying indentation. Add coverage for mixed-case SELECT.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/sqlparse-qa"
      },
      "session_id": "1f4c7280e313"
    },
    "response": {
      "run_id": "819210cf21d84857a41a11eb553ddb2c",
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

Thứ tự step: route → triage_only → subagent_request → request_received → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → validation → route → finish → subagent_result → run_summary.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_sqlparse-feature](../../archive/20261216-before-rerun/usecase_01/testcase_sqlparse-feature).
