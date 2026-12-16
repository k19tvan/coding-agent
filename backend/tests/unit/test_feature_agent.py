"""Feature agent: plan, execute step by step, checkpoint, resume, idempotent steps."""

import json
import os
import signal
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM, LLMTimeoutError
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.orchestrator.compaction import SECTIONS, CompactionPolicy
from agent_system.subagents.bugfix_agent.contracts import TestRun
from agent_system.subagents.feature_agent import (
    FeatureAgent,
    FeatureAgentConfig,
    FeatureTaskRequest,
    TaskIdConflict,
    TaskNotFound,
    validate_task_id,
)
from agent_system.subagents.feature_agent.idempotency import pending_diff
from agent_system.subagents.feature_agent.proposers import ProposalError
from agent_system.subagents.feature_agent.store import TaskStore
from tests.feature_support import LOG_FILE, LocalBackend, ScriptedPlanner, ScriptedProposer, make_repo, scripted_plan

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Interrupt(BaseException):
    """Stands in for a killed process: not an Exception, so the agent cannot convert it into a status."""


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path / "repo")


def make_agent(tmp_path, *, planner=None, proposer=None, backend=None, llm=None, **config):
    backends = []

    def factory(workspace, run_id):
        backends.append(backend(workspace) if callable(backend) else LocalBackend(workspace))
        return backends[-1]

    agent = FeatureAgent(
        llm or FakeLLM(["{}"]), backend_factory=factory, planner=planner or ScriptedPlanner(),
        proposer=proposer or ScriptedProposer(),
        config=FeatureAgentConfig(workspaces_dir=tmp_path / "ws", checkpoint_path=tmp_path / "cp.db", **config),
    )
    agent.created_backends = backends
    return agent


def request_for(repo):
    return FeatureTaskRequest(issue=IssueRequest(title="Add logging", description="Log each step", repo_path=str(repo)))


def read_log(report):
    return Path(report.workspace, LOG_FILE).read_text(encoding="utf-8")


def test_completes_all_steps_and_persists_files(tmp_path, repo):
    agent = make_agent(tmp_path)
    report = agent.start(request_for(repo), "task-a")
    assert report.status == "completed" and report.stop_reason == "all_steps_done"
    assert [step.status for step in report.plan.steps] == ["done"] * 4
    assert read_log(report) == "".join(f"STEP S{n}\n" for n in range(1, 5))
    assert report.files_changed == [LOG_FILE] and report.diff.count("+++ b/") == 4
    assert not (repo / LOG_FILE).exists()  # the source repository is untouched
    store = TaskStore(report.workspace, "task-a")
    state = store.read_state()
    assert state["status"] == "completed" and state["plan"]["steps"][0]["status"] == "done"
    log = "\n".join(store.read_log())
    assert "plan created with 4 steps" in log and "step S4 done" in log and "task completed" in log
    assert report.task_dir == str(store.directory)
    assert {step["step"] for step in report.trace} >= {"plan_created", "step_done", "task_completed"}


def test_status_and_resume_of_finished_task_are_unchanged(tmp_path, repo):
    agent = make_agent(tmp_path)
    done = agent.start(request_for(repo), "task-b")
    again = agent.resume("task-b")
    assert again.status == "completed" and again.diff == done.diff and again.resumed is False
    assert agent.status("task-b").plan == done.plan
    assert len(agent.proposer.proposed) == 4


def test_task_id_rules_and_unknown_tasks(tmp_path, repo):
    agent = make_agent(tmp_path)
    for bad in ("", "../x", "a b", "x" * 65):
        with pytest.raises(ValueError):
            validate_task_id(bad)
    with pytest.raises(TaskNotFound):
        agent.resume("missing")
    with pytest.raises(TaskNotFound):
        agent.status("missing")
    agent.start(request_for(repo), "dup")
    with pytest.raises(TaskIdConflict):
        agent.start(request_for(repo), "dup")
    with pytest.raises(ValueError, match="not a directory"):
        agent.start(request_for(tmp_path / "nope"), "other")


def interrupted_run(tmp_path, repo, task_id, *, kill_on):
    """Run until `kill_on` (a step id) is proposed, as a killed process would."""
    def die(step_id):
        if step_id == kill_on:
            raise Interrupt()

    agent = make_agent(tmp_path, proposer=ScriptedProposer(on_propose=die))
    with pytest.raises(Interrupt):
        agent.start(request_for(repo), task_id)


def test_resume_after_interruption_skips_finished_steps(tmp_path, repo):
    interrupted_run(tmp_path, repo, "task-c", kill_on="S3")
    agent = make_agent(tmp_path)
    before = agent.status("task-c")
    assert [step.status for step in before.plan.steps] == ["done", "done", "doing", "todo"]
    assert before.status == "running"

    report = agent.resume("task-c")
    assert report.status == "completed" and report.resumed is True
    assert agent.proposer.proposed == ["S3", "S4"]
    assert agent.planner.calls == 0
    assert read_log(report) == "".join(f"STEP S{n}\n" for n in range(1, 5))
    assert report.plan.contract == before.plan.contract


def test_two_consecutive_interruptions_keep_contract_and_lines(tmp_path, repo):
    interrupted_run(tmp_path, repo, "task-d", kill_on="S2")
    contract = make_agent(tmp_path).status("task-d").plan.contract

    def die(step_id):
        if step_id == "S4":
            raise Interrupt()

    second = make_agent(tmp_path, proposer=ScriptedProposer(on_propose=die))
    with pytest.raises(Interrupt):
        second.resume("task-d")
    assert second.proposer.proposed == ["S2", "S3"]

    final = make_agent(tmp_path)
    report = final.resume("task-d")
    assert report.status == "completed" and final.proposer.proposed == ["S4"]
    assert report.plan.contract == contract
    assert read_log(report).splitlines() == [f"STEP S{n}" for n in range(1, 5)]


def test_step_applied_but_not_checkpointed_is_not_applied_twice(tmp_path, repo):
    def die():
        raise Interrupt()

    state = {"armed": True}

    def after_apply():
        if state["armed"]:
            state["armed"] = False
            die()

    agent = make_agent(tmp_path, backend=lambda workspace: LocalBackend(workspace, after_apply=after_apply))
    with pytest.raises(Interrupt):
        agent.start(request_for(repo), "task-e")
    workspace = Path(agent.created_backends[0].workspace_root)
    assert (workspace / LOG_FILE).read_text(encoding="utf-8") == "STEP S1\n"

    resumed = make_agent(tmp_path)
    report = resumed.resume("task-e")
    assert report.status == "completed"
    assert resumed.proposer.proposed == ["S2", "S3", "S4"]  # S1 is verified, never re-proposed or re-applied
    assert sum(len(backend.patches) for backend in resumed.created_backends) == 3
    assert read_log(report).splitlines() == [f"STEP S{n}" for n in range(1, 5)]


def test_partial_multi_file_step_applies_only_pending_files(tmp_path, repo):
    class TwoFiles(ScriptedProposer):
        def propose(self, plan, step, workspace, **kwargs):
            from agent_system.subagents.feature_agent.contracts import StepEdit
            from agent_system.subagents.feature_agent.proposers import ProposedStep, build_step_diff

            edit = StepEdit(edits=[{"path": "feature/a.py", "content": "A = 1\n"},
                                   {"path": "feature/b.py", "content": "B = 2\n"}], summary="two files")
            return ProposedStep(build_step_diff(step, edit, workspace), edit.summary)

    class Planner(ScriptedPlanner):
        def plan(self, request, workspace, trace):
            plan = scripted_plan(1)
            plan.steps[0].files = ["feature/a.py", "feature/b.py"]
            return plan

    agent = make_agent(tmp_path, planner=Planner(), proposer=TwoFiles())
    first = agent.start(request_for(repo), "task-f")
    assert first.status == "completed"

    # The process died after writing only a.py: b.py is still pending, a.py must not be applied again.
    workspace = Path(first.workspace)
    (workspace / "feature" / "b.py").unlink()
    remaining = pending_diff(first.diff, workspace)
    assert "feature/b.py" in remaining and "feature/a.py" not in remaining


def test_failed_proposals_fail_the_task_and_resume_does_not_restart(tmp_path, repo):
    class Rejecting(ScriptedProposer):
        def propose(self, *args, **kwargs):
            raise ProposalError("edit touches a file outside the step")

    agent = make_agent(tmp_path, proposer=Rejecting())
    report = agent.start(request_for(repo), "task-g")
    assert report.status == "failed" and report.stop_reason == "proposal_failed"
    assert [step.status for step in report.plan.steps] == ["failed", "todo", "todo", "todo"]
    assert "outside the step" in report.detail and report.next_steps
    assert agent.resume("task-g").status == "failed"


@pytest.mark.parametrize("attempts", [1, 2, 3])
def test_rejected_patch_is_retried_then_fails(tmp_path, repo, attempts):
    class Rejecting(LocalBackend):
        def apply_patch(self, command):
            result = super().apply_patch(command)
            return result.model_copy(update={"applied": False, "error": "hunk failed"})

    agent = make_agent(tmp_path, backend=lambda workspace: Rejecting(workspace), max_step_attempts=attempts)
    report = agent.start(request_for(repo), "task-h")
    assert report.status == "failed" and report.stop_reason == "patch_rejected"
    assert agent.proposer.proposed == ["S1"] * attempts


def test_verification_failure_and_regression_fail_the_step(tmp_path, repo):
    class Failing(LocalBackend):
        def run_tests(self, command):
            self.test_runs += 1
            outcome = "passed" if self.test_runs == 1 else "failed"
            return TestRun(status="completed", outcomes={"tests/test_base.py::test_ok": outcome})

    agent = make_agent(tmp_path, backend=lambda workspace: Failing(workspace))
    report = agent.start(request_for(repo), "task-i")
    assert report.status == "failed" and report.stop_reason == "verification_failed"
    assert "tests/test_base.py::test_ok" in report.detail
    assert [step.status for step in report.plan.steps][:2] == ["failed", "todo"]


@pytest.mark.parametrize(
    "selector",
    ["tests/test_base.py", "tests/test_base.py::test_ok", "tests.test_base::test_ok", "pytest -q tests/test_base.py"],
)
def test_required_tests_match_path_and_dotted_ids(tmp_path, repo, selector):
    planner = ScriptedPlanner(1)
    plan_with_tests = planner.plan

    def plan(request, workspace, trace):
        result = plan_with_tests(request, workspace, trace)
        result.steps[0].tests = [selector]
        return result

    planner.plan = plan
    # The T03 backend reports dotted module ids, not file paths.
    backend = lambda workspace: LocalBackend(workspace, outcomes={"tests.test_base::test_ok": "passed"})
    report = make_agent(tmp_path, planner=planner, backend=backend).start(request_for(repo), "task-sel")
    assert report.status == "completed"


def test_required_tests_that_never_ran_fail_the_step(tmp_path, repo):
    planner = ScriptedPlanner(1)
    plan_with_tests = planner.plan

    def plan(request, workspace, trace):
        result = plan_with_tests(request, workspace, trace)
        result.steps[0].tests = ["tests/test_missing.py"]
        return result

    planner.plan = plan
    report = make_agent(tmp_path, planner=planner).start(request_for(repo), "task-miss")
    assert report.status == "failed" and "tests/test_missing.py" in report.detail


def test_provider_outage_blocks_and_resume_continues(tmp_path, repo):
    class Flaky(ScriptedProposer):
        def propose(self, plan, step, *args, **kwargs):
            if step.id == "S2" and not self.proposed.count("S2") and not getattr(self, "recovered", False):
                self.recovered = True
                raise LLMTimeoutError("provider timed out")
            return super().propose(plan, step, *args, **kwargs)

    proposer = Flaky()
    agent = make_agent(tmp_path, proposer=proposer)
    blocked = agent.start(request_for(repo), "task-j")
    assert blocked.status == "blocked" and blocked.stop_reason == "provider_unavailable"
    assert any("resume task-j" in text for text in blocked.next_steps)
    done = agent.resume("task-j")
    assert done.status == "completed" and done.resumed is True
    assert proposer.proposed == ["S1", "S2", "S3", "S4"]


def test_approval_required_stops_with_needs_user(tmp_path, repo):
    class Gated(ScriptedProposer):
        def propose(self, *args, **kwargs):
            raise ApprovalRequired({"tool": "run_command", "reason": "needs approval"})

    report = make_agent(tmp_path, proposer=Gated()).start(request_for(repo), "task-k")
    assert report.status == "needs_user" and report.approval_requests[0]["tool"] == "run_command"


def test_unexpected_error_is_recorded_as_failure(tmp_path, repo):
    class Broken(ScriptedPlanner):
        def plan(self, *args):
            raise RuntimeError("boom")

    report = make_agent(tmp_path, planner=Broken()).start(request_for(repo), "task-l")
    assert report.status == "failed" and report.stop_reason == "execution_error" and "boom" in report.detail
    assert report.plan is None


def test_context_is_compacted_with_a_five_section_summary(tmp_path, repo):
    summary = dict(zip(SECTIONS, ["Log steps", "Keep importable", "S1 done", "S2 next", "None"]))
    llm = FakeLLM([json.dumps(summary)])
    seen = []

    class Recording(ScriptedProposer):
        def propose(self, plan, step, workspace, *, summary, **kwargs):
            seen.append(summary)
            return super().propose(plan, step, workspace, summary=summary, **kwargs)

    agent = make_agent(tmp_path, llm=llm, proposer=Recording(), compaction=CompactionPolicy(context_window=60))
    report = agent.start(request_for(repo), "task-m")
    assert report.status == "completed"
    events = [step for step in report.trace if step["step"] == "context_compacted"]
    assert events and llm.call_count >= 1
    assert seen[0] == "" and "Goal: Log steps" in seen[-1]
    stored = TaskStore(report.workspace, "task-m").read_state()["context_summary"]
    assert set(stored) == set(SECTIONS) and all(stored.values())


def test_planner_failure_falls_back_to_failed_status_without_plan(tmp_path, repo):
    from agent_system.subagents.feature_agent.proposers import LLMPlanner

    agent = make_agent(tmp_path, planner=LLMPlanner(FakeLLM(["not json"])))
    report = agent.start(request_for(repo), "task-n")
    assert report.status == "failed" and report.plan is None


CRASH_SCRIPT = textwrap.dedent("""
    import os, signal, sys
    from pathlib import Path
    sys.path.insert(0, {backend!r})
    from agent_system.core.contracts import IssueRequest
    from agent_system.core.llm.client import FakeLLM
    from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig, FeatureTaskRequest
    from tests.feature_support import LocalBackend, ScriptedPlanner, ScriptedProposer

    root, mode, journal = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    kill_after = int(sys.argv[4])
    counter = {{"applied": 0}}

    def after_apply():
        counter["applied"] += 1
        if mode == "crash" and counter["applied"] == kill_after:
            os.kill(os.getpid(), signal.SIGKILL)

    agent = FeatureAgent(
        FakeLLM(["{{}}"]),
        backend_factory=lambda workspace, run_id: LocalBackend(workspace, journal=journal, after_apply=after_apply),
        planner=ScriptedPlanner(5), proposer=ScriptedProposer(journal),
        config=FeatureAgentConfig(workspaces_dir=root / "ws", checkpoint_path=root / "cp.db"),
    )
    if mode == "crash":
        agent.start(FeatureTaskRequest(issue=IssueRequest(title="t", description="d", repo_path=str(root / "repo"))), "kill-1")
    else:
        report = agent.resume("kill-1")
        print(report.status)
""")


@pytest.mark.skipif(not hasattr(signal, "SIGKILL"), reason="SIGKILL is not available")
def test_sigkill_after_step_two_then_resume_in_a_new_process(tmp_path, repo):
    root = tmp_path / "proc"
    root.mkdir()
    make_repo(root / "repo")
    journal = root / "journal.txt"
    script = root / "crash.py"
    script.write_text(CRASH_SCRIPT.format(backend=str(BACKEND_ROOT)), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": f"{BACKEND_ROOT / 'src'}{os.pathsep}{BACKEND_ROOT}", "LLM_PROVIDER": "fake",
           "TRACE_DIR": str(root / "traces")}

    crashed = subprocess.run([sys.executable, str(script), str(root), "crash", str(journal), "2"], env=env,
                             capture_output=True, text=True, timeout=120)
    assert crashed.returncode == -signal.SIGKILL, crashed.stderr[-800:]
    before = journal.read_text(encoding="utf-8").splitlines()
    assert before.count("apply feature/log.py") == 2

    resumed = subprocess.run([sys.executable, str(script), str(root), "resume", str(journal), "0"], env=env,
                             capture_output=True, text=True, timeout=120)
    assert resumed.returncode == 0, resumed.stderr[-800:]
    assert resumed.stdout.strip().splitlines()[-1] == "completed"

    lines = journal.read_text(encoding="utf-8").splitlines()
    assert [line for line in lines if line.startswith("propose")] == [f"propose S{n}" for n in range(1, 6)]
    assert lines.count("apply feature/log.py") == 5
    workspace = next(path for path in (root / "ws" / "kill-1").rglob(LOG_FILE) if ".agent_memory" not in path.parts)
    assert workspace.read_text(encoding="utf-8").splitlines() == [f"STEP S{n}" for n in range(1, 6)]
