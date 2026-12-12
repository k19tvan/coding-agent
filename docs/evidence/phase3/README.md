# Hồ sơ kiểm chứng SE373.R11 ngày 12/12/2026

Đối chiếu [số đo từng bộ](metrics.md). Bộ chạy gồm UC01–UC11, an toàn và định tuyến. Kết quả theo từng ca nằm trong các tệp JSON. Nhật ký minh họa ở [traces/samples/phase3](../../../traces/samples/phase3) chỉ giữ các trường đã chọn. Kho đích của ngân hàng là sqlparse tại `09dbe1e`.

## Cách đọc kết quả

- [Đối chiếu ngoại tuyến](offline-diff.md) dùng cùng bộ chấm `d31f357`. [Lượt trước](offline-before.json) thay toàn bộ `backend/src` bằng mã `dd90357` trong bản sao. [Lượt sau](offline-after.json) dùng mã `d31f357`. UC02 tăng từ 12 lên 14/14, Recall@5 tăng từ 0,85 lên 1. Hai ca cải thiện là `flow-parse` và `setup-conventions`. Không có ca đạt chuyển thành trượt. UC03 và ba tính năng UC04 bị chặn theo thiết kế. Bộ định tuyến mô phỏng chỉ đạt 1/10.
- [Lượt A](live-before.json) bắt đầu ở `dd90357`. [Lượt B](live-after.json) bắt đầu ở `964bdb8`, kết thúc khi HEAD đã ở `d31f357`. Hai lượt dùng Gemma qua UIT cho các bài cần mô hình, hàm băm cho truy xuất. Chỉ so sánh [các mã chung](live-diff.md). Việc thêm bộ thử, thay đổi mã trong lúc chạy và hạn mức dịch vụ ảnh hưởng kết quả. Chưa thể quy chênh lệch cho một commit. Bộ chạy mới ghi cả SHA đầu và cuối vào báo cáo.
- [Chạy lại riêng UC01 và UC02](live-retry.json) cho kết quả 12/20 và 9/14. Năm trong sáu tình huống sqlparse của UC01 được phân loại và định tuyến đúng. Lượt này không thay thế kết quả toàn bộ.
- [CI ngoại tuyến](ci.json) tại `c590668` đạt 51/51 trên 6 bộ. Hai thay đổi hướng dẫn sinh kiểm thử và ghi chú phát hành ở `bd0c448` đã qua nhóm 240 kiểm thử cục bộ. Xem lượt kiểm tra bổ sung ở cuối tài liệu.
- Trường `null` biểu thị số đo chưa có, bao gồm chi phí khi thiếu đơn giá. Thời gian đo bằng ms. Các nhóm dùng mẫu số khác nhau. Với UC01, số đo mô hình lấy trên sáu bài sqlparse. Với UC04, số đo này áp dụng cho ba yêu cầu tính năng. Không cộng tỉ lệ các bộ thành điểm chung.

## Kiến trúc và phạm vi bàn giao

```mermaid
flowchart TD
    UI[Web hoặc CLI] --> Router[Điều phối và kiểm tra quyền]
    Router --> QA[Truy xuất và kiểm tra trích dẫn]
    Router --> Plan[Kế hoạch nhiều bước]
    Plan <--> State[(SQLite và bộ nhớ kho mã)]
    Router --> Fix[Sửa lỗi trên bản sao]
    Plan --> Check[Kiểm thử và so sánh bản vá]
    Fix --> Check
    Check --> Review[Reviewer chỉ đọc]
    Review -->|Yêu cầu chỉnh lần đầu ở luồng sửa lỗi| Revise[Coder đề xuất chỉnh sửa]
    Revise --> Replay[Áp dụng trong bản sao mới và kiểm thử lại]
    Replay --> Review
    Review -->|Đã duyệt hoặc cần người quyết định| User[Hiển thị diff và trạng thái]
    QA --> User
    User -->|Quyết định riêng của người dùng| Apply[Kiểm tra lại trước khi ghi]
```

Vòng sửa tự động áp dụng cho bản vá sửa lỗi đã kiểm thử trong ứng dụng. Có tối đa hai lượt rà soát. Khi không thể tự sửa, hệ thống chuyển quyền quyết định cho người dùng. Ở tác vụ tính năng dùng backend mặc định, sinh kiểm thử và tái cấu trúc qua chat, Reviewer có thể yêu cầu người kiểm tra. Các tuyến này không tự sửa theo nhận xét như luồng sửa lỗi. Bộ chấm UC03 gọi tác tử trực tiếp. Không dùng điểm UC03 để kết luận mọi đường gọi đều qua Reviewer.

## Đối chiếu nhật ký mẫu

| UC | Dữ liệu và giới hạn |
|---|---|
| 01 | [Trả lời](../../../traces/samples/phase3/uc01.json) và [hỏi lại](../../../traces/samples/phase3/uc01-clarification.json) lấy từ lượt A. |
| 02 | [Phiên hỏi về giá](../../../traces/samples/phase3/uc02.json) gọi UIT. [Cập nhật chỉ mục](../../../traces/samples/phase3/uc02-update.json) chạy ngoại tuyến. |
| 03 | [Phiên web](../../../traces/samples/phase3/uc03.json) liên kết với UC06. Ở ngân hàng lượt B, 8/10 ca được phép sửa đạt, hai ca 008 và 010 hết token. Ca khóa tệp 011 đúng kỳ vọng. |
| 04 | [Dừng sau bước 2](../../../traces/samples/phase3/uc04.json) rồi hoàn thành bốn bước. Ngân hàng thực tế đạt 0/3, thiếu ngưỡng 2/3. Cả ba dừng khi đề xuất thay đổi. |
| 05 | [Từ chối](../../../traces/samples/phase3/uc05.json), [đồng ý](../../../traces/samples/phase3/uc05-approve.json), [bị cấm](../../../traces/samples/phase3/uc05-prohibited.json) có số lần thực thi lần lượt 0, 1 và 0. |
| 06 | [Hai lượt rà soát](../../../traces/samples/phase3/uc06.json) trong cùng phiên 86e62a7ca14c. Bộ độc lập có một cảnh báo sai ở http-put. |
| 07 | [Sinh kiểm thử](../../../traces/samples/phase3/uc07.json) là ví dụ ngoại tuyến. Lượt B đạt 0/5, có kiểm thử thiếu assert ở cả năm bài. Bài 04 còn trượt kiểm tra độc lập. |
| 08 | [Chẩn đoán](../../../traces/samples/phase3/uc08.json) lưu nhãn và bước đối chiếu, không lưu log thô. Quy tắc đúng 8/8. |
| 09 | [Dựng Markdown](../../../traces/samples/phase3/uc09.json) trên dữ liệu kiểm thử. Lượt B thiếu nhóm changed ở ca 04. |
| 10 | [Tái cấu trúc](../../../traces/samples/phase3/uc10.json) và [hoàn nguyên](../../../traces/samples/phase3/uc10-rollback.json) chạy ngoại tuyến. Trong lượt B, hai ca có kết quả kiểm thử cuối, cả hai qua cục bộ nhưng một ca trượt bộ chấm độc lập. |
| 11 | [Phiên MCP](../../../traces/samples/phase3/uc11.json) dùng máy khách cùng tiến trình. Một lần đọc thành công, hai yêu cầu bị chính sách chặn và một lỗi tham số trước bước thực thi. |

## Chạy lại từ thư mục backend

```bash
uv sync --frozen
uv run --frozen python scripts/fetch_target.py
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen pytest -q
uv run --frozen python -m evals.run --profile ci-offline --offline --out evals/reports/ci
uv run --frozen python -m evals.run --all --offline --out evals/reports/offline
```

Các lệnh dưới đây cần cấu hình riêng của tiến trình cho mô hình thật và có thể dùng hạn mức dịch vụ. Chạy trên Linux có hỗ trợ môi trường mạng cô lập. Giữ nguyên commit trong suốt lần đo, dùng thư mục kết quả riêng và lưu báo cáo thô ngoài Git.

```bash
uv run --frozen python -m scripts.demo_feature_resume --live
RAG_EMBEDDER=hash uv run --frozen python -m evals.run --all --live --out evals/reports/live
uv run --frozen python -m evals.run --suite uc07,uc09 --live --out evals/reports/recheck
```

Lệnh mô phỏng gián đoạn tạo thư mục tạm, dừng tiến trình con sau bước thứ hai rồi khởi động tiến trình khác. Chương trình kiểm tra thứ tự áp dụng, mục tiêu, mã băm hai tệp đầu và các tệp được tạo. Nếu mô hình lập kế hoạch khác yêu cầu, lần chạy báo lỗi. Lệnh đánh giá toàn bộ trả mã khác 0 khi có bộ bị chặn hoặc không đạt.

## Kiểm tra bản bàn giao

Tại `c590668`, toàn bộ 1.914 kiểm thử backend qua trên Linux, 19 cảnh báo. Lần chạy này dùng mô hình mô phỏng và tách nhật ký theo phép thử. Frontend đã build thành công, Vite có cảnh báo kích thước gói.

## Kiểm tra bổ sung trước khi cập nhật main

Bản `11e62ae` đã qua 1.919 kiểm thử backend và 51/51 ca của cấu hình CI ngoại tuyến. Frontend build thành công. Trên 135 mã ca ngoại tuyến, 112 đạt, 14 bị chặn và 9 trượt ở bộ định tuyến mô phỏng. Không có mã nào từ đạt chuyển thành trượt so với đối chứng ngoại tuyến. Xem [dữ liệu đã lọc](pre-push.json).

Lần chạy qua UIT dùng cùng SHA đầu và cuối, chỉ chạy lại UC04, UC09 và UC07. UC09 đạt 5/5, UC07 đạt 2/5. Các kết quả mới bổ sung cho lượt A và B, không thay thế số đo cũ.

UC04 đạt 11/14, gồm 11 ca quy trình và 0/3 yêu cầu phát triển tính năng trên sqlparse. Cả ba yêu cầu đều dừng ở bước đề xuất thay đổi, trước khi có bản hoàn chỉnh. Bản mới bỏ phần ngữ cảnh trùng khớp trước khi kiểm tra xung đột. Khi mô hình trả sai định dạng, lần thử tiếp theo dùng đoạn mã gốc duy nhất để xác định vị trí thay đổi. Giới hạn vẫn là hai lần đề xuất mỗi bước.

| Bài | Bước dừng | Phản hồi đầu | Phản hồi khi thử lại |
|---|---|---|---|
| feature-001, bỏ dấu chấm phẩy cuối câu | S2 sau khi hoàn tất S1 | Tiêu đề khối sửa hoặc đường dẫn không hợp lệ | JSON thiếu dấu phân cách |
| feature-002, định dạng tên hàm | S1 | Mã Python sai thụt lề | Phần tử thay thế thứ hai sai cấu trúc |
| feature-003, liệt kê bảng | S1 | Thiếu dấu kết thúc khối | Chuỗi JSON chưa đóng |

Kết quả khôi phục tiến độ vẫn được chấm riêng. Không hạ ngưỡng 2/3, không sửa đề bài hoặc phép thử ẩn.

Ở UC07, hai bài 01 và 02 đạt. Ca 03 thiếu câu lệnh assert trong một số phép thử, ca 04 trượt một phép thử của bộ đối chứng, ca 05 báo lỗi mã nguồn ngoài dự kiến và còn thiếu assert. Cả ba ca này cũng trượt trong lượt A. Không có ca nào chuyển từ đạt sang trượt trong ba bộ vừa chạy lại so với lượt A. Kết quả tổng hợp của lệnh chạy qua UIT vẫn là không đạt.
