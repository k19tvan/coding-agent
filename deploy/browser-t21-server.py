"""Serve an isolated T21 browser fixture with the real checkpoint and memory routes."""

import os
import sys
from pathlib import Path
from time import sleep

from agent_system.core.llm.client import FakeLLM, LLMTimeoutError
from agent_system.interfaces import adapter, server
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig
from tests.feature_support import LocalBackend, ScriptedPlanner, ScriptedProposer


def main() -> None:
    runtime = Path(os.environ["T21_FIXTURE_ROOT"]).resolve(strict=True)

    class OneOutagePerTask(ScriptedProposer):
        def __init__(self) -> None:
            super().__init__()
            self.failed_once: set[Path] = set()

        def propose(self, plan, step, workspace, **kwargs):
            # Leave time for a live checkpoint read, then block step two once per task.
            if step.id == "S1":
                sleep(2)
            if step.id == "S2" and workspace not in self.failed_once:
                self.failed_once.add(workspace)
                raise LLMTimeoutError("Simulated provider timeout")
            return super().propose(plan, step, workspace, **kwargs)
    agent = FeatureAgent(
        FakeLLM(["{}"]),
        planner=ScriptedPlanner(2),
        proposer=OneOutagePerTask(),
        backend_factory=LocalBackend,
        config=FeatureAgentConfig(workspaces_dir=runtime / "workspaces", checkpoint_path=runtime / "tasks.db"),
    )

    # Supply scripted boundaries to T08 while using the production HTTP handlers.
    server.call_feature_task = lambda body, **_: adapter.call_feature_task(body, agent=agent)
    server.call_task_status = lambda task_id: adapter.call_task_status(task_id, agent=agent)
    server.call_resume_task = lambda task_id: adapter.call_resume_task(task_id, agent=agent)
    server.run_server(host="127.0.0.1", port=int(sys.argv[1]))


if __name__ == "__main__":
    main()
