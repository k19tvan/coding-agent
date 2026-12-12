"""Run a four-step UC04 job and resume it in a fresh Python process after step two."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import create_llm_client
from agent_system.core.trace import subscribe_trace
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig, FeatureTaskRequest

SPEC = """Implement a unit conversion library in exactly four sequential steps. Create one new file per step.
Step 1 create distance.py with km_to_m(km) returning the distance in meters.
Step 2 create duration.py with hours_to_seconds(hours) converting hours to seconds.
Step 3 create velocity.py with speed_mps(km, hours) importing both prior functions, returning speed in metres per second, raising ValueError for hours <= 0.
Step 4 create test_velocity.py with pytest tests for the two conversions, speed_mps(36, 1) == 10, and invalid duration.
Keep all four files at repository root. Preserve existing tests. Run the entire suite on each step."""
TASK = "resume-04"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(base: Path) -> None:
    source = base / "source"
    agent = FeatureAgent(create_llm_client(), config=FeatureAgentConfig(
        workspaces_dir=base / "workspace", checkpoint_path=base / "state.sqlite",
    ))
    if not source.exists():
        source.mkdir()
        (source / "test_existing.py").write_text(
            "def test_units():\n    assert 3600 == 60 * 60\n", encoding="utf-8"
        )
        count = 0

        def stop_after_two(event: dict) -> None:
            nonlocal count
            if event["step"] == "step_done":
                count += 1
            if event["step"] == "step_selected" and count == 2:
                print("Checkpoint 2 saved. Stopping worker.", flush=True)
                os._exit(85)

        with subscribe_trace(stop_after_two):
            agent.start(FeatureTaskRequest(issue=IssueRequest(
                title="Implement conversion library", description=SPEC, repo_path=str(source)
            )), TASK)
        raise RuntimeError("Did not reach the required checkpoint")

    before = agent.status(TASK)
    check(before.plan is not None and [s.status for s in before.plan.steps] ==
          ["done", "done", "todo", "todo"], "Unexpected saved plan")
    workspace = Path(before.workspace)
    first = [workspace / name for name in ("distance.py", "duration.py")]
    digests = [hashlib.sha256(p.read_bytes()).digest() for p in first]
    result = agent.resume(TASK)
    check(result.plan is not None and result.plan.contract == before.plan.contract,
          "Changed plan after resume")
    check(result.status == "completed" and all(s.status == "done" for s in result.plan.steps),
          "Task did not complete")
    check(digests == [hashlib.sha256(p.read_bytes()).digest() for p in first], "Modified prior work")
    check([e["step_id"] for e in result.trace if e["step"] == "step_patch_applied"] ==
          [s.id for s in result.plan.steps], "A step was omitted, reordered or repeated")
    check(set(result.files_changed) == {"distance.py", "duration.py", "velocity.py", "test_velocity.py"},
          "Unexpected output files")
    check({p.name for p in source.glob("*.py")} == {"test_existing.py"}, "Source modified")
    print("Completed once per step. Tests per step:",
          [e["tests"] for e in result.trace if e["step"] == "step_tested"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True, help="Uses the configured LLM")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    check(os.environ.get("LLM_PROVIDER") == "openai_compatible", "Set a live provider first")
    if args.worker:
        run(args.worker)
    else:
        with TemporaryDirectory(prefix="uc04-demo-") as directory:
            cmd = [sys.executable, "-m", "scripts.demo_feature_resume", "--live", "--worker", directory]
            check(subprocess.run(cmd).returncode == 85, "Worker failed before checkpoint")
            subprocess.run(cmd, check=True)
