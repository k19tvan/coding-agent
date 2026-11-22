# Target Repository Specification (`T02`)

Tài liệu này cố định repository mục tiêu (target repo) dùng để đánh giá coding agent cho các use case của Nhóm 20 (`UC-01`, `UC-02`, `UC-03`, `UC-04`, `UC-07`, `UC-10`).

---

## 1. Thông tin định danh chính thức

| Thuộc tính | Giá trị cố định |
|---|---|
| **Tên repository** | `sqlparse` (`andialbrecht/sqlparse`) |
| **URL nguồn chính thức** | `https://github.com/andialbrecht/sqlparse` (`https://github.com/andialbrecht/sqlparse.git`) |
| **Pinned Commit SHA (40 ký tự)** | `09dbe1eec31ed1b3cd05366748865f11ba427d32` |
| **Giấy phép (License)** | `BSD-3-Clause` |
| **Tác giả / Bản quyền** | `Copyright (c) 2016, Andi Albrecht <albrecht.andi@gmail.com>` |
| **Yêu cầu Python** | `>=3.10` (đã kiểm chứng trên Python `3.14.3` với `pytest 9.2.0`) |
| **Runtime dependencies** | Không có (`0` external runtime dependencies; pure Python) |
| **Manifest SHA-256** | `72b48c529365046888add64f34015fcf05dd2fc0f1888bb315fa3c0a1a20a153` (50 tracked `.py`/`.sql` files) |
| **File baseline đối chiếu** | [`baseline_sqlparse.json`](./baseline_sqlparse.json) |

---

## 2. Khảo sát ứng viên và lý do chọn `sqlparse`

Nhóm đã khảo sát 3 repository Python mã nguồn mở phổ biến trước khi chốt:

| Ứng viên | License | Source Files | Source Lines (Total / SLOC) | Kết quả chạy `pytest` độc lập | Quyết định |
|---|---|---:|---:|---|---|
| **`andialbrecht/sqlparse`** (`09dbe1ee...`) | `BSD-3-Clause` | 21 files (`sqlparse/`) | **4.398** / **3.262** | **Pass ngay** (`540` collected: `538` passed, `2` xfailed, `0` failed/error trong ~2,8s), không cần cài thêm package ngoài `pytest` | **Chọn** |
| `jmespath/jmespath.py` (`2812594e...`) | `MIT` | 8 files (`jmespath/`) | 1.675 / 1.274 | Lỗi collection (`ModuleNotFoundError: hypothesis`) và cảnh báo `PytestRemovedIn10Warning` trên `pytest 9.x` | Loại |
| `marshmallow-code/marshmallow` (`777ff660...`) | `MIT` | 14 files (`src/marshmallow/`) | 5.037 / 3.925 | Lỗi collection nếu thiếu `simplejson` / `pytz` trong môi trường tối giản | Loại |

**Lý do chọn `sqlparse`:**
1. **Đúng phạm vi quy mô (1.000–10.000 dòng code):** Phần source package `sqlparse/` có **4.398 dòng tổng** (**3.262 dòng code thực** không tính dòng trống và comment), nằm gọn trong khoảng 1.000–10.000 dòng.
2. **Kiến trúc đa module rõ ràng:** Chia thành CLI (`cli.py`), API chính (`__init__.py`, `formatter.py`), Lexer (`lexer.py`, `keywords.py`, `tokens.py`), AST/Token model (`sql.py`), Engine (`engine/filter_stack.py`, `engine/grouping.py`, `engine/statement_splitter.py`) và Filters (`filters/reindent.py`, `filters/others.py`, `filters/output.py`, `filters/tokens.py`, `filters/aligned_indent.py`, `filters/right_margin.py`). Phù hợp cho cả bug 1 file, bug 2 file, bug vòng lặp treo (`hanging_test`), và tính năng nhiều bước chạm ≥ 3 file.
3. **Chạy hoàn toàn offline, không xung đột dependency:** Thuần Python chuẩn, không cần dịch vụ ngoài hay kết nối mạng khi chạy test, thực thi toàn bộ 540 test chỉ trong ~2,8 giây.

---

## 3. Phương pháp đo quy mô mã nguồn (LOC Methodology)

Quy mô mã nguồn được tính tự động bằng hàm `compute_loc_metrics()` trong [`backend/scripts/fetch_target.py`](../../scripts/fetch_target.py), **tách biệt hoàn toàn** giữa source package (`sqlparse/`) và bộ test (`tests/`), đồng thời loại trừ `.git/`, `.venv/`, `__pycache__/`, `docs/`, `build/`:

| Thành phần | Số file `.py` | Tổng số dòng (`total_lines`) | Dòng code thực (`SLOC`, không trống, không `#`) | Dòng comment | Dòng trống |
|---|---:|---:|---:|---:|---:|
| **Source package (`sqlparse/`)** | **21** | **4.398** | **3.262** | 419 | 717 |
| **Test suite (`tests/`)** | 12 | 3.816 | 2.912 | 187 | 717 |

---

## 4. Cách tải, cache và kiểm chứng Baseline

Target repository **không được commit trực tiếp** vào repo nhóm (`nhom-20`). Thay vào đó, script [`backend/scripts/fetch_target.py`](../../scripts/fetch_target.py) tải đúng commit SHA về thư mục cache cục bộ `backend/.target_cache/sqlparse-09dbe1eec31ed1b3cd05366748865f11ba427d32` (đã thêm vào `.gitignore`).

Chạy từ thư mục `backend/`:

```powershell
# 1. Tải target repo (hoặc dùng lại cache nếu đã tải) và xác minh SHA + manifest SHA-256
uv run python scripts/fetch_target.py

# 2. Chỉ kiểm tra tính toàn vẹn của cache hiện có (không gọi mạng)
uv run python scripts/fetch_target.py --verify-only --json

# 3. Chạy lại toàn bộ pytest gốc của target và xuất baseline JSON
uv run python scripts/fetch_target.py --capture-baseline --json
```

---

## 5. Trạng thái Baseline của bộ test gốc

Toàn bộ kết quả theo từng test ID được lưu tại [`baseline_sqlparse.json`](./baseline_sqlparse.json):

- **Tổng số test collected:** `540`
- **Passed (trong JUnit XML):** `538` (gồm `537` passed thông thường + `1` non-strict `xpass` là `tests.test_regressions::test_issue484_comments_and_newlines`)
- **XFailed (có sẵn từ upstream):** `2`
  - `tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting` (`@pytest.mark.xfail(reason="Needs fixing")`)
  - `tests.test_format::test_format_right_margin` (`@pytest.mark.xfail(reason="Needs fixing")`)
- **Failed / Errors / Skipped:** `0`

Khi chấm bằng `grade.py`, mọi test đang có trạng thái `"passed"` trong [`baseline_sqlparse.json`](./baseline_sqlparse.json) nếu chuyển sang `failed`, `error`, `skipped`/`xfailed`, hoặc biến mất khỏi danh sách thực thi đều bị ghi nhận là **regression**.

---

## 6. Bản quyền và Attribution (`BSD-3-Clause`)

`sqlparse` được phân phối theo giấy phép **BSD 3-Clause License**:
- Copyright (c) 2016, Andi Albrecht `<albrecht.andi@gmail.com>`. All rights reserved.
- Bản sao đầy đủ của file `LICENSE` nằm trong thư mục gốc của mọi bản checkout/workspace được dựng bởi `fetch_target.py` và `prepare.py`.
