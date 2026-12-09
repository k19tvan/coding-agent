"""Compare aggregate metrics and per-case regressions between two real reports."""
import argparse
import json
from pathlib import Path


def compare(a: dict, b: dict) -> dict:
    previous = {s["suite"]: s for s in a["suites"]}
    rows, regressions, missing = [], [], []
    for suite in b["suites"]:
        old = previous.get(suite["suite"], {})
        for metric, current in suite["metrics"].items():
            before = old.get("metrics", {}).get(metric)
            delta = current - before if isinstance(before, (float, int)) and isinstance(current, (float, int)) else None
            rows.append({"suite": suite["suite"], "metric": metric, "before": before, "after": current, "delta": delta})
        old_cases = {c.get("id", c.get("case_id")): c for c in old.get("cases", [])}
        new_cases = {c.get("id", c.get("case_id")): c for c in suite.get("cases", [])}
        for cid, case in old_cases.items():
            if case["status"] == "passed":
                if cid not in new_cases:
                    missing.append(f"{suite['suite']}:{cid}")
                elif new_cases[cid]["status"] != "passed":
                    regressions.append(f"{suite['suite']}:{cid}")
    for name, suite in previous.items():
        if name not in {s["suite"] for s in b["suites"]}:
            missing.extend(f"{name}:{c.get('id', c.get('case_id'))}" for c in suite["cases"] if c["status"] == "passed")
    setup = {}
    for field in ("mode", "llm_provider", "llm_model", "embedder", "embedding_model", "target_commit"):
        if a.get(field) != b.get(field):
            setup[field] = {"before": a.get(field), "after": b.get(field)}
    return {
        "before": a["run_id"], "after": b["run_id"], "notes": [a.get("note"), b.get("note")],
        "setup_changes": setup, "regressions": regressions, "missing_cases": missing, "metrics": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report_a", type=Path)
    parser.add_argument("report_b", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = compare(json.loads(args.report_a.read_text()), json.loads(args.report_b.read_text()))
    lines = [f"# Evaluation comparison · {result['before']} → {result['after']}", ""]
    for run, note in zip(("Baseline", "Current"), result["notes"], strict=True):
        if note:
            lines.append(f"- {run} · {note}")
    for field, values in result["setup_changes"].items():
        lines.append(f"- {field} · {values['before']} → {values['after']}")
    lines.extend(["", "| Suite | Metric | Before | After | Delta |", "|---|---|---|---|---|"])
    lines.extend(f"| {r['suite']} | {r['metric']} | {r['before']} | {r['after']} | {r['delta']} |" for r in result["metrics"] if r["before"] is not None or r["after"] is not None)
    lines += ["", f"Regressions: {result['regressions']}", f"Missing cases: {result['missing_cases']}"]
    print("\n".join(lines))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.with_suffix(".json").write_text(json.dumps(result, indent=2))
        args.out.with_suffix(".md").write_text("\n".join(lines) + "\n")
    return 1 if result["regressions"] or result["missing_cases"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
