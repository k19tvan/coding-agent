"""Grade T08 deliverables on the T02 feature bank without exposing reference solutions."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from agent_system.core.contracts import IssueRequest
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig, FeatureTaskRequest

from .issues.grade import grade_workspace
from .issues.prepare import ISSUES_ROOT, load_issue_meta, prepare_workspace


def feature_cases() -> list[str]:
    return sorted(
        meta.parent.name for meta in ISSUES_ROOT.glob("*/meta.yaml")
        if load_issue_meta(meta.parent.name).type == "feature"
    )


def run_case(case_id: str, target: Path, llm) -> dict:
    with TemporaryDirectory(prefix=f"uc04-{case_id}-") as directory:
        scratch = Path(directory)
        source = scratch / "source"
        prepare_workspace(case_id, source, target_dir=target, allow_network=False)
        issue_text = (ISSUES_ROOT / case_id / "issue.md").read_text(encoding="utf-8")
        request = FeatureTaskRequest(issue=IssueRequest(
            title=issue_text.splitlines()[0].lstrip("# ").strip(),
            description=issue_text,
            repo_path=str(source),
        ))
        agent = FeatureAgent(llm, config=FeatureAgentConfig(
            workspaces_dir=scratch / "tasks", checkpoint_path=scratch / "tasks.db",
        ))
        started = perf_counter()
        task = agent.start(request, case_id)
        latency_ms = (perf_counter() - started) * 1000
        # Grading uses the actual task workspace and happens after the agent returns.
        grade = grade_workspace(case_id, Path(task.workspace), target_dir=target, allow_network=False)
        return {
            "status": task.status, "stop_reason": task.stop_reason,
            "files_changed": task.files_changed,
            "steps_planned": len(task.plan.steps) if task.plan else 0,
            "steps_completed": sum(step.status == "done" for step in task.plan.steps) if task.plan else 0,
            "resolved": grade["resolved"], "regressions": grade["regressions"],
            "integrity_violations": grade.get("integrity_violations", []),
            "run_id": task.run_id, "trace": task.trace, "latency_ms": latency_ms,
        }
