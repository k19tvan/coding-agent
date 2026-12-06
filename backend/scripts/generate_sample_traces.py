"""Generate offline sample traces (UC-01 issue triage, UC-02 repository Q&A) into traces/samples/.

Usage: PYTHONBREAKPOINT=0 .venv/bin/python scripts/generate_sample_traces.py

The offline LLM reports no usage, so token counts here are a rough estimate (characters / 4) priced
as `gpt-4o-mini`. They only demonstrate the trace format; real runs record provider-reported usage.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
SAMPLES = BACKEND.parent / "traces" / "samples"
sys.path.insert(0, str(BACKEND / "src"))
os.environ["TRACE_DIR"] = str(SAMPLES)
os.environ["AGENT_CHECKPOINT_DB"] = str(BACKEND / ".sample_checkpoints.db")

from agent_system.core.contracts import IssueRequest  # noqa: E402
from agent_system.orchestrator import ChatTurn, run_chat_turn  # noqa: E402
from agent_system.orchestrator.offline import OfflineAssistantLLM  # noqa: E402
from agent_system.orchestrator.process import process_issue  # noqa: E402


class EstimatedUsageLLM(OfflineAssistantLLM):
    model = "gpt-4o-mini"

    def complete(self, messages, response_schema=None):
        response = super().complete(messages, response_schema)
        response.model = self.model
        prompt = sum(len(m.content) for m in messages) // 4
        response.usage = {"prompt_tokens": prompt, "completion_tokens": len(response.text) // 4}
        return response


def main() -> None:
    repo = str(BACKEND / "tests" / "fixtures" / "sample_repo")
    if SAMPLES.exists():
        shutil.rmtree(SAMPLES)
    llm = EstimatedUsageLLM()
    uc01 = process_issue(
        IssueRequest(
            title="Add CSV export",
            description="Users need to export the report table as a CSV file from the reports page.",
            repo_path=repo,
        ),
        thread_id="sample-uc01",
        llm=llm,
    )
    uc02 = run_chat_turn(
        ChatTurn(user_text="Where is the main entry point of this repository?", history=[], repo_path=repo),
        llm=llm,
        thread_id="sample-uc02",
    )
    print("UC-01:", uc01.status, uc01.run_id)
    print("UC-02:", uc02.route, uc02.run_id)
    Path(os.environ["AGENT_CHECKPOINT_DB"]).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
