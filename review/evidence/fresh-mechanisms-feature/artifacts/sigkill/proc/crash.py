
import os, signal, sys
from pathlib import Path
sys.path.insert(0, '/workspace/uit/nhom-20/backend')
from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig, FeatureTaskRequest
from tests.feature_support import LocalBackend, ScriptedPlanner, ScriptedProposer

root, mode, journal = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
kill_after = int(sys.argv[4])
counter = {"applied": 0}

def after_apply():
    counter["applied"] += 1
    if mode == "crash" and counter["applied"] == kill_after:
        os.kill(os.getpid(), signal.SIGKILL)

agent = FeatureAgent(
    FakeLLM(["{}"]),
    backend_factory=lambda workspace, run_id: LocalBackend(workspace, journal=journal, after_apply=after_apply),
    planner=ScriptedPlanner(5), proposer=ScriptedProposer(journal),
    config=FeatureAgentConfig(workspaces_dir=root / "ws", checkpoint_path=root / "cp.db"),
)
if mode == "crash":
    agent.start(FeatureTaskRequest(issue=IssueRequest(title="t", description="d", repo_path=str(root / "repo"))), "kill-1")
else:
    report = agent.resume("kill-1")
    print(report.status)
