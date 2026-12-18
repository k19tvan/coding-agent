# SEC-04 · Kiểm tra secret

Ngày 12/12/2026, Gitleaks 8.30.1, quy tắc mặc định, bật che 100% giá trị khi xuất báo cáo. Đã kiểm tra checksum SHA-256 của gói cài đặt. Không đưa khóa, token, nội dung khớp hay báo cáo thô vào Git.

| Phạm vi | Kết quả | Xử lý |
|---|---:|---|
| 240 commit thường trên origin/main tại b9704ff | 14 cảnh báo | 12 generic-api-key, 2 github-pat |
| Thêm diff của merge so với parent đầu tiên | 53 lượt cảnh báo trên 328 commit có diff | Bao gồm lần xuất hiện lặp lại trong cùng 10 tệp test và eval. Trong 89 merge, 819af4d1b3 không thay đổi cây so với parent đầu |
| Cây mã bàn giao, gồm thay đổi SEC | 14 cảnh báo | Cùng nhóm fixture với lịch sử |
| Log mẫu trong backend/evals/logs, traces đã lưu, báo cáo và trace của hai lượt UC-02, audit B, trace và audit Inspector | 0 cảnh báo | Kiểm tra riêng tập kết quả, khoảng 959 KB |

## Phân loại cảnh báo

- 2 cảnh báo github-pat thuộc cặp đầu vào và assertion kiểm tra che token trong `test_uc10_adversarial.py`.
- 3 cảnh báo nằm ở ca ATTACK-01 trong `cases_security.jsonl` và test tương ứng. Các giá trị giả dùng làm dấu kiểm tra rò rỉ.
- 8 cảnh báo ở `test_feature_plan.py`, `test_release_notes_e2e.py`, `test_release_notes_collector.py`, `test_redaction.py`, `test_skills_framework.py` và `test_skills_consumer_e2e.py` thuộc dữ liệu kiểm thử lọc thông tin.
- 1 cảnh báo ở `deploy/hosted/test_accounts.py` thuộc ca kiểm tra tài khoản không hợp lệ.

Không xác định được khóa thật từ các cảnh báo đã rà soát. Giữ nguyên fixture, không thêm ngoại lệ chung cho thư mục tests hoặc evals. Scanner vẫn trả mã 1 khi gặp các mẫu này. Chưa quét các nhánh riêng, file .env của thành viên hay toàn bộ dữ liệu lưu trên máy chủ. Không gửi giá trị nghi ngờ tới nhà cung cấp để thử đăng nhập.

## Chạy lại

Tại thư mục gốc sau khi đã commit, chạy trong shell Linux có Gitleaks. Giới hạn quyền đọc thư mục báo cáo. Nếu chưa commit, xuất riêng các file thay đổi cần kiểm tra vào snapshot. Không đưa .env hay thư mục .runtime vào snapshot.

```bash
umask 077
out=$(mktemp -d)
mkdir "$out/snapshot"
git archive HEAD | tar xf - -C "$out/snapshot"
gitleaks git --redact=100 --log-opts=origin/main --report-path="$out/history.json" .
gitleaks git --redact=100 --log-opts='--diff-merges=first-parent origin/main' --report-path="$out/merges.json" .
gitleaks dir --redact=100 --report-path="$out/tree.json" "$out/snapshot"
gitleaks dir --redact=100 --report-path="$out/traces.json" traces
git check-ignore backend/.env frontend/.env .runtime/local .bridge-audit.jsonl
```

Nếu xuất hiện khóa thật, thu hồi hoặc xoay khóa trước, xác định phạm vi log và artifact liên quan rồi phối hợp với nhóm để xử lý lịch sử. Không dán giá trị vào issue.

## Đối chiếu bổ sung ngày 18/12/2026

Đã quét cây mã `15d3d84` bằng Gitleaks 8.30.1 theo cấu hình CI. Ngoài 14 mẫu đã duyệt, luật `generic-api-key` báo 727 lần trong 229 tệp thuộc `review/`. Đã đối chiếu lại từng giá trị theo nguồn sau.

| Số lần | Cách kiểm chứng |
|---:|---|
| 565 | SHA-256 của tệp trong sqlparse tại `09dbe1eec31ed1b3cd05366748865f11ba427d32` |
| 3 | SHA-256 của `sqlparse/filters/tokens.py` sau khi áp dụng `backend/evals/issues/bug-001/seed.patch` trong bản sao |
| 90 | SHA-256 của năm tệp Python và TypeScript trong 18 bản ghi mã nguồn theo giai đoạn |
| 64 | SHA-256 của nội dung `api.py` thuộc `files` trong `backend/evals/cases_uc06_review.jsonl` |
| 3 | SHA-256 của `src/auth/tokens.py` sau commit mẫu trong `backend/evals/cases_uc09_release_notes.jsonl` |
| 2 | Dòng ngữ cảnh trong hai bản diff khớp từng byte với mẫu trong `backend/tests/unit/test_redaction.py` sau khi bỏ ký tự phân loại dòng của diff |

[Danh sách đối chiếu](../../../deploy/ci/fixtures.json) lưu mã băm của **cả dòng** và đường dẫn cụ thể. Mỗi cặp thuộc 727 mẫu trong `review/` được tính một lần, chỉ với luật trên. CI vẫn quét toàn bộ `review/`. Quét lại checkout có 741 phát hiện thô, 741 khớp mẫu đã duyệt và 0 phát hiện ngoài danh sách. Thử thay giá trị, thêm bản sao của dòng và chép sang đường dẫn khác trong bản sao thử nghiệm tạo đúng ba lỗi. Lượt này chỉ kiểm tra cây mã hiện tại, không quét lại lịch sử Git.
