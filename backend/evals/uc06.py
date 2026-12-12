"""Score UC-06 under the selected LLM_PROVIDER. Labels never enter reviewer input."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from agent_system.core.trace import TraceRecorder
from agent_system.skills import SkillPermissionError
from agent_system.subagents.reviewer_agent import ReviewerAgent

from .usage import trace_usage

DATA = Path(__file__).with_name("cases_uc06_review.jsonl")
FIXTURE_FILES = {"api.py", "client.js", "client.ts"}


def _prepare_checkout(root: Path, files: dict[str, str]) -> None:
    """Keep each review's searchable sources separate from other cases and their labels."""
    if files.keys() - FIXTURE_FILES:
        raise ValueError("Unexpected UC-06 fixture filename")
    root.mkdir()
    (root / "AGENTS.md").write_text("Use snake_case for Python functions.", encoding="utf-8")
    for name, source in files.items():
        (root / name).write_text(source, encoding="utf-8")


def evaluate() -> dict:
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()]
    rows = []
    found = expected = emitted = valid = 0
    with TemporaryDirectory() as temp:
        reviewer = ReviewerAgent(temp)
        try:
            reviewer.registry.call("apply_patch", {})
        except SkillPermissionError:
            write_denied = True
        else:
            write_denied = False
        for index, case in enumerate(cases):
            root = Path(temp) / str(index)
            _prepare_checkout(root, case.get("files", {}))
            start = perf_counter()
            trace = TraceRecorder(case["id"])
            report = ReviewerAgent(root, trace=trace).review(case["diff"])
            from evals.evidence import record
            record(case["id"], trace.run_id, trace.steps)
            want = {tuple(item) for item in case["expected"]}
            got = {(f.file, f.line, f.rule) for f in report.findings}
            found += len(got & want)
            expected += len(want)
            emitted += len(got)
            valid += sum(line in case["anchors"].get(path, []) for path, line, _ in got)
            rows.append({"case": case["id"], "verdict": report.verdict,
                         "verdict_correct": report.verdict == ("request_changes" if want else "approve"),
                         "false_positives": sorted(got - want), "missed": sorted(want - got),
                         "latency_ms": (perf_counter() - start) * 1000, **trace_usage(trace.steps)})
    return {"cases": rows, "write_denied": write_denied, "true_positives": found,
            "expected": expected, "emitted": emitted, "valid_citations": valid,
            "false_positives": emitted - found, "recall": found / expected,
            "precision": found / emitted if emitted else 0,
            "passed": (write_denied and found / expected >= 0.70 and valid == emitted
                       and all(row["verdict_correct"] for row in rows))}


if __name__ == "__main__":
    metrics = evaluate()
    print(json.dumps(metrics, indent=2))
    raise SystemExit(0 if metrics["passed"] else 1)
