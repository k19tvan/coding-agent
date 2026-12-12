# Hồ sơ kiểm chứng SE373.R11 ngày 12/12/2026

[Lượt kiểm chứng UC‑02, UC‑04, UC‑07 và UC‑09](recheck.md) ghi riêng kết quả sửa các ca còn thiếu ở đợt khảo sát trước.

[Kết quả trên hai phiên bản cố định b9704ff và be92389](final/README.md) gồm
các lượt ngoại tuyến, trực tuyến, kiểm tra lặp lại và phiên MCP riêng. Các lượt
trước đây trong tài liệu này được giữ nguyên để đối chiếu.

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

## Kiểm tra lại UC04 và UC07 ngày 12/12/2026

[Xem số đo từng ca và mã phiên chạy](uc04-uc07-checks.json). Mỗi lượt dùng một bản mã cố định. Bộ chấm độc lập và kho đích sqlparse không thay đổi. Các ca cần mô hình dùng Gemma qua UIT. Bộ CI chạy ngoại tuyến.

| Bản mã | Backend | CI | UC04 trên sqlparse | UC07 |
|---|---:|---:|---:|---:|
| `cfcac19` | 1.961 | 51/51 | 1/3 | 4/5 |
| `c2b4097` | 1.962 | 51/51 | 0/3 | 5/5 |
| `da66377` | 1.964 | 51/51 | 1/3 và 1/3 | Không chạy lại |
| `e04d0a7` | 1.966 | 51/51 | 1/3 và 2/3 | Không chạy lại |

### UC07. Sinh và kiểm chứng test

Bộ chấm yêu cầu câu lệnh `assert` ngay cả khi phép thử đã dùng `pytest.raises`. Với trường hợp đơn giản và loại ngoại lệ xuất hiện trong khai báo lỗi của mô-đun, tác tử kiểm tra thêm kiểu ngoại lệ thực tế. Các phép thử vẫn phải qua kiểm tra tĩnh, chạy pytest và đo độ bao phủ. Khi một test thất bại, tác tử nhận traceback và mã của hàm test đó. Cách lấy phần đầu của tệp trước đây có thể cắt mất hàm gây lỗi.

| Ca | Test đạt / đã chạy | Độ bao phủ tăng (điểm phần trăm) | Kết quả ở `c2b4097` |
|---|---:|---:|---|
| 01. Tính giá | 21/21 | 86,54 | Đạt |
| 02. Kiểm tra tài khoản | 32/32 | 86,96 | Đạt |
| 03. Dữ liệu thời tiết và I/O | 28/28 | 84,81 | Đạt |
| 04. Hoàn tiền | 16/17 | 85,25 | Phát hiện đúng lỗi, qua đối chứng |
| 05. Quản lý kho | 54/54 | 85,63 | Đạt |

Ở ca 04, công thức hoàn tiền cộng phí thay vì trừ phí. Một test thất bại trên mã có lỗi và vượt qua khi bộ chấm thay bằng bản sửa đối chứng. Cả năm ca đều giữ nguyên mã nguồn ban đầu. Kết quả 5/5 thuộc lượt chạy được ghi trong bảng. Các lượt trước có trường hợp suy diễn sai kết quả tính giá, nhầm giá trị trả về với số dư sau thao tác và sinh chuỗi JSON sai cú pháp.

### UC04. Thực hiện yêu cầu nhiều bước

Bộ UC04 có 11 ca kiểm tra bộ nhớ và quy trình cùng ba bài phát triển tính năng. Ngưỡng 2/3 chỉ tính trên ba bài tính năng. Cột `resolved` phản ánh kết quả của bộ chấm độc lập. Trạng thái `verification_failed` cho biết bước kiểm thử nội bộ của tác tử chưa qua. Chẳng hạn ở `cfcac19`, bài bỏ dấu chấm phẩy qua bộ chấm độc lập nhưng dừng ở bước kiểm thử thứ tư. Luồng tạm dừng và tiếp tục trong tiến trình mới được kiểm tra riêng bằng `scripts.demo_feature_resume`.

Ở `da66377`, hai lần chạy riêng UC04 đều đạt 12/14. Cả hai đều giải được bài định dạng tên hàm theo bộ chấm độc lập nhưng chưa hoàn tất bước kiểm thử do tác tử sinh. Bài liệt kê bảng dừng khi lập kế hoạch. Bài bỏ dấu chấm phẩy dừng khi lập kế hoạch trong lượt thứ nhất và khi kiểm tra trong lượt thứ hai. Không có phép thử gốc nào của sqlparse chuyển từ đạt sang trượt.

Khi sửa tệp Python, tác tử định vị hàm và lớp theo cây cú pháp của tệp gốc. Mô hình đề xuất mã, chương trình tính vị trí và thụt lề rồi kiểm tra phạm vi, cú pháp và vùng chồng lấn. Với hàm trả về nhiều giá trị, việc lấy cả kết quả làm chỉ số mảng có thể gây lỗi. Tác tử đối chiếu cách tách giá trị ở các lời gọi có sẵn. Đối với cấu trúc cây, nhóm chứa các phần tử con và phần tử lá có vai trò khác nhau. Trong sqlparse, sửa phần văn bản lưu tạm ở một nhóm có thể không thay đổi chuỗi đầu ra vì bộ kết xuất đọc giá trị ở các lá.

Ở `e04d0a7`, khi thêm phương thức vào mô-đun lớn, tác tử có thể đọc một ví dụ trong kho nếu tên tệp có ít nhất hai từ liên quan đến yêu cầu. Các tệp ví dụ chỉ cung cấp ngữ cảnh. Tác tử không chạy chúng. Lần sửa kế hoạch có hướng dẫn phân biệt tệp kiểm thử cần tạo với tệp đã có. Bộ kiểm thử gốc vẫn chạy sau mỗi bước.

Hai lượt chấm toàn bộ UC04 trên cùng bản `e04d0a7` dùng cùng đề bài và bộ chấm. Lượt đầu đạt 12/14, chỉ giải được bài bỏ dấu chấm phẩy. Lượt sau đạt 13/14, trong đó cả 11 ca quy trình đều qua và hai trong ba bài tính năng đạt. Ngưỡng 2/3 của đề tài được đáp ứng ở lượt sau. Lệnh chấm vẫn trả mã thoát 1 vì còn một ca thất bại. Hai lần chạy chưa đủ để kết luận tác tử đạt ngưỡng ổn định.

| Tính năng trong lượt sau | Bước đã xong | Bộ chấm độc lập | Trạng thái tác tử |
|---|---:|---|---|
| Bỏ dấu chấm phẩy cuối câu lệnh | 4/4 | Đạt | Reviewer yêu cầu chỉnh sửa |
| Định dạng chữ hoa, chữ thường của tên hàm | 5/5 | Đạt | Reviewer yêu cầu chỉnh sửa |
| Liệt kê tên bảng | 3/4 | Trượt | Kiểm thử nội bộ ở bước 4 thất bại |

Hai bản vá đạt kiểm thử vẫn dừng ở `review_required`. Kết quả chấm không thay thế quyết định phê duyệt. Ở bài thứ ba, phản hồi JSON đầu tiên bị lỗi định dạng. Lần thử tiếp theo nhận được mã Python hợp lệ và tác tử hoàn tất ba bước chỉnh sửa. Các kiểm thử ở bước thứ tư chưa qua. Bản ghi rút gọn không xác định được câu truy vấn cụ thể gây sai lệch. Không ghi nhận hồi quy hoặc vi phạm tính toàn vẹn trong ba bài.

Hai bản sau `c2b4097` chỉ thay đổi phần thực hiện tính năng của UC04 và kiểm thử tương ứng. Mã UC07 giữ nguyên. Lượt chạy backend ở `e04d0a7` có 19 cảnh báo về API sắp ngừng hỗ trợ của thư viện Rope.

### Cách chạy lại

Chạy trong thư mục `backend/` với kho đích đã tải và cấu hình mô hình cấp riêng cho tiến trình. Hai lệnh chấm qua mô hình tạo hai báo cáo riêng.

```bash
uv sync --frozen
uv run --frozen python scripts/fetch_target.py
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen pytest -q
OUT=$(mktemp -d)
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen python -m evals.run --offline --profile ci-offline --out "$OUT/ci"
RAG_EMBEDDER=hash uv run --frozen python -m evals.run --live --suite uc04 --out "$OUT/uc04"
RAG_EMBEDDER=hash uv run --frozen python -m evals.run --live --suite uc07 --out "$OUT/uc07"
uv run --frozen python -m scripts.demo_feature_resume --live
```
