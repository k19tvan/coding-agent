import json

import pytest

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM
from agent_system.interfaces.cli import run_cli
from agent_system.orchestrator.issue_routes import dispatch_ticket
from agent_system.orchestrator.process import get_llm_client


def ticket(route):
    kind = {"answer": "question", "fix": "bug", "implement": "feature", "reject": "invalid",
            "ask_user": "bug"}[route]
    return IssueResult(run_id="route-test", status="needs_user" if route == "ask_user" else "completed",
        ticket=IssueTicket(type=kind, priority="P2", priority_reason="test", route=route,
            summary="Outside scope", clarification_questions=["Which input?"] if route == "ask_user" else []))


@pytest.fixture
def request_data(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    repo = tmp_path / "target"
    repo.mkdir()
    return IssueRequest(title="Test", description="Test issue", repo_path=str(repo))


@pytest.mark.parametrize(("route","expected"), [
    ("fix","needs_user"), ("answer","needs_user"), ("ask_user","needs_user"),
    ("reject","rejected"), ("implement","unsupported")])
def test_no_dispatch_without_authority(request_data, route, expected):
    out = dispatch_ticket(request_data, ticket(route), llm=FakeLLM(["unused"]))
    assert out.status == expected
    assert all(s["step"] != "route_dispatch" for s in out.triage.trace)


def test_invalid_path_cannot_start_confirmed_repair(request_data):
    triage = ticket("fix")
    triage.ticket.affected_files = ["missing.py"]
    out = dispatch_ticket(request_data, triage, llm=FakeLLM(["unused"]), confirmed=True)
    assert out.status == "failed"
    assert "bugfix_start" not in {s["step"] for s in out.triage.trace}


@pytest.mark.parametrize("status", ["needs_user", "completed"])
def test_pending_tool_approval_blocks_dispatch(request_data, status):
    triage = ticket("fix")
    triage.status = status
    triage.approval_requests = [{"tool": "apply_patch"}]
    out = dispatch_ticket(request_data, triage, llm=FakeLLM(["unused"]), confirmed=True)
    assert out.status == "needs_user"
    assert out.triage.approval_requests == triage.approval_requests
    assert out.repair is None


def test_post_triage_confirmation_defaults_to_no(request_data, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda: "")
    code = run_cli(["-t", "Test", "-d", "Test issue", "--repo", request_data.repo_path,
                    "--confirm-route", "--json"], processor=lambda req: ticket("fix"))
    assert code != 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "needs_user" and out["repair"] is None


def test_real_answer_shares_trace(sample_repo_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "logs"))
    req = IssueRequest(title="calculate_total", description="calculate_total", repo_path=str(sample_repo_dir))
    out = dispatch_ticket(req, ticket("answer"), llm=get_llm_client(), confirmed=True)
    assert out.status == "completed" and out.citations
    steps = [s["step"] for s in out.triage.trace]
    assert steps.index("route_dispatch") < steps.index("rag_qa_start") < steps.index("route_outcome")
    assert steps[-1] == "run_summary"


def test_confirmed_fix_repairs_only_workspace_copy(request_data, monkeypatch):
    from pathlib import Path

    from agent_system.orchestrator import issue_routes
    from agent_system.subagents.bugfix_agent.backend import T03RepairBackend

    root = Path(request_data.repo_path)
    source = "def add(a, b):\n    return a - b\n"
    (root / "calc.py").write_text(source)
    (root / "tests").mkdir()
    (root / "tests/test_calc.py").write_text(
        "from calc import add\ndef test_add():\n    assert add(1, 2) == 3\n"
    )
    request_data.title = "Bug in calc.py add"
    request_data.description = "calc.py add(1, 2) returns -1 instead of 3"
    diff = "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n+    return a + b\n"
    llm = FakeLLM([{"root_cause": "add subtracts", "files": ["calc.py"],
                    "evidence": ["calc.py:L1"]}, {"diff": diff}])
    monkeypatch.setattr(issue_routes, "create_backend", lambda path, run_id:
                        T03RepairBackend(path, run_id, require_network_namespace=False))
    out = dispatch_ticket(request_data, ticket("fix"), llm=llm, confirmed=True)
    assert out.status == "completed", out.repair
    assert out.repair.diff == diff and out.repair.full_suite.passed
    assert (root / "calc.py").read_text() == source
