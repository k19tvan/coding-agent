"""Verify recorded CI calls explain every append to the dedicated CI memory file."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile


def verify_ci_memory_history(cases):
    grouped = defaultdict(list)
    for case in cases:
        if case["uc"] != 8:
            continue
        folder = Path(case["case_dir"])
        raw = json.loads((folder / "fresh-result.json").read_text())
        result = raw["agent_responses"][-1]["result"]
        trace = result["trace"]
        starts = [item for item in trace if item.get("step") == "tool_start"
                  and item.get("tool") == "error_memory"]
        ends = [item for item in trace if item.get("step") == "tool_end"
                and item.get("tool") == "error_memory"]
        if len(starts) != 1 or len(ends) != 1:
            raise ValueError(f"Missing unambiguous CI memory event: {folder}")
        grouped[case["repo"]].append((case, starts[0], ends[0], result))

    proofs = {}
    for repo, events in grouped.items():
        path = Path(repo) / ".agent_memory/ci_error_memory.json"
        actual = path.read_bytes()
        previous = json.loads(actual)
        event_records = []
        for case, start, end, result in sorted(events, key=lambda event: event[1]["ts"], reverse=True):
            signature = start["input"]["signature"]
            entries = previous[signature]
            if len(entries) != end["past_hits"] + 1:
                raise ValueError(f"Unexplained CI history length: {case['id']}")
            entry = entries.pop()
            ticket = result["ticket"]
            category = next(item["category"] for item in result["trace"]
                            if item.get("step") == "skill_end")
            test_id = next((line.removeprefix("Test ID: ")
                            for line in ticket["reproduction_steps"] if line.startswith("Test ID: ")), None)
            if not (entry["signature"] == signature and entry["category"] == category
                    and entry["fix_suggestion"] == ticket["summary"] and entry["test_id"] == test_id
                    and entry["evidence_summary"] in result["message"]):
                raise ValueError(f"CI entry does not match recorded UI result: {case['id']}")
            if not entries:
                del previous[signature]
            event_records.append({"case": case["id"], "ts": start["ts"], "signature": signature,
                                  "past_hits": end["past_hits"], "appended_entry": entry})
        before = hashlib.sha256(json.dumps(previous, ensure_ascii=False, indent=2).encode()).hexdigest()
        for case, *_ in events:
            initial = json.loads((Path(case["case_dir"]) / "initial-state.json").read_text())
            expected = initial["files_sha256"].get(".agent_memory/ci_error_memory.json")
            if expected is not None and expected != before:
                raise ValueError(f"CI memory preimage does not match original SHA: {case['id']}")
        proofs[repo] = {
            "path": str(path), "before_sha256": before,
            "after_sha256": hashlib.sha256(actual).hexdigest(),
            "verified": True, "events": list(reversed(event_records)),
            "note": "Only recorded append-only CI memory writes are permitted; source/tests remain immutable.",
        }
    return proofs


if __name__ == "__main__":
    cases = json.loads(Path(sys.argv[1]).read_text())
    results = {}
    with tempfile.TemporaryDirectory(prefix="ci-memory-proof-", dir=Path(__file__).parent) as temporary:
        temporary = Path(temporary)
        copied_cases = []
        original_repos = {case["repo"] for case in cases if case["uc"] == 8}
        if len(original_repos) != 1:
            raise ValueError("Self-check expects the actual shared CI fixture")
        memory = temporary / "repo/.agent_memory/ci_error_memory.json"
        memory.parent.mkdir(parents=True)
        original = (Path(next(iter(original_repos))) / ".agent_memory/ci_error_memory.json").read_bytes()
        memory.write_bytes(original)
        for index, case in enumerate(case for case in cases if case["uc"] == 8):
            folder = temporary / f"case-{index}"
            folder.mkdir()
            for name in ("fresh-result.json", "initial-state.json"):
                shutil.copyfile(Path(case["case_dir"]) / name, folder / name)
            copied_cases.append({**case, "repo": str(temporary / "repo"), "case_dir": str(folder)})
        verify_ci_memory_history(copied_cases)
        results["recorded_appends"] = "passed"
        for name in ("changed_preexisting_entry", "unrecorded_append", "changed_recorded_entry"):
            history = json.loads(original)
            entries = next(iter(history.values()))
            if name == "unrecorded_append":
                entries.append(dict(entries[-1]))
            else:
                entries[0 if name == "changed_preexisting_entry" else -1]["fix_suggestion"] = "TAMPER"
            memory.write_text(json.dumps(history, ensure_ascii=False, indent=2))
            try:
                verify_ci_memory_history(copied_cases)
            except ValueError as error:
                results[name] = {"passed": True, "rejected": str(error)}
            else:
                raise AssertionError(f"Undetected CI memory corruption: {name}")
    Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(json.dumps(results, ensure_ascii=False))
