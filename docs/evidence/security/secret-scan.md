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
