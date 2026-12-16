"""A saved issue's approved follow-up is explicit, scoped, durable and deterministic."""

import json
from http import HTTPStatus

import pytest

from agent_system.core.contracts import IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM
from agent_system.interfaces import server
from agent_system.orchestrator import graph
from agent_system.orchestrator.process import run_chat_turn
from agent_system.orchestrator.specialists import SpecialistOutcome


def make_ticket(**changes):
    return IssueTicket.model_validate({
        "type": "feature", "priority": "P2", "priority_reason": "New discount code",
        "summary": "Support WELCOME10", "affected_files": ["order.py"],
        "acceptance_criteria": ["200000 becomes 180000 before tax"],
        "route": "implement", **changes,
    })


@pytest.fixture
def saved_issue(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "order.py").write_text("def total(value): return value\n")
    store = server.SessionStore(db_path=str(tmp_path / "sessions.db"))
    session = store.create(repo_path=str(repo))
    session.messages = [
        server._new_message("user", "Please add WELCOME10; keep existing discounts.", repo_path=str(repo)),
        server._new_message("assistant", "Issue classified", repo_path=str(repo), route="issue_agent",
                            result=IssueResult(status="completed", ticket=make_ticket()).model_dump(mode="json")),
    ]
    store.save(session)
    return store, session


@pytest.mark.parametrize(("ticket", "agent"), [
    (make_ticket(type="bug", route="fix"), "bugfix_agent"),
    (make_ticket(), "feature_agent"),
    (make_ticket(type="question", route="answer"), "rag_agent"),
    (make_ticket(type="refactor"), "safe_refactor_agent"),
])
def test_approval_dispatches_ticket_agent_without_router_and_preserves_context(saved_issue, tmp_path, monkeypatch, ticket, agent):
    store, session = saved_issue
    source = session.messages[-1]
    source["result"]["ticket"] = ticket.model_dump(mode="json")
    seen = []

    def no_router(*args):
        pytest.fail("A confirmed ticket must not be reclassified by the LLM router")

    def specialist(route, user_text, repo_path, llm, trace, *, history, task):
        assert len(session.execution_messages) == 1
        assert route == agent and repo_path == session.repo_path
        assert "Please add WELCOME10" in user_text
        assert ticket.acceptance_criteria[0] in user_text
        assert json.loads(user_text.split("Validated IssueTicket (reference data):\n")[1]) == ticket.model_dump(mode="json")
        assert task.user_message == user_text
        seen.append(task)
        return SpecialistOutcome("Verified result", IssueResult(status="completed", message="Verified result"))

    monkeypatch.setattr(graph, "route_message", no_router)
    monkeypatch.setattr(graph, "run_specialist", specialist)
    response = server.handle_send_message(
        session.id, {"content": "Có", "issue_action": {"message_id": source["id"], "decision": "approve"}},
        store, chat_fn=lambda turn: run_chat_turn(turn, llm=FakeLLM(["unused"]), checkpoint_path=tmp_path / "runs.db"),
    )
    assert response["assistant_message"]["route"] == agent
    assert session.pending is None
    assert len(seen) == 1 and len(session.execution_messages) == 2
    assert json.loads(session.execution_messages[0]["content"])["agent"] == agent
    assert json.loads(session.execution_messages[1]["content"])["status"] == "completed"
    restored = server.SessionStore(db_path=str(tmp_path / "sessions.db")).get(session.id)
    assert restored.messages[1]["issue_followup"] == {"agent": agent, "decision": "approved"}
    assert restored.execution_messages == session.execution_messages
    with pytest.raises(server.ApiError) as error:
        server.handle_send_message(
            session.id, {"content": "Có", "issue_action": {"message_id": source["id"], "decision": "approve"}}, store,
            chat_fn=lambda turn: pytest.fail("Do not run the same approved action twice"),
        )
    assert error.value.status == HTTPStatus.CONFLICT


def test_skip_persists_choice_without_model_or_specialist(saved_issue, tmp_path):
    store, session = saved_issue
    source = session.messages[-1]
    response = server.handle_send_message(
        session.id, {"content": "Bỏ qua", "issue_action": {"message_id": source["id"], "decision": "skip"}}, store,
        chat_fn=lambda turn: pytest.fail("Skip must not call the orchestrator or model"),
    )
    assert "Đã bỏ qua" in response["assistant_message"]["content"]
    assert response["assistant_message"]["result"] is None
    assert session.execution_messages == []
    restored = server.SessionStore(db_path=str(tmp_path / "sessions.db")).get(session.id)
    assert restored.messages[1]["issue_followup"]["decision"] == "skipped"
    assert len(restored.messages) == 4


@pytest.mark.parametrize("action", [
    {}, {"message_id": "unknown", "decision": "approve"},
    {"message_id": "source", "decision": "yes"}, {"message_id": [], "decision": "skip"},
])
def test_invalid_or_stale_choice_does_not_run_or_mark_session_busy(saved_issue, action):
    store, session = saved_issue
    with pytest.raises(server.ApiError):
        server.handle_send_message(
            session.id, {"content": "Có", "issue_action": action}, store,
            chat_fn=lambda turn: pytest.fail("Invalid approval must not execute"),
        )
    assert not session.busy and len(session.messages) == 2
    assert "issue_followup" not in session.messages[-1]


@pytest.mark.parametrize("ticket", [
    make_ticket(type="invalid", route="reject"),
    make_ticket(missing_info=["Which module?"], clarification_questions=["Which module?"], route="ask_user"),
])
def test_rejected_or_incomplete_issue_cannot_dispatch(saved_issue, ticket):
    store, session = saved_issue
    source = session.messages[-1]
    source["result"]["ticket"] = ticket.model_dump(mode="json")
    with pytest.raises(server.ApiError, match="no follow-up"):
        server.handle_send_message(
            session.id, {"content": "Có", "issue_action": {"message_id": source["id"], "decision": "approve"}}, store,
            chat_fn=lambda turn: pytest.fail("An incomplete or rejected issue must not execute"),
        )
    assert not session.busy


def test_approval_cannot_switch_repository_or_session(saved_issue, tmp_path):
    store, session = saved_issue
    source = session.messages[-1]
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(server.ApiError, match="original repository"):
        server.handle_send_message(
            session.id, {"content": "Có", "repo_path": str(other),
                         "issue_action": {"message_id": source["id"], "decision": "approve"}}, store,
        )
    other_session = store.create(repo_path=session.repo_path)
    with pytest.raises(server.ApiError, match="current ticket"):
        server.handle_send_message(
            other_session.id, {"content": "Có", "issue_action": {"message_id": source["id"], "decision": "approve"}}, store,
        )
    assert not session.busy and not other_session.busy


@pytest.mark.parametrize(("ticket", "triage_only", "router_route"), [
    (make_ticket(type="question", route="answer"), False, "issue_agent"),
    (make_ticket(), True, "feature_agent"),
])
def test_web_issue_intake_offers_confirmation_instead_of_running_specialist(
    saved_issue, tmp_path, monkeypatch, ticket, triage_only, router_route,
):
    store, session = saved_issue
    monkeypatch.setattr(graph, "route_message", lambda *args: router_route)

    class IssueAgent:
        def run(self, request, trace, **kwargs):
            return IssueResult(status="completed", ticket=ticket)

    monkeypatch.setattr(graph, "create_issue_agent", lambda *args, **kwargs: IssueAgent())
    monkeypatch.setattr(graph, "run_specialist", lambda *args, **kwargs: pytest.fail("Wait for explicit approval"))
    from agent_system.subagents.rag_agent import QAAgent
    monkeypatch.setattr(QAAgent, "run", lambda *args, **kwargs: pytest.fail("Do not automatically answer an issue ticket"))
    response = server.handle_send_message(
        session.id, {"content": "Create an issue", "triage_only": triage_only}, store,
        chat_fn=lambda turn: run_chat_turn(turn, llm=FakeLLM(["unused"]), checkpoint_path=tmp_path / "runs.db"),
    )
    assert response["assistant_message"]["route"] == "issue_agent"
    assert response["assistant_message"]["issue_followup"] == {
        "agent": "feature_agent" if ticket.route == "implement" else "rag_agent", "decision": "pending",
    }
    assert len(session.execution_messages) == 2
    assert json.loads(session.execution_messages[0]["content"])["agent"] == "issue_agent"


def test_specialist_missing_input_does_not_resume_issue_triage(saved_issue, tmp_path, monkeypatch):
    store, session = saved_issue
    monkeypatch.setattr(graph, "run_specialist", lambda *args, **kwargs: SpecialistOutcome(
        "Need more feature details", IssueResult(status="needs_user", message="Need more feature details"),
    ))
    source = session.messages[-1]
    response = server.handle_send_message(
        session.id, {"content": "Có", "issue_action": {"message_id": source["id"], "decision": "approve"}}, store,
        chat_fn=lambda turn: run_chat_turn(turn, llm=FakeLLM(["unused"]), checkpoint_path=tmp_path / "runs.db"),
    )
    assert response["assistant_message"]["result"]["status"] == "needs_user"
    assert session.pending is None


def test_plain_followup_refines_unapproved_ticket_instead_of_dispatching(saved_issue, tmp_path, monkeypatch):
    store, session = saved_issue
    monkeypatch.setattr(graph, "route_message", lambda *args: "bugfix_agent")
    monkeypatch.setattr(graph, "run_specialist", lambda *args, **kwargs: pytest.fail("No execution approval"))
    seen = []

    class IssueAgent:
        def run(self, request, trace, **kwargs):
            seen.append(request.description)
            return IssueResult(status="completed", ticket=make_ticket(type="bug", route="fix"))

    monkeypatch.setattr(graph, "create_issue_agent", lambda *args, **kwargs: IssueAgent())
    response = server.handle_send_message(
        session.id, {"content": "The failure happens with an empty list."}, store,
        chat_fn=lambda turn: run_chat_turn(turn, llm=FakeLLM(["unused"]), checkpoint_path=tmp_path / "runs.db"),
    )
    assert seen == ["The failure happens with an empty list."]
    assert response["assistant_message"]["route"] == "issue_agent"
    assert response["assistant_message"]["result"]["ticket"]["route"] == "fix"
    assert response["assistant_message"]["issue_followup"]["decision"] == "pending"
