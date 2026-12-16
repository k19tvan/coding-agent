# UC-04 · sigkill-separate-process-resume

**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**

Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.

## Lệnh nguyên văn

````bash
bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh
````

## Kỳ vọng

SIGKILL thật sau step 2; process mới resume, không replay step hoàn thành.
