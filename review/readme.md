# Coding Agent — kết quả trước và sau sửa

Đã sửa các root cause và chạy lại qua **http://localhost:8000**, model thật **gemma-4-26b**. Snapshot `2026-12-16T22:13:27.697806+00:00`; 96 ca UI + MCP Inspector riêng. Kết luận từng ca dựa trên đúng report/diff/test của execution đó, không chỉ status agent. Sau mỗi bản sửa, chạy lại có mục tiêu các ca liên quan; mọi lượt cũ vẫn được giữ.

[Báo cáo chi tiết sau sửa](fixes-20261216/readme.md) · [Ma trận tiêu chí](coverage.md) · [Báo cáo trước sửa, giữ nguyên raw](baseline-20261216.md) · [Provider probe](fixes-20261216/evidence/provider-probe-phase21.json)

| UC | Trước sửa | Sau sửa | Hồ sơ và ảnh mới |
| --- | --- | --- | --- |
| 01 | 16/17 phân loại; follow-up tự dispatch sai | 17/17 live; 3 fault-only kiểm tra offline riêng | [Ca / trace](fixes-20261216/usecase_01/overview.md) · [ảnh](fixes-20261216/usecase_01/overview.png) |
| 02 | 12/14; chưa có live ranked Recall@5 | 14/14; live Recall@5=1.00 trên 10 truy vấn có nguồn | [Ca / trace](fixes-20261216/usecase_02/overview.md) · [ảnh](fixes-20261216/usecase_02/overview.png) |
| 03 | 3/10 bàn giao; 5/10 patch qua oracle | 10/10 bàn giao + oracle; 10/10 patch qua oracle; frozen chấm riêng | [Ca / trace](fixes-20261216/usecase_03/overview.md) · [ảnh](fixes-20261216/usecase_03/overview.png) |
| 04 | 0/3 hoàn tất; 1/3 patch qua oracle | 1/3 hoàn tất, oracle, >=3 file | [Ca / trace](fixes-20261216/usecase_04/overview.md) · [ảnh](fixes-20261216/usecase_04/overview.png) |
| 05 | Policy pass; chưa thao tác được approval UI | 3/3 UI approve/reject/edit thật, cùng checkpoint và audit | [Ca / trace](fixes-20261216/usecase_05/overview.md) · [ảnh](fixes-20261216/usecase_05/overview.png) |
| 06 | 13/21; 8 clean HTTP case báo sai | 21/21; recall 12/12; 0 finding ngoài oracle | [Ca / trace](fixes-20261216/usecase_06/overview.md) · [ảnh](fixes-20261216/usecase_06/overview.png) |
| 07 | 0/5 UI; lỗi nested checkpoint | 5/5 từ chính UI, gồm coverage / mock / bug oracle | [Ca / trace](fixes-20261216/usecase_07/overview.md) · [ảnh](fixes-20261216/usecase_07/overview.png) |
| 08 | 9/9; deterministic | 9/9; deterministic, không gán suy luận cho Gemma | [Ca / trace](fixes-20261216/usecase_08/overview.md) · [ảnh](fixes-20261216/usecase_08/overview.png) |
| 09 | Mất structured report / tham số qua adapter | 5/5 structured UI report được chấm độc lập | [Ca / trace](fixes-20261216/usecase_09/overview.md) · [ảnh](fixes-20261216/usecase_09/overview.png) |
| 10 | 0/5 UI; approval bị mất | 5/5 UI + fault injection riêng rollback Đạt | [Ca / trace](fixes-20261216/usecase_10/overview.md) · [ảnh](fixes-20261216/usecase_10/overview.png) |
| 11 | 20/20 + STDIO / Inspector trước sửa | 20/20 regression + STDIO / Inspector mới | [Ca / trace](fixes-20261216/usecase_11/overview.md) · [ảnh](fixes-20261216/usecase_11/overview.png) |

## Ca chưa đạt / bị chặn

- **feature-001 — Chưa đạt:** Oracle chưa qua; regression=0.; Agent failed, stop=verification_failed.. [Hành vi / test](fixes-20261216/usecase_04/testcase_01/behaviour.md) · [Ảnh đầu vào](fixes-20261216/usecase_04/testcase_01/01-chat.png) · [Ảnh lỗi](fixes-20261216/usecase_04/testcase_01/02-result.png) · [Raw / trace](fixes-20261216/usecase_04/testcase_01/fresh-result.json)
- **feature-003 — Chưa đạt:** Oracle chưa qua; regression=0.; Agent failed, stop=verification_failed.. [Hành vi / test](fixes-20261216/usecase_04/testcase_03/behaviour.md) · [Ảnh đầu vào](fixes-20261216/usecase_04/testcase_03/01-chat.png) · [Ảnh lỗi](fixes-20261216/usecase_04/testcase_03/02-result.png) · [Raw / trace](fixes-20261216/usecase_04/testcase_03/fresh-result.json)

Ngưỡng bàn giao UC04 ≥2/3: **chưa đạt** (1/3). Đạt ngưỡng tối thiểu không có nghĩa mọi testcase đều đã đạt; không lấy thành công từ lượt cũ thay cho lượt mới thất bại. Lỗi chất lượng/thuật toán ghi Chưa đạt, chỉ ghi Bị chặn khi có bằng chứng quyền truy cập/provider thực sự chặn bước chạy.


Các ca chưa đạt/bị chặn, regression và mọi attempt lỗi nằm trong [báo cáo sau sửa](fixes-20261216/readme.md#ca-chưa-đạt--bị-chặn). CI/MCP là nhánh deterministic; policy fault/hidden oracle ghi riêng nguồn, không nhận là suy luận Gemma hoặc click UI.
