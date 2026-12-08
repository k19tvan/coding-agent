"""Score UC-04 long-term memory: a task learns conventions, a new process reuses and forgets them.

Session 1 runs the feature agent to completion on a throwaway repository. Session 2 runs in a separate
Python process and prints the planner prompt it would send; the case labels never enter that prompt.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BACKEND_ROOT = Path(__file__).resolve().parent.parent
for _path in (str(BACKEND_ROOT / "src"), str(BACKEND_ROOT)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.interfaces.adapter import call_memory_delete
from agent_system.orchestrator.memory import RepoMemory
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig, FeatureTaskRequest
from agent_system.subagents.feature_agent.agent import load_conventions
from agent_system.subagents.feature_agent.proposers import LLMPlanner

DATA = Path(__file__).with_name("cases_uc04_memory.jsonl")
NEW_FILE = "feature/added.py"
ISSUE_TITLE = "Add a helper module"
ISSUE_TEXT = "Add feature/added.py with a function that returns a greeting."

PLAN = {
    "goal": "Add the helper module",
    "constraints": [],
    "acceptance_criteria": ["feature/added.py exists"],
    "steps": [{"id": "S1", "title": "Create the module", "files": [NEW_FILE], "tests": []}],
}
EDIT = {"edits": [{"path": NEW_FILE, "content": "def greeting():\n    return 'hello'\n"}], "summary": "added"}

REPOSITORIES = {
    "clean": {
        "pyproject.toml": "[tool.ruff]\nline-length = 100\n",
        "feature/__init__.py": "",
        "feature/core.py": (
            "import logging\n\nlogger = logging.getLogger(__name__)\n\n\n"
            "class OrderBook:\n    def add_order(self, order_id):\n        logger.info('add %s', order_id)\n"
            "        return order_id\n\n    def cancel_order(self, order_id):\n        return order_id\n\n"
            "    def total_orders(self):\n        return 0\n"
        ),
        "tests/test_base.py": "def test_ok():\n    assert True\n",
    },
    "messy": {
        "feature/__init__.py": "",
        "feature/core.py": (
            "def addOrder(order_id):\n    print('add', order_id)\n    return order_id\n\n"
            "def cancel_order(order_id):\n    return order_id\n\n"
            "def totalOrders():\n    return 0\n\n\nclass order_book:\n    pass\n"
        ),
        "tests/test_base.py": "def test_ok():\n    assert True\n",
    },
}


class PassingBackend:
    """Applies patches with the real tool and reports a green suite without spawning pytest."""

    def __init__(self, workspace: Path) -> None:
        self.root = Path(workspace)

    def run_tests(self, command):
        from agent_system.subagents.bugfix_agent.contracts import TestRun

        return TestRun(status="completed", outcomes={"tests/test_base.py::test_ok": "passed"})

    def apply_patch(self, command):
        from agent_system.core.contracts import ApplyPatchInput
        from agent_system.subagents.bugfix_agent.contracts import PatchResult
        from agent_system.subagents.issue_agent.tools.apply_patch import apply_patch

        result = apply_patch(ApplyPatchInput(repo_path=str(self.root), diff=command.diff))
        return PatchResult(applied=result.success, error=result.error or "")

    def get_diff(self, *, timeout: float) -> str:
        return ""


def materialize(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def run_learning_session(repo: Path, scratch: Path, issue_text: str) -> str:
    agent = FeatureAgent(
        FakeLLM([PLAN, EDIT]),
        backend_factory=lambda workspace, run_id: PassingBackend(workspace),
        config=FeatureAgentConfig(workspaces_dir=scratch / "ws", checkpoint_path=scratch / "cp.db"),
    )
    request = FeatureTaskRequest(issue=IssueRequest(title=ISSUE_TITLE, description=issue_text, repo_path=str(repo)))
    return agent.start(request, "learn-1").status


def planner_prompt(repo: str) -> dict:
    """What a brand-new process sends to the planner for the same repository."""
    request = FeatureTaskRequest(issue=IssueRequest(title=ISSUE_TITLE, description=ISSUE_TEXT, repo_path=repo))
    trace = TraceRecorder("memory-eval")
    conventions = load_conventions(request, trace)
    llm = FakeLLM([PLAN])
    plan = LLMPlanner(llm).plan(request.model_copy(update={"conventions": conventions}), Path(repo), trace)
    return {"prompt": "\n".join(message.content for message in llm.calls[0]), "plan": plan.model_dump(mode="json")}


def second_session(repo: Path) -> dict:
    """Run the planner prompt in a separate process, as a later session would."""
    done = subprocess.run(
        [sys.executable, "-m", "evals.uc04_memory", "--prompt", str(repo)],
        cwd=BACKEND_ROOT, capture_output=True, text=True, timeout=120, check=False,
        env={**os.environ, "PYTHONPATH": f"{BACKEND_ROOT}{os.pathsep}{BACKEND_ROOT / 'src'}"},
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr[-500:])
    return json.loads(done.stdout)


def evaluate_case(case: dict, scratch: Path) -> dict:
    repo = scratch / "repo"
    materialize(repo, REPOSITORIES[case["files"]])
    failures: list[str] = []
    if case["scenario"] == "seeded":
        RepoMemory(repo).save(case["memory_seed"])
        baseline_plan = None
    else:
        status = run_learning_session(repo, scratch, case.get("issue_text", ISSUE_TEXT))
        if status != "completed":
            failures.append(f"learning session ended as {status}")
        learned = {entry.key for entry in RepoMemory(repo).entries()}
        failures += [f"not learned: {key}" for key in case.get("expect_learned", []) if key not in learned]
        failures += [f"unexpectedly learned: {key}" for key in case.get("expect_not_learned", []) if key in learned]
        missing_source = [e.key for e in RepoMemory(repo).entries() if not e.source_run_id or not e.created_at]
        failures += [f"no provenance: {key}" for key in missing_source]
    action = case["action"]
    if action == "clear":
        call_memory_delete(str(repo))
    elif action.startswith("delete:"):
        call_memory_delete(str(repo), action.split(":", 1)[1])
    result = second_session(repo)
    prompt = result["prompt"]
    failures += [f"prompt lacks: {text}" for text in case["expect_prompt_contains"] if text not in prompt]
    failures += [f"prompt still has: {text}" for text in case["expect_prompt_absent"] if text in prompt]
    if case.get("expect_single_data_block") and prompt.count("</feature_data>") != 1:
        failures.append("memory closed the untrusted data block")
    if case.get("expect_plan_unchanged"):
        RepoMemory(repo).clear()
        baseline_plan = second_session(repo)["plan"]
        if result["plan"] != baseline_plan:
            failures.append("memory content changed the plan")
    return {"case": case["id"], "passed": not failures, "failures": failures}


def evaluate() -> dict:
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = []
    for case in cases:
        with TemporaryDirectory() as temp:
            rows.append(evaluate_case(case, Path(temp)))
    return {"cases": rows, "passed_count": sum(row["passed"] for row in rows), "total": len(rows),
            "passed": all(row["passed"] for row in rows)}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--prompt":
        sys.stdout.write(json.dumps(planner_prompt(sys.argv[2])))
        raise SystemExit(0)
    metrics = evaluate()
    print(json.dumps(metrics, indent=2))
    raise SystemExit(0 if metrics["passed"] else 1)
