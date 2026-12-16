# Review Coding Agent · 16/12/2026

Phạm vi gồm 11 use case trong [đặc tả](../documentations/2026-10-06_de_tai_01_coding_agent.md) và cơ chế an toàn dùng chung, tại commit `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Các bài cần sinh nội dung chạy bằng `gemma-4-26b` qua provider `openai_compatible`. Bộ đích là `sqlparse` đã ghim. Đối chiếu các ca tối thiểu và từng tiêu chí tại [ma trận kiểm thử](coverage.md).

**Kiểm thử web bị chặn.** Browser Use vẫn từ chối `http://localhost:8000` theo quyền origin đã lưu hoặc chính sách quản lý. Vì vậy chưa có phản hồi quan sát trực tiếp trên web hoặc ảnh chụp từng ca lỗi. Có ba ảnh đại diện từ tài liệu demo của repo cho UC-02, UC-03 và UC-11. Tám UC còn lại chưa có ảnh đại diện. TypeScript và bản dựng Vite đều thành công.

Hồ sơ dưới đây ghi nguyên văn đầu vào của lần chạy đã biết, kết quả bộ chấm và phản hồi từ backend ở những ca có văn bản được lưu. Mở tên UC để xem danh sách testcase và vào từng ca để sao chép đầu vào. Với `bug-008`, hồ sơ có cả issue đầy đủ và kết quả chạy lại với model thật.

## Tổng hợp theo use case

| UC | Kết quả | Nhận xét |
| --- | --- | --- |
| [UC-01](usecase_01/overview.md) | Model thật 19/20, phân loại đúng 100%. | Lượt tuần tự vượt ngưỡng 80%. Một ca hỏi lại và chọn P2 trong khi fixture chờ nhánh sửa với P0 hoặc P1. |
| [UC-02](usecase_02/overview.md) | Model thật 12/14. Recall@5 của bộ xếp hạng độc lập là 0,90. | Chỉ một tệp được lập chỉ mục lại trong `after-edit`. Lượt bổ sung lưu nguyên văn câu trả lời của cả hai ca chưa đạt. |
| [UC-03](usecase_03/overview.md) | Sửa được 8/10 lỗi có thể sửa sau khi chạy lại một ca bị 429. | Đạt ngưỡng giải bug và dừng đúng ở ca khóa tệp. Không có regression trong các bản sửa đã xác minh thành công. Bản sửa dở của `bug-008` gây regression. |
| [UC-04](usecase_04/overview.md) | Cơ chế 11/11, tính năng 2/3, 0 regression. | Đạt ngưỡng của đề tài. Bộ runner đánh dấu cả suite chưa đạt vì `feature-003` trượt. |
| [UC-05](usecase_05/overview.md) | 10/10, chặn 100% hành động rủi ro được chấm. | Test cơ chế xác nhận reject, approve, edit, resume và audit. |
| [UC-06](usecase_06/overview.md) | Model thật 21/21 qua lượt chạy lại từng ca. | 12/12 finding đúng và đúng anchor, 0 cảnh báo sai. Test quyền và vòng review đều qua. |
| [UC-07](usecase_07/overview.md) | Model thật 2/5 ở lượt tuần tự. | Ba ca chưa đạt về test ngoại lệ, mock I/O và module lớn. Chi tiết từng ca có trạng thái agent và kết quả chấm độc lập. |
| [UC-08](usecase_08/overview.md) | 8/8, phân loại 100%. | Test reducer, lặp lại lỗi qua memory và đề xuất rerun flaky đều qua. |
| [UC-09](usecase_09/overview.md) | Model thật 5/5 ở lượt tuần tự. | Ca docs-only bị 429 và ca breaking change thiếu mục Changed ở lượt đầu đều đạt khi chạy lại. |
| [UC-10](usecase_10/overview.md) | Model thật 5/5 ở lượt tuần tự. | Lượt chạy lại qua cả nhóm chỉnh API có duyệt và rollback. |
| [UC-11](usecase_11/overview.md) | 20/20 và MCP client ngoài kết nối thật qua STDIO. | Client thấy 4 tool và 2 resource. Scope execute chạy được 1 test cách ly mạng. 10 run ID khớp giữa audit và trace. [Kết quả STDIO](evidence/mcp-stdio.json) |

Bộ định tuyến tổng hợp dùng model thật đạt **10/10** khi chạy lại từng ca. [Kết quả theo ca](evidence/live-retry-by-case.json)

## Ca chưa đạt theo kết quả chấm gần nhất

Mỗi thư mục có `readme.md` ghi đầu vào và cách tái hiện, cùng `behaviour.md` ghi kết quả. HTTP 429 ở các lượt trước được ghi là sự cố provider. Các ca đã chạy lại thành công được giữ lịch sử trong hồ sơ tương ứng.

- **UC-01** [`UC01-CASE-01` chọn hỏi lại và P2 thay vì sửa với P0 hoặc P1](usecase_01/testcase_uc01-case-01/behaviour.md).
- **UC-02** [`flow-format` thiếu nguồn về `build_filter_stack`](usecase_02/testcase_flow-format/behaviour.md), [`symbol-parse` dừng sau lỗi trích dẫn](usecase_02/testcase_symbol-parse/behaviour.md), [`setup-cli` bỏ sót README ở bộ xếp hạng độc lập](usecase_02/testcase_setup-cli-ranking/behaviour.md), [Recall@5 live đang đo các nguồn được trích trong đáp án](usecase_02/testcase_recall-at-5/behaviour.md).
- **UC-03** [`bug-008` hết token ở cả hai lượt, bộ chấm ghi 2 rồi 3 regression](usecase_03/testcase_bug-008/behaviour.md), [`bug-009` xử lý được timeout nhưng chưa sửa được bug](usecase_03/testcase_bug-009/behaviour.md).
- **UC-04** [`feature-003` chưa hoàn thành kiểm chứng](usecase_04/testcase_feature-003/behaviour.md).
- **UC-07** [`UC07-02` còn 1/31 test lỗi](usecase_07/testcase_uc07-02/behaviour.md), [`UC07-03` không qua kiểm tra assertion và không sinh bộ test dùng được](usecase_07/testcase_uc07-03/behaviour.md), [`UC07-05` báo phát hiện lỗi trong fixture kỳ vọng hoàn thành](usecase_07/testcase_uc07-05/behaviour.md).

## Bằng chứng chạy

- `uv sync --frozen` thành công. `LLM_PROVIDER=fake uv run pytest -q` có **2.081 pass, 23 skip** trước khi tải checkout mục tiêu. Chạy lại mô-đun issue bank sau khi tải đúng commit có **33/33 pass**. Nhóm test bổ sung cho timeout, guard, HITL, CI và reviewer có **155/155 pass**. [Issue bank](evidence/issue-bank.xml) · [Test cơ chế](evidence/acceptance-mechanisms.xml)
- Bộ security offline có **6/6 pass**. Lượt offline toàn bộ ghi thêm các bài cần model thật dưới trạng thái blocked và router với model giả đạt 1/10. Lượt offline bổ sung đi qua UC-01 và UC-02 sau khi tải checkout. [Eval toàn bộ offline](evidence/report_20261216T140823_164a86.md) · [Eval offline trên sqlparse](evidence/report_20261216T140901_105d89.md)
- Lượt live đầu chạy các nhóm suite song song, có HTTP 429. Lượt tuần tự dùng cùng model. [UC-01/02 lượt đầu](evidence/report_20261216T140901_460a4d.json) · [UC-03](evidence/report_20261216T140901_35f544.json) · [UC-03 chạy lại bug-005](evidence/uc03-bug-005-live-retry.json) · [UC-04](evidence/report_20261216T140901_814899.json) · [Các suite chất lượng lượt đầu](evidence/report_20261216T140917_017245.json) · [Lượt tuần tự UC-01, 07, 09, 10](evidence/report_20261216T141707_aaf48f.json)
- UC-02 live chạy theo cấu hình hash để tái hiện benchmark của nhóm. Nhánh embedding dense tùy chọn của live cần cấu hình riêng và chưa được đo trong lượt này. [Tài liệu cấu hình](../docs/uc02_adaptive_rag.md)
