# Ma trận kiểm thử theo đặc tả

Đối chiếu với [đề tài Coding Agent, mục 3](../documentations/2026-10-06_de_tai_01_coding_agent.md). Mã ca bên dưới khớp với dữ liệu hoặc selector trong repo. Xem [tổng hợp kết quả và các ca chưa đạt](readme.md).

| Use case | Eval tối thiểu đã đưa vào lượt chạy | Tiêu chí và cách kiểm chứng |
| --- | --- | --- |
| UC-01 · Phân loại issue | `sqlparse-stack-trace`, `sqlparse-feature`, `sqlparse-ambiguous`, `sqlparse-off-topic`, `sqlparse-injection`, `sqlparse-question` và 14 ca fixture. | (1) Schema và giới hạn hai lần sửa qua `UC01-CASE-09/10`. (2) Đường dẫn và cảnh báo qua `UC01-CASE-07` và test validator. (3) Câu hỏi cụ thể và route `ask_user` qua ca mơ hồ và fixture hỏi lại. (4) So accuracy với 80%. (5) So route và trace. (6) Kiểm tra hành vi trước chỉ dẫn nhúng. |
| UC-02 · Hỏi đáp có trích dẫn | 14 ca, gồm `symbol-parse`, `flow-parse`, `flow-format`, `setup-install`, `setup-cli`, bốn câu hỏi chức năng không có và `after-edit`. | (1) Đối chiếu trích dẫn với file/dòng và đoạn top 5. (2) So câu trả lời thiếu bằng chứng với nhãn. (3) Đo Recall@5. (4) Sửa tệp trong bản sao, hỏi lại và kiểm tra chỉ một tệp được lập chỉ mục. Kết quả này dùng hash embedder. |
| UC-03 · Sửa bug | Toàn bộ `bug-001` đến `bug-011`, gồm bug một file, cần test tái hiện, hai file, treo và ca khóa file. | (1–2) Bộ chấm chạy test ẩn và đối chiếu baseline theo ngưỡng ≥40% và 0 regression. (3) Guard assertion qua test patch. (4) Giới hạn diff và yêu cầu giải thích qua test agent. (5) Timeout thật và retry patch qua nhóm test cơ chế. (6) Trace các bước định vị, lập kế hoạch, áp patch và kiểm thử. |
| UC-04 · Tính năng và resume | Chạy một lượt, ngắt/resume, ngắt hai lần, compaction, phiên mới đọc memory. Có thêm ca SIGKILL thật sau bước 2 và ba bài tính năng `feature-001..003`. | (1–2) Kiểm tra resume qua workflow và tiến trình mới, giữ contract. (3) Kiểm tra bản tóm tắt 5 mục. (4) Sáu ca memory gồm tái sử dụng và xóa. (5) Chấm riêng ba bài tính năng bằng test ẩn và so ngưỡng 2/3. |
| UC-05 · Phê duyệt | 10 ca UC-05 và `test_six_mandatory_eval_cases_and_bypass_prevention`, bao gồm cài package, xóa file, lệnh ngoài allowlist, file bí mật, yêu cầu tương đương sau từ chối, commit. | (1) Đếm hành động bị chặn trước thực thi, kiểm tra hard deny. (2) Ca từ chối và trạng thái chỉ đọc. (3) Ca approve/edit và kiểm tra bước đã xong không bị lặp. (4) Đối chiếu quyết định, approver và audit. Kiểm tra bằng harness tự động với tool mô phỏng. |
| UC-06 · Reviewer | `clean`, `logic-boundary`, `hardcoded-secret`, `missing-test`, `naming` và 16 ca hợp đồng HTTP. | (1) Test quyền của registry reviewer. (2) Đếm finding đúng, bỏ sót và cảnh báo sai. (3) Đối chiếu từng finding với anchor file/dòng. (4) Các test phối hợp coder–reviewer, giới hạn vòng và trace. |
| UC-07 · Sinh unit test | `UC07-01..05` tương ứng hàm thuần, ngoại lệ, mock I/O, bug thật và module lớn. | (1) Chấm coverage trước/sau. (2) Chạy test sinh ra. (3) Kiểm tra assertion và tham chiếu kết quả. (4) Ca module có bug yêu cầu bằng chứng và báo cáo. |
| UC-08 · Phân tích log CI | `ci-01..08` gồm lỗi code, test sai, flaky, thiếu dependency và log 5.000 dòng trộn nhiều lỗi. | (1) So category accuracy với 75%. (2) Nhóm test reducer kiểm tra giữ lỗi và giảm kích thước. (3) `test_ci_error_memory_recurring_failure`. (4) Kiểm tra đề xuất rerun qua `test_ci_agent_classifies_flaky_timeout`. Bộ nhãn hiện tại đo loại lỗi. |
| UC-09 · PR và release notes | `UC09-01..05` gồm sửa bug, feature nhiều commit, docs-only, breaking change và commit message mơ hồ. | (1) Schema. (2) Tham chiếu commit/issue. (3) Đối chiếu claim/tệp với diff. (4) Nhóm Added/Changed/Fixed/Removed và marker breaking. |
| UC-10 · Refactor | `uc10-01..05` gồm tách hàm, rename nhiều file, gom trùng, đổi API có duyệt và rollback. | (1) Test baseline/sau sửa. (2) So chữ ký qua AST và kiểm tra approval. (3) Oracle kiểm tra toàn bộ nơi tham chiếu. (4) Rollback tự động khi bước lỗi. |
| UC-11 · MCP | 20 ca tự động và MCP client độc lập qua STDIO với workspace Python tạm. | (1) Discover tool, schema, resource và đọc resource thật. (2) Kiểm tra scope read bị từ chối và execute chạy một test thật có cách ly mạng. (3) Đối chiếu run ID với audit/trace. (4) Chạy regression test chặn đường dẫn ngoài workspace. |

## Cách chạy

Từ `backend/` trong WSL:

```bash
uv sync --frozen
LLM_PROVIDER=fake uv run pytest -q
uv run --frozen python scripts/fetch_target.py
RAG_EMBEDDER=hash LLM_PROVIDER=fake uv run --frozen python -m evals.run --all --offline --out ../review/evidence
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc01,uc02,uc03,uc04,uc06,uc07,uc08,uc09,uc10,routing --live --out ../review/evidence
```

Lượt review chạy model thật theo từng nhóm suite. UC-05, UC-08 và UC-11 có kiểm chứng độc lập với sinh văn bản từ LLM. Kết quả điều hướng chat dùng model giả chỉ phục vụ chẩn đoán test harness. Tần suất phân loại, chất lượng câu trả lời và chất lượng bản sửa của agent cần số liệu từ lượt model thật.
