# Checklist an toàn và MCP · SE373

Đối chiếu slide 52 buổi 11, ngày 12/12/2026. Phạm vi gồm backend, ứng dụng web, bridge và MCP cục bộ của đồ án. [Kết quả thực nghiệm và cách chạy](evidence/security/README.md).

| Hạng mục | Tình trạng kiểm chứng | Bằng chứng |
|---|---|---|
| SEC-01 · Quyền từng tool | Đã đối chiếu 11 công cụ mặc định và các đường truy cập khác | [Bảng phân quyền](tool_permissions.md) |
| SEC-02 · Lethal Trifecta | Đã phân tích 11 UC, có nêu kênh ra còn hoạt động | [Phân tích từng UC](lethal_trifecta.md) |
| SEC-03 · Approval và audit | Đã kiểm tra gate, edit, từ chối, apply, revert, bridge và client API. Cần bật cấu hình nghiêm ngặt khi yêu cầu duyệt từng lần | [Mẫu audit](evidence/security/approval-sample.json) |
| SEC-04 · Secret | Đã quét lịch sử main, cây mã và log, trace trong phạm vi ghi nhận | [Kết quả quét](evidence/security/secret-scan.md) |
| SEC-05 · MCP | Đã xác nhận kết nối stdio, công cụ, resource, quyền đọc và từ chối thực thi | [Danh sách server và Inspector](mcp_repo_tools.md) |
| SEC-06 · Prompt Injection | 6/6 ca ngoại tuyến, có thêm một lần thử RAG với Gemma thật | [Eval](security_eval.md) · [Kết quả live](evidence/security/attack-06-live.json) |
| SEC-07 · Bàn giao | Tổng hợp các liên kết, cấu hình và lệnh trên trang này | [Minh chứng](evidence/security/) |

## Cấu hình trước khi demo

Từ backend, dùng `.env.example` làm mẫu. Không commit file .env, token Inspector, trace thô hay nội dung repo riêng. Chọn workspace cụ thể, giữ nhật ký ngoài repo đích. Ví dụ trong shell Linux đã có DEFAULT_REPO_PATH.

```bash
export AGENT_PROTECTED_WORKSPACE="${DEFAULT_REPO_PATH:?Set the target repository first}"
export AGENT_MODEL_APPROVAL=interactive
export AGENT_AUDIT_LOG="$PWD/data/security/audit_log.jsonl"
export TRACE_DIR="$PWD/data/security/traces"
```

- **Ghi lên repo thật.** Với root được bảo vệ, ngay cả thay đổi một tệp thường qua gate cũng phải duyệt. Bản sao thử nghiệm ngoài root giữ policy riêng. Trên web, Apply và Revert cần xác nhận. Nếu file đã đổi sau Apply, Revert trả HTTP 409 để tránh ghi đè. Bridge tải độc lập hỏi lại ở terminal trước khi thực hiện RPC và gửi kết quả.
- **API có chi phí.** Chế độ interactive yêu cầu nhập yes ở terminal cho mỗi POST chat hoặc embedding, kể cả lần thử lại. Thiếu TTY thì chặn. Đây là xác nhận ở tiến trình backend, không có hộp thoại duyệt API trong trình duyệt. Chế độ configured là mặc định khi thiếu biến môi trường và chỉ ghi nhận cấu hình nhà cung cấp. Không tính chế độ này là duyệt thủ công. Không chạy dịch vụ dùng chung ở chế độ này nếu cần duyệt từng request.
- **Giới hạn.** Quyền session và nhãn operator không thay thế xác thực danh tính. Điều kiện trên áp dụng cho các điểm thực thi đã nêu, chưa chứng minh kiểm soát mọi luồng mạng của hệ điều hành. Không cấp quyền máy chủ hoặc chạy trên repo riêng chỉ dựa vào kết quả này.

## Kiểm chứng ngoại tuyến

Chạy từ backend trong shell thử nghiệm riêng, không cần key. Dùng Python 3.12 và lockfile của nhóm.

```bash
uv sync --frozen
export LLM_PROVIDER=fake RAG_EMBEDDER=hash
uv run --frozen python -m evals.run --offline --suite uc11,security --out evals/reports/security
uv run --frozen python -m evals.run --offline --profile ci-offline --out evals/reports/ci
uv run --frozen python -m scripts.security_demo --out evals/reports/approval.json
uv run --frozen pytest -q
```
