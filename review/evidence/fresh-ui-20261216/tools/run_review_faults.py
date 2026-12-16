import json
from datetime import datetime, timezone
from pathlib import Path

from evals.uc10_evals import load_uc10_cases, _execute_single_uc10_case
import evals.evidence

output = Path("/workspace/uit/nhom-20/review/evidence/fresh-mechanisms-parent")
output.mkdir(exist_ok=True)
traces = []


def record(case_id, run_id, trace):
    traces.append({"case_id": case_id, "run_id": run_id, "trace": trace})


evals.evidence.record = record
results = []
for case in load_uc10_cases():
    if case.expected.expect_approval_gate or case.expected.expect_rollback:
        result = _execute_single_uc10_case(case, suite_run_id="fresh-deterministic-20261216", llm=None)
        results.append(result.model_dump(mode="json"))
        print(json.dumps(results[-1], ensure_ascii=False), flush=True)
(output / "uc10-faults.json").write_text(json.dumps({
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "mode": "deterministic harness; LLM_PROVIDER=fake; NOT live-model proof or UI actions",
    "command": "cd backend && LLM_PROVIDER=fake PYTHONPATH=.:src uv run --no-sync python <session>/files/run_review_faults.py",
    "parameters": "Only expected.expect_approval_gate or expected.expect_rollback; _execute_single_uc10_case(..., llm=None).",
    "results": results, "traces": traces,
}, ensure_ascii=False, indent=2))
