"""Show the real default behavior before T03 is installed (no API key required)."""

import json
from pathlib import Path

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixRequest


def main() -> int:
    sample = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "sample_repo"
    llm = FakeLLM(["This response must never be requested without T03."])
    result = BugFixAgent(llm).run(BugFixRequest(issue=IssueRequest(
        title="Investigate a calculator bug",
        description="Use the isolated workspace and reproduce the failure before editing.",
        repo_path=str(sample),
    )))
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
    assert result.status == "blocked" and result.stop_reason == "missing_t03"
    assert llm.call_count == 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
