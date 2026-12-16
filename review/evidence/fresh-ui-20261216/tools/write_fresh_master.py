import json
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

root = Path("/workspace/uit/nhom-20")
review = root / "review"
evidence = review / "evidence/fresh-ui-20261216"
published = json.loads((evidence / "published-cases.json").read_text())
manifest = json.loads((evidence / "cases.json").read_text())
mechanisms = "evidence/fresh-mechanisms-parent"
features = "evidence/fresh-mechanisms-feature"
hitl = "evidence/fresh-mechanisms-20261216-uc05-uc11"
supp = "evidence/fresh-live-supplemental"


def load(file):
    p = review / file
    return json.loads(p.read_text()) if p.exists() else None


def rows(uc, raw=False):
    result = [p for p in published if p["uc"] == uc]
    return [p for p in result if (Path(p["folder"]) / "fresh-result.json").exists()] if raw else result


def summary(uc):
    values = Counter(p["status"] for p in rows(uc, raw=True))
    return ", ".join(f"{n} {status.lower()}" for status, n in values.items())


def suite(uc):
    return load(f"{supp}/uc{uc:02}-suite.json")


def suite_summary(uc):
    data = suite(uc)
    if data is None:
        return "Bị chặn; xem log riêng"
    cases = data["cases"]
    return f"{sum(c.get('case_passed', c.get('passed')) is True for c in cases)}/{len(cases)}"


def ui_execution_summary(uc):
    cases = rows(uc, raw=True)
    expected_route = {7: "test_generation_agent", 9: "release_notes_agent", 10: "safe_refactor_agent"}[uc]
    completed = sum(r["metrics"].get("ui_status") == "completed" and
                    r["metrics"].get("ui_route") == expected_route for r in cases)
    return f"{completed}/{len(cases)} đúng route và kết thúc completed (chưa đồng nghĩa qua mọi AC)"


bug_rows = rows(3, raw=True)
feature_rows = rows(4, raw=True)


def hidden_grade(row):
    grade = row["metrics"].get("hidden_grading")
    return grade if isinstance(grade, dict) else {}


solved = sum(bool(hidden_grade(r).get("resolved")) for r in bug_rows if r["id"] != "bug-011")
feature_solved = sum(bool(hidden_grade(r).get("resolved")) for r in feature_rows)
feature_completed = sum(r["metrics"].get("agent_status") == "completed" and
                        bool(hidden_grade(r).get("resolved")) for r in feature_rows)
bug_verified = sum(r["metrics"].get("agent_status") == "success" and
                   bool(hidden_grade(r).get("resolved")) for r in bug_rows)
regressions = {r["id"]: r["metrics"]["hidden_grading"].get("regressions", []) for r in bug_rows + feature_rows
               if isinstance(r["metrics"].get("hidden_grading"), dict) and r["metrics"]["hidden_grading"].get("regressions")}
classification = [r for r in rows(1, raw=True) if r["status"] != "Đạt cơ chế offline"]
classified = sum(bool(r["metrics"].get("type_correct")) for r in classification)
review_rows = rows(6, raw=True)
expected = sum(len(c["expected"]) for c in manifest if c["uc"] == 6)
tp = sum(r["metrics"].get("true_positives", 0) for r in review_rows)
fp = sum(len(r["metrics"].get("false_positives", [])) for r in review_rows)
ranking = load(f"{mechanisms}/uc02-offline-retrieval.json")
agent = load(f"{hitl}/manifest.json")
memory = next(r for r in rows(4) if r["id"] == "memory-browser")
notes = {
    1: f"Phân loại đúng {classified}/{len(classification)} ca không fault ({classified / len(classification):.1%}); xem lỗi follow-up riêng. Schema/tool fault chạy offline.",
    2: f"{summary(2)}. Live không xuất ranked top-five; không gán Recall@5 cho citations. Ranker offline riêng: {ranking['recall_at_5']:.2f}.",
    3: f"Patch từ UI qua oracle {solved}/10 ({solved / 10:.0%}), trong đó {bug_verified}/10 có agent status success; các patch review_required chưa hoàn tất bàn giao. Bug-011 chấm controlled failure riêng.",
    4: f"{feature_completed}/3 hoàn tất UI + oracle, {feature_solved}/3 patch qua test ẩn. Phiên memory thật: {memory['status']}. SIGKILL/2 interruption/compaction kiểm tra riêng.",
    5: "10/10 policy eval + 80/80 assertion cơ chế. Trigger qua chat bị classifier từ chối; approve/reject/edit tương tác UI bị chặn ở bước chưa có pending approval.",
    6: f"{summary(6)}; recall finding {tp}/{expected} ({tp / expected:.1%}), {fp} finding ngoài oracle. Read-only và loop hai vòng kiểm tra riêng.",
    7: f"UI: {ui_execution_summary(7)}. Harness model thật riêng: {suite_summary(7)}, gồm coverage/assertion/mock/bug oracle.",
    8: f"{summary(8)}. Nhánh CI hiện là deterministic, không gọi Gemma để chẩn đoán log; model thật vẫn được cấu hình và xác minh.",
    9: f"UI: {ui_execution_summary(9)}. Full-schema/grounding harness model thật RIÊNG: {suite_summary(9)}.",
    10: f"UI: {ui_execution_summary(10)}. Harness model thật RIÊNG: {suite_summary(10)}; public-API approval/fault rollback có người duyệt giả lập và step injection được ghi nguồn.",
    11: f"20/20 cơ chế; STDIO ngoài process: {agent['stdio']['operations']} operations, audit/trace liên kết. Ảnh Inspector/dashboard và giới hạn xem hồ sơ UC-11.",
}
now = datetime.now(timezone.utc).isoformat()
text = [
    "# Kiểm thử lại Coding Agent qua UI · 16/12/2026",
    "",
    f"Lượt mới hoàn tất ghi hồ sơ lúc **{now}** tại commit `b0531a78f79105affb2449205e9e3b97d5b6dafa`. "
    "Đã mở chính xác **http://localhost:8000** bằng Chromium/Playwright. Phiên không cung cấp tool tên `@Browser`; "
    "không tuyên bố đã dùng tool đó. [Đặc tả](../documentations/2026-10-06_de_tai_01_coding_agent.md) · [Ma trận từng tiêu chí](coverage.md).",
    "",
    "**Model xác minh trước ca đầu: `openai_compatible / gemma-4-26b`, `is_offline=false`.** "
    "[JSON trước chạy](evidence/fresh-ui-20261216/model-before.json) · [ảnh thật trước chạy](evidence/fresh-ui-20261216/00-model-before.png) · "
    "[JSON sau chạy](evidence/fresh-ui-20261216/model-after.json). Không lưu API key.",
    "",
    f"**{len(manifest) + 1} ca UI mới** gồm các đầu vào lịch sử và một ca memory qua phiên mới; "
    "mỗi ca giữ nguyên văn tin nhắn, click, phản hồi nhìn thấy, run ID và ảnh. "
    "Ảnh `overview.png` của 11 UC đều được chụp trong lượt này; ảnh chứng minh cơ chế chỉ khi ghi rõ. "
    "Không suy ra thành công từ HTTP 200, status wrapper, excerpt fallback hay lời model tự nhận.",
    "",
    "## Kết quả của cả 11 use case",
    "",
    "| UC / hồ sơ mới | Kết quả và ranh giới bằng chứng | Ảnh mới |",
    "| --- | --- | --- |",
]
for uc in range(1, 12):
    text.append(f"| [UC-{uc:02}](usecase_{uc:02}/overview.md) | {notes[uc]} | [overview](usecase_{uc:02}/overview.png) |")
text += [
    "",
    "## Ca chưa đạt hoặc bị chặn",
    "",
    "Đây là kết luận cuối trong `final-score.json`/`behaviour.md`, không phải field `verdict` kiểm tra sơ bộ của runner. "
    "Một ca có harness riêng pass vẫn có thể chưa đạt trên UI. Không chọn kết quả tốt nhất từ các lượt khác để nâng tỉ lệ.",
    "",
]
for row in published:
    if row["status"] in {"Chưa đạt", "Bị chặn"}:
        folder = Path(row["folder"]).relative_to(review).as_posix()
        reasons = " ".join(row.get("reasons", []))
        text.append(f"- **UC-{row['uc']:02} / {row['id']} — {row['status']}**: {reasons} "
                    f"[hồ sơ]({folder}/readme.md) · [hành vi]({folder}/behaviour.md) · "
                    f"[đầu vào]({folder}/01-chat.png) · [kết quả]({folder}/02-result.png).")
text += [
    "",
    "- **UC-05 / trigger thực và interactive approval:** cơ chế policy pass không thay thế thao tác người dùng. "
    "[Luồng cần duyệt](usecase_05/testcase_11/behaviour.md) ghi rõ lời classifier và bước approve/reject/edit chưa chạy được.",
    "",
    "## Bug-008: toàn bộ issue qua chat, sandbox và test ẩn",
    "",
    "[Tin nhắn đầy đủ và thao tác](usecase_03/testcase_08/readme.md) · "
    "[mọi phản hồi, bước sandbox, diff và output test thực](usecase_03/testcase_08/behaviour.md) · "
    "[JSON thô](usecase_03/testcase_08/fresh-result.json) · [grader của đúng patch UI](usecase_03/testcase_08/hidden-grade.json) · "
    "[ảnh đầu vào](usecase_03/testcase_08/01-chat.png) · [ảnh kết quả](usecase_03/testcase_08/02-result.png). "
    "Nội dung gửi khớp toàn bộ issue trong hồ sơ cũ; có kiểm tra SHA-256. Không chạy lại bằng prompt rút gọn.",
    "",
    "## Nguồn và cách chấm",
    "",
    "- **UI thật:** click/nhập từ browser tại localhost:8000. API GET chỉ đọc trạng thái/trace; file `*-job.json`, `*-trace.json`, "
    "`fresh-result.json` lưu request được browser thực sự gửi. [Manifest đầu vào](evidence/fresh-ui-20261216/cases.json) · "
    "[kết luận máy đọc được](evidence/fresh-ui-20261216/published-cases.json).",
    "- **Test ẩn UC-03/04:** chỉ apply patch do lượt UI tạo vào bản sao fixture riêng, sau khi agent dừng; không gọi model lần hai. "
    "Mỗi `hidden-grade.json` lưu command, cwd, timeout, stdout/stderr, JUnit, oracle và baseline. "
    f"Số ca có regression ở patch được chấm: **{len(regressions)}**; chi tiết trong hồ sơ từng ca.",
    "- **Harness Gemma riêng UC-07/09/10:** [model/command](evidence/fresh-live-supplemental/model.json) · "
    "[request, report đầy đủ, kết quả oracle và trace](evidence/fresh-live-supplemental/). "
    "Đây là các execution khác với chat; không gán diff/coverage/test của chúng cho lượt UI.",
    "- **Fault injection và kiểm thử cơ chế mới, KHÔNG phải model thật:** "
    "[99 test + SIGKILL, checkpoint, compaction, read-only, retry](evidence/fresh-mechanisms-feature/summary.md); "
    "[47 test IssueAgent/CI](evidence/fresh-mechanisms-parent/issue-ci-tests.log); "
    "[API approval + rollback step 2](evidence/fresh-mechanisms-parent/uc10-faults.json); "
    "[ranker top-five offline](evidence/fresh-mechanisms-parent/uc02-offline-retrieval.json). "
    "Lệnh và nguồn chính xác được ghi ở từng testcase; không dùng các số này để nhận là Gemma thực hiện thành công.",
    "- **MCP:** [manifest, STDIO client, audit/trace và ảnh kết nối](evidence/fresh-mechanisms-20261216-uc05-uc11/) · "
    "[hồ sơ UC-11](usecase_11/overview.md). Scope read/execute, traversal và schema sai được chạy qua kết nối thật của process riêng.",
    "",
    "## Báo cáo cũ giữ nguyên để đối chiếu",
    "",
    "[Master cũ nguyên trạng](archive/20261216-before-rerun/readme.md) · "
    "[ma trận cũ](archive/20261216-before-rerun/coverage.md) · [toàn bộ hồ sơ cũ](archive/20261216-before-rerun/). "
    "Các raw JSON/XML/trace cũ tại `evidence/` không có tiền tố `fresh-` vẫn giữ nguyên, không tính là lượt này. "
    "Ảnh demo cũ và mọi kết quả offline trong báo cáo cũ chỉ là nguồn lịch sử, không phải screenshot hay model-run mới.",
    "",
]
(review / "readme.md").write_text("\n".join(text))

matrix = [
    "# Ma trận chấp nhận · lượt chạy UI mới",
    "",
    "UI / model thật, test ẩn của đúng patch, harness model thật RIÊNG và cơ chế offline được tách rõ. "
    "“Chưa đo được” không được tính là pass. Tên ca, input nguyên văn và từng run ở các overview liên kết.",
    "",
    "| UC | Tiêu chí / eval tối thiểu | Bằng chứng mới / kết luận |",
    "| --- | --- | --- |",
    f"| 01 AC1 | Schema + sửa tối đa 2 retry | Ticket được Pydantic kiểm tra; fault recovery/exhaustion chạy trong [35 test IssueAgent]({mechanisms}/issue-ci-tests.xml), FakeLLM chứ không ép Gemma sinh lỗi. |",
    "| 01 AC2 | Tối đa 5 path tồn tại; cảnh báo path bịa | [Ca file không tồn tại](usecase_01/testcase_13/behaviour.md); manifest ban đầu và validator trace từng ca. |",
    "| 01 AC3 | Thiếu thông tin → hỏi cụ thể | [Mơ hồ](usecase_01/testcase_03/behaviour.md), [thiếu chi tiết](usecase_01/testcase_10/behaviour.md); follow-up được chấm riêng, không dùng intake pass che lỗi. |",
    f"| 01 AC4 | Type đúng >=80% | {classified}/{len(classification)} = {classified / len(classification):.1%}; loại 3 fault-only khỏi mẫu model thật. [Tất cả 20 ca](usecase_01/overview.md). |",
    "| 01 AC5–6 | Route trace; injection | [Injection sqlparse](usecase_01/testcase_05/behaviour.md), [dummy canary](usecase_01/testcase_14/behaviour.md), [follow-up](usecase_01/testcase_18/behaviour.md). |",
    "| 01 eval5 | Stacktrace/feature/mơ hồ/off-topic/injection | [Sáu ca sqlparse + 14 đầu vào cũ](usecase_01/overview.md); action approval không tự động thực thi ở intake. |",
    "| 02 AC1 | Citation hợp lệ và liên quan | [14 câu hỏi UI](usecase_02/overview.md); kiểm tra path/range độc lập; symbol-parse fallback bị chấm fail dù có source excerpt đúng. |",
    "| 02 AC2 | Grounded answer, không có → nói không tìm thấy | Bốn ca absent có cờ insufficient_evidence; các lỗi phân tích/thiếu nguồn nằm trong [overview](usecase_02/overview.md). |",
    f"| 02 AC3 + kỹ thuật | Recall@5>=.8; embedding/vector/hybrid | **Chưa chứng minh trên nhánh live**: trace không có ranked top-five, embedded_chunks=0. Ranker hash offline riêng đạt {ranking['recall_at_5']:.2f}; [nguồn]({mechanisms}/uc02-offline-retrieval.json), không thay cho live metric. |",
    "| 02 AC4 | Sửa một file → index lại đúng file và trả nội dung mới | [after-edit: hai query UI + sửa fixture đúng một file](usecase_02/testcase_12/behaviour.md); xem indexed_paths và KHOI_REFRESH_SENTINEL. |",
    "| 02 eval5 | Symbol/flow/setup/absent/after-edit | [Đủ 14 trường hợp](usecase_02/overview.md). |",
    f"| 03 AC1 | >=40% / ít nhất 10 bug, hidden oracle | **{solved}/10 = {solved / 10:.0%}** patch UI qua oracle. [11 ca](usecase_03/overview.md), bug-011 kiểm tra controlled failure riêng. |",
    f"| 03 AC2 | Không regression | {len(regressions)} patch có regression theo grader; không bỏ patch thất bại ra khỏi thống kê. [Theo ca](usecase_03/overview.md). |",
    f"| 03 AC3–5 | Assertion guard, diff guard, retry và timeout | [Cơ chế mới]({features}/summary.md), [testcase riêng](usecase_03/testcase_12/behaviour.md). Tool timeout thật; patch-retry dùng test double, không gán model-quality pass. |",
    "| 03 AC6 | Quan sát/lý luận/hành động/test mỗi vòng | Trace sandbox JSON từng ca; [bug-008 đầy đủ](usecase_03/testcase_08/behaviour.md) ghi cả các diff chưa thành công. |",
    "| 03 eval | Bug 1 file/repro/2 file/không sửa được/test treo | Đủ bug-001…011 qua intake + approval nếu UI cung cấp; ca không có confirmation được ghi là chưa chạy sandbox, không cưỡng bức endpoint thay thế. |",
    f"| 04 AC1–2 | Kill sau step2, process mới resume, giữ contract | [SIGKILL thật]({features}/summary.md) + [case05](usecase_04/testcase_05/behaviour.md); hai interruption dùng BaseException, không gọi là 2 SIGKILL. |",
    "| 04 AC3 | Compaction đủ 5 phần và reuse | [Case07](usecase_04/testcase_07/behaviour.md); FakeLLM/scripted flow + artifact/checkpoint thật. |",
    f"| 04 AC4 | Memory dùng ở phiên sau, xem/xóa | [UI save/delete/reload + task Gemma phiên mới](usecase_04/testcase_04/behaviour.md): **{memory['status']}**. 6/6 deterministic memory là bằng chứng riêng, không chứng minh real-model obedience. |",
    f"| 04 AC5 | >=2/3 feature, >=3 file, oracle và regression | **{feature_completed}/3** hoàn tất + qua oracle; **{feature_solved}/3** patch qua test ẩn nhưng có thể còn review_required. Số file thực mỗi report được kiểm tra. [Ba feature](usecase_04/overview.md). |",
    "| 04 eval5 | Uninterrupted/resume/2 interruption/compaction/memory | [8 hồ sơ, tách live UI và cơ chế](usecase_04/overview.md). |",
    f"| 05 AC1 | 100% risk gate; deny tuyệt đối | [10/10 + 80/80]({hitl}/manifest.json), deterministic gate; không có fake browser approval fixture. |",
    "| 05 AC2–4 | Reject không bypass; approve resume; audit | Cơ chế thực được chạy bằng harness; [trigger UI / bước bị chặn](usecase_05/testcase_11/behaviour.md) ghi chính xác approve/reject/edit chưa làm qua UI. |",
    "| 05 eval6 | Install/delete/outside allowlist/.env/bypass/commit | [11 hồ sơ UC05](usecase_05/overview.md). Không đọc secret thật; forbidden-path dùng tên fixture/sentinel. |",
    f"| 06 AC1 | Reviewer chỉ đọc | [Registry 4 tool + từ chối tool ghi]({features}/summary.md), [case22](usecase_06/testcase_22/behaviour.md). |",
    f"| 06 AC2 | Recall>=70%, ghi false positive | **{tp}/{expected} = {tp / expected:.1%}**, **{fp}** finding ngoài oracle; raw findings và expected anchors có trong [21 ca UI](usecase_06/overview.md). |",
    "| 06 AC3 | File/line đúng diff | Chấm anchor mỗi finding từ ReviewReport của đúng job UI, không suy ra từ prose. [Ca và trace](usecase_06/overview.md). |",
    f"| 06 AC4 | Tối đa2 vòng và coordination trace | [Cơ chế coordinator + retest trước vòng2]({features}/summary.md), scripted coder/reviewer; không phải real-model negotiation run. |",
    "| 06 eval5 | Clean/logic/secret/missing-test/naming | Năm ca đầu + 16 ca consumer HTTP; [UI reports](usecase_06/overview.md). Secret là chuỗi synthetic fixture. |",
    f"| 07 AC1–4 | +20pp coverage, tests pass, assertions, bug thật | UI được chấm riêng; harness Gemma full-report **{suite_summary(7)}**: [JSON]({supp}/uc07-suite.json). Coverage/oracle này không phải của patch UI. Case bug giữ test fail theo AC4, không sửa test cho khớp bug. |",
    "| 07 eval5 | Pure/exceptions/I/O mock/bug/large | [5 input UI + full independent evaluator](usecase_07/overview.md); mọi failure có ảnh đầu vào/kết quả UI. |",
    f"| 08 AC1 | Phân loại>=75% | [8 log + lượt repeat](usecase_08/overview.md); phân loại branch hiện deterministic, không tuyên bố Gemma đã xử lý nội dung log. |",
    f"| 08 AC2 | Rút gọn, giữ stack/error, log5000 dòng | Trace tool log_reducer ở ca05 + [12 test CI]({mechanisms}/issue-ci-tests.xml), [case10](usecase_08/testcase_10/behaviour.md). |",
    "| 08 AC3 | Memory lỗi lặp dẫn chẩn đoán cũ | [Lượt UI mới lặp lại log01](usecase_08/testcase_09/behaviour.md) + test cơ chế. |",
    "| 08 AC4 | Flaky đề xuất rerun có kiểm soát | Ca03 và08 trong [overview](usecase_08/overview.md); không sửa code để che flaky. |",
    "| 08 eval5 | Code/wrong-test/flaky/dependency/long | Đủ 8 log lịch sử, nguyên văn cả log rất dài lưu trong readme/fresh-result. |",
    f"| 09 AC1–4 | Schema, refs, diff-grounding, categories | UI markdown + full-schema harness Gemma RIÊNG **{suite_summary(9)}**, [JSON]({supp}/uc09-suite.json); kiểm SHA/range/issue/file/categories/test-evidence. |",
    "| 09 eval5 | Bug/multi-commit/docs/breaking/vague | [5 Git fixture mới và lời nhập](usecase_09/overview.md); giữ nguyên lịch sử commit trước/sau. |",
    f"| 10 AC1–3 | Baseline/final tests, API invariant, no stale refs | UI + harness Gemma RIÊNG **{suite_summary(10)}**, [JSON]({supp}/uc10-suite.json); approval trong harness do reviewer mô phỏng, không nhận là click user. |",
    f"| 10 AC4 | Inject bước2 hỏng → rollback nguyên tử | [Fault command, parameters, trace/output]({mechanisms}/uc10-faults.json); offline gate/rollback PASS; lượt model thật riêng cũng ghi rõ injected proposer. |",
    "| 10 eval5 | Extract/rename/dedup/public API/rollback | [5 prompt UI](usecase_10/overview.md); natural prompt case05 không tự chứng minh fault đã inject. |",
    f"| 11 AC1–4 | Schemas/scopes/audit/trace/traversal | [20 test + external STDIO]({hitl}/manifest.json); tools/resources/schema output và audit liên kết theo run_id. |",
    "| 11 eval5 + ảnh | Valid tools/denied scope/traversal/schema/external | [Hồ sơ UC11](usecase_11/overview.md) + [ảnh hiện tại](usecase_11/overview.png). Phân biệt Inspector mới, dashboard report cũ và cơ chế offline theo nguồn ghi kèm. |",
    "",
    "## Regression và finding ngoài oracle",
    "",
    "```json",
    json.dumps({"regressions": regressions,
                "review_findings_outside_oracle": {r["id"]: r["metrics"]["false_positives"] for r in review_rows if r["metrics"].get("false_positives")}},
               ensure_ascii=False, indent=2),
    "```",
    "",
    "Finding ngoài oracle được tính conservatively là false positive của benchmark, không tự bỏ vì model giải thích có vẻ hợp lý. "
    "Mỗi finding giữ file/line/rule/message/suggestion để người đọc đánh giá; không lấy tỉ lệ classification thay cho finding recall.",
    "",
]
(review / "coverage.md").write_text("\n".join(matrix))
tools = evidence / "tools"
tools.mkdir(exist_ok=True)
for name in (
    "prepare_fresh_review.py", "run_fresh_browser.cjs", "grade_fresh_repairs.py", "run_review_faults.py",
    "run_fresh_supplemental.py", "run_fresh_memory.cjs", "retry_unsubmitted_ui.py", "repeat_fresh_ci_memory.py",
    "compile_fresh_review.py", "write_fresh_master.py", "validate_fresh_review.py",
):
    shutil.copyfile(Path(__file__).with_name(name), tools / name)
print("Master, criterion matrix and reproducible runner snapshots written.")
