# UC-06 · Reviewer trước khi bàn giao diff

T11 do Duy phụ trách trên nhánh `feature/uc06-reviewer-agent`. Reviewer dùng
`ToolRegistry` của T03 và nạp `skills/code-review/SKILL.md` qua `SkillLoader`
của T04 với vai trò `reviewer`.

## Chạy từ thư mục backend

```bash
uv sync --frozen
export LLM_PROVIDER=fake
uv run python -m agent_system.subagents.reviewer_agent --repo /path/to/checkout --ref HEAD
uv run python -m agent_system.subagents.reviewer_agent --repo /path/to/checkout \
    --diff original.diff --revised-diff revision.diff
uv run pytest tests/unit/test_reviewer*.py tests/unit/test_uc06_eval.py tests/integration/test_uc06_cli.py -q
uv run python -m evals.run --suite uc06 --offline --out /tmp/uc06-after
```

Trong PowerShell, đặt provider bằng `$env:LLM_PROVIDER = 'fake'`.
`--ref HEAD` xét thay đổi đã stage và thay đổi ở working tree của file Git theo dõi.
Dùng `--ref main...HEAD` để xét commit của nhánh hoặc `--diff` để truyền unified
diff. Bản sửa cho vòng hai phải là **toàn bộ diff so với cùng bản gốc**.

CLI trả JSON gồm `status`, `reports`, `reason` và `trace`. Mã thoát 0 báo
đã duyệt, 1 báo cần sửa hoặc cần người quyết định, 2 báo lỗi khởi tạo/đọc đầu vào.
Dùng `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL`, `LLM_MODEL` và
`LLM_API_KEY` qua môi trường của tiến trình để dùng dịch vụ Chat Completions.
Khi dùng `fake`, model trả danh sách rỗng ở mọi ca. Các finding của lượt eval
offline do bộ kiểm tra tĩnh phát hiện.

## Gắn Coder

```python
from agent_system.subagents.reviewer_agent import ReviewerAgent, coordinate_review

def review_coder_change(repo, coder):
    reviewer = ReviewerAgent(repo)
    initial_diff = reviewer.workspace_diff("HEAD")

    def revise(previous_diff, report):
        coder.revise(previous_diff, report.model_dump())
        return reviewer.workspace_diff("HEAD")

    return coordinate_review(reviewer, initial_diff, revise=revise)
```

Host cấp Coder qua callback `revise`. Coder nhận diff và report vòng một rồi trả
bản sửa. Reviewer chỉ có `git_diff`, `read_file`, `list_files` và `search_code`.
Cấu hình thừa hoặc thiếu tool bị chặn khi khởi tạo. Mọi lời gọi vượt quyền đi
qua kiểm tra của `SkillScopedRegistry` trước khi tới T03.

Nếu vòng đầu duyệt, coordinator trả `approved` ngay. Khi cần sửa mà host chưa
cấp Coder, kết quả là `needs_revision`. Sau một lần sửa, yêu cầu thay đổi ở
vòng hai chuyển thành `needs_human`. Lỗi model, diff không thể xét hoặc lỗi
Coder cũng chuyển người quyết định. Trace ghi số vòng ở `review_request`,
`review_report`, `coder_revision` và `human_handoff`. Hai event của reviewer
ghi cả phiên bản skill.

## Bằng chứng và cách đọc kết quả

Mỗi `ReviewReport` có `verdict` và mảng `findings`. Mỗi finding gồm `file`,
`line`, `severity`, `rule`, `message`, `suggestion`. Reviewer đọc quy ước từ
`CONTRIBUTING`, `CONTRIBUTING.md` hoặc `AGENTS.md` ở gốc repo. Bộ luật kiểm tra
Python bằng AST. Model nhận cả ngữ cảnh, dòng xóa và dòng thêm, với tọa độ
tường minh. Các finding trùng file, dòng và rule được gộp. Validator chỉ giữ
citation thuộc hunk, dùng số dòng bản mới hoặc số dòng bản cũ ở hunk chỉ xóa.
Nếu mọi citation model đề nghị đều sai và không còn bằng chứng nào, review
chuyển người kiểm tra. Diff nhị phân, diff bị cắt và đường dẫn bị T03 chặn
cũng cần người kiểm tra.

## Đánh giá khả năng phát hiện lỗi

Bộ `backend/evals/cases_uc06_review.jsonl` gồm 5 diff ban đầu và 16 ca HTTP.
Mỗi ca có một thư mục tạm riêng chứa quy ước, mã API và mã client nếu cần.
Bộ chấm so khớp từng bộ ba (file, dòng, rule). Reviewer chỉ nhận diff và đọc
mã nguồn qua các công cụ được cấp quyền. Nhãn kỳ vọng và tên ca được giữ
riêng ở bộ chấm.

Hai lượt chạy dùng cùng 21 ca, cùng phiên bản `evals/uc06.py` và
`LLM_PROVIDER=fake`. Mỗi lượt ghi vào một tệp audit mới. Mốc trước là
reviewer tại `5deed4a`, mốc sau là `e4a00f3`.

| Chỉ số | Trước P2 | Sau P2 |
|---|---:|---:|
| Ca có đúng kết luận và tập finding | 14/21 | 21/21 |
| Precision | 5/5 (100%) | 12/12 (100%) |
| Recall | 5/12 (41,67%) | 12/12 (100%) |
| Finding trỏ đến dòng hợp lệ trong diff | 5/5 | 12/12 |
| Cảnh báo sai | 0 | 0 |
| Độ trễ trung bình mỗi ca | 63,76 ms | 90,64 ms |

Bảy ca bị bỏ sót ở mốc trước gồm GET có options, POST, PUT, PATCH, DELETE,
POST qua alias và PATCH qua hàm bọc. Các ca đối chứng gồm yêu cầu khác
phương thức hoặc đường dẫn, phương thức chưa xác định, API giữ tên trường cũ,
client hỗ trợ cả hai tên và client được cập nhật trong cùng diff.

Để lặp lại phép so sánh, dùng hai checkout riêng. Chép cùng hai tệp
`evals/uc06.py` và `evals/cases_uc06_review.jsonl` của bản sau vào checkout
trước. Từ `backend/` của mỗi checkout, chạy lệnh eval ở trên với thư mục
kết quả riêng, sau đó chạy lệnh sau từ checkout mới.

```bash
uv run python -m evals.compare /tmp/uc06-before /tmp/uc06-after
```

Phép đo chỉ phản ánh các mẫu cú pháp có trong bộ dữ liệu. Độ trễ phụ thuộc
vào tải máy và kích thước nhật ký audit. Runner còn kiểm tra việc registry
từ chối `apply_patch`. Test CLI kiểm tra giao thức HTTP và hai vòng review
với dịch vụ kiểm thử cục bộ.

## Kiểm tra ảnh hưởng tới nơi đang dùng API

Reviewer dùng hai rule bổ sung khi review qua CLI hoặc màn hình review. Cả hai đọc
code qua registry chỉ đọc. Finding trỏ vào dòng đổi tên trong diff, còn message
chỉ ra file và dòng của nơi vẫn dùng hợp đồng cũ.

| Rule | Khi nào reviewer báo |
| --- | --- |
| `response-field-rename` | API Flask đổi tên một trường JSON. Client JS/TS gọi đúng phương thức và đường dẫn, đọc `.json()` rồi tiếp tục dùng tên cũ. |
| `broken-python-import` | Module Python đổi tên một hàm public cấp module và một module khác vẫn dùng `from ... import` tên cũ. Hỗ trợ import tuyệt đối, import tương đối và `as`. |

Ví dụ, nếu `GET /api/review` đổi `findings` thành `review_findings` và
`view.tsx` đọc `body.findings` từ chính response đó, finding ghi cả vị trí
producer lẫn consumer. Giữ key cũ làm alias, hoặc sửa client trong cùng diff,
sẽ xử lý finding. Khi review vòng hai, gửi toàn bộ diff so với cùng bản gốc.

### Phạm vi phân tích HTTP

- Phía Flask, reviewer nhận diện `GET`, `POST`, `PUT`, `PATCH` và `DELETE`
  qua decorator trực tiếp hoặc `route(..., methods=[...])`. Khi không khai
  báo phương thức, `route` mặc định là GET. Hai handler cùng đường dẫn nhưng
  khác phương thức được xét riêng. Hàm cần có một lệnh `return` trực tiếp,
  trả về từ điển hoặc `jsonify`, có thể kèm mã trạng thái và header.
- Phía JS, JSX, TS và TSX, reviewer lần theo `fetch`, các tên thay thế khai
  báo bằng `const` và hàm bọc chuyển tiếp tham số. Hàm bọc có thể trả về
  response hoặc JSON đã giải mã. Reviewer nhận diện truy cập thuộc tính,
  chỉ số chuỗi và destructuring. Ví dụ, `const {findings: rows} = data`
  vẫn đọc trường `findings`. Phép gán vào trường không được tính là đọc.
- Đối với hàm bọc trong module khác, reviewer chỉ theo một cấp import tương
  đối. Việc tra cứu dùng `list_files` và `read_file`. Nếu danh sách bị cắt
  ở 500 tệp hoặc có nhiều module cùng khớp, reviewer bỏ qua phép suy luận
  đó. Tối đa 12 module phụ được đọc trong một lượt.
- URL động, phương thức phụ thuộc dữ liệu lúc chạy, chuỗi callback và
  hàm bọc có nhiều nhánh cần người review kiểm tra. Khi chưa xác định được
  phương thức, reviewer không tự gán GET. Kết quả chỉ nêu một vị trí sử dụng
  cho mỗi bộ ba file, dòng và rule theo hợp đồng `ReviewReport`.

Mỗi lượt xét tối đa 12 file cung cấp API, 8 thay đổi endpoint và 24 file
ứng viên cho mỗi phép tìm. Khi checkout chứa bản trước hoặc sau patch,
reviewer đối chiếu hunk để đọc phiên bản mà diff đề xuất. File thiếu bằng
chứng hoặc bị giới hạn đọc sẽ được bỏ qua.
