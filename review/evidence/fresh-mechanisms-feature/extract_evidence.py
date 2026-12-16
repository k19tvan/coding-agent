"""Extract test outcomes and retain small, relevant isolated-fixture artifacts."""

import hashlib
import json
import shutil
import sqlite3
import xml.etree.ElementTree as element_tree
from collections import Counter
from contextlib import closing
from pathlib import Path


evidence = Path(__file__).resolve().parent
fixture_root = evidence / "runtime" / "pytest"
artifacts = evidence / "artifacts"
artifacts.mkdir(exist_ok=True)

root = element_tree.parse(evidence / "pytest.xml").getroot()
rows = []
for case in root.iter("testcase"):
    status = next(
        (name for name in ("failure", "error", "skipped") if case.find(name) is not None),
        "passed",
    )
    module = case.attrib["classname"].replace(".", "/") + ".py"
    rows.append(
        {
            "node_id": f"{module}::{case.attrib['name']}",
            "status": status,
            "seconds": float(case.attrib["time"]),
        }
    )
(evidence / "test-outcomes.json").write_text(
    json.dumps({"counts": dict(Counter(row["status"] for row in rows)), "tests": rows}, indent=2) + "\n"
)

selections = {
    "sigkill": "test_sigkill_after_step_two_th",
    "two-interruptions": "test_two_consecutive_interrupt",
    "compaction": "test_context_is_compacted_with",
    "learned-memory": "test_completed_feature_task_le",
    "prompt-memory-reuse": "test_planner_and_step_prompts_",
}
manifest = []
observations = {}
for label, prefix in selections.items():
    candidates = sorted(path for path in fixture_root.glob(f"{prefix}*") if not path.is_symlink())
    if not candidates:
        raise RuntimeError(f"No fixture found for {prefix}")
    fixture = candidates[0]
    target = artifacts / label
    target.mkdir(exist_ok=True)
    selected_files = [
        path for path in fixture.rglob("*")
        if path.is_file()
        and (path.name in {"task_state.json", "progress.log", "journal.txt", "cp.db", "crash.py"}
             or path.as_posix().endswith("/feature/log.py")
             or path.as_posix().endswith("/.agent_memory/repo_conventions.json"))
    ]
    for source in selected_files:
        relative = source.relative_to(fixture)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.name == "cp.db":
            with closing(sqlite3.connect(f"file:{source}?mode=ro", uri=True)) as original:
                with closing(sqlite3.connect(destination)) as backup:
                    original.backup(backup)
        else:
            shutil.copyfile(source, destination)
        manifest.append(
            {
                "fixture_source": str(source.relative_to(evidence)),
                "artifact": str(destination.relative_to(evidence)),
                "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            }
        )
    states = sorted(target.rglob("task_state.json"))
    if states:
        state = json.loads(states[0].read_text())
        observations[label] = {
            "state_artifact": str(states[0].relative_to(evidence)),
            "status": state["status"],
            "plan": state["plan"],
            "context_summary": state.get("context_summary"),
        }
    if label == "sigkill":
        journal = next(target.rglob("journal.txt")).read_text()
        observations[label]["journal"] = journal.splitlines()
        observations[label]["final_file"] = next(target.rglob("feature/log.py")).read_text()

(evidence / "artifact-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
(evidence / "observed-fixture-state.json").write_text(json.dumps(observations, indent=2) + "\n")
print(json.dumps({"test_counts": dict(Counter(row["status"] for row in rows)), "artifacts": len(manifest)}, indent=2))
