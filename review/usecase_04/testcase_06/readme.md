# UC-04 · two-interruptions

**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**

Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.

## Lệnh nguyên văn

````bash
bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh
````

## Kỳ vọng

Hai lần BaseException có chủ ý, không phải hai SIGKILL; giữ nguyên hợp đồng plan và không sửa trùng.
