"""Independently grade only patches produced by the current UI review."""
import json
import os
import time
from pathlib import Path

from evals.issues.prepare import copy_clean_target_tree, apply_patch_in_dir
from evals.issues.grade import grade_workspace
import evals.issues.grade as grading
from scripts.fetch_target import get_default_target_dir

root = Path("/workspace/uit/nhom-20")
evidence = Path(os.environ.get("REVIEW_EVIDENCE", str(root / "review/evidence/fresh-ui-20261216")))
manifest = json.loads((evidence / "cases.json").read_text())
cases = [c for c in manifest if c["uc"] in (3, 4)]
destination_root = Path(os.environ.get("REVIEW_GRADING_ROOT", str(Path(__file__).parent / "fresh-review-grading")))
destination_root.mkdir(exist_ok=True)
target = get_default_target_dir()
deadline = time.monotonic() + 4 * 3600
done = set()
original_run = grading.run_process_with_timeout
processes = []


def recorded_process(cmd, *, cwd, env, timeout):
    result = original_run(cmd, cwd=cwd, env=env, timeout=timeout)
    record = {"command": cmd, "cwd": str(cwd), "timeout": timeout,
              "environment": {k: env[k] for k in ("PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE") if k in env},
              "exit_code": result[0], "stdout": result[1], "stderr": result[2],
              "timed_out": result[3], "elapsed": result[4]}
    for argument in cmd:
        if argument.startswith("--junitxml="):
            xml = Path(argument.partition("=")[2])
            if xml.exists():
                record["junit_xml"] = xml.read_text()
    processes.append(record)
    return result


grading.run_process_with_timeout = recorded_process
while len(done) != len(cases) and time.monotonic() < deadline:
    for case in cases:
        if case["id"] in done:
            continue
        folder = Path(case["case_dir"])
        raw_file = folder / "fresh-result.json"
        if not raw_file.exists():
            continue
        output = folder / "hidden-grade.json"
        if output.exists():
            done.add(case["id"])
            continue
        raw = json.loads(raw_file.read_text())
        report = raw.get("task_report") or {}
        if case["uc"] == 3:
            reports = [(j.get("result") or {}).get("assistant_message", {}).get("result", {}).get("bugfix_report")
                       for j in raw.get("jobs", [])]
            report = next((r for r in reversed(reports) if r), {})
        patch = report.get("diff", "")
        candidate = destination_root / case["id"]
        record = {"source": "Actual UI-produced sandbox diff only; no new model call.",
                  "case_id": case["id"], "ui_job_ids": raw.get("job_ids", []),
                  "candidate": str(candidate), "diff_present": bool(patch),
                  "command": ["grade_workspace", case["id"], str(candidate),
                              "target_dir=" + str(target), "allow_network=False", "timeout_override=180"]}
        processes.clear()
        try:
            if not candidate.exists():
                copy_clean_target_tree(Path(case["repo"]), candidate)
                if patch:
                    diff_file = folder / "sandbox.diff"
                    diff_file.write_text(patch)
                    apply_patch_in_dir(candidate, diff_file)
            record["grade"] = grade_workspace(case["id"], candidate, target_dir=target,
                                               allow_network=False, timeout_override=180)
        except Exception as error:
            record["error"] = f"{type(error).__name__}: {error}"
        record["processes"] = list(processes)
        output.write_text(json.dumps(record, ensure_ascii=False, indent=2))
        done.add(case["id"])
        print(case["id"], json.dumps(record.get("grade", {}).get("hidden_suite", record.get("error"))), flush=True)
    if len(done) != len(cases):
        time.sleep(8)
if len(done) != len(cases):
    raise TimeoutError("UI cases not completed: " + ", ".join(c["id"] for c in cases if c["id"] not in done))
