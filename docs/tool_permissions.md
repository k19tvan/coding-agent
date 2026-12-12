# Quyền của công cụ và điều kiện phê duyệt

[Checklist](security_checklist.md) · [Registry](../backend/src/agent_system/subagents/issue_agent/tools/registry.py) · [Policy](../backend/src/agent_system/core/security/policy.py) · [HITL](../backend/src/agent_system/core/security/hitl_gate.py)

Host chọn thư mục gốc. Quyền của skill bị giới hạn bởi cả vai trò và registry khi chạy. Reviewer UC-06 chỉ có bốn quyền đọc gồm `list_files`, `read_file`, `search_code` và `git_diff`. Quyết định cấm có ưu tiên cao hơn thao tác duyệt. Sau khi bị từ chối, tác nhân chỉ được tiếp tục phân tích ở chế độ đọc trong lượt đó.

## 11 công cụ đăng ký mặc định

| Công cụ | Quyền | Phạm vi và giới hạn | Khi nào cần người duyệt |
|---|---|---|---|
| `list_files` | Đọc | Cây thư mục đã chọn, giới hạn số kết quả, bỏ thư mục phụ thuộc và cache | Tự chạy trong phạm vi cho phép |
| `read_file` | Đọc | Đường dẫn hợp lệ, giới hạn dòng và ký tự. Chặn tệp nhạy cảm và liên kết thoát workspace | Tự chạy. Từ chối đường dẫn bị cấm |
| `search_code` | Đọc | Tìm chuỗi hoặc regex trong mã, giới hạn kết quả và ngữ cảnh | Tự chạy trong workspace |
| `apply_patch` | Ghi | Unified diff, kiểm tra đích, guard bảo vệ assertion. Endpoint web kiểm tra xác nhận trước khi áp dụng | Luôn duyệt trên thư mục được bảo vệ. Ngoài đó có thể tự sửa tối đa 5 tệp thường. Xóa, đổi tên, sửa cấu hình CI, dependency, thay đổi API công khai được đánh dấu hoặc đích không rõ đều cần duyệt |
| `run_tests` | Thực thi | Pytest cô lập, giới hạn thời gian, chặn mạng. MCP yêu cầu scope execute | Tự chạy khi đủ điều kiện. Không hạ yêu cầu cô lập khi host thiếu hỗ trợ |
| `run_command` | Thực thi | Dạng argv, không shell. Phân biệt lệnh và cờ cho phép | Tự chạy với mẫu hợp lệ như git status, python -m pytest, ruff, mypy. Ngoài allowlist cần duyệt. Lệnh bị cấm vẫn bị từ chối |
| `git_status` | Đọc | Trạng thái repo đã chọn | Tự chạy |
| `git_diff` | Đọc | Diff của repo đã chọn | Tự chạy |
| `git_log` | Đọc | Lịch sử Git tại repo đã chọn | Tự chạy |
| `git_commit` | Ghi | Tạo commit trong repo đã chọn | Bắt buộc |
| `git_push` | Ghi và mạng | Remote và nhánh được yêu cầu, cấm main và master | Bắt buộc với nhánh được phép |

## Các đường truy cập khác

| Bề mặt | Quyền và phạm vi | Quyết định |
|---|---|---|
| MCP repo-tools | Bốn tool đầu vào gồm ba tool đọc và run_tests. Hai resource chỉ đọc | CLI stdio/HTTP chỉ có read. Adapter trong tiến trình sử dụng quyền execute riêng cho run_tests |
| Web Apply / Revert | Diff đã xác nhận hoặc snapshot của phiên, kiểm tra hash trước hoàn tác | Cả hai POST yêu cầu `confirmed: true`. Revert còn yêu cầu backup ID. Session ID là định danh phiên, không chứng minh danh tính cá nhân |
| Local Bridge | list_files, search_code, read_file/file_read, file_tree, write_file, run_tests, git_diff. Chạy trên máy người kết nối | Hỏi ở terminal trước khi thực hiện và gửi kết quả từng RPC. Thiếu TTY thì từ chối. Không coi pytest của bridge là sandbox T03 |
| Chat API / Embedding API | Gửi nội dung cho endpoint đã cấu hình, có thể tiêu tốn hạn mức | Chế độ interactive hỏi trước từng POST. Chế độ configured ghi nhận cấu hình, không hỏi từng lần |
| Embedding local | Qwen trên máy chủ, cache vector theo repo | Khi đã có trọng số và bật offline, không cần API embedding |

Đặt `AGENT_PROTECTED_WORKSPACE` bằng thư mục repo gốc. Nếu bỏ trống, policy dùng `AGENT_ALLOWED_REPO_ROOT` nếu có. Khi cả hai trống, policy giữ quy tắc tối đa 5 tệp. Đặt journal, trace và cache ngoài repo đích. Chỉ dùng bridge với máy chủ và mã nguồn tin cậy.

## Minh chứng

- [Quyết định duyệt và từ chối](evidence/security/approval-sample.json) dùng executor mô phỏng, không tạo commit thật.
- [Kiểm thử policy](../backend/tests/unit/test_security_policy.py), [checkpoint và duyệt](../backend/tests/unit/test_hitl_gate.py), [Apply và Revert](../backend/tests/unit/test_patch_roundtrip.py), [gửi dữ liệu](../backend/tests/unit/test_security_approval.py).
