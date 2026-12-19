"""Feature agent entry points: orchestrator dispatch, adapter errors, CLI commands and HTTP routes."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from agent_system.core.contracts import IssueRequest, IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM
from agent_system.interfaces import server
from agent_system.interfaces.adapter import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    call_feature_task,
    call_resume_task,
    call_task_status,
)
from agent_system.interfaces.cli import _run_cli
from agent_system.interfaces.server import ApiError, handle_create_task
from agent_system.interfaces.task_cli import render_report
from agent_system.orchestrator.feature import dispatch_implement
from agent_system.subagents.feature_agent import FeatureAgent, FeatureAgentConfig
from tests.feature_support import LocalBackend, ScriptedPlanner, ScriptedProposer, make_repo


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path / "repo")


@pytest.fixture
def agent(tmp_path):
    return FeatureAgent(
        FakeLLM(["{}"]), backend_factory=lambda workspace, run_id: LocalBackend(workspace),
        planner=ScriptedPlanner(2), proposer=ScriptedProposer(),
        config=FeatureAgentConfig(workspaces_dir=tmp_path / "ws", checkpoint_path=tmp_path / "cp.db"),
    )


def ticket(route):
    return IssueTicket(
        type="feature", priority="P2", priority_reason="requested", route=route,
        affected_files=["feature/log.py"], acceptance_criteria=["lists every step"],
    )


def triage(route="implement", **overrides):
    return IssueResult(status="completed", ticket=ticket(route), run_id="r1", **overrides)


def issue(repo):
    return IssueRequest(title="Add logging", description="Log each step", repo_path=str(repo))


def test_dispatch_requires_a_completed_confirmed_implement_route(repo, agent):
    llm = FakeLLM(["{}"])
    for result in (triage("fix"), triage("answer"), IssueResult(status="needs_user"),
                   triage(approval_requests=[{"tool": "x"}])):
        outcome = dispatch_implement(result, issue(repo), llm=llm, confirmed=True, agent=agent)
        assert outcome.task is None and "No completed implement route" in outcome.message
    unconfirmed = dispatch_implement(triage(), issue(repo), llm=llm, agent=agent)
    assert unconfirmed.task is None and "Confirm" in unconfirmed.message


def test_dispatch_seeds_the_request_from_the_ticket(repo, agent):
    captured = {}

    class Spy(ScriptedPlanner):
        def plan(self, request, workspace, trace):
            captured["request"] = request
            return super().plan(request, workspace, trace)

    agent.planner = Spy(2)
    outcome = dispatch_implement(triage(), issue(repo), llm=FakeLLM(["{}"]), confirmed=True, task_id="d1", agent=agent)
    assert outcome.task.status == "completed" and outcome.message == "all_steps_done"
    assert captured["request"].acceptance_criteria == ["lists every step"]
    assert captured["request"].affected_files == ["feature/log.py"]


def test_adapter_validates_input_and_maps_task_errors(repo, agent):
    for payload in ({}, {"title": " "}, {"title": "t", "repo_path": str(repo / "nope")},
                    {"title": "t", "repo_path": str(repo), "task_id": 5},
                    {"title": "t", "repo_path": str(repo), "acceptance_criteria": "text"}):
        with pytest.raises(InvalidInputError):
            call_feature_task(payload, agent=agent)
    with pytest.raises(InvalidInputError):
        call_feature_task({"title": "t", "repo_path": str(repo), "task_id": "../bad"}, agent=agent)
    with pytest.raises(NotFoundError):
        call_resume_task("missing", agent=agent)
    with pytest.raises(NotFoundError):
        call_task_status("missing", agent=agent)

    report = call_feature_task({"title": "Add logging", "repo_path": str(repo), "task_id": "ad-1"}, agent=agent)
    assert report["status"] == "completed" and report["plan"]["steps"][0]["status"] == "done"
    with pytest.raises(ConflictError):
        call_feature_task({"title": "Add logging", "repo_path": str(repo), "task_id": "ad-1"}, agent=agent)
    assert call_task_status("ad-1", agent=agent)["plan"] == report["plan"]
    assert call_resume_task("ad-1", agent=agent)["resumed"] is False


def test_cli_implement_status_and_resume(repo, agent, capsys):
    from agent_system.interfaces.task_cli import run_task_command

    code = run_task_command(["implement", "-t", "Add logging", "-r", str(repo), "--task-id", "cli-1", "--json"],
                            agent=agent)
    assert code == 0
    assert json.loads(capsys.readouterr().out)["status"] == "completed"
    assert run_task_command(["task-status", "cli-1"], agent=agent) == 0
    text = capsys.readouterr().out
    assert "Task cli-1: completed" in text and "[  done] S1" in text
    assert run_task_command(["resume", "cli-1", "--json"], agent=agent) == 0
    capsys.readouterr()
    assert run_task_command(["resume", "ghost"], agent=agent) == 1
    assert "No saved task" in capsys.readouterr().err
    assert run_task_command(["implement"], agent=agent) == 1
    assert run_task_command(["implement", "-t", "x", "-r", str(repo / "none")], agent=agent) == 1


def test_cli_routes_task_commands_before_the_legacy_parser(monkeypatch):
    seen = []
    monkeypatch.setattr("agent_system.interfaces.task_cli.run_task_command", lambda argv: seen.append(argv) or 7)
    assert _run_cli(["resume", "abc"]) == 7 and seen == [["resume", "abc"]]


def test_render_report_marks_blocked_tasks_for_resume():
    text = render_report({
        "task_id": "t", "status": "blocked", "stop_reason": "provider_unavailable", "detail": "timeout",
        "plan": {"goal": "g", "steps": [{"id": "S1", "title": "a", "status": "done"},
                                         {"id": "S2", "title": "b", "status": "doing"}]},
        "next_steps": ["Run `issue-agent resume t` to continue from the last checkpoint."],
    })
    assert "blocked (provider_unavailable)" in text and "[ doing] S2" in text and "resume t" in text


def test_server_handler_rejects_bad_bodies_and_bridge_paths(repo, agent):
    with pytest.raises(ApiError):
        handle_create_task([])
    with pytest.raises(ApiError) as bridge:
        handle_create_task({"title": "t", "repo_path": "bridge://abc"})
    assert bridge.value.code == "bridge_task_unsupported"
    out = handle_create_task({"title": "Add logging", "repo_path": str(repo), "task_id": "srv-1"}, agent=agent)
    assert out["status"] == "completed"


@pytest.fixture
def http_server(monkeypatch, agent):
    # Inject the isolated agent, keeping the real HTTP handlers and session plumbing.
    monkeypatch.setattr("agent_system.interfaces.adapter._feature_agent", lambda configured: agent)
    monkeypatch.setattr(server.Handler, "store", server.SessionStore())
    monkeypatch.setattr(server, "_task_patch_backups", {})
    httpd = server.create_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(base, method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_http_apply_and_revert_file_created_then_edited(http_server, repo):
    status, session = call(http_server, "POST", "/api/sessions", {"repo_path": str(repo)})
    assert status == 200
    context = {"session_id": session["id"]}
    task = "/api/tasks/create-edit"
    target = repo / "feature/log.py"
    status, report = call(http_server, "POST", "/api/tasks", {
        **context, "title": "Add logging", "repo_path": str(repo), "task_id": "create-edit",
    })
    assert status == 200 and report["status"] == "completed"
    assert not target.exists()

    def session_task():
        status, detail = call(http_server, "GET", "/api/sessions/" + session["id"])
        assert status == 200 and len(detail["messages"]) == 2
        return detail["messages"][1]["result"]["feature_task"]

    assert not session_task()["applied"]
    status, applied = call(http_server, "POST", task + "/apply", {**context, "confirmed": True})
    assert status == 200, applied
    assert applied["files"] == ["feature/log.py"]
    assert target.read_text().splitlines() == ["STEP S1", "STEP S2"]
    assert session_task()["backup_id"] == applied["backup_id"]

    status, restored = call(http_server, "POST", task + "/revert", {
        **context, "confirmed": True, "backup_id": applied["backup_id"],
    })
    assert status == 200 and restored["reverted"]
    assert not target.exists()
    assert session_task()["reverted"] and not server._task_patch_backups


def test_http_task_lifecycle(http_server, repo):
    status, created = call(http_server, "POST", "/api/tasks",
                           {"title": "Add logging", "repo_path": str(repo), "task_id": "http-1"})
    assert status == 200 and created["status"] == "completed"
    status, saved = call(http_server, "GET", "/api/tasks/http-1")
    assert status == 200 and saved["plan"]["goal"] == created["plan"]["goal"]
    status, resumed = call(http_server, "POST", "/api/tasks/http-1/resume", {})
    assert status == 200 and resumed["status"] == "completed"
    assert call(http_server, "GET", "/api/tasks/ghost")[0] == 404
    assert call(http_server, "POST", "/api/tasks/ghost/resume", {})[0] == 404
    assert call(http_server, "POST", "/api/tasks", {"title": "t", "repo_path": str(repo), "task_id": "http-1"})[0] == 409
    assert call(http_server, "POST", "/api/tasks", {"description": "no title", "repo_path": str(repo)})[0] == 400
    assert call(http_server, "GET", "/api/tasks/a/b")[0] == 404
    assert call(http_server, "POST", "/api/tasks/x/other", {})[0] == 404
