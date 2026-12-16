"""Real T03 sandbox and checks, scripted reviewer and coder responses."""
import json

import pytest

from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator.handoff import review_delivery
from agent_system.subagents.reviewer_agent import ReviewerAgent
from agent_system.subagents.issue_agent.tools.run_tests import _unshare_works

PATCH = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return abs(a + b)
"""
APPROVE = {"verdict": "approve", "findings": []}
REJECT = {"verdict": "request_changes", "findings": [
    {"file": "calc.py", "line": 2, "rule": "negative", "severity": "high",
     "message": "Negative sums become positive", "suggestion": "Remove abs"}]}


def delivery(root, new, verdict=APPROVE, path="calc.py"):
    (root / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (root / "test_calc.py").write_text("from calc import add\ndef test_add():\n    assert add(-3, 2) == -1\n")
    trace = TraceRecorder("coord")
    review_llm = FakeLLM([REJECT, verdict])
    reviewer = ReviewerAgent(root, llm=review_llm, trace=trace)
    coder = FakeLLM([{"edits": [{"path": path, "replacements": [{"old": "abs(a + b)", "new": new}]}]}])
    context = "Fix signed addition; preserve negative results."
    result = review_delivery(root, PATCH, trace, coder=coder, reviewer=reviewer,
                             task_context=context)
    assert all(json.loads(call[-1].content.splitlines()[-1])["task_context"] == context
               for call in review_llm.calls)
    assert json.loads(coder.calls[0][-1].content)["task_context"] == context
    assert (root / "calc.py").read_text().endswith("return a - b\n")
    return result, [e["step"] for e in trace.steps]


@pytest.mark.skipif(not _unshare_works(), reason="Requires isolated T03 test execution")
@pytest.mark.parametrize("verdict,status", [(APPROVE, "approved"), (REJECT, "needs_human")])
def test_revision_replays_and_retests_same_base(tmp_path, verdict, status):
    result, events = delivery(tmp_path, "a + b", verdict)
    assert result.outcome.status == status, events
    assert result.tests.passed
    assert "+    return a + b" in result.diff and "-    return a - b" in result.diff
    assert events.count("review_request") == 2 and events.count("coder_revision") == 1
    assert events.index("revision_tested") < events.index("review_request", 1)
    assert ("human_handoff" in events) == (status == "needs_human")


@pytest.mark.parametrize("path", ["calc.py", "test_calc.py", "../other.py"])
def test_failing_or_out_of_scope_revision_never_replaces_diff(tmp_path, path):
    result, events = delivery(tmp_path, "0", path=path)
    assert result.outcome.status == "needs_human"
    assert result.diff == PATCH and result.tests is None and events.count("review_request") == 1
