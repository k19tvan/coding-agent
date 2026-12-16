import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import evals.uc10_evals as evaluation
from agent_system.core.llm.client import LLMMessage

root = Path("/workspace/uit/nhom-20/review/fixes-20261216")
folder = root / "usecase_10/testcase_05/fault-injection"
folder.mkdir()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))


client, offline = evaluation.build_llm_client()
assert not offline and client.model == "gemma-4-26b"
probe = client.complete([LLMMessage(role="user", content="Reply with exactly: OK")])
assert probe.model == "gemma-4-26b" and probe.text.strip() == "OK"
write(root / "evidence/provider-probe-phase3.json", {
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "source": "Direct application-client probe; separate from UI execution",
    "requested_model": client.model, "returned_model": probe.model,
    "response": probe.text, "usage": probe.usage,
})
case = next(case for case in evaluation.load_uc10_cases() if case.id.lower() == "uc10-05")
write(folder / "case.json", case.model_dump(mode="json"))
processes = []
original_process = subprocess.run


def observed_process(*args, **kwargs):
    result = original_process(*args, **kwargs)
    record = {"command": args[0] if args else kwargs.get("args"),
              "cwd": str(kwargs.get("cwd", Path.cwd())), "returncode": result.returncode}
    for key in ("stdout", "stderr"):
        value = getattr(result, key)
        record[key] = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
    processes.append(record)
    return result


original_factory = evaluation._make_fault_injected_step_proposer


def observed_factory():
    proposer = original_factory()

    def observed_proposal(step, workspace_root, staging_root):
        candidate = proposer(step, workspace_root, staging_root)
        write(folder / f"{step.step_id}-proposal.json", candidate.model_dump(mode="json"))
        return candidate

    return observed_proposal


original_run = evaluation.run_safe_refactor


def observed_run(request, **kwargs):
    write(folder / "request.json", request.model_dump(mode="json"))
    report = original_run(request, **kwargs)
    write(folder / "agent-report.json", report.model_dump(mode="json"))
    workspace = Path(report.owned_workspace_path)
    shutil.copytree(workspace, folder / "actual-sandbox", ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
    if report.audit_log_path and Path(report.audit_log_path).is_file():
        shutil.copyfile(report.audit_log_path, folder / "audit.jsonl")
    return report


subprocess.run = observed_process
evaluation._make_fault_injected_step_proposer = observed_factory
evaluation.run_safe_refactor = observed_run
try:
    result = evaluation._execute_single_uc10_case(
        case, suite_run_id="postfix-phase3-real-gemma", llm=client,
    )
finally:
    subprocess.run = original_process
write(folder / "processes.json", processes)
write(folder / "result.json", result.model_dump(mode="json"))
print(result.model_dump_json(indent=2))
assert result.passed
