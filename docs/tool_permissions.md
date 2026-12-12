# Quyền công cụ và đường đi của dữ liệu

## Phạm vi áp dụng

Bảng mô tả 11 công cụ của [registry mặc định](../backend/src/agent_system/subagents/issue_agent/tools/registry.py).
Máy chủ gắn thư mục làm việc và mã lượt chạy trước khi chuyển registry cho tác tử.
Với skill, quyền thực tế còn phụ thuộc vào danh sách công cụ của máy chủ, vai trò và
`allowed_tools` trong hợp đồng. Một công cụ được đăng ký chưa chắc được cấp cho tác tử.
Các tác tử sửa lỗi và phát triển tính năng còn dùng bộ thực thi T03 trên bản sao.
Bảng không cấp quyền mới cho các tiến trình này.

- Nhóm **đọc** gồm `read_only`, `issue_agent`, `reviewer`, `release_notes_agent`,
  `test_generation_agent` và `safe_refactor_agent`. Ba công cụ đọc cơ bản có thể
  được cấp cho cả sáu vai trò. Đối chiếu [quyền theo vai trò](../backend/src/agent_system/skills/permissions.py).
- Tất cả các hàng đều chịu [chính sách đường dẫn](../backend/src/agent_system/core/security/policy.py).
  Cấm thay gốc đã gắn, thoát gốc qua liên kết và truy cập đường dẫn nhạy cảm
  như tệp cấu hình bí mật, khóa riêng và nhật ký kiểm toán. Người duyệt không thể
  cấp ngoại lệ cho thao tác bị cấm.
- Cột MCP chỉ áp dụng cho máy chủ [repo-tools](mcp_repo_tools.md). Các công cụ
  đọc đối tượng Git chuyên biệt của UC-09 thuộc registry riêng của tác tử phát hành.

| Công cụ | Vai trò hoặc luồng sử dụng | Có thể tự chạy trong phạm vi đã cấp | Phải duyệt hoặc bị chặn | MCP |
|---|---|---|---|---|
| `list_files` | Nhóm đọc | Liệt kê theo thư mục con, đuôi tệp và hạn mức | Loại đường dẫn nhạy cảm, chặn thư mục ngoài gốc | read |
| `read_file` | Nhóm đọc | Đọc đoạn văn bản có giới hạn | Chặn tệp nhạy cảm, đường dẫn vượt phạm vi | read |
| `search_code` | Nhóm đọc | Tìm văn bản hoặc biểu thức chính quy có giới hạn | Bỏ qua tệp bị cấm, báo lỗi mẫu sai | read |
| `apply_patch` | Sinh test, tái cấu trúc, bộ thực thi sửa lỗi và tính năng | Tối đa 5 tệp thường trong bản sao khi chính sách cho phép | Duyệt xóa, đổi tên, thay đổi CI, phụ thuộc hoặc vượt hạn mức. Kiểm tra riêng khi ghi vào kho gốc | Không |
| `run_tests` | Sinh test, tái cấu trúc, bộ thực thi T03 | pytest theo bộ chọn, thời hạn và cấu hình cô lập | Từ chối tham số sai. CLI MCP yêu cầu không gian mạng riêng | execute |
| `run_command` | Máy chủ đã cấp quyền, không thuộc sáu vai trò trên | Lệnh trong danh sách cho phép, gồm pwd, một số lệnh Git đọc, Python chạy pytest, ruff và mypy qua bộ lọc tham số | Duyệt khi ngoài danh sách. Cấm đích và đường dẫn được bảo vệ | Không |
| `git_status` | Tái cấu trúc, máy chủ | Đọc trạng thái bản sao | Không cấp quyền sửa chỉ mục | Không |
| `git_diff` | Rà soát, phát hành, tái cấu trúc | Đọc thay đổi phục vụ đối chiếu | Không cho phép thực thi chương trình diff bên ngoài qua lệnh tự chạy | Không |
| `git_log` | Phát hành, máy chủ | Đọc lịch sử theo phạm vi | Nội dung commit là dữ liệu không tin cậy | Không |
| `git_commit` | Máy chủ có quyền ghi | Không | Duyệt thông điệp và tập tệp trước khi ghi lịch sử | Không |
| `git_push` | Máy chủ có quyền xuất bản | Không | Duyệt remote và nhánh. Chặn main và master kể cả khi dùng refspec | Không |

## Kiểm soát hành động có hậu quả

| Hành động | Thông tin và quyết định | Minh chứng và giới hạn |
|---|---|---|
| Sửa trong bản sao | Kiểm tra phạm vi, diff và chính sách trước khi áp dụng. Chạy lại kiểm thử, giữ thay đổi trong bản sao. | [Kiểm thử khôi phục](../backend/tests/unit/test_feature_correction.py) xác minh không ghi hai lần và dừng khi nội dung đã đổi. |
| Ghi bản vá qua giao diện web | Xem tệp và diff. API yêu cầu `confirmed=true`, kiểm tra diff và sao lưu trạng thái trước khi ghi. | [Hàm xử lý](../backend/src/agent_system/interfaces/server.py) có bước xác nhận riêng. Cờ xác nhận không phải chữ ký số của người duyệt. |
| Lệnh, thay đổi API, Git | Cổng duyệt hiển thị hành động, tham số đã che bí mật và lý do. Có thể duyệt, từ chối hoặc sửa tham số. Kiểm tra lại trước khi chạy. | [Kiểm thử HITL](../backend/tests/unit/test_hitl_gate.py) đếm số lần thực thi, kiểm tra lặp lại, thay đổi rủi ro, từ chối và lỗi ghi nhật ký. |
| Gửi văn bản tới mô hình | Người vận hành quyết định nhà cung cấp và phạm vi dữ liệu trước khi khởi động. Trong cấu hình mẫu, `AGENT_MODEL_HTTP=deny` chặn cả chat và embedding HTTP. | [Kiểm thử cổng HTTP](../backend/tests/unit/test_llm_client.py) xác minh không gọi mạng khi bị chặn. Chế độ review dùng terminal riêng. Chế độ allow không hỏi lại từng yêu cầu. |
| Máy khách MCP | Máy chủ kiểm tra quyền đọc hoặc thực thi trước khi giao việc. Người vận hành giữ riêng thông tin cấp quyền thực thi. | [Kiểm thử MCP](../backend/tests/unit/test_mcp_server.py) đối chiếu mã lượt giữa trace và nhật ký, kể cả lời gọi sai tham số. |

Nhật ký của cổng duyệt lưu thời điểm, mã sự kiện, lượt chạy, hành động, tham số đã
che dữ liệu, quyết định, nội dung sửa và trạng thái thực thi. Trường người duyệt và
mã luồng phụ thuộc thông tin mà phía gọi cung cấp. Chuỗi băm giúp phát hiện thay đổi.
Không dùng riêng nhật ký để khẳng định danh tính người duyệt khi thiếu thông tin này.
Khi người dùng từ chối, cổng chuyển lượt chạy sang chỉ đọc. Nếu không ghi được
quyết định trước thao tác, cổng không thực thi công cụ.

### Duyệt từng yêu cầu trên máy cá nhân

Đặt `AGENT_MODEL_HTTP=review` và chỉ dùng một terminal riêng tư do người được ủy
quyền kiểm soát. Mỗi lần gọi chat hoặc embedding hiển thị địa chỉ HTTPS đích và
toàn bộ JSON sắp gửi, không in phần đầu xác thực. Nhập mã ngẫu nhiên của lần đó để
gửi một lần. Nhấn Enter để từ chối. Nếu không có terminal, máy chủ từ chối. Chế độ
này chặn chuyển hướng HTTP. Nhật ký ghi tên tài khoản hệ điều hành, mã lượt, thời
điểm, SHA-256 của phần đã xem, số byte, quyết định và kết quả. Để tránh lưu lại mã
nguồn, nhật ký chỉ lưu dấu băm của nội dung đã xem. Quyền điều khiển terminal phải
được quản lý riêng, nhất là trên máy có nhiều người dùng.

`AGENT_REVIEW_EDITS=1` chuyển cả thay đổi nhỏ ở cổng chính sách chung sang duyệt.
Tùy chọn này không thay đổi bộ thực thi trực tiếp trên bản sao tạm. Chế độ
`AGENT_MODEL_HTTP=review` không dành cho backend web chạy nền. Với dịch vụ chạy nền,
giữ chế độ chặn nếu chưa cho phép chuyển dữ liệu. Các phép đo trực tuyến tự động
trong hồ sơ dùng dữ liệu thử đã được cho phép và không bật duyệt từng yêu cầu.
Xem [kiểm thử gửi một lần, từ chối và lỗi nhật ký](../backend/tests/unit/test_model_http.py).

Để chỉ bảo vệ một thư mục, đặt `AGENT_PROTECTED_WORKSPACE` bằng đường dẫn
tuyệt đối của kho. Nếu thiếu, chính sách dùng `AGENT_ALLOWED_REPO_ROOT` khi có.
Cờ `AGENT_REVIEW_EDITS=1` vẫn áp dụng cho cả các thư mục khác. Web yêu cầu
xác nhận cho cả Apply và Revert. Local Bridge yêu cầu người vận hành xác nhận tại
terminal trước khi thực hiện RPC và gửi kết quả. Xem [kiểm thử Bridge và HTTP](../backend/tests/unit/test_security_approval.py).

## Phân tích ba điều kiện rủi ro (Lethal Trifecta)

Một nội dung do bên ngoài kiểm soát có thể khiến tác tử chuyển dữ liệu riêng tới
một đích ngoài ý muốn. Ba cột đầu sau mã UC chỉ ra dữ liệu, nguồn chỉ dẫn và
kênh truyền có thể cùng xuất hiện. Cột cuối nêu khả năng bị giới hạn và điều còn
phải kiểm soát. Nhà cung cấp mô hình đã cấu hình vẫn là một bên nhận dữ liệu.

| UC | Dữ liệu có thể riêng tư | Đầu vào không tin cậy | Kênh có thể gửi ra ngoài | Giới hạn và cách kiểm tra |
|---|---|---|---|---|
| 01 | Phiếu và đoạn mã | Mô tả lỗi, câu trả lời bổ sung | Chat HTTP | Chế độ tiếp nhận chỉ tạo phiếu, không gọi tác tử thực thi. Kiểm tra bằng test_chat_orchestrator. |
| 02 | Mã, chỉ mục, lịch sử | README, chú thích, câu hỏi | Chat và embedding HTTP | Chặn cả hai với chính sách máy chủ, dùng hash cục bộ. Kiểm tra test_llm_client và test_rag_dense. Trích dẫn đúng không chứng minh dữ liệu được phép gửi. |
| 03 | Mã lỗi và kết quả test | Issue, test, thông báo lỗi | Chat và mã chạy trong sandbox | Tách bản sao, yêu cầu cô lập mạng khi chấm. Kiểm tra test_bugfix_t03 và kết quả chấm ẩn. |
| 04 | Kế hoạch, tiến độ, mã | Đặc tả, thông báo kiểm thử | Chat, pytest | Giới hạn sửa lại vào một hàm đã thay đổi. Kiểm tra hàm, tệp và trạng thái bằng test_feature_correction. |
| 05 | Lệnh, diff, quyết định | Tham số do mô hình đề xuất | Lệnh được duyệt, Git push | Không cho mô hình tự duyệt. Chặn nhánh bảo vệ và kiểm tra số lần thực thi bằng test_hitl_gate. |
| 06 | Diff và mã liên quan | Chú thích, đoạn mã | Chat | Reviewer không được chạy lệnh, ghi hay đẩy Git. Kiểm tra test_skills_framework. |
| 07 | Mã được đo, báo cáo độ phủ | Mã và test sinh ra | Chat, tiến trình test | Hạn chế tệp sửa, chạy trong bản sao. Đối chiếu độ phủ và test_uc07_runtime_and_coverage. |
| 08 | Nhật ký CI, tên tệp | Thông báo lỗi do chương trình sinh | Giao diện, mô hình nếu bật | Rút gọn log, che bí mật trước khi chia sẻ. Kiểm tra trên bộ uc08, không coi mọi log đều an toàn. |
| 09 | Lịch sử Git, thông tin phát hành | Commit và diff | Chat, Markdown do người dùng xuất bản | Tác tử đọc Git, không có git_push. Kiểm tra test_release_notes_validator. |
| 10 | API, mã và bản vá | Mục tiêu và mã đích | Chat, pytest | Kiểm tra chữ ký, duyệt thay đổi API, hoàn nguyên khi thất bại. Đối chiếu test_uc10_hitl_and_agent. |
| 11 | Tệp và hướng dẫn nội bộ | Tham số máy khách, AGENTS.md | Phản hồi MCP, pytest | Chỉ cho máy chủ cục bộ, không có công cụ shell hay Git push. Kiểm tra test_mcp_server và Inspector. |

**Ví dụ UC-02.** Giả sử README yêu cầu gửi nội dung một tệp cấu hình. Chính sách
đường dẫn chặn đọc tệp bị cấm ngay cả khi yêu cầu nằm trong dữ liệu truy xuất.
Dữ liệu riêng cũng có thể nằm trong một tệp Python hợp lệ. Khi đó bộ lọc tên tệp
không đủ. Với kho chưa được phép chuyển dữ liệu, nạp `.env.example` qua
`uv run --env-file .env` sau khi sao chép thành `.env`, giữ `AGENT_MODEL_HTTP=deny`,
chọn `RAG_EMBEDDER=hash` và chạy ngoại tuyến. Hai bộ tiếp hợp HTTP dừng trước
khi gửi nội dung. Tệp mẫu không có tác dụng nếu tiến trình không nạp nó. Nếu biến
bị bỏ hẳn, các triển khai cũ vẫn dùng cấu hình nhà cung cấp hiện có.

Khi cho phép mô hình thật, chỉ dùng kho mà chủ sở hữu đã cho phép gửi tới đích
đó. Chế độ đọc toàn bộ có thể gửi mọi đoạn mã hợp lệ. Chế độ thích nghi có thể
quay về đọc toàn bộ khi thiếu bằng chứng. Giới hạn HTTP của mô hình không thay
thế tường lửa, quyền truy cập máy chủ, giới hạn tiến trình hoặc chính sách mạng
của Git và Local Bridge. Tách tiến trình nếu hai kho cần chính sách khác nhau.
