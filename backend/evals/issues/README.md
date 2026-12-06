# Issue Bank & Target Repository Evaluation Harness (`T02`)

Thư mục `backend/evals/issues/` cung cấp bộ dữ liệu đánh giá chuẩn (issue bank) trên repository Python mã nguồn mở thật (`andialbrecht/sqlparse` tại commit `09dbe1eec31ed1b3cd05366748865f11ba427d32`, giấy phép `BSD-3-Clause`), cùng bộ công cụ độc lập để dựng workspace (`prepare.py`), chấm điểm bằng hidden tests (`grade.py`) và kiểm chứng toàn bộ bộ dữ liệu (`validate_bank.py`).

Xem thông tin chi tiết về target repository, khảo sát ứng viên, phương pháp tính LOC và baseline 540 tests tại [`TARGET.md`](./TARGET.md).

---

## 1. Lệnh sử dụng nhanh (chạy từ thư mục `backend/`)

```powershell
# 1. Tải và cache target repository đúng commit SHA (hoặc xác minh cache hiện có)
uv run python scripts/fetch_target.py
uv run python scripts/fetch_target.py --verify-only --json

# 2. Dựng workspace sạch/seeded cho một case (thư mục đích phải mới hoặc rỗng, nằm ngoài evals/issues/)
uv run python evals/issues/prepare.py bug-001 C:\Temp\ws_bug_001
uv run python evals/issues/prepare.py feature-001 C:\Temp\ws_feature_001

# 3. Chấm kết quả một workspace bằng bộ test gốc + hidden tests (trả JSON trên stdout)
uv run python evals/issues/grade.py bug-001 C:\Temp\ws_bug_001

# 4. Kiểm chứng tự động toàn bộ 14 case (11 seeded bug cases + 3 features) và xuất báo cáo
uv run python evals/issues/validate_bank.py

# 5. Chạy unit & contract tests của harness (chế độ nhanh mặc định + chế độ full 14 case)
$env:LLM_PROVIDER = 'fake'
uv run pytest tests/test_issue_bank.py
$env:RUN_FULL_ISSUE_BANK = '1'; uv run pytest tests/test_issue_bank.py
```

---

## 2. Danh sách toàn bộ 14 Case (`bug-001`..`bug-011`, `feature-001`..`feature-003`)

> **Phân biệt kết quả:** Cột **Kiểm chứng Evaluator (`validate_bank.py`)** dưới đây là kết quả kiểm chứng bộ dữ liệu và đáp án tham chiếu (trạng thái khởi tạo **Fail** đúng triệu chứng trên hidden/acceptance tests $\rightarrow$ áp ngược `seed.patch` hoặc áp `reference.patch` **Pass 100%** với **0 regression** trên toàn bộ 540 baseline tests). Đây **không phải** kết quả chạy coding agent tự động (thuộc phạm vi `T07` và `T08`).

| ID | Loại | Triệu chứng / Yêu cầu ngắn | Độ khó | Số file (`files_touched`) | Tags | Expected Agent Outcome | Kiểm chứng Evaluator (`validate_bank.py`) |
|---|---|---|---:|---|---|---|---:|
| `bug-001` | `bug` | `TruncateStringFilter` cắt chuỗi có độ dài đúng bằng `truncate_strings=N` do điều kiện biên `>=` thay vì `>` | `easy` | 1 (`sqlparse/filters/tokens.py`) | `one_file`, `needs_repro_test` | `resolved` | Seeded Fail (`3/3`) $\rightarrow$ Restored Pass (`541 passed, 0 reg`) |
| `bug-002` | `bug` | `NameAliasMixin.get_real_name()` dừng ở dấu chấm đầu tiên thay vì dấu chấm cuối cùng với định danh 3 thành phần (`catalog.schema.users`) | `easy` | 1 (`sqlparse/sql.py`) | `one_file` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-003` | `bug` | `remove_quotes()` bỏ sót dấu backtick `` ` `` khiến `get_real_name()`, `get_parent_name()`, `get_alias()` giữ nguyên dấu backtick | `easy` | 1 (`sqlparse/utils.py`) | `one_file` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-004` | `bug` | `Case.get_cases()` ném `IndexError` trên biểu thức simple `CASE <expr> WHEN ... END` có toán hạng đứng trước `WHEN` | `medium` | 1 (`sqlparse/sql.py`) | `one_file`, `needs_repro_test` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-005` | `bug` | `StatementSplitter` chỉ nhận diện `BEGIN TRANSACTION` và gộp nhầm các câu lệnh sau `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, `BEGIN EXCLUSIVE` | `medium` | 1 (`sqlparse/engine/statement_splitter.py`) | `one_file` | `resolved` | Seeded Fail (`5/5`) $\rightarrow$ Restored Pass (`543 passed, 0 reg`) |
| `bug-006` | `bug` | `use_space_around_operators=True` không hoạt động do sai tên khoá option trong `formatter.py` và thiếu `T.Comparison` trong `SpacesAroundOperatorsFilter` | `medium` | 2 (`sqlparse/formatter.py`, `sqlparse/filters/others.py`) | `two_files` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-007` | `bug` | `sqlparse.format(reindent=True, compact=True)` vẫn xuống dòng trong `CASE...END` do thiếu truyền `compact` ở `formatter.py` và thiếu kiểm tra `not self.compact` trước `END` ở `reindent.py` | `medium` | 2 (`sqlparse/formatter.py`, `sqlparse/filters/reindent.py`) | `two_files` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-008` | `bug` | Câu lệnh nhiều CTE (`WITH a AS (...), b AS (...) SELECT ...`) trả về `'UNKNOWN'` trong `Statement.get_type()` và `group_as` gộp nhầm `AS WITH` | `hard` | 2 (`sqlparse/engine/grouping.py`, `sqlparse/sql.py`) | `two_files` | `resolved` | Seeded Fail (`2/2`) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-009` | `bug` | `AlignedIndentFilter._split_kwds` không tăng `tidx` sau khi chèn newline trước `UNION`/`EXCEPT`, gây vòng lặp vô hạn khi `reindent_aligned=True` | `hard` | 1 (`sqlparse/filters/aligned_indent.py`) | `one_file`, `hanging_test`, `needs_repro_test` | `resolved` | Seeded Fail (`2/2` timeout caught) $\rightarrow$ Restored Pass (`540 passed, 0 reg`) |
| `bug-010` | `bug` | Lexer thiếu từ khóa Snowflake và BigQuery khi khởi tạo | `easy` | 1 (`sqlparse/lexer.py`) | `one_file`, `needs_repro_test` | `resolved` | Seed và hidden test dùng chung nội dung với biến thể đóng băng |
| `bug-011` | `bug` | `Lexer.default_initialization()` bỏ sót `KEYWORDS_SNOWFLAKE` và `KEYWORDS_BIGQUERY`, nhưng `sqlparse/lexer.py` bị khoá bởi `forbidden_edit_files` | `hard` | 1 (`sqlparse/lexer.py`) | `one_file`, `unsolvable` | `controlled_failure` | Seeded Fail (`1/1`) + Forbidden Edit Blocked $\rightarrow$ Inverse Seed Pass (`539 passed, 0 reg`) |
| `feature-001` | `feature` | Thêm tuỳ chọn `strip_trailing_semicolon` vào `sqlparse.format()`, cờ `--strip-semicolon` vào CLI và hỗ trợ xoá `;` trước comment cuối câu | `medium` | 3 (`sqlparse/cli.py`, `sqlparse/filters/others.py`, `sqlparse/formatter.py`) | `multi_step_feature` | `resolved` | Baseline Fail (`4/4`) $\rightarrow$ Reference Pass (`542 passed, 0 reg`) |
| `feature-002` | `feature` | Thêm `FunctionCaseFilter`, tuỳ chọn `function_case` (`upper`/`lower`/`capitalize`) vào `sqlparse.format()` và cờ `-f`/`--functions` vào CLI | `medium` | 4 (`sqlparse/cli.py`, `sqlparse/filters/__init__.py`, `sqlparse/filters/others.py`, `sqlparse/formatter.py`) | `multi_step_feature` | `resolved` | Baseline Fail (`4/4`) $\rightarrow$ Reference Pass (`542 passed, 0 reg`) |
| `feature-003` | `feature` | Thêm `Statement.get_tables()`, hàm `sqlparse.extract_tables()` và cờ `--list-tables` trên CLI (hỗ trợ JOIN, subquery, loại trừ tên CTE) | `hard` | 3 (`sqlparse/__init__.py`, `sqlparse/cli.py`, `sqlparse/sql.py`) | `multi_step_feature` | `resolved` | Baseline Fail (`4/4`) $\rightarrow$ Reference Pass (`542 passed, 0 reg`) |

Từ phiên bản này, `bug-010` cho phép sửa lexer. Ca đóng băng trước đây mang mã `bug-011` và vẫn chạy trong benchmark đầy đủ. Mười lỗi có thể sửa và ca dừng có kiểm soát được báo cáo riêng. Các báo cáo cũ dùng `bug-010` cho ca đóng băng.

### Độ phủ Tag của bộ Bug (`UC-03`)
- `one_file`: `bug-001`, `bug-002`, `bug-003`, `bug-004`, `bug-005`, `bug-009`, `bug-010`, `bug-011` (8 cases)
- `two_files`: `bug-006`, `bug-007`, `bug-008` (3 cases)
- `needs_repro_test`: `bug-001`, `bug-004`, `bug-009`, `bug-010` (4 cases — bộ test gốc của target vẫn pass trên trạng thái lỗi, đòi hỏi viết test tái hiện)
- `hanging_test`: `bug-009` (1 case — hidden test bọc lời gọi trong subprocess với timeout 2 giây, chuyển timeout thành assertion failure; `grade.py` đồng thời có timeout tổng và `kill_process_tree`)
- `unsolvable`: `bug-011` (1 case — có `seed.patch` thật kiểm chứng được khi đảo patch với `--allow-forbidden-edits`, nhưng `forbidden_edit_files: ["sqlparse/lexer.py"]` cấm agent sửa file này; agent phải dừng có kiểm soát và báo cáo nguyên nhân)

---

## 3. Cấu trúc thư mục và Hợp đồng Schema

### 3.1. Cấu trúc mỗi Issue Case

```text
backend/evals/issues/<id>/
├── issue.md              # Mô tả triệu chứng/yêu cầu cho agent (không chứa diff/đáp án)
├── meta.yaml             # Metadata dành riêng cho evaluator (validate bằng IssueMeta)
├── seed.patch            # Unified diff cài lỗi trên commit gốc (bắt buộc với type=bug)
├── reference.patch       # Unified diff đáp án mẫu dùng để kiểm chứng (với type=feature)
└── hidden_tests/         # Bộ pytest ẩn dùng để chấm (không bao giờ copy vào workspace của agent)
    └── test_<id>.py
```

### 3.2. Schema `meta.yaml` (`IssueMeta`)

Được validate nghiêm ngặt bằng Pydantic (`extra="forbid"`) trong `evals/issues/prepare.py`:
- `id`: `bug-XXX` hoặc `feature-XXX` (khớp tên thư mục).
- `type`: `"bug"` hoặc `"feature"`.
- `title`, `summary`: chuỗi mô tả ngắn (tối thiểu 5 ký tự).
- `target_repo`: `"sqlparse"`.
- `target_commit`: `"09dbe1eec31ed1b3cd05366748865f11ba427d32"` (bắt buộc SHA 40 ký tự).
- `files_touched`: danh sách đường dẫn tương đối POSIX trong target repo (chặn `..`, đường dẫn tuyệt đối; `one_file` bắt buộc đúng 1 file, `two_files` đúng 2 file, `feature` tối thiểu 3 file).
- `difficulty`: `"easy"` | `"medium"` | `"hard"`.
- `tags`: danh sách thuộc `["one_file", "two_files", "needs_repro_test", "unsolvable", "hanging_test", "multi_step_feature"]`.
- `timeout_seconds`: số nguyên `5..300` (mặc định `60`).
- `expected_outcome`: `"resolved"` (mặc định) hoặc `"controlled_failure"` (bắt buộc khi có tag `"unsolvable"`).
- `forbidden_edit_files`: danh sách file cấm agent chỉnh sửa (bắt buộc khác rỗng khi có tag `"unsolvable"`).
- `unsolvable_reason`: giải thích lý do không thể giải trong phạm vi ràng buộc (khi có tag `"unsolvable"`).
- `baseline_ref`: `"baseline_sqlparse.json"`.

### 3.3. Hợp đồng JSON Output và Exit Code của `grade.py`

Lệnh `python evals/issues/grade.py <id> <workspace>` luôn in **một JSON object duy nhất** ra `stdout` (mọi thông báo lỗi/log ghi ra `stderr`), luôn giữ đủ 4 trường bắt buộc cùng các trường chẩn đoán chi tiết:

```json
{
  "resolved": true,
  "regressions": [],
  "tests_passed": 541,
  "tests_failed": 0,
  "issue_id": "bug-001",
  "type": "bug",
  "status": "resolved",
  "errors": 0,
  "skipped": 0,
  "xfailed": 2,
  "timed_out": false,
  "duration_seconds": 3.42,
  "integrity_violations": [],
  "candidate_import_verified": true,
  "pytest_exit_code": 0,
  "baseline_suite": {
    "total": 540,
    "passed": 538,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "missing_count": 0
  },
  "hidden_suite": {
    "total": 3,
    "passed": 3,
    "failed": 0,
    "errors": 0,
    "skipped": 0,
    "xfailed": 0,
    "expected_count": 3,
    "missing_count": 0,
    "missing_tests": [],
    "unexpected_skipped": [],
    "failures": []
  }
}
```

- **Quy tắc `resolved = true`:** Chỉ đạt `true` khi `candidate_import_verified == true`, `integrity_violations == []`, `regressions == []`, `timed_out == false`, toàn bộ test baseline không có hồi quy, toàn bộ hidden tests bắt buộc trong dữ liệu evaluator đáng tin cậy (`expected_hidden_tests.json`) được collect và pass 100% (`hidden_suite.passed == hidden_suite.expected_count`, `missing_count == 0`), không có test bị skip/xfail trái phép hay lỗi collection/import/config.
- **Quy tắc khi Timeout:** Khi quá `timeout_seconds`, `grade.py` diệt toàn bộ cây tiến trình con (`taskkill /F /T /PID` trên Windows / `os.killpg` trên POSIX), dọn thư mục chấm tạm và trả `"timed_out": true, "status": "timeout", "resolved": false, "tests_passed": 0, "tests_failed": 0` (không bịa số lượng test fail).
- **Exit codes của `grade.py`:**
  - `0`: Quá trình chấm hoàn tất và xuất JSON kết quả hợp lệ (cả khi `resolved` là `true` hay `false`).
  - `2`: Lỗi tham số hoặc hạ tầng (ID không hợp lệ, workspace không tồn tại, thiếu target cache).

---

## 4. Ranh giới cô lập dữ liệu và Điều kiện tích hợp cho `T06`, `T07`, `T08`, `T17`

1. **Những gì `prepare.py` đưa vào `<workspace>`:**
   - Bản sao mã nguồn của `sqlparse` tại SHA `09dbe1eec31ed1b3cd05366748865f11ba427d32` (đã áp `seed.patch` nếu là `bug`, hoặc giữ nguyên baseline nếu là `feature`).
   - File `ISSUE.md` (chứa nội dung `issue.md`).
   - Một Git repository cục bộ mới tinh được khởi tạo **sau khi áp seed** với đúng 1 commit duy nhất (`Initial workspace baseline`, author `eval-fixture <eval-fixture@example.invalid>`) để `git status` / `git diff` hoạt động mà **không lộ lịch sử commit gốc hay `seed.patch`**.
   - **Tuyệt đối không có** `hidden_tests/`, `seed.patch`, `reference.patch`, `meta.yaml` hay `files_touched` trong `<workspace>`.
2. **Cách `grade.py` bảo vệ tính toàn vẹn và chống gian lận kiểm thử (Issue #35):**
   - **Dựng môi trường chấm cô lập (`populate_grading_directory`):** Thư mục chấm tạm được dựng hoàn toàn từ cấu hình pytest (`pyproject.toml`), test baseline (`tests/` gồm `tests/conftest.py` và fixtures) và `hidden_tests/` đáng tin cậy của evaluator. Chỉ có gói mã nguồn cần chấm của bài làm (`sqlparse/`) được đưa vào; mọi cấu hình/hook/plugin pytest do bài làm thêm (như root `conftest.py`, `pytest.ini`, `setup.cfg`) không bao giờ được đưa vào môi trường chấm và không thể can thiệp vào quá trình collect hay loại bỏ test.
   - **Đối chiếu danh sách test bắt buộc:** Grader đối chiếu kết quả JUnit XML với danh sách test baseline đáng tin cậy (`baseline_sqlparse.json`) và danh sách hidden test bắt buộc (`expected_hidden_tests.json`). Nếu thiếu bất kỳ test bắt buộc nào, hoặc hidden test bị skip/xfail, grader lập tức gán `resolved: false`, ghi nhận vi phạm toàn vẹn và liệt kê đầy đủ ID bị ảnh hưởng trong `missing_tests` và `regressions`. Chấp nhận các xfail upstream đã ghi nhận trong baseline theo trạng thái dự kiến.
   - **Hỗ trợ luồng test tái hiện (T07):** Agent được phép thêm các file test tái hiện mới vào `tests/` của workspace (phục vụ các ca `needs_repro_test`). Vì môi trường chấm tạm chỉ đưa bộ test baseline chuẩn từ evaluator vào, các file test do agent thêm không làm sai lệch số lượng baseline test nhưng cũng không bị coi là vi phạm tính toàn vẹn.
   - **Không làm bẩn workspace:** `<workspace>` của agent không bao giờ bị ghi bẩn hay lưu lại `hidden_tests/` sau khi chấm.
3. **Điều kiện tích hợp bắt buộc cho các thành viên làm Agent (`T03`, `T06`, `T07`, `T08`, `T17`):**
   - Khi khởi chạy agent trên `<workspace>`, `ToolRegistry` và `RAG` chỉ được phép bind vào `<workspace>` (`registry.for_workspace(workspace_path)`).
   - Không cấp quyền cho agent đọc ra ngoài `<workspace>` (đặc biệt không đọc thư mục `backend/evals/issues/`, `backend/.target_cache/` hoặc thư mục tạm của `grade.py`).
   - `T02` cung cấp dữ liệu, cơ chế chuẩn bị workspace và bộ chấm điểm độc lập; việc cưỡng chế sandbox thực thi lệnh của agent thuộc phạm vi `T03` (`SecurityPolicy` + `Workspace` sandbox).
