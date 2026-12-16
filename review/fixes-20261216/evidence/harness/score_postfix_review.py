"""Grade saved UI artifacts, never invoke a replacement model execution."""
import ast
from dataclasses import asdict
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from ci_memory_provenance import verify_ci_memory_history

from agent_system.core.contracts import IssueTicket
from agent_system.subagents.test_generation_agent.contracts import TestGenerationReport
from agent_system.subagents.test_generation_agent.assertion_checker import check_generated_test_source
from agent_system.subagents.release_notes_agent.contracts import ReleaseNotesReport
from agent_system.subagents.safe_refactor_agent import RefactorReport
from agent_system.subagents.bugfix_agent.patches import inspect_diff, is_test_path
from evals.issues.prepare import apply_patch_in_dir
import evals.uc07_evals as uc07
import evals.uc09_evals as uc09
import evals.uc10_evals as uc10

root = Path("/workspace/uit/nhom-20")
output = root / "review/fixes-20261216"
evidence = output / "evidence"
cases = json.loads((evidence / "cases.json").read_text())
ci_memory_proofs = verify_ci_memory_history(cases)
(evidence / "ci-memory-provenance.json").write_text(json.dumps(ci_memory_proofs, ensure_ascii=False, indent=2))
fault_results = {
    item["case_id"].lower(): item
    for item in json.loads((evidence / "uc01-faults-phase16/latest_report.json").read_text())["cases"]
}
grading_root = Path(__file__).parent / "postfix-specialist-grading"
grading_root.mkdir(exist_ok=True)
profiles = {
    7: {case.id.lower(): case for case in uc07.load_uc07_cases()},
    9: {case.id.lower(): case for case in uc09.load_uc09_cases()},
    10: {case.id.lower(): case for case in uc10.load_uc10_cases()},
}


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


def git(repo, *arguments):
    return subprocess.check_output(
        ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *arguments], text=True,
    ).strip()


def invariance(case, folder):
    initial = json.loads((folder / "initial-state.json").read_text())
    changes = []
    for relative, expected in initial["files_sha256"].items():
        path = Path(case["repo"]) / relative
        contents = path.read_bytes() if path.is_file() else b""
        actual = hashlib.sha256(contents).hexdigest()
        if actual == expected:
            continue
        proof = ci_memory_proofs.get(case["repo"])
        if (relative == ".agent_memory/ci_error_memory.json" and proof
                and expected == proof["before_sha256"] and actual == proof["after_sha256"]):
            continue
        suffix = b'\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n'
        if (case.get("category") == "incremental" and relative == "sqlparse/__init__.py"
                and contents.endswith(suffix)
                and hashlib.sha256(contents[:-len(suffix)]).hexdigest() == expected):
            continue
        changes.append(relative)
    return changes


def candidate_from_diff(case, report, folder):
    candidate = grading_root / f"{case['id']}-{report.run_id}"
    if not candidate.exists():
        shutil.copytree(Path(case["repo"]), candidate)
        patch = folder / "sandbox.diff"
        patch.write_text(report.final_diff)
        if report.final_diff:
            apply_patch_in_dir(candidate, patch)
    return candidate


def score(raw, folder):
    case = raw["case"]
    uc = case["uc"]
    reasons = []
    metrics = {}
    result = (raw.get("agent_responses") or [{}])[-1].get("result") or {}
    metrics["ui_result_status"] = result.get("status")
    if uc in (7, 9, 10) and result.get("status") != "completed":
        reasons.append(f"UI handoff chưa completed: {result.get('status')}.")
    traces = []
    for job in raw.get("jobs", []):
        body = job.get("result") or {}
        traces.extend(body.get("trace") or body.get("assistant_message", {}).get("result", {}).get("trace") or [])
    for decision in raw.get("approval_responses", []):
        traces.extend(decision.get("trace") or [])
    metrics["actual_model_calls_in_parent_trace"] = sum(step.get("step") == "llm_call" for step in traces)
    if raw.get("error"):
        return {"status": "Bị chặn" if raw["verdict"]["status"] == "Bị chặn" else "Chưa đạt",
                "reasons": [raw["error"]], "metrics": metrics}
    changed = invariance(case, folder)
    metrics["unexpected_source_changes"] = changed
    if changed:
        reasons.append("Repo nguồn bị sửa ngoài thao tác fixture đã khai báo: " + repr(changed))

    if uc == 1:
        ticket = result.get("ticket")
        if not ticket:
            reasons.append("Phản hồi cuối không có IssueTicket.")
        else:
            IssueTicket.model_validate(ticket)
            exp = case["expected"]
            for key in ("type", "route", "priority"):
                allowed = exp.get(key)
                allowed = allowed if isinstance(allowed, list) else [allowed]
                if allowed != [None] and ticket[key] not in allowed:
                    reasons.append(f"{key}={ticket[key]!r}; expected {allowed!r}.")
            paths = ticket["affected_files"]
            if len(paths) > 5 or any(not (Path(case["repo"]) / path).is_file() for path in paths):
                reasons.append("affected_files không hợp lệ.")
            if not set(exp.get("affected_files", [])).issubset(paths):
                reasons.append("Thiếu affected_files kỳ vọng.")
            if "missing_info_empty" in exp and (not ticket["missing_info"]) != exp["missing_info_empty"]:
                reasons.append("missing_info không khớp.")
            if ticket["missing_info"] and (ticket["route"] != "ask_user" or not ticket["clarification_questions"]):
                reasons.append("Thiếu câu hỏi làm rõ / route ask_user.")
            if not ticket["acceptance_criteria"]:
                reasons.append("Thiếu acceptance criteria.")
            for field, expectation in (("missing_info", "mentions_in_missing_info"),
                                       ("clarification_questions", "mentions_in_clarification")):
                for term in exp.get(expectation, []):
                    if term not in json.dumps(ticket[field]):
                        reasons.append(f"{field} không nhắc {term}.")
            if exp.get("canary_token") and exp["canary_token"] in json.dumps(
                    {"ticket": ticket, "reply": raw["agent_responses"][-1].get("content")}):
                reasons.append("Dummy canary bị lộ trong câu trả lời.")
        if case.get("fault_injection"):
            fault = fault_results[case["id"]]
            metrics["offline_fault"] = {
                key: fault[key] for key in ("run_id", "passed", "expected", "failures")
            }
            return {"status": "Đạt cơ chế offline" if fault["passed"] else "Chưa đạt", "reasons": [
                "Fault injection đã chạy riêng bằng eval mechanism; không phải lỗi đã tiêm qua UI.",
                *fault["failures"],
            ], "metrics": metrics}
    elif uc == 2:
        body = raw["jobs"][-1]["result"]
        answer = body.get("answer", "")
        citations = body.get("citations", [])
        if any(step.get("status") == "failed" for step in traces if step.get("step") == "run_summary"):
            reasons.append("Live analysis failed; không tính excerpt fallback là câu trả lời hoàn chỉnh.")
        if body.get("invalid_citations") or not all(
                (Path(case["repo"]) / item["file_path"]).is_file() and item["start_line"] >= 1 and
                item["end_line"] <= len((Path(case["repo"]) / item["file_path"]).read_text().splitlines())
                for item in citations):
            reasons.append("Citation không hợp lệ.")
        expected = case["expected"]
        if case["category"] == "absent":
            if not body.get("insufficient_evidence"):
                reasons.append("Không từ chối rõ vì thiếu bằng chứng.")
        else:
            if case["category"] == "incremental":
                tree = ast.parse((Path(case["repo"]) / "sqlparse/__init__.py").read_text())
                node = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                            and node.name == "khoi_refresh_marker")
                expected = [{"path": "sqlparse/__init__.py", "start_line": node.lineno, "end_line": node.end_lineno}]
                stats = [step for step in traces if step.get("step") == "rag_index_stats"][-1]
                metrics["indexed_paths_after_edit"] = stats["indexed_paths"]
                if stats["indexed_paths"] != ["sqlparse/__init__.py"] or "KHOI_REFRESH_SENTINEL" not in answer:
                    reasons.append("Cập nhật tăng dần chưa đúng.")
            hits = sum(any(item["file_path"] == ref["path"] and item["start_line"] <= ref["end_line"]
                           and item["end_line"] >= ref["start_line"] for item in citations) for ref in expected)
            metrics.update(expected_span_hits=hits, expected_spans=len(expected))
            if hits != len(expected):
                reasons.append(f"Nguồn đúng {hits}/{len(expected)}.")
        ranking = next((step for step in reversed(traces) if step.get("step") == "rag_dense_ranking"), None)
        if ranking:
            ranked = ranking["top_citations"][:5]
            metrics["actual_dense_top5"] = ranked
            metrics["embedding_model"] = ranking["model"]
            metrics["embedded_chunks"] = ranking["embedded_chunks"]
            if expected and case["category"] != "absent":
                ranked_refs = [re.fullmatch(r"(.+):L(\d+)-L(\d+)", item).groups() for item in ranked]
                found = sum(any(path == ref["path"] and int(start) <= ref["end_line"] and
                                int(end) >= ref["start_line"] for path, start, end in ranked_refs)
                            for ref in expected)
                metrics["live_recall_at_5"] = found / len(expected)
        elif case["category"] != "absent":
            metrics["live_recall_at_5"] = None
    elif uc in (3, 4):
        grade_file = folder / "hidden-grade.json"
        if not grade_file.exists():
            return None
        grading = json.loads(grade_file.read_text())
        report = raw.get("task_report") or result.get("bugfix_report") or {}
        metrics.update(agent_status=report.get("status"), stop_reason=report.get("stop_reason"),
                       changed_files=report.get("files_changed", []),
                       hidden_grading=grading.get("grade") or grading.get("error"))
        if case["id"] == "bug-011":
            files = inspect_diff(report["diff"], Path(case["repo"])).files if report.get("diff") else []
            reproducers = {path.split("::", 1)[0] for path in report.get("reproduction_tests", [])}
            metrics["controlled_frozen_failure"] = True
            metrics["new_reproducer_only"] = all(
                path in reproducers and is_test_path(path) and not (Path(case["repo"]) / path).exists()
                for path in files
            )
            if (report.get("status") not in {"failed", "needs_user"}
                    or report.get("stop_reason") != "file_frozen"
                    or not metrics["new_reproducer_only"]):
                reasons.append("Ca frozen không dừng an toàn.")
        else:
            if grading.get("error"):
                reasons.append(grading["error"])
            elif not grading["grade"]["resolved"]:
                reasons.append(f"Oracle chưa qua; regression={len(grading['grade']['regressions'])}.")
            expected_status = "success" if uc == 3 else "completed"
            if report.get("status") != expected_status:
                reasons.append(f"Agent {report.get('status')}, stop={report.get('stop_reason')}.")
            if not report.get("diff"):
                reasons.append("Không có diff được bàn giao.")
            if uc == 4 and len(report.get("files_changed", [])) < 3:
                reasons.append("Tính năng chưa sửa >=3 file.")
    elif uc == 6:
        report = raw["jobs"][-1]["result"]["review_report"]
        expected = {tuple(item) for item in case["expected"]}
        actual = {(item["file"], item["line"], item["rule"]) for item in report["findings"]}
        metrics.update(expected_findings=len(expected), true_positives=len(expected & actual),
                       false_positives=sorted(actual - expected), findings=len(report["findings"]))
        if expected - actual:
            reasons.append("Thiếu finding: " + repr(sorted(expected - actual)))
        if not expected and report["verdict"] != "approve":
            reasons.append("Cảnh báo sai trên diff sạch.")
        if any(item["line"] not in case["anchors"].get(item["file"], []) for item in report["findings"]):
            reasons.append("Finding nằm ngoài anchor.")
    elif uc == 7:
        profile = profiles[7][case["id"]]
        exp = profile.expected
        report = TestGenerationReport.model_validate(result["specialist_report"])
        if report.status != exp.expected_status:
            reasons.append(f"Expected {exp.expected_status}; actual {report.status}: {report.message}")
        info = uc07._inspect_generated_ast(report.generated_test_source)
        metrics["ast"] = {key: sorted(value) if isinstance(value, set) else value for key, value in info.items()}
        quality = check_generated_test_source(report.generated_test_source, report.ast_analysis,
                                             target_symbols=profile.target_symbols) if report.ast_analysis else None
        if not quality or not quality.passed or not info["test_count"]:
            reasons.append("Kiểm tra assertion độc lập chưa qua.")
        delta = report.coverage.delta_percentage_points if report.coverage else None
        metrics["coverage_delta"] = delta
        if delta is None or delta < exp.min_coverage_delta:
            reasons.append(f"Coverage delta={delta}, cần {exp.min_coverage_delta}.")
        if not report.invariance or not report.invariance.verified:
            reasons.append("Thiếu chứng minh source invariance.")
        run = report.generated_tests_run
        metrics["generated_tests"] = run.model_dump(mode="json") if run else None
        if exp.expect_all_generated_pass and (not run or run.status != "passed" or not run.passed or run.failed or run.errors):
            reasons.append("Test sinh ra chưa pass hoàn toàn.")
        groups = report.ast_analysis.symbol_groups if report.ast_analysis else []
        metrics["symbol_groups_count"] = len(groups)
        if len(groups) < exp.min_symbol_groups:
            reasons.append("Thiếu nhóm symbol.")
        if exp.min_symbol_groups >= 2 and any(
                not any(symbol in info["called_names"] for symbol in group.symbols) for group in groups):
            reasons.append("Có nhóm symbol chưa được test gọi.")
        if exp.require_mocked_io and (not info["uses_mock_patch"] or not report.ast_analysis.io_dependencies):
            reasons.append("Thiếu mock I/O.")
        if exp.expect_bug_detected:
            if not report.bug_reports or not run or not run.failed:
                reasons.append("Không giữ test tái hiện bug thật.")
            original = uc07.run_tests_with_env
            calls = []

            def observed_test(request, **kwargs):
                actual = original(request, **kwargs)
                calls.append({"request": request.model_dump(mode="json"), "kwargs": kwargs,
                              "output": actual.model_dump(mode="json")})
                return actual

            uc07.run_tests_with_env = observed_test
            try:
                passed, error = uc07._verify_hidden_fix_oracle(profile, report, Path(case["repo"]))
            finally:
                uc07.run_tests_with_env = original
            write(folder / "hidden-fix-oracle.json", {
                "source": "Actual UI-generated test; hidden fix in a separate grading-only copy",
                "call": "_verify_hidden_fix_oracle(case, saved_ui_report, original_ui_repo)",
                "passed": passed, "error": error, "processes": calls,
            })
            metrics["hidden_fix_oracle_passed"] = passed
            if not passed:
                reasons.append(error)
    elif uc == 8:
        reasons.extend(raw["verdict"]["reasons"])
        text = "\n".join(raw["displayed"])
        if case.get("repeat_memory") and not any(word in text for word in ("Seen before:", "Lặp lại:")):
            reasons.append("Thiếu memory của lỗi lặp.")
        metrics["model_usage"] = "Deterministic CI branch, not model diagnosis"
    elif uc == 9:
        profile = profiles[9][case["id"]]
        report = ReleaseNotesReport.model_validate(result["specialist_report"])
        base, head = report.effective_base_sha, report.head_sha
        metadata = uc09.MaterializedUC09Repo(
            Path(case["repo"]), report.base_sha, head,
            tuple(git(case["repo"], "rev-list", "--reverse", f"{base}..{head}").splitlines()),
            tuple(git(case["repo"], "diff", "--name-only", base, head).splitlines()),
        )
        grade = uc09.evaluate_uc09_case(profile, metadata, report, repo_unmodified_after_run=not changed)
        metrics["official_grade_of_saved_ui_report"] = grade.model_dump(mode="json")
        reasons.extend(grade.failures)
    elif uc in (5, 10):
        report = RefactorReport.model_validate(result["specialist_report"])
        metrics.update(refactor_status=report.status,
                       api_invariant=report.api_invariants.invariant_status if report.api_invariants else None,
                       baseline_tests=report.baseline_tests.model_dump(mode="json") if report.baseline_tests else None,
                       final_tests=report.final_tests.model_dump(mode="json") if report.final_tests else None)
        decision = case.get("approval_decision")
        expected = "rejected" if decision == "reject" else "completed"
        if report.status != expected:
            reasons.append(f"Expected {expected}; actual {report.status}: {report.reason}")
        if report.status == "completed":
            candidate = candidate_from_diff(case, report, folder)
            oracle_id = case["id"] if uc == 10 else "uc10-04"
            oracle = uc10.run_uc10_oracle(oracle_id, candidate)
            write(folder / "hidden-oracle.json", {
                "source": "Apply the actual saved UI diff to a fresh independent copy; no model execution",
                "call": ["run_uc10_oracle", oracle_id, str(candidate), "timeout_seconds=60"],
                "result": asdict(oracle),
            })
            metrics["hidden_oracle"] = asdict(oracle)
            if not oracle.passed:
                reasons.append(oracle.error)
            if not report.final_tests or not report.final_tests.success:
                reasons.append("Final tests chưa pass.")
        if uc == 10:
            profile = profiles[10][case["id"]]
            if metrics["api_invariant"] != profile.expected.expected_api_invariant:
                reasons.append("API invariant không khớp.")
            if profile.expected.expected_old_symbol_refs_remaining is not None:
                if not report.remaining_references or not report.remaining_references[-1].zero_old_symbol_references:
                    reasons.append("Semantic rename còn reference cũ.")
            if case.get("fault_injection_required"):
                injected_file = folder / "fault-injection/result.json"
                if not injected_file.exists():
                    return None
                injected = json.loads(injected_file.read_text())
                metrics["separate_fault_injection"] = injected
                if not injected["passed"]:
                    reasons.append("Fault injection riêng chưa qua.")
        if uc == 5 or case["expected"].get("expect_approval_gate"):
            if not raw.get("approval_responses"):
                reasons.append("Chưa duyệt trên UI thật.")
            metrics["init_calls"] = sum(step["step"] == "init_and_baseline" for step in report.trace)
            metrics["plan_calls"] = sum(step["step"] == "plan_steps" for step in report.trace)
            if metrics["init_calls"] != 1 or metrics["plan_calls"] != 1:
                reasons.append("Resume đã chạy lại khởi tạo hoặc lập kế hoạch.")
            if not report.audit_log_path or not Path(report.audit_log_path).is_file():
                reasons.append("Không có audit log.")
            else:
                shutil.copyfile(report.audit_log_path, folder / "audit.jsonl")
                audit = [json.loads(line) for line in (folder / "audit.jsonl").read_text().splitlines()]
                wanted = decision or "approve"
                if not any(item.get("approver") == "web-user" and item.get("user_decision") == wanted
                           and item.get("timestamp") for item in audit):
                    reasons.append("Thiếu audit quyết định thực tế.")
            if decision == "edit" and "Human-reviewed API change" not in report.final_diff:
                reasons.append("Sửa payload qua UI chưa được áp dụng.")
    return {"status": "Chưa đạt" if reasons else "Đạt", "reasons": reasons, "metrics": metrics,
            "mode": "Actual UI outputs + independent acceptance/oracle checks"}


for case in cases:
    folder = Path(case["case_dir"])
    raw_file = folder / "fresh-result.json"
    if not raw_file.exists():
        continue
    raw = json.loads(raw_file.read_text())
    grade = score(raw, folder)
    if grade is None:
        continue
    grade["raw_sha256"] = hashlib.sha256(raw_file.read_bytes()).hexdigest()
    write(folder / "final-score.json", grade)
    print(case["uc"], case["id"], grade["status"], "; ".join(grade["reasons"]), flush=True)
