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
uv run pytest tests/unit/test_reviewer_agent.py tests/integration/test_uc06_cli.py -q
uv run python -m evals.uc06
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

Bộ eval lưu nhãn độc lập trong `backend/evals/cases_uc06_review.jsonl`.
Runner chỉ truyền diff và quy ước chung cho reviewer. Nhãn đối chiếu gồm bộ
ba file, số dòng và rule. Lượt chạy offline cho kết quả sau.

| Ca | Kết quả | Bằng chứng |
| --- | --- | --- |
| Thay đổi sạch | approve | Không có finding |
| Lỗi cận trên | request_changes | `series.py:10` |
| Credential gán cố định | request_changes | `settings.py:3` |
| Thêm hàm thiếu test | request_changes | `spans.py:1` |
| Sai quy ước đặt tên | request_changes | `labels.py:1` |

Recall 4/4, precision 4/4, citation hợp lệ 4/4, false positive 0. Runner còn
thử gọi `apply_patch` qua chính registry của reviewer và yêu cầu bị từ chối.
Test tích hợp CLI dùng HTTP cục bộ để kiểm tra định dạng yêu cầu, phản hồi,
và hai vòng review qua client OpenAI-compatible.

Bộ năm ca chỉ có một diff sạch. Trong repo lớn, test gián tiếp thông qua API
có thể khiến luật `missing-test` cảnh báo thừa vì nó tìm lời gọi hàm trong
hunk test. Nhánh bảo vệ bên trong vòng lặp có thể khiến cảnh báo cận trên
không áp dụng. Kết quả offline đo các lỗi đã gắn nhãn trong bộ này. Chạy lại
cùng runner với provider triển khai để đo chất lượng finding do model bổ sung.
