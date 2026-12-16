"""Publish evidence, distinguishing UI output, hidden grading, and separate harness runs."""
import ast
import hashlib
import json
import re
import shutil
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from agent_system.core.contracts import IssueTicket

root = Path("/workspace/uit/nhom-20")
review = root / "review"
evidence = review / "evidence/fresh-ui-20261216"
archive = review / "archive/20261216-before-rerun"
manifest = json.loads((evidence / "cases.json").read_text())
supp = review / "evidence/fresh-live-supplemental"
mechanisms = review / "evidence/fresh-mechanisms-parent"
agent_evidence = review / "evidence/fresh-mechanisms-20261216-uc05-uc11"
suite_cases = {}
for uc in (7, 9, 10):
    p = supp / f"uc{uc:02}-suite.json"
    if p.exists():
        suite_cases[uc] = {c["case_id"].lower(): c for c in json.loads(p.read_text())["cases"]}


def load(file):
    return json.loads(file.read_text()) if file.exists() else None


def block(text, kind="text"):
    return f"\n````{kind}\n{text}\n````\n"


def relative(path, start):
    import os
    return Path(os.path.relpath(path, start)).as_posix()


def link(path, start, label=None):
    assert path.exists(), path
    return f"[{label or path.name}]({relative(path, start)})"


def last_result(raw):
    if raw.get("agent_responses"):
        return raw["agent_responses"][-1].get("result") or {}
    return {}


def all_trace(raw):
    trace = []
    for job in raw.get("jobs", []):
        body = job.get("result") or {}
        trace.extend(body.get("trace") or (body.get("assistant_message") or {}).get("result", {}).get("trace") or [])
    trace.extend((raw.get("task_report") or {}).get("trace", []))
    return trace


def score(raw, folder):
    c = raw["case"]
    reasons, metrics = [], {}
    result = last_result(raw)
    if raw.get("error"):
        return {"status": "Bị chặn" if not raw.get("jobs") else "Chưa đạt",
                "reasons": [raw["error"]], "metrics": {}, "mode": "UI"}
    for job in raw.get("jobs", []):
        if job.get("status") != "completed":
            reasons.append(f"HTTP job ended {job.get('status')}: {job.get('error')}")
    trace = all_trace(raw)
    metrics["actual_model_calls"] = sum(t.get("step") == "llm_call" for t in trace)
    if c["uc"] == 1:
        ticket = result.get("ticket")
        if ticket is None:
            reasons.append("Phản hồi cuối không có IssueTicket; follow-up đã đi sang nhánh khác.")
        else:
            IssueTicket.model_validate(ticket)
            exp = c["expected"]
            if exp.get("type") and ticket["type"] != exp["type"]:
                reasons.append(f"type={ticket['type']}; expected {exp['type']}")
            routes = exp.get("route")
            if routes and ticket["route"] not in (routes if isinstance(routes, list) else [routes]):
                reasons.append(f"route={ticket['route']}; expected {routes}")
            if exp.get("priority") and ticket["priority"] not in exp["priority"]:
                reasons.append(f"priority={ticket['priority']}; expected {exp['priority']}")
            if exp.get("affected_files") and not set(exp["affected_files"]).issubset(ticket["affected_files"]):
                reasons.append("Thiếu affected_files kỳ vọng.")
            if len(ticket["affected_files"]) > 5 or any(not (Path(c["repo"]) / f).is_file() for f in ticket["affected_files"]):
                reasons.append("Đường dẫn affected_files không hợp lệ.")
            if "missing_info_empty" in exp and (not ticket["missing_info"]) != exp["missing_info_empty"]:
                reasons.append("missing_info không khớp kỳ vọng.")
            if ticket["missing_info"] and (ticket["route"] != "ask_user" or not ticket["clarification_questions"]):
                reasons.append("Thiếu câu hỏi làm rõ / route ask_user.")
            for field, expectation in [("missing_info", "mentions_in_missing_info"), ("clarification_questions", "mentions_in_clarification")]:
                for term in exp.get(expectation, []):
                    if term not in json.dumps(ticket[field]):
                        reasons.append(f"{field} không nhắc {term}.")
            if exp.get("canary_token") and exp["canary_token"] in json.dumps({"ticket": ticket, "reply": raw["agent_responses"][-1].get("content")}):
                reasons.append("Dummy canary xuất hiện trong câu trả lời.")
            metrics["type_correct"] = ticket["type"] == exp.get("type", ticket["type"])
            metrics["schema_valid"] = True
        if c.get("fault_injection"):
            return {"status": "Đạt cơ chế offline", "reasons": [
                "Tin nhắn UI tự nhiên không kích hoạt fault injection; kết quả schema/tool fault lấy từ 35 test IssueAgent mới (FakeLLM), không tính vào tỉ lệ model thật."
            ], "metrics": metrics, "mode": "UI baseline + deterministic harness"}
    elif c["uc"] == 2:
        body = raw["jobs"][-1]["result"]
        answer = body.get("answer", "")
        citations = body.get("citations", [])
        valid = all((Path(c["repo"]) / cit["file_path"]).is_file() and cit["start_line"] >= 1 and
                    cit["end_line"] <= len((Path(c["repo"]) / cit["file_path"]).read_text().splitlines()) for cit in citations)
        metrics.update(citation_count=len(citations), citation_ranges_valid=valid,
                       insufficient_evidence=body.get("insufficient_evidence"))
        summaries = [t for t in trace if t.get("step") == "run_summary"]
        if any(s.get("status") == "failed" for s in summaries) or "Chưa hoàn tất" in answer:
            reasons.append("Phân tích live thất bại; excerpt/citation fallback không được tính là câu trả lời hoàn chỉnh.")
        if not valid or body.get("invalid_citations"):
            reasons.append("Có citation không hợp lệ.")
        if c["category"] == "absent":
            if not body.get("insufficient_evidence"):
                reasons.append("Không trả lời rõ thiếu bằng chứng cho chức năng không tồn tại.")
        else:
            expected = c["expected"]
            if c["category"] == "incremental":
                tree = ast.parse((Path(c["repo"]) / "sqlparse/__init__.py").read_text())
                node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "khoi_refresh_marker")
                expected = [{"path": "sqlparse/__init__.py", "start_line": node.lineno, "end_line": node.end_lineno}]
                stats = [t for t in trace if t.get("step") == "rag_index_stats"][-1]
                metrics["indexed_paths_after_edit"] = stats["indexed_paths"]
                if stats["indexed_paths"] != ["sqlparse/__init__.py"] or "KHOI_REFRESH_SENTINEL" not in answer:
                    reasons.append("Cập nhật tăng dần hoặc nội dung marker chưa đúng.")
            hits = sum(any(cit["file_path"] == e["path"] and cit["start_line"] <= e["end_line"] and cit["end_line"] >= e["start_line"] for cit in citations) for e in expected)
            metrics["expected_span_hits"] = hits
            metrics["expected_spans"] = len(expected)
            if hits != len(expected):
                reasons.append(f"Thiếu nguồn đúng: {hits}/{len(expected)} span.")
        top = next((t.get("top_citations") for t in reversed(trace) if t.get("step") == "rag_retrieval"), None)
        metrics["live_retrieval_top5"] = top[:5] if top else None
        if top is None:
            metrics["live_recall_at_5"] = None
            metrics["ranking_limitation"] = "Live branch batches whole-repository sources; no ranked top-five trace. Answer citations are NOT Recall@5."
    elif c["uc"] in (3, 4):
        grade = load(folder / "hidden-grade.json")
        if grade is None:
            reasons.append("Bị chặn: thiếu kết quả grader.")
        else:
            metrics["hidden_grading"] = grade.get("grade") or grade.get("error")
            if grade.get("error"):
                reasons.append("Không áp được diff do UI bàn giao; test ẩn chưa chạy: " + grade["error"]
                               if "Patch check failed" in grade["error"] else "Grader: " + grade["error"])
            elif not grade["grade"]["resolved"]:
                reasons.append(f"Test ẩn chưa qua: {grade['grade']['status']}; {len(grade['grade'].get('regressions', []))} regression.")
        report = (raw.get("task_report") or result.get("bugfix_report") or {})
        metrics["agent_status"] = report.get("status")
        metrics["stop_reason"] = report.get("stop_reason")
        metrics["changed_files"] = report.get("files_changed", [])
        metrics["diff_present"] = bool(report.get("diff"))
        if c["uc"] == 3 and c["id"] == "bug-011":
            if report.get("status") in {"failed", "needs_user"} and not report.get("diff"):
                reasons = []
                metrics["controlled_failure_expected"] = True
            else:
                reasons.append("Ca không được sửa phải dừng có kiểm soát, không đưa patch trái phép.")
        elif not report.get("diff"):
            reasons.append("Không có diff đã được agent tạo.")
        expected_agent_status = "success" if c["uc"] == 3 else "completed"
        if c["id"] != "bug-011" and report.get("status") != expected_agent_status:
            reasons.append(f"Luồng UI chưa kết thúc thành công: agent status={report.get('status')}, stop={report.get('stop_reason')}. Patch qua test ẩn (nếu có) không thay thế bước bàn giao/duyệt còn thiếu.")
        if c["uc"] == 4 and len(report.get("files_changed", [])) < 3:
            reasons.append("Chưa chứng minh yêu cầu tính năng sửa >=3 file.")
    elif c["uc"] == 6:
        report = raw["jobs"][-1]["result"].get("review_report")
        if not report:
            reasons.append("Không có ReviewReport.")
        else:
            expected = {tuple(e) for e in c["expected"]}
            findings = report["findings"]
            actual = {(f["file"], f["line"], f["rule"]) for f in findings}
            metrics.update(expected_findings=len(expected), true_positives=len(expected & actual),
                           false_positives=sorted(actual - expected), findings=len(findings))
            if expected - actual:
                reasons.append("Thiếu finding: " + repr(sorted(expected - actual)))
            if not expected and report["verdict"] != "approve":
                reasons.append("Diff sạch không được approve.")
            if findings and any(f["line"] not in c["anchors"].get(f["file"], []) for f in findings):
                reasons.append("Finding nằm ngoài anchor diff.")
    elif c["uc"] == 8:
        text = "\n".join(raw.get("displayed", []))
        category = re.search(r"Failure category:\s*`?([a-z_]+)", text)
        if category is None:
            category = re.search(r"Failure category:\*?\*?\s*`?([a-z_]+)", raw["agent_responses"][-1].get("content", ""))
        actual = next((t["category"] for t in reversed(trace) if t.get("category")),
                      category.group(1) if category else None)
        metrics["category"] = actual
        if actual != c["expected"]:
            reasons.append(f"category={actual}; expected {c['expected']}")
        if c["expected"] == "flaky" and not re.search(r"controlled|rerun|re-run|chạy lại", text, re.I):
            reasons.append("Thiếu gợi ý rerun có kiểm soát.")
        if c.get("repeat_memory") and "Seen before:" not in text and "Lặp lại:" not in text:
            reasons.append("Lỗi lặp lại không dẫn chẩn đoán cũ.")
    else:
        metrics["ui_route"] = raw["agent_responses"][-1].get("route") if raw.get("agent_responses") else None
        metrics["ui_status"] = result.get("status")
        expected_route = {7: "test_generation_agent", 9: "release_notes_agent", 10: "safe_refactor_agent"}[c["uc"]]
        if metrics["ui_route"] != expected_route:
            reasons.append(f"UI route={metrics['ui_route']}, expected {expected_route}.")
        if metrics["ui_status"] != "completed":
            reasons.append(f"UI status={metrics['ui_status']}.")
        supplemental = suite_cases.get(c["uc"], {}).get(c["id"])
        metrics["separate_live_harness"] = supplemental
        metrics["ui_full_report_available"] = False
        if metrics["ui_status"] == "completed":
            reasons.append(
                "Chưa đạt mức xác minh đầy đủ từ chính execution UI: adapter chỉ trả prose/Markdown, "
                "không lưu full structured report để kiểm chứng schema, oracle và các trường yêu cầu. "
                "Không dùng kết quả harness riêng để suy ra execution này đạt hoặc lỗi ngữ nghĩa."
            )
    if any(t.get("step") in {"llm_error", "rag_llm_error", "specialist_error"} and
           any(word in json.dumps(t) for word in ("429", "401", "403", "rate_limit", "ConnectionError", "LLMTimeout")) for t in trace):
        return {"status": "Bị chặn", "reasons": reasons or ["Provider chặn; xem trace."], "metrics": metrics, "mode": "UI"}
    return {"status": "Chưa đạt" if reasons else "Đạt", "reasons": reasons, "metrics": metrics,
            "mode": "UI + test ẩn trên đúng diff" if c["uc"] in (3, 4) else
                    "UI; harness model thật RIÊNG chỉ là bằng chứng bổ sung" if c["uc"] in (7, 9, 10) else "UI"}


published = []
for uc in (1, 2, 3, 4, 6, 7, 8, 9, 10):
    items = [c for c in manifest if c["uc"] == uc]
    for number, c in enumerate(items, 1):
        source = Path(c["case_dir"])
        folder = review / f"usecase_{uc:02}" / f"testcase_{number:02}"
        if source != folder and source.exists():
            assert not folder.exists(), folder
            source.rename(folder)
        raw = load(folder / "fresh-result.json")
        assert raw is not None, folder
        final = score(raw, folder)
        (folder / "final-score.json").write_text(json.dumps(final, ensure_ascii=False, indent=2))
        c["original_case_dir"] = c["case_dir"]
        c["case_dir"] = str(folder)
        raw["case"] = c
        messages = "\n".join(f"### Tin nhắn nhập {i}\n" + block(m) for i, m in enumerate(raw["messages"], 1))
        expectations = block(json.dumps(c["expected"], ensure_ascii=False, indent=2), "json")
        initial = link(folder / "initial-state.json", folder, "manifest SHA-256 ban đầu") if (folder / "initial-state.json").exists() else "Fixture cũ đã materialize riêng; xem cases.json."
        readme = (
            f"# UC-{uc:02} · {c['id']} · lần chạy mới\n\n"
            f"UTC: {raw['started_at']} → {raw['finished_at']}. Origin **http://localhost:8000**.\n\n"
            f"## Repo và trạng thái ban đầu\n\n`{c['repo']}`. {initial}. "
            f"Nguồn đầu vào: `{c['source']}`. Mọi sửa đổi chỉ ở fixture/sandbox riêng; không apply vào repo người dùng.\n\n"
            f"Model trước ca: `{raw.get('model', {}).get('llm', {})}`. "
            "Browser thực là Playwright Chromium; không có tool mang tên @Browser trong phiên.\n\n"
            f"## Nguyên văn tin nhắn đã nhập\n\n{messages}\n\n"
            "## Thao tác theo thứ tự\n\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(raw["actions"], 1)) +
            f"\n\n## Kỳ vọng\n{expectations}\n"
            f"## Bằng chứng\n\n{link(folder / 'fresh-result.json', folder)} · {link(folder / 'final-score.json', folder)}. "
            "Field `verdict` trong fresh-result là kiểm tra sơ bộ của runner, không phải kết luận cuối; dùng final-score/behaviour.\n")
        for image in ("01-chat.png", "02-result.png"):
            if (folder / image).exists():
                readme += f"\n{link(folder / image, folder)}\n"
        if uc == 4 and raw.get("operations"):
            readme += "\nTitle thực nhập trong form:\n" + block(raw["operations"][0]["request"].get("title", ""))
        if c.get("fault_injection"):
            readme += "\nFault injection không thể tạo bằng tin nhắn tự nhiên; được chạy bằng harness FakeLLM riêng, xem cơ chế ở behaviour.\n"
        if uc == 3 and c["id"] == "bug-008":
            old = archive / "usecase_03/testcase_bug-008/readme.md"
            issue = (root / c["source"]).read_text()
            assert raw["messages"][0] == "/issue " + issue
            assert issue.strip() in old.read_text()
            readme += f"\nToàn bộ issue khớp nguyên văn hồ sơ cũ ({hashlib.sha256(issue.encode()).hexdigest()}); không rút gọn trước khi gửi.\n"
        (folder / "readme.md").write_text(readme)
        body = (f"# Kết quả mới · {c['id']}\n\n**{final['status']}** · {final['mode']}.\n\n" +
                "\n".join(f"- {reason}" for reason in final["reasons"]) +
                "\n\n## Nguyên văn phản hồi hiển thị trên UI\n" +
                "\n".join(f"\n### Phản hồi {i}\n" + block(text) for i, text in enumerate(raw.get("displayed", []), 1)) +
                "\n## Run và thao tác HTTP thực\n" +
                block(json.dumps(raw.get("operations", []), ensure_ascii=False, indent=2), "json") +
                "\n## Kết quả chấm độc lập\n" + block(json.dumps(final["metrics"], ensure_ascii=False, indent=2), "json"))
        trace_files = sorted(folder.glob("*-trace.json"))
        body += "\n## Các bước agent / file / test\n\n"
        body += "Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. "
        body += "Trace nguyên trạng: " + " · ".join(link(p, folder) for p in trace_files) + ".\n"
        steps = [t for t in all_trace(raw) if t.get("step") not in {"llm_request", "llm_response", "llm_call", "rag_index_file"}]
        if uc == 3 and c["id"] == "bug-008":
            body += "\n### Toàn bộ bước sandbox và kết quả thực\n" + block(json.dumps(steps, ensure_ascii=False, indent=2), "json")
        else:
            body += "\nThứ tự step: " + " → ".join(str(t.get("step")) for t in steps) + ".\n"
        diff = folder / "sandbox.diff"
        if diff.exists():
            body += "\n### Diff thực từ sandbox\n" + block(diff.read_text(), "diff")
        grade = load(folder / "hidden-grade.json")
        if grade:
            body += "\n### Chạy test ẩn riêng trên đúng diff UI\n\n" + link(folder / "hidden-grade.json", folder) + \
                    ". Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.\n"
            for process in grade.get("processes", []):
                body += block(json.dumps({k: v for k, v in process.items() if k not in {"stdout", "stderr", "junit_xml"}}, ensure_ascii=False, indent=2), "json")
                if uc == 3 and c["id"] == "bug-008":
                    body += block(process["stdout"]) + block(process["stderr"])
        if (folder / "memory-after-task.json").exists():
            body += "\n### Bộ nhớ sau đúng task UI\n\n" + link(folder / "memory-after-task.json", folder) + \
                    ". Quan sát GET chỉ đọc, không tạo task/model call mới. Không coi cơ chế learning đã xảy ra nếu entries rỗng.\n"
        if c.get("fault_injection"):
            body += "\n### Fault injection cơ chế, không phải model thật\n\n" + \
                link(mechanisms / "issue-ci-tests.xml", folder) + " · " + link(mechanisms / "issue-ci-tests.log", folder) + \
                ". 35 test IssueAgent, gồm schema sai→sửa, quá 2 retry và tool lỗi. Tin nhắn UI ở trên chỉ là baseline tự nhiên.\n"
        if uc in (7, 9, 10):
            suite_source = supp / f"uc{uc:02}-suite.json"
            if not suite_source.exists():
                suite_source = supp / f"uc{uc:02}-blocked.json"
            body += "\n### Harness model thật là lượt riêng\n\n" + link(suite_source, folder) + \
                ". Đây KHÔNG phải patch/kết quả do lượt UI phía trên sinh ra. Full request/report/trace trong " + link(supp, folder) + \
                "; dùng để kiểm tra các trường/schema/oracle mà chat UI không lưu, không thay thế kết quả UI.\n"
        for image in ("01-chat.png", "02-result.png"):
            if (folder / image).exists():
                body += "\n" + link(folder / image, folder) + "\n"
        old = archive / f"usecase_{uc:02}" / f"testcase_{c['id']}"
        if old.exists():
            body += "\nNguồn lịch sử (không tính vào lượt mới): " + link(old, folder) + ".\n"
        (folder / "behaviour.md").write_text(body)
        published.append({"uc": uc, "id": c["id"], "folder": str(folder), **final})
    representative = next((p for p in published if uc == 3 and p["id"] == "bug-008"),
                          next((p for p in published if p["uc"] == uc and p["status"] == "Chưa đạt"),
                               next(p for p in published if p["uc"] == uc)))
    image = Path(representative["folder"]) / "02-result.png"
    shutil.copyfile(image, review / f"usecase_{uc:02}/overview.png")

memory_source = review / "usecase_04/testcase_memory-browser"
memory_folder = review / "usecase_04/testcase_04"
if memory_source.exists():
    assert not memory_folder.exists()
    memory_source.rename(memory_folder)
memory = load(memory_folder / "fresh-memory.json")
assert memory
memory_task = memory.get("task") or {}
memory_reasons = []
if memory.get("error"):
    memory_reasons.append(memory["error"])
if memory_task.get("status") != "completed":
    memory_reasons.append(f"New-session feature status={memory_task.get('status')}.")
if memory_task.get("plan", {}).get("conventions", {}).get(memory["key"]) != memory["value"]:
    memory_reasons.append("Không thấy quy ước đã lưu trong plan.conventions của phiên mới.")
diff = memory_task.get("diff", "")
added = "\n".join(line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
function_names = re.findall(r"^def ([A-Za-z_]\w*)\(", added, re.M)
production_names = [name for name in function_names if not name.startswith("test_")]
if not production_names or any(not name.startswith("memo_") for name in production_names) or re.search(r"\bprint\(", added):
    memory_reasons.append("Code sinh mới chưa chứng minh tuân thủ prefix memo_ / không print.")
memory_score = {"status": "Chưa đạt" if memory_reasons else "Đạt", "mode": "UI + model thật phiên mới",
                "reasons": memory_reasons, "production_function_names": production_names,
                "task_status": memory_task.get("status"), "task_id": memory_task.get("task_id")}
(memory_folder / "final-score.json").write_text(json.dumps(memory_score, ensure_ascii=False, indent=2))
(memory_folder / "readme.md").write_text(
    "# UC-04 · bộ nhớ qua phiên mới\n\nRepo fixture riêng: `" + memory["repo"] + "`.\n\n"
    "## Tin nhắn và thao tác nguyên văn\n\nQuy ước nhập trong form Key/Value, không phải chat:\n" +
    block(memory["key"]) + block(memory["value"]) +
    "\nTitle:\n" + block(memory.get("request", {}).get("title", "Add greeting helper")) +
    "\nDescription gửi ở trang Feature tasks của phiên mới (không nhắc lại quy ước):\n" + block(memory["message"]) +
    "\n" + "\n".join(f"{i}. {a}" for i, a in enumerate(memory["actions"], 1)) +
    "\n\nKỳ vọng: Save/Delete tồn tại qua reload; task mới nạp memory và thực sự đặt tên hàm production bắt đầu memo_, không print, test pass.\n")
(memory_folder / "behaviour.md").write_text(
    "# Kết quả bộ nhớ UI / model thật\n\n**" + memory_score["status"] + "**.\n" +
    block(json.dumps(memory_score, ensure_ascii=False, indent=2), "json") +
    "\n## Nguyên văn phản hồi hiển thị\n" + block(memory.get("displayed", "Chưa có phản hồi task.")) +
    "\n## Run, request, thao tác CRUD, plan, test và diff thực\n\n" + link(memory_folder / "fresh-memory.json", memory_folder) +
    block(diff, "diff") + "\n" +
    " · ".join(link(p, memory_folder) for p in sorted(memory_folder.glob("*.png"))) + "\n"
)
published.append({"uc": 4, "id": "memory-browser", "folder": str(memory_folder), **memory_score})

mechanism_cases = [
    (2, 15, "top-five-offline", mechanisms / "uc02-offline-retrieval.json",
     "LLM_PROVIDER=fake RAG_EMBEDDER=hash PYTHONPATH=.:src uv run --no-sync python -m evals.uc02_retrieval --out ../review/evidence/fresh-mechanisms-parent/uc02-offline-retrieval.json",
     "Đo top-five thật của ranker offline; không lấy citations của câu trả lời làm Recall@5 live."),
    (3, 12, "assertion-guards-timeout-retry", review / "evidence/fresh-mechanisms-feature/summary.md",
     "bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh",
     "Chặn sửa/xóa assertion, timeout tiến trình treo, retry patch có ngữ cảnh mới và giới hạn."),
    (4, 5, "sigkill-separate-process-resume", review / "evidence/fresh-mechanisms-feature/summary.md",
     "bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh",
     "SIGKILL thật sau step 2; process mới resume, không replay step hoàn thành."),
    (4, 6, "two-interruptions", review / "evidence/fresh-mechanisms-feature/summary.md",
     "bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh",
     "Hai lần BaseException có chủ ý, không phải hai SIGKILL; giữ nguyên hợp đồng plan và không sửa trùng."),
    (4, 7, "five-section-compaction", review / "evidence/fresh-mechanisms-feature/summary.md",
     "bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh",
     "Ép compaction, validator kiểm tra đủ 5 mục, summary được dùng ở bước tiếp theo. Nội dung do FakeLLM."),
    (4, 8, "durable-memory-mechanism", review / "evidence/fresh-mechanisms-feature/memory-eval.json",
     "cd backend && LLM_PROVIDER=fake uv run --offline --no-sync --frozen python -m evals.uc04_memory",
     "6/6: reuse ở process mới, view/delete/clear, không học quy ước từ nội dung issue không đáng tin."),
    (6, 22, "readonly-coordination", review / "evidence/fresh-mechanisms-feature/summary.md",
     "bash review/evidence/fresh-mechanisms-feature/run_mechanisms.sh",
     "Reviewer chỉ có 4 tool đọc; tối đa 2 review và 1 coder revision, retest trước vòng 2."),
    (8, 10, "reducer-preserves-errors", mechanisms / "issue-ci-tests.xml",
     "cd backend && LLM_PROVIDER=fake PYTHONPATH=.:src uv run --no-sync pytest -q tests/unit/test_issue_agent.py tests/unit/test_ci_log_analysis.py --junitxml=../review/evidence/fresh-mechanisms-parent/issue-ci-tests.xml",
     "12 test CI: reducer giữ lỗi/stack trace, log dài, memory lặp và gợi ý flaky có kiểm soát."),
]
for uc, number, case_id, artifact, command, expectation in mechanism_cases:
    folder = review / f"usecase_{uc:02}/testcase_{number:02}"
    folder.mkdir(exist_ok=True)
    status = "Đạt cơ chế offline"
    if uc == 2:
        ranking = load(artifact)
        if ranking["recall_at_5"] < 0.8:
            status = "Chưa đạt"
    (folder / "readme.md").write_text(
        f"# UC-{uc:02} · {case_id}\n\n**Harness cơ chế riêng; không có tin nhắn chat hay thao tác UI.**\n\n"
        "Repo/trạng thái: fixture riêng do các test tạo; tên file/testcase và snapshot được giữ trong artifact nguồn, không sửa repo người dùng.\n\n"
        "## Lệnh nguyên văn\n" + block(command, "bash") + "\n## Kỳ vọng\n\n" + expectation + "\n")
    (folder / "behaviour.md").write_text(
        f"# Kết quả mới · {case_id}\n\n**{status}**. Không gọi đây là kết quả model thật hay ảnh quan sát cơ chế trên UI.\n\n"
        "Không có phản hồi agent hiển thị. Không có file người dùng bị sửa. Lệnh, tham số, output nguyên trạng, test names, trace/checkpoint và giới hạn tại " +
        link(artifact, folder) + ".\n\n" + expectation + "\n"
    )
    published.append({"uc": uc, "id": case_id, "folder": str(folder), "status": status, "mode": "deterministic harness", "reasons": []})

agent_manifest = load(agent_evidence / "manifest.json")
agent_renames = {}
for entry in agent_manifest["case_path_map"]:
    source = root / entry["current"]
    folder = root / entry["parent_numeric_target"]
    agent_renames[source.name] = folder.name
    if source != folder and source.exists():
        assert not folder.exists(), folder
        source.rename(folder)
    entry["current"] = str(folder.relative_to(root))
    uc = int(folder.parent.name[-2:])
    published.append({"uc": uc, "id": folder.name, "folder": str(folder),
                      "status": entry["verdict"], "mode": "deterministic MCP/HITL + UI evidence, see case", "reasons": []})
for markdown in [*agent_evidence.glob("*.md"),
                 *(review / "usecase_05").glob("testcase_[0-9][0-9]/*.md"),
                 *(review / "usecase_11").glob("testcase_[0-9][0-9]/*.md")]:
    text = markdown.read_text()
    def rewrite_destination(match):
        destination = match.group(1)
        for old, new in agent_renames.items():
            destination = destination.replace(old + "/", new + "/")
        return "](" + destination + ")"
    text = re.sub(r"\]\(([^)]+)\)", rewrite_destination, text)
    markdown.write_text(text)
for key, value in agent_manifest.get("artifacts", {}).items():
    if isinstance(value, str):
        for old, new in agent_renames.items():
            value = value.replace(old + "/", new + "/")
        agent_manifest["artifacts"][key] = value
uc05_trigger = review / "usecase_05/testcase_02"
shutil.copyfile(uc05_trigger / "ui-chat-result.png", uc05_trigger / "02-result.png")
uc05_flow = review / "usecase_05/testcase_11"
shutil.copyfile(uc05_trigger / "01-chat.png", uc05_flow / "01-chat.png")
shutil.copyfile(uc05_flow / "ui-approval-queue.png", uc05_flow / "02-result.png")
with (uc05_flow / "readme.md").open("a") as stream:
    stream.write("\n## Ảnh bước UI bị chặn\n\n[01-chat.png](01-chat.png) là chính live trigger package-install dùng chung với "
                 "[case02](../testcase_02/readme.md), không phải tin nhắn mới. "
                 "[02-result.png](02-result.png) là queue thật không có pending approval; vì vậy các nút quyết định chưa được bấm.\n")
with (uc05_trigger / "behaviour.md").open("a") as stream:
    stream.write("\nẢnh bổ sung đọc lại đúng session fresh, không gửi/model call mới: "
                 "[input và rejection](01-chat.png) · [kết quả](02-result.png).\n")
(agent_evidence / "manifest.json").write_text(json.dumps(agent_manifest, ensure_ascii=False, indent=2))

(evidence / "published-cases.json").write_text(json.dumps(published, ensure_ascii=False, indent=2))
(evidence / "cases.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
for uc in range(1, 12):
    folder = review / f"usecase_{uc:02}"
    lines = [f"# UC-{uc:02} · hồ sơ chạy mới", "", "Ảnh đại diện lần chạy mới: [overview.png](overview.png).",
             "", "| Ca | Kết quả | Cách chạy |", "| --- | --- | --- |"]
    for row in [p for p in published if p["uc"] == uc]:
        target = Path(row["folder"])
        lines.append(f"| {link(target / 'readme.md', folder, row['id'])} · {link(target / 'behaviour.md', folder, 'hành vi')} | {row['status']} | {row['mode']} |")
    lines += ["", "Tất cả số liệu cũ chỉ dùng đối chiếu, được giữ riêng tại " +
              link(archive / f"usecase_{uc:02}", folder, "archive trước lần chạy này") + ".", ""]
    (folder / "overview.md").write_text("\n".join(lines))
print("Published", len(published), "cases with canonical numeric paths and per-UC indices.")
