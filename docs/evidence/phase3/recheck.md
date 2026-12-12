# Kiểm chứng bổ sung cho UC‑02, UC‑04, UC‑07 và UC‑09

Ngày 12/12/2026, nhóm chạy bốn bộ đánh giá với Gemma 4 26B qua UIT. UC‑02 và UC‑04 dùng bản sqlparse `09dbe1e`. UC‑07 và UC‑09 dùng các kho thử nghiệm do từng bộ dựng riêng. [Số đo theo ca](recheck.json) ghi mã lần chạy và commit cho từng bộ. Mỗi lượt có cùng commit ở thời điểm bắt đầu và kết thúc. Tệp chỉ giữ kết quả chấm và các chỉ số cần đối chiếu.

| Bộ | Commit | Kết quả | Điều kiện kiểm tra |
|---|---|---:|---|
| UC‑02 | `6f63469` | 14/14 | Recall@5 bằng 1,00. Cả 20 trích dẫn đều hợp lệ. |
| UC‑04 | `d7504cf` | 13/14 | 11/11 ca quy trình và bộ nhớ. Bộ chấm độc lập xác nhận 2/3 tính năng, không có hồi quy. |
| UC‑07 | `6f63469` | 5/5 | Độ bao phủ tăng từ 83,33 đến 86,96 điểm phần trăm theo từng ca. Ca 04 phát hiện lỗi và sinh một báo cáo. |
| UC‑09 | `6f63469` | 5/5 | Tỉ lệ đúng lược đồ, tỉ lệ tham chiếu hợp lệ và độ chính xác phân loại đều bằng 1,00. |

## Phạm vi kết luận

- UC‑02 dùng `RAG_STRATEGY=adaptive` và `RAG_EMBEDDER=hash`. Ở lượt đầu, câu hỏi về luồng định dạng chỉ trích nơi gọi hàm. Lượt sau kiểm tra riêng hai đầu của lời gọi. Kết quả không đại diện cho chế độ đọc toàn bộ kho mặc định hay dịch vụ nhúng Qwen.
- UC‑04 gồm sáu ca về bộ nhớ, năm ca về lập kế hoạch và khôi phục tác vụ, ba bài lập trình. Chỉ ba bài cuối dùng bộ chấm tính năng độc lập. Ở lượt `6f63469`, chỉ bài 001 đạt. Trên `d7504cf`, hai bài 001 và 002 đạt trong cùng một lượt. Bài 001 dừng để chờ người duyệt. Bài 002 qua bộ chấm độc lập nhưng tác tử báo `verification_failed` khi chạy kiểm thử trong bản sao làm việc. Bài 003 về trích xuất tên bảng từ SQL không qua kiểm chứng. Cả ba bản sao đều không có hồi quy trên tập kiểm thử gốc và không vi phạm tính toàn vẹn. Kết quả đạt ngưỡng 2/3 của T08. Bộ chạy tổng hợp vẫn trả mã thoát 1 vì có một bài trượt. Các lượt phát triển cho kết quả khác nhau, nên chưa thể coi 2/3 là mức bảo đảm cho mọi lượt.
- UC‑07 đối chiếu nội dung trích với đúng nguồn đặc tả. Khi mô hình bỏ dấu định dạng mã nội tuyến, bộ kiểm chứng tìm lại câu gốc trước khi lập báo cáo. Phép kiểm tra tính toàn vẹn mã nguồn đạt ở cả năm ca.
- UC‑09 kiểm tra từng mô-đun Python mới theo danh sách tệp của commit. Một dòng bổ sung chỉ xác nhận sự hiện diện của tệp. Các nhận định về hành vi vẫn phải qua bộ kiểm chứng.

Từ `6f63469` đến `d7504cf`, thay đổi mã nguồn và kiểm thử chỉ thuộc UC‑04. Bảng ghi kết quả từng bộ trọn vẹn. [Lượt khảo sát trước](final/README.md) vẫn được lưu riêng.

## Chạy lại

Từ thư mục `backend/`, cấu hình kết nối UIT cho tiến trình và chọn `LLM_PROVIDER=openai_compatible`, `LLM_MODEL=gemma-4-26b`, `RAG_EMBEDDER=hash`. Máy chạy UC‑04 phải hỗ trợ môi trường cô lập của bộ công cụ. Mỗi thư mục đầu ra dùng cho một lượt riêng.

```bash
uv sync --frozen
uv run --frozen python scripts/fetch_target.py
RAG_STRATEGY=adaptive uv run --frozen python -m evals.run --suite uc02 --live --out /tmp/se373-rag
uv run --frozen python -m evals.run --suite uc04 --live --out /tmp/se373-feature
uv run --frozen python -m evals.run --suite uc07,uc09 --live --out /tmp/se373-tests-notes
```

## Kiểm thử hồi quy

Trên `d7504cf`, pytest đạt 2.054/2.054 với 19 cảnh báo. Sáu bộ CI ngoại tuyến đạt 52/52 và qua kiểm tra chính sách. Bộ CI và pytest có các ca trùng nhau. Kết quả CI không thay thế phép đo với UIT.

```bash
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen pytest -q
LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run --frozen python -m evals.run --profile ci-offline --offline --out /tmp/se373-ci
uv run --frozen python -m evals.compare --check-policy /tmp/se373-ci --profile ci-offline
```
