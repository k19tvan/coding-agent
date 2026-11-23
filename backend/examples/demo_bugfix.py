"""Run T07 with real T03 tools in a fresh copy; default demo needs no API key.

For a live repository run, supply --repo, --title and --description and configure
LLM_* environment variables. The source checkout is never edited.
"""

import argparse
import json
import tempfile
from pathlib import Path

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM, create_llm_client
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixRequest
from agent_system.subagents.bugfix_agent.backend import T03RepairBackend
from agent_system.subagents.issue_agent.tools.workspace import Workspace


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--title")
    parser.add_argument("--description")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.repo and (not args.title or not args.description):
        parser.error("--repo requires --title and --description")
    demo_source = None
    if args.repo:
        source = args.repo
        llm = create_llm_client()
    else:
        demo_source = tempfile.TemporaryDirectory(prefix="uc03-demo-source-")
        source = Path(demo_source.name)
        (source / "calc.py").write_text("def add(a, b):\n    return a - b\n")
        (source / "tests").mkdir()
        (source / "tests/test_calc.py").write_text(
            "from calc import add\ndef test_add():\n    assert add(1, 2) == 3\n"
        )
        llm = FakeLLM([
            {"root_cause": "add subtracts instead of adding", "files": ["calc.py"],
             "evidence": ["calc.py:L1"]},
            {"diff": "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"},
        ])
    workspace = Workspace.create(source)
    from uuid import uuid4
    run_id = uuid4().hex[:12]
    backend = T03RepairBackend(workspace.root, run_id)
    request = BugFixRequest(issue=IssueRequest(
        title=args.title or "Bug in calc.py add",
        description=args.description or "calc.py add(1, 2) returns -1 instead of 3",
        repo_path=str(workspace.root),
    ))
    from agent_system.core.trace import TraceRecorder
    report = BugFixAgent(llm, backend).run(request, TraceRecorder(run_id))
    output = args.out or workspace.root.parent / "bugfix-report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n")
    print(f"{report.status}: {report.stop_reason}\nWorkspace: {workspace.root}\nReport: {output}")
    if demo_source:
        demo_source.cleanup()
    # Preserve the isolated result for review, even after a controlled failure.
    return 0 if report.status == "success" else 2 if report.status in {"blocked", "needs_user"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
