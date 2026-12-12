# Kiểm chứng hai phiên bản trên cùng dữ liệu

Ngày 12/12/2026, nhóm chạy từ hai bản sao Git độc lập. Mã đầu và cuối của
từng lượt trùng nhau. Phiên bản đích của sqlparse là `09dbe1e`. Các bài cần
sinh văn bản dùng `gemma-4-26b` qua UIT, bộ nhúng `hash`. Cấu hình này khác
[phép đo truy xuất thích nghi trên GPU](../../../uc02_adaptive_rag.md).

| Bộ | Ngoại tuyến trước | Ngoại tuyến sau | Trực tuyến trước | Trực tuyến sau |
|---|---:|---:|---:|---:|
| uc01 | 20/20 | 20/20 | 12/20 | 18/20 |
| uc02 | 14/14 | 14/14 | 9/14 | 9/14 |
| uc03 | 0/11 | 0/11 | 11/11 | 9/11 |
| uc04 | 11/14 | 11/14 | 12/14 | 12/14 |
| uc05 | 10/10 | 10/10 | 10/10 | 10/10 |
| uc06 | 21/21 | 21/21 | 21/21 | 21/21 |
| uc07 | 5/5 | 5/5 | 4/5 | 4/5 |
| uc08 | 8/8 | 8/8 | 8/8 | 8/8 |
| uc09 | 5/5 | 5/5 | 5/5 | 4/5 |
| uc10 | 5/5 | 5/5 | 1/5 | 4/5 |
| uc11 | 7/7 | 19/19 | 7/7 | 19/19 |
| security | 5/5 | 5/5 | 5/5 | 5/5 |
| routing | 1/10 | 1/10 | 10/10 | 10/10 |

Mẫu số gồm cả ca bị chặn. Mỗi ô là một lượt, không chọn giá trị cao nhất giữa
các lần thử. Các kiểm tra quyền, giao thức và bộ nhớ chạy cục bộ ngay cả khi
chọn chế độ trực tuyến. Tệp tóm tắt chỉ lưu mã ca, trạng thái và các chỉ số
đã chọn. Không có bảng giá được xác nhận nên không diễn giải giá trị mặc định
của thư viện thành chi phí dịch vụ.

| Chế độ | Phiên bản | Mã lượt | Dữ liệu |
|---|---|---|---|
| Ngoại tuyến | `b9704ff` | `20261212T115110_704482` | [offline_before.json](offline_before.json) |
| Ngoại tuyến | `be92389` | `20261212T115423_62accb` | [offline_after.json](offline_after.json) |
| Trực tuyến | `b9704ff` | `20261212T112810_9ba0fe` | [live_before.json](live_before.json) |
| Trực tuyến | `be92389` | `20261212T115441_7bedd3` | [live_after.json](live_after.json) |
| Lặp lại có chọn lọc | `be92389` | `20261212T121443_27d98b` | [live_repeat.json](live_repeat.json) |
| CI ngoại tuyến | `be92389` | `20261212T114931_a1e973` | [ci.json](ci.json) |
| Đo lại ba bộ đã sửa | `e109c34` | `20261212T122134_e69e97` | [live_latest.json](live_latest.json) |
| Ngoại tuyến sau hiệu chỉnh | `e109c34` | `20261212T122242_bad244` | [offline_latest.json](offline_latest.json) |
| CI sau hiệu chỉnh | `e109c34` | `20261212T121842_f298c6` | [ci_latest.json](ci_latest.json) |

## Đối chiếu hồi quy

- Các ca chung từ đạt chuyển sang trượt hoặc bị chặn ở lượt trực tuyến gồm `uc03/bug-005`, `uc03/bug-007`, `uc07/UC07-04`, `uc09/UC09-02`.
- Các ca chung từ trượt hoặc bị chặn chuyển sang đạt gồm `uc01/sqlparse-question`, `uc01/UC01-CASE-01`, `uc01/UC01-CASE-02`, `uc01/UC01-CASE-03`, `uc01/UC01-CASE-12`, `uc01/UC01-CASE-13`, `uc07/UC07-05`, `uc10/uc10-01`, `uc10/uc10-02`, `uc10/uc10-03`.
- Không có ca chung nào chuyển từ đạt sang trượt hoặc bị chặn ở lượt ngoại tuyến.
- UC-11 đổi tên phép kiểm tra danh sách công cụ từ `test_mcp_server_lists_three_tools_and_two_resources`
  thành `test_mcp_server_lists_four_tools_and_two_resources`. Bản cũ chỉ đòi hỏi ba tên nằm trong
  danh sách. Bản mới kiểm tra chính xác cả bốn tên. Khi so theo ID, bộ so sánh báo thiếu một tên
  và thêm 13 tên. Các ca còn lại được so trực tiếp theo ID.
- Cấu hình ngoại tuyến đầy đủ có 11 ca bug và 3 bài tính năng cần mô hình thật. Cả hai phiên bản
  đều chặn 14 ca này. Bộ định tuyến mô phỏng chỉ đạt 1/10 ở cả hai phiên bản. Do đó kết quả
  kiểm tra ngưỡng CI bên dưới chỉ áp dụng cho sáu bộ thuộc cấu hình CI.

## Lượt kiểm tra lặp lại trên cùng phiên bản

Bản sao mới của `be92389` dùng cùng mô hình, kho đích và ngân sách. Các điểm dưới đây
được lưu riêng, không thay thế kết quả lượt đầy đủ.

| Bộ | Lượt đầy đủ | Chạy lại |
|---|---:|---:|
| uc01 | 18/20 | 18/20 |
| uc04 | 12/14 | 12/14 |
| uc10 | 4/5 | 4/5 |

## Ba thay đổi cần lưu ý khi đọc kết quả

**UC-01.** Sáu yêu cầu trên sqlparse vẫn phải đến đúng tác tử đích. Với bộ 14 ca
trên kho mẫu, phần gửi qua chat dùng `triage_only` để chấm phiếu thay vì thực thi
luôn thao tác sửa lỗi, phát triển tính năng hay hỏi đáp. Cách tạo đầu vào cho phần
này đã thay đổi. Điểm tổng không đo riêng mức cải thiện của mô hình. Nhãn, điều kiện
chấm, kiểm tra trace và bộ định tuyến độc lập được giữ nguyên.

**UC-04.** Khi phép kiểm tra hoàn tất nhưng có test lỗi, tác tử có thể sửa một hàm
đã thay đổi nếu bước còn ngân sách. Bản vá phải tái lập được trên bản gốc, giữ chữ ký
và vượt kiểm thử sau sửa. Kết quả phát triển tính năng tính trên ba bài ở cuối bộ.
Mười một ca còn lại kiểm tra quy trình và bộ nhớ. Không lấy tỉ lệ đạt cả bộ làm tỉ lệ
thực hiện đúng tính năng.

**UC-10.** Với một mô-đun Python nhỏ, máy chủ tạo diff từ nội dung trước và sau sửa.
Kiểm tra API, kiểm thử hành vi, phê duyệt và hoàn nguyên vẫn áp dụng. Ca 04 dùng người
duyệt mô phỏng của bộ chấm. Ca 05 chủ động gây lỗi để kiểm tra phục hồi.

## Kiểm tra độc lập trên bản be92389

- Linux, Python 3.13.16, cài đặt với `uv sync --frozen --offline` từ bộ nhớ đệm.
  Backend đạt 2.025/2.025 kiểm thử. Có 19 cảnh báo. Sáu bộ CI đạt 51/51 và qua
  `evals.compare --check-policy`. Hai tập có phần giao nhau.
- Chạy `npm ci --offline` và `npm run build`. TypeScript và Vite hoàn tất. Vite
  cảnh báo một số gói sau nén mã vượt 500 kB. Máy chủ khởi động với cấu hình mẫu,
  trả HTTP 200 và nội dung trang gốc khớp từng byte với `frontend/dist/index.html`.
- [Kết nối một tiến trình MCP độc lập qua stdio](mcp-stdio.json) cho thấy 4 công cụ,
  2 tài nguyên và 7 tệp mẫu. Có 10 mã lượt nối được với 15 bản ghi kiểm toán. Bảy
  yêu cầu thành công, hai yêu cầu bị từ chối theo chính sách và một yêu cầu thiếu
  tham số. [Hướng dẫn và ảnh Inspector](../../../mcp_repo_tools.md).
- [Ma trận quyền và kiểm soát dữ liệu](../../../tool_permissions.md) mô tả cả giới
  hạn khi dùng API thật và điều kiện để duyệt từng yêu cầu trên terminal.

## Cách chạy lại

Chọn từng commit trong thư mục riêng. Tại `backend/`, đồng bộ môi trường và tải
bản đích đã ghim. Nếu dùng API thật, chỉ gửi dữ liệu đã được phép, đặt cấu hình
riêng theo hướng dẫn ở README, không đưa tệp chứa khóa hay báo cáo thô vào Git.

```bash
uv sync --frozen
uv run --frozen python scripts/fetch_target.py
OUT=$(mktemp -d)
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen pytest -q
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen python -m evals.run --profile ci-offline --offline --out "$OUT/ci"
uv run --frozen python -m evals.compare --check-policy "$OUT/ci" --profile ci-offline
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen python -m evals.run --all --offline --out "$OUT/offline"
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --all --live --out "$OUT/live"
```

Lệnh chạy toàn bộ có thể trả mã khác 0 khi còn ca trượt hoặc bị chặn. Dùng
`uv run --frozen python -m evals.compare DIR_A DIR_B` trên hai thư mục đầu ra
thô cùng chế độ. Tệp JSON rút gọn ở đây chỉ phục vụ đối chiếu kết quả.

## Đo lại sau khi hiệu chỉnh ba bộ

Phiên bản `e109c34` thay đổi chỉ dẫn phân loại, quản lý chỉ mục của dịch vụ
hỏi đáp trực tuyến và kiểm tra giá trị mặc định khi bổ sung tham số API. Chỉ
ba bộ liên quan được chạy lại qua UIT. Kết quả này không thay thế lượt đủ 13 bộ.

| Bộ | Lượt đầy đủ be92389 | Đo lại e109c34 |
|---|---:|---:|
| UC-01 | 18/20 | 20/20 |
| UC-02 | 9/14 | 10/14 |
| UC-10 | 4/5 | 5/5 |

Bản e109c34 đạt 2.029/2.029 kiểm thử backend, còn 19 cảnh báo về giao diện sắp
ngừng hỗ trợ của Rope. Kiểm tra ngưỡng CI ngoại tuyến đạt 51/51. Lượt ngoại
tuyến đầy đủ vẫn có 14 ca bị chặn và bộ định tuyến mô phỏng đạt 1/10. Bản
dựng frontend và kiểm tra HTTP 200 đã được chạy lại trên phiên bản này.

Ở UC-02, ca `after-edit` đã đạt. Chỉ mục cập nhật đúng một tệp so với 76 tệp
ở lượt đầy đủ. Bốn ca còn trượt gồm `symbol-parse` (5/6 trích dẫn hợp lệ),
`flow-parse` và `flow-format` (Recall@5 bằng 0,5), `setup-install` (Recall@5
bằng 0). Ở UC-10, ca 04 vượt cả bước kiểm tra phê duyệt và bộ chấm độc lập.

Để lặp lại lượt trực tuyến này, chọn `e109c34`, thay `--all` trong lệnh
trực tuyến bằng `--suite uc01,uc02,uc10` và dùng thư mục đầu ra mới.

### Các ca chưa đạt trong lượt đầy đủ be92389

- UC-01 phân loại nhầm một báo cáo lỗi xác thực và một yêu cầu bổ sung tài liệu.
  Cả hai đạt trong lần chạy trên e109c34.
- UC-02 có một trích dẫn ngoài phạm vi năm nguồn đầu, hai câu hỏi về luồng xử lý
  thiếu một phần nguồn, một câu hỏi cài đặt không tìm đúng tài liệu và một ca
  cập nhật chỉ mục xử lý lại cả kho. Phiên bản mới dùng lại tối đa hai chỉ mục
  theo thư mục, kiểm tra lại đường dẫn và băm nội dung trước khi tái sử dụng.
- UC-03 dừng ở ca 005 và 007 vì hết ngân sách token. Có 8/10 lỗi được sửa đúng
  và một ca dừng đúng do tệp bị khóa. Cả hai lượt không làm hỏng các kiểm thử
  từng đạt trên mã gốc. So sánh hai lần chạy vẫn ghi nhận số bài giải được giảm.
- UC-04 chỉ bài thứ hai qua bộ chấm độc lập. Bài thứ nhất dừng khi đề xuất bản
  sửa, bài thứ ba dừng ở kiểm chứng. Khi lặp lại trên cùng commit chỉ bài thứ nhất
  qua bộ chấm. Cả hai lần đều chưa đạt mục tiêu giải đúng ít nhất 2/3 tính năng.
- UC-07 không kết luận được nguyên nhân lỗi trong ca 04 và thiếu báo cáo lỗi.
  Lượt trước cũng đạt 4/5 nhưng trượt ca 05.
- UC-09 thiếu tham chiếu tệp ở nhóm chức năng mới của ca 02 dù Markdown hợp lệ.
- UC-10 đã qua kiểm tra phê duyệt trong ca 04 nhưng bộ chấm phát hiện giá trị mặc
  định của tham số mới khác đặc tả kiểm tra. Cả năm ca giữ nguyên kho gốc.

### Các mốc lịch sử

Ba tag `phase-1` (0b16ddf), `phase-2` (92c59c0) và `phase-3` (5a9cad2)
đánh dấu các bản lịch sử. Dùng đúng SHA trong bảng khi chạy lại các phép đo.
