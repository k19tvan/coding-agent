"""Generate sanitized HITL records against a no-op executor in an isolated workspace."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.security.hitl_gate import HITLGate
from agent_system.core.security.policy import Action, SecurityPolicy


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        audit = AuditLogger(Path(directory) / "audit.jsonl")
        calls = []

        def simulate(action):
            calls.append(action.action_type)
            return {"success": True}

        gate = HITLGate(SecurityPolicy(directory), audit)
        graph = gate.build_graph(simulate, checkpointer=InMemorySaver())
        for decision in ("approve", "reject"):
            run = f"demo-{decision}"
            config = {"configurable": {"thread_id": run}}
            action = Action(action_type="git_commit", payload={"message": "demo"})
            state = graph.invoke({"action": action.model_dump(), "run_id": run,
                                  "requester": "demo-agent"}, config)
            request = state["__interrupt__"][0].value
            graph.invoke(Command(resume={"decision": decision, "approver": "demo-reviewer",
                                         "request_id": request["request_id"]}), config)
            if calls != ["git_commit"]:
                raise RuntimeError("Expected one simulated execution across both decisions")
        rows = [{k: v for k, v in record.items() if k not in ("previous_hash", "hash", "scope")}
                for record in audit.records()]
        for row in rows:
            row["scope"] = "<temporary workspace>"
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
