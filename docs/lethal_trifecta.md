# Lethal Trifecta trên 11 use case

Ba khả năng kết hợp tạo rủi ro khi tác nhân đọc dữ liệu riêng, nhận chỉ dẫn từ nguồn không tin cậy và gửi nội dung ra ngoài. Bảng xét trường hợp repo riêng và có thể gọi mô hình qua mạng. Dữ liệu gửi tới UIT đã rời tiến trình ứng dụng dù dịch vụ nằm trong trường.

| UC | Dữ liệu có thể riêng tư | Nội dung không tin cậy | Kênh ra | Khả năng bị loại bỏ hoặc giới hạn và rủi ro còn lại |
|---|---|---|---|---|
| 01 Triage | Đường dẫn, đoạn mã | Issue, comment | Chat API | Giới hạn quyền công cụ và kiểm tra đường dẫn. Mô hình vẫn có thể nhận nội dung issue |
| 02 RAG | Mã nguồn, tài liệu, câu hỏi | README, comment, lịch sử | Chat API, embedding API tùy chọn | Qwen offline loại kênh embedding từ xa. Lọc tệp nhạy cảm, ngăn đóng khối evidence giả. Gemma vẫn nhận nguồn, có thể mở rộng tới toàn repo |
| 03 Bug fix | Mã, diff, kết quả test | Issue, mã, test | Chat API, Git nếu được duyệt | Pytest sandbox cắt mạng của test. Việc gửi ngữ cảnh cho mô hình là kênh khác |
| 04 Feature | Kế hoạch, bộ nhớ, code | Yêu cầu, tài liệu, trạng thái cũ | Chat API | Bản sao cô lập giới hạn sửa repo gốc. Checkpoint và memory có thể chứa thông tin riêng |
| 05 HITL | Tham số thao tác | Đề xuất của tác nhân | Git hoặc lệnh được duyệt | Gate tự thân không cần mạng. Hard deny và từ chối chặn thực thi. Duyệt sai vẫn có thể gửi dữ liệu |
| 06 Review | Diff, quy ước nội bộ | Diff do Coder tạo | Chat API | Bỏ quyền ghi và chạy lệnh của reviewer. Giới hạn này không loại kênh gửi diff cho mô hình |
| 07 Generate tests | Module, log test | Source, test sinh ra | Chat API | Cô lập chạy test và kiểm tra assertion. Không đưa credential thật vào fixture |
| 08 CI triage | Log CI, stack trace | Log, tên test | Không cần mạng ở bộ phân loại bằng quy tắc | Rút gọn log trước xử lý. Nếu đưa log sang chat thì phải xét lại kênh ra |
| 09 Release notes | Lịch sử commit, issue | Commit message | Chat API, bản mô tả được chia sẻ | Kiểm chứng nguồn, chỉ tạo bản nháp. Không tự xuất bản bản nháp |
| 10 Refactor | Source, API, diff | Mã và hướng dẫn | Chat API | Rollback hạn chế tác động ghi. Không thu hồi được nội dung đã gửi |
| 11 MCP | Cây thư mục, nội dung file | Tham số client, repo | Phản hồi cho client | Stdio giới hạn giao tiếp vào tiến trình cục bộ. Scope read không cho chạy test nhưng vẫn đọc được mã. Không công khai HTTP |

## Cách trả lời khi vấn đáp

**UC nào có thể hội tụ cả ba khả năng?** Khi dùng mô hình từ xa với kho riêng, UC-01, 02, 03, 04, 06, 07, 09, 10 đều có thể đủ ba. UC-05 phụ thuộc hành động được duyệt, UC-08 phụ thuộc đường xử lý log, UC-11 phụ thuộc client nhận dữ liệu. Với repo công khai vẫn cần kiểm tra tệp cục bộ chưa commit.

**Loại một khả năng thế nào?** Chạy offline với dữ liệu kiểm thử tổng hợp, không cung cấp credential hoặc client ra mạng. Với demo thật, chỉ chọn repo đã được phép chia sẻ, dùng embedding offline và phê duyệt nội dung gửi đi. Redaction và prompt có thể giảm rủi ro, không đảm bảo loại bỏ mọi dữ liệu riêng.

**Kiểm chứng ở đâu?** [ATTACK-06](../backend/tests/unit/test_security_attack_suite.py) kiểm tra biên evidence và che dữ liệu. [Bảng quyền](tool_permissions.md) nêu từng điều kiện. Lượt chạy live trên sqlparse được phép dùng Gemma, nên kênh Chat API vẫn hoạt động.
