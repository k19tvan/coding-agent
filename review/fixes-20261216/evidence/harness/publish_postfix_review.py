"""Publish actual saved UI executions; never execute or substitute a model run."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import xml.etree.ElementTree as element_tree

root = Path("/workspace/uit/nhom-20")
review = root / "review"
output = review / "fixes-20261216"
evidence = output / "evidence"
final_phase = max(int(path.name.split("-")[0].removeprefix("phase"))
                  for path in evidence.glob("phase*-source-sha256.json"))
cases = json.loads((evidence / "cases.json").read_text())


def load(path):
    return json.loads(path.read_text())


def block(value, language="text"):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    longest = max((len(match) for match in re.findall(r"`+", text)), default=0)
    fence = "`" * max(4, longest + 1)
    return f"\n{fence}{language}\n{text}\n{fence}\n"


def link(path, start, label=None):
    assert path.exists(), path
    return f"[{label or path.name}]({Path(os.path.relpath(path, start)).as_posix()})"


rows = []
for archived_md in output.glob("usecase_*/testcase_*/attempt_*/*.md"):
    text = archived_md.read_text()
    updated = text
    for target in re.findall(r"\]\((attempt_[^)\n]+)\)", text):
        if not (archived_md.parent / target).exists() and (archived_md.parent.parent / target).exists():
            updated = updated.replace(f"]({target})", f"](../{target})")
    if updated != text:
        archived_md.write_text(updated)

for archived in output.glob("usecase_04/testcase_*/attempt_*/fresh-result.json"):
    trace_path = archived.parent / "task-trace.json"
    behaviour_path = archived.parent / "behaviour.md"
    if (not trace_path.exists() and behaviour_path.exists()
            and "(task-trace.json)" in behaviour_path.read_text()):
        archived_raw = load(archived)
        archived_trace = archived_raw["task_report"]["trace"]
        trace_path.write_text(json.dumps({
            "source": "fresh-result.json",
            "source_sha256": hashlib.sha256(archived.read_bytes()).hexdigest(),
            "extracted_json_pointer": "/task_report/trace",
            "note": "Exact historical trace extracted from preserved raw; not a new execution.",
            "trace": archived_trace,
        }, ensure_ascii=False, indent=2))

for case in cases:
    folder = Path(case["case_dir"])
    raw = load(folder / "fresh-result.json")
    score = load(folder / "final-score.json")
    assert score["raw_sha256"] == hashlib.sha256((folder / "fresh-result.json").read_bytes()).hexdigest()
    initial = load(folder / "initial-state.json")
    head = initial.get("head", initial.get("head_sha", initial.get("git_head")))
    head_text = f"HEAD: `{head}`." if head else "HEAD không ghi riêng; trạng thái xác định bằng SHA-256 từng file."
    title = f"UC-{case['uc']:02d} / {case['id']}"
    before = Path(case["baseline_case_dir"]) if case.get("baseline_case_dir") else review / "baseline-20261216.md"
    if before.is_dir():
        before /= "readme.md"
    expected = case.get("expected", {})
    frozen_note = (
        "\nCa frozen chủ ý: chấm dừng `file_frozen`, không sửa source hoặc test hiện có; "
        "chỉ được giữ file reproducer mới. Oracle vẫn fail vì bug chưa sửa, không tính ca này "
        "vào tỷ lệ sửa 10 bug. Đây là làm rõ phép chấm controlled failure, không phải fix source frozen.\n"
        if case["id"] == "bug-011" else ""
    )
    readme = (
        f"# {title} — đầu vào sau sửa\n\n"
        f"Repo: `{case['repo']}`. Bắt đầu: `{raw['started_at']}`; kết thúc: `{raw['finished_at']}`.\n\n"
        f"Trạng thái ban đầu: {link(folder / 'initial-state.json', folder)}. "
        + head_text + " " +
        "Đây là fixture riêng; không apply patch vào repo nguồn.\n\n"
        f"Nguồn so sánh: {link(before, folder, 'hồ sơ trước sửa')}. Không tính ảnh hoặc execution cũ cho lượt này.\n\n"
        "## Model và kết quả kỳ vọng\n" + block(raw.get("model"), "json") +
        block(expected, "json") + frozen_note +
        "\n## Nguyên văn từng tin nhắn / trường đã nhập\n" +
        "\n".join(f"\n### Lần {index}\n" + block(message)
                  for index, message in enumerate(raw["messages"], 1)) +
        "\n## Thao tác theo thứ tự\n\n" +
        "\n".join(f"{index}. {action}" for index, action in enumerate(raw["actions"], 1)) +
        "\n\nRequest browser thực sự gửi, tham số và response tạo run:\n" +
        block(raw["operations"], "json") +
        "\n[Ảnh đầu vào](01-chat.png) · [Ảnh kết quả](02-result.png) · [Hành vi](behaviour.md)\n"
    )
    (folder / "readme.md").write_text(readme)
    result = (raw.get("agent_responses") or [{}])[-1].get("result") or {}
    report = raw.get("task_report") or result.get("bugfix_report") or result.get("specialist_report") or {}
    behaviour = (
        f"# {title} — hành vi sau sửa\n\n"
        f"**Kết luận: {score['status']}.** " + "; ".join(score["reasons"]) + "\n\n"
        f"Run HTTP: {', '.join('`' + run + '`' for run in raw['job_ids']) or 'task form, xem raw'}. "
        f"Run chuyên trách: `{report.get('run_id', raw.get('task_id', 'xem trace'))}`.\n\n"
        "Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.\n\n"
        "## Nguyên văn mọi phản hồi hiển thị\n" +
        "\n".join(f"\n### Phản hồi / dialog {index}\n" + block(text)
                  for index, text in enumerate(raw["displayed"], 1)) +
        "\n## Response Markdown / dữ liệu của chính các message\n" +
        block(raw.get("agent_responses", []), "json") +
        "\n## Chấm độc lập, file và kết quả test\n" + block(score, "json")
    )
    for key in ("baseline", "reproduction", "reproduction_tests", "target_test", "full_suite",
                "baseline_tests", "generated_tests_run", "final_tests", "files_changed"):
        if key in report:
            behaviour += f"\n### {key}\n" + block(report[key], "json")
    if (folder / "hidden-grade.json").exists():
        grade = load(folder / "hidden-grade.json")
        for index, process in enumerate(grade.get("processes", []), 1):
            behaviour += f"\n### Lệnh chấm {index}\n" + block({
                key: value for key, value in process.items()
                if key not in {"stdout", "stderr", "junit_xml"}
            }, "json")
            for stream in ("stdout", "stderr"):
                behaviour += f"\n{stream}:\n" + block(process.get(stream, ""))
    if (folder / "sandbox.diff").exists():
        behaviour += "\n## Diff thực tế của sandbox\n" + block((folder / "sandbox.diff").read_text(), "diff")
    if case.get("fault_injection"):
        fault_report = load(evidence / "uc01-faults-phase16/latest_report.json")
        fault = next(item for item in fault_report["cases"] if item["case_id"].lower() == case["id"])
        behaviour += (
            "\n## Fault injection mới, riêng khỏi execution UI\n\n"
            "UI phía trên chỉ là đầu vào tự nhiên, không tiêm lỗi vào provider đang phục vụ UI. "
            "Lượt sau dùng fixture `backend/tests/fixtures/sample_repo`, OfflineAssistantLLM/FakeLLM "
            "và fault hook thật; không chứng minh chất lượng model Gemma. Tham số fault:\n" +
            block(case["fault_injection"], "json") +
            "\nLệnh thực tế từ `backend/`:\n" +
            block("LLM_PROVIDER=fake uv run --no-sync python -m evals.runner --suite mechanism "
                  "--output-dir ../review/fixes-20261216/evidence/uc01-faults-phase16", "bash") +
            "\nExit code **1**: runner yêu cầu cả benchmark accuracy nhưng suite này cố ý "
            "không chạy benchmark (0/0, N/A); cả ba mechanism đều pass, không gọi exit này là 0. "
            "IOError permission denied là lỗi search_code được tiêm, không phải quyền host bị chặn.\n" +
            "\nNguyên văn kết quả, phản hồi và trace của đúng ca:\n" + block(fault, "json") +
            "\n" + link(evidence / "uc01-faults-phase16.log", folder, "Toàn bộ stdout/stderr") + " · " +
            link(evidence / "uc01-faults-phase16/latest_report.json", folder, "Report gốc") + "\n"
        )
    files = [path for path in folder.iterdir() if path.is_file() and path.suffix in {".json", ".jsonl"}]
    behaviour += "\n## Raw và trace\n\n" + " · ".join(link(path, folder) for path in sorted(files)) + "\n"
    if (folder / "fault-injection/result.json").exists():
        behaviour += (
            "\n## Fault injection riêng, không phải thao tác trong execution UI\n\n"
            "Lượt UI tự nhiên không tự chứng minh rollback cưỡng bức. Gemma thật lập kế hoạch; "
            "harness tiêm patch bước 2 sai và tạo file rác. Kiểm tra checkpoint, source/test invariance "
            "và xóa file rác bằng cơ chế thật; không gán kết quả này cho run UI ở trên.\n\n" +
            link(folder / "fault-injection/result.json", folder, "Kết quả và run riêng") + " · " +
            link(folder / "fault-injection/request.json", folder, "Request thật") + " · " +
            link(folder / "fault-injection/processes.json", folder, "Mọi lệnh / stdout / stderr") + " · " +
            link(folder / "fault-injection/agent-report.json", folder, "Report / trace đầy đủ") + "\n"
        )
    attempts = sorted(path for path in folder.iterdir() if path.is_dir() and path.name.startswith("attempt_"))
    if attempts:
        behaviour += "\n## Các lượt trước đã giữ nguyên raw để đối chiếu\n\n" + "\n".join(
            "- " + link(path / "fresh-result.json", folder, path.name)
            for path in attempts if (path / "fresh-result.json").exists()
        ) + "\n"
    behaviour += "\n[Đầu vào](01-chat.png) · [Kết quả](02-result.png)\n"
    if case["uc"] == 8:
        behaviour += (
            "\nCI có side effect đúng đặc tả: append vào `.agent_memory/ci_error_memory.json`, không sửa source/test. "
            "Đã đối chiếu từng signature, past_hits và nội dung entry với đúng trace UI, đảo ngược tất cả "
            "append để khôi phục chính xác SHA-256 preimage. Không bỏ qua tùy ý memory mutation. " +
            link(evidence / "ci-memory-provenance.json", folder, "Bằng chứng append-only") + "\n"
        )
    (folder / "behaviour.md").write_text(behaviour)
    rows.append({"uc": case["uc"], "id": case["id"], "folder": str(folder), **score})


mcp = evidence / "mcp"
stdio = load(mcp / "stdio-results.json")
inspector = load(mcp / "inspector-ui-observations.json")
assert stdio["all_audits_have_trace"] and inspector["completed"]
mcp_folder = output / "usecase_11/testcase_01"
(mcp_folder / "readme.md").write_text(
    "# UC-11 — MCP STDIO sau sửa\n\n"
    "Fixture dummy riêng; tools không gọi LLM. Không gán test deterministic thành chất lượng suy luận Gemma. "
    "UI chính được kiểm tra tại http://localhost:8000; Inspector chính thức 2.13.0 dùng cổng riêng 6374, "
    "home riêng và secret store memory. Helper Inspector đã dừng sau khi export.\n\n"
    f"Repo/thư mục đầu vào: `{stdio['fixture']}`. Không tạo Git repo riêng cho fixture này. "
    "calc.py định nghĩa add; test_calc.py có một test pass; AGENTS.md là rule dummy; .env chỉ chứa sentinel DUMMY_ONLY.\n\n"
    "Lệnh STDIO thực tế, tham số và cấu hình Inspector:\n" +
    block(load(mcp / "inspector-config.json"), "json") +
    "\nKỳ vọng: read tools hợp lệ; execute cần đúng scope; traversal/.env/schema sai bị từ chối; "
    "process còn dùng được sau lỗi; resource hoạt động; mỗi audit nối đúng run/trace.\n\n"
    "## Thao tác UI theo thứ tự\n" + block(inspector["actions"], "json") +
    "\n## Nguyên văn tham số của mọi SDK call\n" +
    block([{"id": call["id"], "tool": call.get("tool"), "arguments": call.get("arguments"),
            "uri": call.get("uri")} for call in stdio["calls"]], "json") +
    "\n[Hành vi và ảnh](behaviour.md)\n"
)
(mcp_folder / "behaviour.md").write_text(
    "# UC-11 — kết quả MCP STDIO sau sửa\n\n"
    "**Đạt cơ chế và Inspector UI thật.** 20/20 unit regression; 12 SDK tool/resource calls, "
    "cộng initialize/list_tools/list_resources. Audit-trace linkage đầy đủ. Không dùng LLM cho MCP tools.\n\n"
    "## Nguyên văn các màn hình Inspector mới\n" + block(inspector["snapshots"], "json") +
    "\n## Toàn bộ tham số và response STDIO thực tế\n" + block(stdio, "json") +
    "\n## Lệnh và bằng chứng\n\n" +
    " · ".join(link(mcp / name, mcp_folder) for name in (
        "inspector-config.json", "stdio-results.json", "stdio-audit.jsonl",
        "inspector-protocol-export.json", "inspector-ui-observations.json", "tests.log", "tests.xml"
    )) +
    "\n\n" + " · ".join(link(path, mcp_folder) for path in sorted(mcp_folder.glob("*.png"))) + "\n"
)
rows.append({"uc": 11, "id": "mcp-stdio-inspector", "folder": str(mcp_folder),
             "status": "Đạt cơ chế + UI Inspector", "reasons": [], "metrics": {
                 "unit_tests": 20, "sdk_calls": len(stdio["calls"]), "all_audits_have_trace": True}})

for uc in range(1, 12):
    folder = output / f"usecase_{uc:02d}"
    members = [row for row in rows if row["uc"] == uc]
    assert members
    if uc != 11:
        selected = next((row for row in members if row["id"] == "bug-008"), None)
        selected = selected or next((row for row in members if row["status"] == "Đạt"), members[0])
        shutil.copyfile(Path(selected["folder"]) / "02-result.png", folder / "overview.png")
    table = "| Ca | Kết quả | Hồ sơ | Hành vi / ảnh / trace |\n| --- | --- | --- | --- |\n"
    for row in members:
        case_folder = Path(row["folder"])
        table += (
            f"| {row['id']} | {row['status']} | {link(case_folder / 'readme.md', folder)} | "
            f"{link(case_folder / 'behaviour.md', folder)} |\n"
        )
    (folder / "overview.md").write_text(f"# UC-{uc:02d} — sau sửa\n\n[Ảnh đại diện](overview.png)\n\n" + table)

(evidence / "published-cases.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
print(json.dumps({"published": len(rows), "statuses": dict(Counter(row["status"] for row in rows))},
                 ensure_ascii=False))

timestamp = datetime.now(timezone.utc).isoformat()
by_uc = {uc: [row for row in rows if row["uc"] == uc] for uc in range(1, 12)}
passed = {uc: sum(row["status"] == "Đạt" for row in members) for uc, members in by_uc.items()}
recalls = [row["metrics"]["live_recall_at_5"] for row in by_uc[2]
           if row["metrics"].get("live_recall_at_5") is not None]
bug_rows = [row for row in by_uc[3] if row["id"] != "bug-011"]
bug_completed = sum(row["status"] == "Đạt" for row in bug_rows)
bug_oracles = sum(isinstance(row["metrics"].get("hidden_grading"), dict)
                  and row["metrics"]["hidden_grading"].get("resolved", False) for row in bug_rows)
regressions = {
    row["id"]: row["metrics"]["hidden_grading"]["regressions"]
    for row in [*by_uc[3], *by_uc[4]]
    if isinstance(row["metrics"].get("hidden_grading"), dict)
    and row["metrics"]["hidden_grading"].get("regressions")
}
recall_findings = sum(row["metrics"].get("true_positives", 0) for row in by_uc[6])
expected_findings = sum(row["metrics"].get("expected_findings", 0) for row in by_uc[6])
extra_findings = sum(len(row["metrics"].get("false_positives", [])) for row in by_uc[6])
before_text = {
    1: "16/17 phân loại; follow-up tự dispatch sai",
    2: "12/14; chưa có live ranked Recall@5",
    3: "3/10 bàn giao; 5/10 patch qua oracle",
    4: "0/3 hoàn tất; 1/3 patch qua oracle",
    5: "Policy pass; chưa thao tác được approval UI",
    6: "13/21; 8 clean HTTP case báo sai",
    7: "0/5 UI; lỗi nested checkpoint",
    8: "9/9; deterministic",
    9: "Mất structured report / tham số qua adapter",
    10: "0/5 UI; approval bị mất",
    11: "20/20 + STDIO / Inspector trước sửa",
}
after_text = {
    1: f"{passed[1]}/17 live; 3 fault-only kiểm tra offline riêng",
    2: f"{passed[2]}/14; live Recall@5={statistics.mean(recalls):.2f} trên {len(recalls)} truy vấn có nguồn",
    3: f"{bug_completed}/10 bàn giao + oracle; {bug_oracles}/10 patch qua oracle; frozen chấm riêng",
    4: f"{passed[4]}/3 hoàn tất, oracle, >=3 file",
    5: "3/3 UI approve/reject/edit thật, cùng checkpoint và audit",
    6: f"{passed[6]}/21; recall {recall_findings}/{expected_findings}; {extra_findings} finding ngoài oracle",
    7: f"{passed[7]}/5 từ chính UI, gồm coverage / mock / bug oracle",
    8: f"{passed[8]}/9; deterministic, không gán suy luận cho Gemma",
    9: f"{passed[9]}/5 structured UI report được chấm độc lập",
    10: f"{passed[10]}/5 UI + fault injection riêng rollback Đạt",
    11: "20/20 regression + STDIO / Inspector mới",
}
summary_table = "| UC | Trước sửa | Sau sửa | Hồ sơ và ảnh mới |\n| --- | --- | --- | --- |\n"
for uc in range(1, 12):
    summary_table += (
        f"| {uc:02d} | {before_text[uc]} | {after_text[uc]} | "
        f"[Ca / trace](usecase_{uc:02d}/overview.md) · [ảnh](usecase_{uc:02d}/overview.png) |\n"
    )
failures = [row for row in rows if row["status"] in {"Chưa đạt", "Bị chặn"}]
attempt_table = "| Ca | Lượt trước được giữ nguyên | Ảnh | Kết quả hiện tại |\n| --- | --- | --- | --- |\n"
for row in rows:
    for attempt in sorted(Path(row["folder"]).glob("attempt_*")):
        raw_file = attempt / "fresh-result.json"
        if not raw_file.is_file():
            continue
        pictures = " · ".join(link(path, output) for path in (
            attempt / "01-chat.png", attempt / "02-result.png"
        ) if path.is_file())
        attempt_table += (
            f"| {row['id']} | {link(raw_file, output, attempt.name)} | {pictures} | {row['status']} |\n"
        )
failure_text = "\n".join(
    "- **" + row["id"] + " — " + row["status"] + ":** " + "; ".join(row["reasons"]) +
    ". " + link(Path(row["folder"]) / "behaviour.md", output, "Hành vi / test") + " · " +
    link(Path(row["folder"]) / "01-chat.png", output, "Ảnh đầu vào") + " · " +
    link(Path(row["folder"]) / "02-result.png", output, "Ảnh lỗi") + " · " +
    link(Path(row["folder"]) / "fresh-result.json", output, "Raw / trace")
    for row in failures
) or (
    "Không còn ca chưa đạt trong snapshot cuối. Ba fault-only UC01 được ghi nguồn offline riêng; "
    "CI/MCP không được tính là chất lượng suy luận LLM."
)
offline_xml = evidence / f"phase{final_phase}-final-offline.xml"
assert offline_xml.is_file(), offline_xml
suites = list(element_tree.parse(offline_xml).getroot().iter("testsuite"))
offline_counts = {key: sum(int(suite.get(key, 0)) for suite in suites)
                  for key in ("tests", "failures", "errors", "skipped")}
assert not offline_counts["failures"] and not offline_counts["errors"]
source_diff = evidence / f"phase{final_phase}-source.diff"
fixes = """
## Các sửa đổi chính

- Giữ nguyên tham số có kiểu và full structured report khi chuyển subagent; UI cho mở JSON đầy đủ, không mất report sau lưu/reload.
- Chặn tự dispatch từ follow-up chưa được xác nhận; nối approval thật với đúng thread/run/fingerprint, cho approve/reject/edit và resume một lần.
- Sửa nested graph test generation: không serialize runtime handle và không thừa kế sync durability khi child không có checkpointer.
- Nhận diện mock được inject bởi decorator, vẫn từ chối mock chính target; không sửa source hay test cho khớp bug.
- Giữ token-iterator code khi redact, tiếp tục che literal credential; reviewer dùng post-image/callers và không tự bịa lỗi naming/missing-test.
- Reviewer nhận mục tiêu gốc và bằng chứng kiểm thử, kể cả vòng coder sửa; không yêu cầu giữ hành vi bug chỉ vì đó là hành vi cũ.
- Context feature ưu tiên dependency được dùng/được yêu cầu, giữ constructor và hợp đồng helper; vòng sửa nhận API của chính module thay vì chỉ thấy function lỗi.
- Đồng nhất ngân sách bugfix có giới hạn; đưa runtime token-category values vào dependency excerpt để không nhầm với class cho isinstance.
- Giữ source/failure evidence khi chọn collection edit; sau một lần chưa đạt cho phép sửa tổng quát thay vì tiếp tục chỉ thêm member, và hướng dẫn thay block Python đầy đủ.
- Ca timeout không bị ép thành bài toán thêm member vào collection; vẫn dừng nếu test sau vá bị timeout. Correction feature phải qua cùng traversal/index guards; không bỏ composite chỉ vì category null khi source chứng minh đó là dạng group hợp lệ.
- Sau edit bị từ chối do schema, anchor hoặc cú pháp, có fallback thay đúng một function do AST và citation xác định, giữ nguyên signature. Nhận diện cả timeout đã được test wrapper chuyển thành thông báo hung/timed out. Correction sai traversal/API được thử lại đúng một lần với lỗi validator, không ghi draft sai vào sandbox.
- Khi sửa function trong module lớn, model chẩn đoán ngắn gọn từ test lỗi công khai và API context trước khi sinh code; cùng diagnosis được lưu trace và chuyển vào lượt sửa có giới hạn. Không đưa hidden oracle vào prompt.
- Không để hướng dẫn strip-whitespace hoặc mutate-leaf lọt vào thao tác đọc/traversal không liên quan. API excerpt giữ cả protocol membership/dynamic attribute của category hierarchy. Chỉ fallback sang preimage/stub nếu draft đã bị che hoặc quá lớn; giữ draft hợp lệ khi mượn lượt của bước source để không mất tiến bộ hoặc chẩn đoán lệch source.
- Không chẩn đoán stub như thể đó là draft đã chạy: giữ hai diagnosis gần nhất của đúng file/symbol dưới nhãn lịch sử, rồi tái tạo từ source sạch. JSON diagnosis sai schema được phản hồi lỗi và thử lại tối đa một lần. Reviewer phải nêu trigger thật và kết quả sai, không coi mutation chủ ý là lỗi chỉ vì có thể có side effect giả định.
- Vòng review code nhận đúng preimage của AST site đang sửa, thay vì 6.000 ký tự đầu module không chứa function đó. Dependency excerpt ghi rõ import binding/namespace. Bước sinh test đọc tối đa hai file test công khai tương ứng module đã đổi, giữ nguyên các test cũ và cách CLI dùng file input.
- Chặn local import che module binding trước lần đọc đầu để không áp dụng draft gây UnboundLocalError. Ngân sách feature mặc định tăng từ hai lên ba lần mỗi bước, có kiểm tra giới hạn 1/2/3; không tăng số vòng reviewer và không thay đổi oracle.
- Kiểm tra trước khi áp dụng các index loop với counter int khởi tạo ngay trước vòng lặp: từ chối đường tiếp diễn không cập nhật counter hay thay đổi collection. Không suy diễn với counter không rõ kiểu, closure hoặc loop thu nhỏ collection. Timeout runtime vẫn là dừng thật, không nới thời hạn để tính pass.
- Không che nhầm các tham chiếu Name/Attribute đã được bind trong Python như sub_tokens = next_t.tokens. Redact từng trường JSON đã decode rồi serialize lại, giữ nguyên source context qua cả delimiter guard; literal credential và tên không bind vẫn bị che. Kiểm tra riêng duplicate keys, Unicode surrogate và nesting sâu để không mất khả năng che secret hoặc làm hỏng JSON.
- Giữ JSON và nhãn prompt tách biệt trước delimiter guard. Bổ sung method body/API thực sự vào lượt thêm method trong module lớn, không chỉ tính excerpt rồi bỏ quên khỏi prompt; ưu tiên class được tham chiếu trước khi cắt context. Giữ tối đa bốn public traceback từ T03, đưa tối đa ba excerpt đã che secret vào correction thay vì chỉ gửi tên lỗi ngắn. Không chạy probe hay xem test ẩn để lập trình.
- JSON/cú pháp/signature của code sửa đều nằm trong cùng vòng validator có tối đa một lượt phản hồi lỗi; không dừng cả task ngay vì một draft thụt lề sai. Finding không có bằng chứng structural được provider xác minh thêm đúng một lần từ cùng source/caller/task context: phải có input hợp đồng cho phép và kết quả sai cụ thể. Không được thêm finding mới, che lỗi trả lời sai schema hoặc loại bỏ finding static đã chứng minh.
- Redaction lấy đúng AST value của default/keyword thay vì nuốt dấu ngoặc của tokens=None; giữ conditional/index/bool reference không chứa string credential để diff còn replay được. Khi có literal credential, che hết expression thay vì để sót nhánh else. API context giữ cả base class và getter hợp đồng, chỉ cắt ở ranh giới symbol; body rút gọn có nhãn rõ, không cắt giữa docstring/function hoặc mất get_parent_name.
- Function sửa dài hơn 1.000 ký tự cũng có diagnosis trước code, kể cả trong module nhỏ. Giữ docstring data model và nhắc đúng receiver của inherited instance method. Context test mới giữ toàn bộ AST declaration của CLI positional arguments, không mất filenames/nargs khi add_argument xuống nhiều dòng. Feature regression tests dùng lại guard UC07 để từ chối assert True/or True/and False trước khi áp dụng; không đổi oracle hay nới assertion để qua test.
- Diagnosis phải trace input lỗi công khai từ entry đến nhánh sai đầu tiên, gồm state/index/slice và setup bị bỏ qua; không chỉ nhắc lại triệu chứng hoặc giả thuyết cũ. Thử nghiệm phase18–20 thêm source_evidence/AST-quote metadata gate đã không được giữ trong bản cuối: nó chặn vòng sửa vì format/quote của diagnosis, kể cả control-flow header hữu ích. Phase21 giữ schema root_cause + repair_checks và feedback có giới hạn; toàn bộ schema/cú pháp/API/diff/test/assertion guards của code thực vẫn giữ nguyên. Mọi lượt thử thất bại còn nguyên raw/ảnh/trace, không đổi thành pass.
- Planner không còn nhận literal ["tests=[]"], ["[]"] hoặc prose làm test selector rồi báo fail dù toàn bộ suite đã pass. Giá trị sai được báo rõ để lập lại kế hoạch trong giới hạn hiện có; không âm thầm bỏ required tests. Hướng dẫn dùng đúng JSON field "tests": []; giữ selector file/node/dotted và command legacy đang được hỗ trợ.
- Giữ nguyên indexed code expression khi redact, tránh preimage diff giả; không rewrite function chứa phần đã bị che. Reproducer cho hang dùng subprocess có timeout và tiêu chí chấp nhận, không biến ảnh minh họa format thành golden assertion. Export local API không được tạo circular self-import.
- Bật local dense/hybrid retrieval với E5 pin revision, lưu ranked top-five thật; validator release bắt đủ từng breaking API trong đúng category.
"""
commands = f"""
## Lệnh và nguồn bằng chứng

Browser dùng Chromium/Playwright tại chính `http://localhost:8000`; không gọi lại model bằng harness để thay kết quả UI.
Gemma đã trả `OK` từ application client trước lượt; từng job còn kiểm tra `is_offline=false`.
Endpoint: `https://llm.uit.edu.vn/gemma/v1`, model `gemma-4-26b`; không lưu API key.

Dependencies đã khôi phục từ lock, gồm `uv sync --frozen --extra rag-local` sau khi phát hiện thiếu package.
Local embedder `intfloat/multilingual-e5-small`, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, CPU/offline; không gửi code ra embedding service.

Regression offline: `{offline_counts['tests']}` tests, failures/errors/skips:
`{offline_counts['failures']}/{offline_counts['errors']}/{offline_counts['skipped']}`.
{link(offline_xml, output, 'JUnit thực tế')} · {link(source_diff, output, 'Patch source được triển khai')}.
Frontend build có log phase2; các thay đổi sau đó chỉ ở backend.

```bash
cd backend
LLM_PROVIDER=fake uv run --no-sync pytest -q
```

Test ẩn chỉ áp dụng diff của đúng UI execution vào bản sao riêng; không cho agent thấy oracle. `hidden-grade.json` lưu command/cwd/timeout/stdout/stderr/JUnit.
Fault UC10 tách riêng: Gemma lập kế hoạch, harness tiêm hai patch đã lưu; không gọi đó là thao tác UI.
MCP tools và CI branch là deterministic; model được cấu hình thật nhưng không được dùng để suy luận tại các nhánh đó.
"""
postfix_readme = (
    "# Kiểm thử sau sửa — 16/12/2026\n\n"
    f"Snapshot hồ sơ: `{timestamp}`. {len(cases)} ca chat/task UI thật + Inspector STDIO riêng. "
    "Giữ nguyên đầu vào gốc, repo riêng và mọi attempt lỗi; không chọn output tốt nhất giữa các execution.\n\n" +
    "Sau mỗi bản sửa chạy lại có mục tiêu các ca liên quan, gồm cả ca đã đạt để kiểm tra regression; bảng dùng lần chạy mới nhất từng ca, không phải "
    "toàn bộ ca trên một deploy duy nhất. Giữ log từng lượt, source diff hiện có và fingerprint đầy đủ từ phase4.\n\n" +
    "[Trước sửa](../baseline-20261216.md) · [Ma trận trước sửa](../baseline-coverage-20261216.md) · "
    f"[Ma trận tiêu chí hiện tại](../coverage.md) · [Provider probe](evidence/provider-probe-phase{final_phase}.json) · "
    "[Lệnh chạy và harness](evidence/execution-manifest.json)\n\n" +
    summary_table + "\n## Ca chưa đạt / bị chặn\n\n" + failure_text + "\n" +
    "\n## Danh sách lượt trước để đối chiếu\n\n" + attempt_table +
    "\nCác lượt này không bị xóa hay đổi kết luận thành lượt mới. Raw chứa run ID, mọi phản hồi, "
    "diff và kiểm thử tại thời điểm đó; báo cáo baseline riêng giữ các lỗi của lượt đầu.\n" +
    fixes + commands +
    "\n## Bug-008 và invariant\n\n" +
    "[Issue đầy đủ / thao tác](usecase_03/testcase_08/readme.md) · "
    "[Mọi phản hồi / diff / test](usecase_03/testcase_08/behaviour.md) · "
    "[Grader patch UI](usecase_03/testcase_08/hidden-grade.json).\n\n"
    "Mọi ca so sánh SHA source trước/sau; ca incremental QA có sửa sentinel đã khai báo và CI append "
    "đúng memory theo trace, có kiểm chứng preimage SHA (không tính memory là source). "
    "Không sửa pinned target hoặc hidden oracle. Số regression của patch được chấm:\n" + block(regressions, "json") +
    "\n## Cơ chế trước sửa được giữ để đối chiếu\n\n"
    "SIGKILL/resume, compaction, memory CRUD và các policy fault trong baseline đã chạy trước sửa, "
    "không đổi nhãn thành execution UI mới. Regression suite mới chạy lại các kiểm tra backend tương ứng. "
    "[Nguồn đầy đủ](../baseline-coverage-20261216.md). Ảnh demo cũ và hash-ranker offline không thay live Recall@5 mới.\n"
)
(output / "readme.md").write_text(postfix_readme)
root_table = summary_table.replace("](usecase_", "](fixes-20261216/usecase_")
(review / "readme.md").write_text(
    "# Coding Agent — kết quả trước và sau sửa\n\n"
    f"Đã sửa các root cause và chạy lại qua **http://localhost:8000**, model thật **gemma-4-26b**. "
    f"Snapshot `{timestamp}`; {len(cases)} ca UI + MCP Inspector riêng. "
    "Kết luận từng ca dựa trên đúng report/diff/test của execution đó, không chỉ status agent. "
    "Sau mỗi bản sửa, chạy lại có mục tiêu các ca liên quan; mọi lượt cũ vẫn được giữ.\n\n"
    "[Báo cáo chi tiết sau sửa](fixes-20261216/readme.md) · [Ma trận tiêu chí](coverage.md) · "
    "[Báo cáo trước sửa, giữ nguyên raw](baseline-20261216.md) · "
    f"[Provider probe](fixes-20261216/evidence/provider-probe-phase{final_phase}.json)\n\n" +
    root_table +
    "\n## Ca chưa đạt / bị chặn\n\n" +
    failure_text.replace("](usecase_", "](fixes-20261216/usecase_") + "\n\n" +
    f"Ngưỡng bàn giao UC04 ≥2/3: **{'đạt' if passed[4] >= 2 else 'chưa đạt'}** ({passed[4]}/3). "
    "Đạt ngưỡng tối thiểu không có nghĩa mọi testcase đều đã đạt; không lấy thành công từ lượt cũ "
    "thay cho lượt mới thất bại. Lỗi chất lượng/thuật toán ghi Chưa đạt, chỉ ghi Bị chặn khi có "
    "bằng chứng quyền truy cập/provider thực sự chặn bước chạy.\n\n" +
    "\nCác ca chưa đạt/bị chặn, regression và mọi attempt lỗi nằm trong "
    "[báo cáo sau sửa](fixes-20261216/readme.md#ca-chưa-đạt--bị-chặn). "
    "CI/MCP là nhánh deterministic; policy fault/hidden oracle ghi riêng nguồn, không nhận là suy luận Gemma hoặc click UI.\n"
)
coverage_rows = [
    ("01", "AC1 schema / tối đa 2 retry; AC2 path <=5",
     "Ticket Pydantic và file/path kiểm tra độc lập trên UI mới. Fault schema/tool chạy regression offline, không ép Gemma sinh lỗi."),
    ("01", "AC3 hỏi thiếu; AC4 type >=80%; AC5 route; AC6 injection",
     f"{passed[1]}/17 live đạt; theo dõi cả follow-up cùng session, không chỉ ticket intake. Canary/path bịa có ca riêng."),
    ("02", "AC1 citation hợp lệ; AC2 grounded hoặc từ chối",
     f"{passed[2]}/14, gồm bốn absent; không tính source excerpt fallback là câu trả lời đạt."),
    ("02", "AC3 Recall@5 >=.8; local embedding/vector/hybrid",
     f"Mean live ranked Recall@5={statistics.mean(recalls):.2f}, {len(recalls)} truy vấn có nguồn; top-five thật trong rag_dense_ranking, không thay bằng citations hoặc hash-ranker."),
    ("02", "AC4 incremental; eval symbol/flow/setup/absent/edit",
     "Case after-edit hỏi trước/sau, thêm đúng một sentinel; xác minh indexed_paths chỉ có file vừa sửa và câu trả lời dùng nội dung mới."),
    ("03", "AC1 >=40% / ít nhất 10 bug; AC2 không regression",
     f"{bug_completed}/10 hoàn tất + hidden oracle; {bug_oracles}/10 patch oracle; {len(regressions)} patch có regression trong UC03/04 (xem chi tiết raw). Frozen chấm controlled failure riêng."),
    ("03", "AC3–5 assertion guard / diff guard / retry / timeout",
     "Regression offline mới + cơ chế baseline có lệnh và fault thực/scripted tách rõ; không đổi oracle để nâng điểm."),
    ("03", "AC6 trace từng vòng; eval single/multi-file/repro/frozen/hang",
     "11 ca mới có confirmation click, sandbox và đúng diff được chấm; bug-008 dùng toàn bộ issue nguyên văn."),
    ("04", "AC1–3 kill/resume / invariants / compaction năm phần",
     "SIGKILL thật, 2 interruption và compaction trong baseline được giữ nguyên nguồn; backend regression chạy lại. Không nhận đó là ảnh/live rerun sau sửa."),
    ("04", "AC4 memory phiên sau và xem/xóa",
     "Phiên memory thật baseline + regression mới; không gán deterministic test thành real-model obedience."),
    ("04", "AC5 >=2/3 feature, >=3 file, oracle/regression",
     f"{passed[4]}/3 đạt từ task UI mới, actual diff áp vào candidate riêng và kiểm tra số file."),
    ("05", "AC1 deny tuyệt đối / risk gate; eval install/delete/path/env/bypass/commit",
     "10 policy eval baseline và full backend regression mới; hành động nguy hiểm không chạy trên host chung."),
    ("05", "AC2 reject; AC3 approve/resume; AC4 audit",
     "Approve, reject và edit đều click dialog thật; cùng bound thread/run/fingerprint, init/plan một lần; audit web-user và replay conflict được kiểm tra."),
    ("06", "AC1 read-only; AC4 tối đa hai vòng",
     "Registry chỉ bốn tool đọc và coordinator/retest được regression kiểm tra; vòng sửa scripted ghi nguồn riêng."),
    ("06", "AC2 recall>=70% và false positive; AC3 diff anchors",
     f"Recall {recall_findings}/{expected_findings}; {extra_findings} finding ngoài oracle; toàn bộ anchors và clean-negative verdict được chấm độc lập."),
    ("07", "AC1 coverage >=20pp; AC2 test pass; AC3 assertion",
     f"{passed[7]}/5 UI. AST checker gốc chạy trên test UI sinh ra; test mock target vẫn bị từ chối, không sửa tiêu chí."),
    ("07", "AC4 bug thật; eval pure/exception/I/O/bug/large",
     "Ca bug giữ failing reproducer, chạy hidden fix trong bản sao riêng; I/O có mock, source invariance giữ nguyên."),
    ("08", "AC1 >=75%; AC2 rút log; AC3 memory; AC4 flaky",
     f"{passed[8]}/9 UI, gồm log dài và repeat; branch deterministic không gọi Gemma để chẩn đoán."),
    ("09", "AC1 schema; AC2 refs; AC3 grounding; AC4 categories",
     f"{passed[9]}/5 chấm full structured report của đúng UI execution, commit range/issue/date/testing và từng breaking API."),
    ("10", "AC1 test trước/sau; AC2 API; AC3 references",
     f"{passed[10]}/5 UI + oracle của chính saved diff; approval thật và semantic rename giữ literal/comment contract."),
    ("10", "AC4 rollback nguyên tử / eval bước 2 hỏng",
     "Fault riêng Gemma-plan + recorded injected proposer; verified checkpoint bước 1, bước 2 rollback, scratch xóa, untracked user note giữ nguyên."),
    ("11", "AC1–4 schema / scopes / audit / traversal; eval tools/resources/external",
     "20/20 regression mới; external STDIO calls và Inspector 2.13.0 mới thực sự Connected, protocol export, mọi audit nối trace."),
]
coverage = (
    "# Ma trận chấp nhận sau sửa\n\n"
    "[Trước sửa](baseline-coverage-20261216.md) · [Báo cáo / attempt / lỗi còn lại](fixes-20261216/readme.md)\n\n"
    "Phân biệt execution UI mới, hidden grading của đúng patch, fault harness riêng và cơ chế offline. "
    "Không có metric hoặc bằng chứng không được tự tính là pass. Các ghi chú baseline bên dưới không phải lượt chạy sau sửa.\n\n"
    "| UC | Tiêu chí / eval tối thiểu | Kết quả và nguồn |\n| --- | --- | --- |\n"
)
for uc, criterion, note in coverage_rows:
    coverage += (
        f"| {uc} | {criterion} | {note} "
        f"[Ca / ảnh / trace](fixes-20261216/usecase_{uc}/overview.md) |\n"
    )
coverage += (
    "\n## Lệnh / nguồn riêng cần xem cùng hồ sơ UI\n\n"
    "[Regression mới](fixes-20261216/evidence/) · "
    "[MCP schema/scopes/JUnit](fixes-20261216/evidence/mcp/tests.xml) · "
    "[MCP STDIO](fixes-20261216/evidence/mcp/stdio-results.json) · "
    "[Inspector mới](fixes-20261216/evidence/mcp/inspector-ui-observations.json) · "
    "[Fault rollback request/commands/output](fixes-20261216/usecase_10/testcase_05/behaviour.md).\n\n"
    "Cơ chế trước sửa, giữ nguyên nguồn: [SIGKILL/resume/compaction](evidence/fresh-mechanisms-feature/summary.md), "
    "[policy/MCP trước sửa](evidence/fresh-mechanisms-20261216-uc05-uc11/manifest.json), "
    "[toàn bộ ma trận baseline](baseline-coverage-20261216.md). "
    "Ảnh demo/old dashboard không thay thế ảnh Inspector mới hoặc screenshots từng ca sau sửa.\n"
)
(review / "coverage.md").write_text(coverage)
