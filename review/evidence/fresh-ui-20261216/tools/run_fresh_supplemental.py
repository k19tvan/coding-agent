"""Supplement UI observations with full real-model reports and independent oracles."""
import json
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

from agent_system.core.llm.client import create_llm_client
from agent_system.subagents.safe_refactor_agent import SafeRefactorAgent
import evals.evidence
import evals.uc07_evals as uc07
import evals.uc09_evals as uc09
import evals.uc10_evals as uc10

root = Path("/workspace/uit/nhom-20")
out = root / "review/evidence/fresh-live-supplemental"
out.mkdir(exist_ok=True)
manifest = json.loads((root / "review/evidence/fresh-ui-20261216/cases.json").read_text())
deadline = time.monotonic() + 4 * 3600
while (any(not (Path(c["case_dir"]) / "fresh-result.json").exists() for c in manifest)
       or not (root / "review/usecase_04/testcase_memory-browser/done.json").exists()):
    if time.monotonic() > deadline:
        raise TimeoutError("UI runner has not completed; supplemental calls not started to avoid parallel provider requests.")
    time.sleep(15)

llm = create_llm_client()
assert llm.model == "gemma-4-26b" and llm.name not in {"fake", "offline"}
(out / "model.json").write_text(json.dumps({
    "at": datetime.now(timezone.utc).isoformat(), "model": llm.model, "provider": llm.name,
    "mode": "real-model Python harness; SEPARATE EXECUTIONS, not UI-produced outputs",
    "command": "cd backend && PYTHONPATH=.:src uv run --no-sync --env-file .env python <session>/files/run_fresh_supplemental.py",
}, indent=2))
sequence = 0


def dump(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if hasattr(value, "to_dict"):
        return value.to_dict()
    raise TypeError(type(value).__name__)


def capture(tag, fn):
    def wrapped(*args, **kwargs):
        global sequence
        sequence += 1
        number = sequence
        req = args[0] if args else kwargs.get("request")
        request = dump(req) if hasattr(req, "model_dump") else str(req)
        if tag.endswith("resume"):
            request = {"thread_id": args[0], "decision": args[1] if len(args) > 1 else kwargs}
        (out / f"{number:02}-{tag}-request.json").write_text(json.dumps(request, ensure_ascii=False, indent=2))
        report = fn(*args, **kwargs)
        (out / f"{number:02}-{tag}-report.json").write_text(json.dumps(dump(report), ensure_ascii=False, indent=2))
        return report
    return wrapped


uc07.generate_unit_tests = capture("uc07", uc07.generate_unit_tests)
uc09.generate_release_notes = capture("uc09", uc09.generate_release_notes)
uc10.run_safe_refactor = capture("uc10", uc10.run_safe_refactor)
original_run = SafeRefactorAgent.run
original_resume = SafeRefactorAgent.resume
SafeRefactorAgent.run = lambda self, *args, **kwargs: capture("uc10-agent", original_run.__get__(self))(*args, **kwargs)
SafeRefactorAgent.resume = lambda self, *args, **kwargs: capture("uc10-resume", original_resume.__get__(self))(*args, **kwargs)
traces = []
evals.evidence.record = lambda case_id, run_id, trace: traces.append({
    "case_id": case_id, "run_id": run_id, "trace": trace,
})
for name, runner in [("uc07", uc07.run_uc07_suite), ("uc09", uc09.run_uc09_suite), ("uc10", uc10.run_uc10_suite)]:
    if (out / f"{name}-suite.json").exists():
        continue
    print(datetime.now(timezone.utc).isoformat(), "START", name, flush=True)
    try:
        suite = runner(llm=llm)
        (out / f"{name}-suite.json").write_text(json.dumps(dump(suite), ensure_ascii=False, indent=2))
        print(datetime.now(timezone.utc).isoformat(), "END", name, flush=True)
    except Exception as error:
        (out / f"{name}-blocked.json").write_text(json.dumps({
            "status": "Bị chặn" if any(s in str(error) for s in ["429", "401", "403", "provider", "Connection", "timeout"]) else "harness_error",
            "error": f"{type(error).__name__}: {error}", "traceback": traceback.format_exc(),
        }, ensure_ascii=False, indent=2))
        print(name, type(error).__name__, str(error)[:250], flush=True)
    (out / "traces.json").write_text(json.dumps(traces, ensure_ascii=False, indent=2))
(out / "done.json").write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat()}))
