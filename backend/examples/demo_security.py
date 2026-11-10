"""Offline approval demo; all file operations happen in a temporary workspace.

Run from backend/: uv run python examples/demo_security.py --decision edit
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.policy import SecurityPolicy
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decision", choices=["approve", "reject", "edit"], default="reject")
    args = parser.parse_args()
    run_id = f"security-demo-{uuid4()}"
    audit = AuditLogger()

    with TemporaryDirectory(prefix="hitl-demo-") as directory:
        root = Path(directory)
        (root / "draft.txt").write_text("Temporary demo content\n", encoding="utf-8")
        policy = SecurityPolicy(root)
        registry = ToolRegistry(root, run_id=run_id, audit_logger=audit)

        def rename_file(payload):
            for value in (payload["source"], payload["destination"]):
                if reason := policy.check_path(value):
                    return {"success": False, "error": reason}
            (root / payload["source"]).rename(root / payload["destination"])
            return {"success": True, "file_path": payload["destination"]}

        registry.register("rename_file", rename_file)
        graph = registry.build_tool_graph("rename_file", checkpointer=InMemorySaver())
        config = {"configurable": {"thread_id": run_id}}
        action = registry.action("rename_file", {"source": "draft.txt", "destination": "reviewed.txt"})
        paused = graph.invoke({"action": action.model_dump(mode="json"), "run_id": run_id}, config)
        request = paused["__interrupt__"][0].value
        assert (root / "draft.txt").exists(), "The tool must not execute before approval"
        print("Approval request:", json.dumps(request, ensure_ascii=False, indent=2))

        response = {"decision": args.decision, "request_id": request["request_id"]}
        if args.decision == "edit":
            response["payload"] = {"input": {"source": "draft.txt", "destination": "user_edited.txt"}, "kwargs": {}}
        done = graph.invoke(Command(resume=response), config)
        print("Result:", json.dumps(done["result"], ensure_ascii=False))
        print("Workspace files:", ", ".join(p.name for p in root.iterdir()))
        if args.decision == "reject":
            retry = registry.call("rename_file", {"source": "draft.txt", "destination": "reviewed.txt"})
            assert not retry.success and (root / "draft.txt").exists()
            print("Repeated action blocked:", retry.error)
    print("Audit:", audit.path)
    print("Run ID:", run_id)


if __name__ == "__main__":
    main()
