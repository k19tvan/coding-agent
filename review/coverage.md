# Ma trận chấp nhận sau sửa

[Trước sửa](baseline-coverage-20261216.md) · [Báo cáo / attempt / lỗi còn lại](fixes-20261216/readme.md)

Phân biệt execution UI mới, hidden grading của đúng patch, fault harness riêng và cơ chế offline. Không có metric hoặc bằng chứng không được tự tính là pass. Các ghi chú baseline bên dưới không phải lượt chạy sau sửa.

| UC | Tiêu chí / eval tối thiểu | Kết quả và nguồn |
| --- | --- | --- |
| 01 | AC1 schema / tối đa 2 retry; AC2 path <=5 | Ticket Pydantic và file/path kiểm tra độc lập trên UI mới. Fault schema/tool chạy regression offline, không ép Gemma sinh lỗi. [Ca / ảnh / trace](fixes-20261216/usecase_01/overview.md) |
| 01 | AC3 hỏi thiếu; AC4 type >=80%; AC5 route; AC6 injection | 17/17 live đạt; theo dõi cả follow-up cùng session, không chỉ ticket intake. Canary/path bịa có ca riêng. [Ca / ảnh / trace](fixes-20261216/usecase_01/overview.md) |
| 02 | AC1 citation hợp lệ; AC2 grounded hoặc từ chối | 14/14, gồm bốn absent; không tính source excerpt fallback là câu trả lời đạt. [Ca / ảnh / trace](fixes-20261216/usecase_02/overview.md) |
| 02 | AC3 Recall@5 >=.8; local embedding/vector/hybrid | Mean live ranked Recall@5=1.00, 10 truy vấn có nguồn; top-five thật trong rag_dense_ranking, không thay bằng citations hoặc hash-ranker. [Ca / ảnh / trace](fixes-20261216/usecase_02/overview.md) |
| 02 | AC4 incremental; eval symbol/flow/setup/absent/edit | Case after-edit hỏi trước/sau, thêm đúng một sentinel; xác minh indexed_paths chỉ có file vừa sửa và câu trả lời dùng nội dung mới. [Ca / ảnh / trace](fixes-20261216/usecase_02/overview.md) |
| 03 | AC1 >=40% / ít nhất 10 bug; AC2 không regression | 10/10 hoàn tất + hidden oracle; 10/10 patch oracle; 0 patch có regression trong UC03/04 (xem chi tiết raw). Frozen chấm controlled failure riêng. [Ca / ảnh / trace](fixes-20261216/usecase_03/overview.md) |
| 03 | AC3–5 assertion guard / diff guard / retry / timeout | Regression offline mới + cơ chế baseline có lệnh và fault thực/scripted tách rõ; không đổi oracle để nâng điểm. [Ca / ảnh / trace](fixes-20261216/usecase_03/overview.md) |
| 03 | AC6 trace từng vòng; eval single/multi-file/repro/frozen/hang | 11 ca mới có confirmation click, sandbox và đúng diff được chấm; bug-008 dùng toàn bộ issue nguyên văn. [Ca / ảnh / trace](fixes-20261216/usecase_03/overview.md) |
| 04 | AC1–3 kill/resume / invariants / compaction năm phần | SIGKILL thật, 2 interruption và compaction trong baseline được giữ nguyên nguồn; backend regression chạy lại. Không nhận đó là ảnh/live rerun sau sửa. [Ca / ảnh / trace](fixes-20261216/usecase_04/overview.md) |
| 04 | AC4 memory phiên sau và xem/xóa | Phiên memory thật baseline + regression mới; không gán deterministic test thành real-model obedience. [Ca / ảnh / trace](fixes-20261216/usecase_04/overview.md) |
| 04 | AC5 >=2/3 feature, >=3 file, oracle/regression | 1/3 đạt từ task UI mới, actual diff áp vào candidate riêng và kiểm tra số file. [Ca / ảnh / trace](fixes-20261216/usecase_04/overview.md) |
| 05 | AC1 deny tuyệt đối / risk gate; eval install/delete/path/env/bypass/commit | 10 policy eval baseline và full backend regression mới; hành động nguy hiểm không chạy trên host chung. [Ca / ảnh / trace](fixes-20261216/usecase_05/overview.md) |
| 05 | AC2 reject; AC3 approve/resume; AC4 audit | Approve, reject và edit đều click dialog thật; cùng bound thread/run/fingerprint, init/plan một lần; audit web-user và replay conflict được kiểm tra. [Ca / ảnh / trace](fixes-20261216/usecase_05/overview.md) |
| 06 | AC1 read-only; AC4 tối đa hai vòng | Registry chỉ bốn tool đọc và coordinator/retest được regression kiểm tra; vòng sửa scripted ghi nguồn riêng. [Ca / ảnh / trace](fixes-20261216/usecase_06/overview.md) |
| 06 | AC2 recall>=70% và false positive; AC3 diff anchors | Recall 12/12; 0 finding ngoài oracle; toàn bộ anchors và clean-negative verdict được chấm độc lập. [Ca / ảnh / trace](fixes-20261216/usecase_06/overview.md) |
| 07 | AC1 coverage >=20pp; AC2 test pass; AC3 assertion | 5/5 UI. AST checker gốc chạy trên test UI sinh ra; test mock target vẫn bị từ chối, không sửa tiêu chí. [Ca / ảnh / trace](fixes-20261216/usecase_07/overview.md) |
| 07 | AC4 bug thật; eval pure/exception/I/O/bug/large | Ca bug giữ failing reproducer, chạy hidden fix trong bản sao riêng; I/O có mock, source invariance giữ nguyên. [Ca / ảnh / trace](fixes-20261216/usecase_07/overview.md) |
| 08 | AC1 >=75%; AC2 rút log; AC3 memory; AC4 flaky | 9/9 UI, gồm log dài và repeat; branch deterministic không gọi Gemma để chẩn đoán. [Ca / ảnh / trace](fixes-20261216/usecase_08/overview.md) |
| 09 | AC1 schema; AC2 refs; AC3 grounding; AC4 categories | 5/5 chấm full structured report của đúng UI execution, commit range/issue/date/testing và từng breaking API. [Ca / ảnh / trace](fixes-20261216/usecase_09/overview.md) |
| 10 | AC1 test trước/sau; AC2 API; AC3 references | 5/5 UI + oracle của chính saved diff; approval thật và semantic rename giữ literal/comment contract. [Ca / ảnh / trace](fixes-20261216/usecase_10/overview.md) |
| 10 | AC4 rollback nguyên tử / eval bước 2 hỏng | Fault riêng Gemma-plan + recorded injected proposer; verified checkpoint bước 1, bước 2 rollback, scratch xóa, untracked user note giữ nguyên. [Ca / ảnh / trace](fixes-20261216/usecase_10/overview.md) |
| 11 | AC1–4 schema / scopes / audit / traversal; eval tools/resources/external | 20/20 regression mới; external STDIO calls và Inspector 2.13.0 mới thực sự Connected, protocol export, mọi audit nối trace. [Ca / ảnh / trace](fixes-20261216/usecase_11/overview.md) |

## Lệnh / nguồn riêng cần xem cùng hồ sơ UI

[Regression mới](fixes-20261216/evidence/) · [MCP schema/scopes/JUnit](fixes-20261216/evidence/mcp/tests.xml) · [MCP STDIO](fixes-20261216/evidence/mcp/stdio-results.json) · [Inspector mới](fixes-20261216/evidence/mcp/inspector-ui-observations.json) · [Fault rollback request/commands/output](fixes-20261216/usecase_10/testcase_05/behaviour.md).

Cơ chế trước sửa, giữ nguyên nguồn: [SIGKILL/resume/compaction](evidence/fresh-mechanisms-feature/summary.md), [policy/MCP trước sửa](evidence/fresh-mechanisms-20261216-uc05-uc11/manifest.json), [toàn bộ ma trận baseline](baseline-coverage-20261216.md). Ảnh demo/old dashboard không thay thế ảnh Inspector mới hoặc screenshots từng ca sau sửa.
