"""Exercise per-workspace QA history without a network or provider credentials."""

import pytest

from agent_system.core.contracts import IssueResult, IssueTicket
from agent_system.core.llm.client import FakeLLM
from agent_system.interfaces import server
from agent_system.orchestrator import ChatTurn, run_chat_turn
from agent_system.orchestrator import graph
from agent_system.orchestrator.compaction import SECTIONS, CompactionPolicy
from agent_system.orchestrator.process import ChatOutcome
from agent_system.orchestrator.router import HISTORY_CONTEXT_MESSAGES, RAG
from agent_system.subagents import rag_agent


@pytest.mark.parametrize("route", ["rag", "issue"])
def test_live_overview_uses_router_and_passes_compacted_history_once(tmp_path, monkeypatch, route):
    class Triage:
        def run(self, request, trace, **kwargs):
            ticket = IssueTicket(type="question", priority="P3", priority_reason="Inquiry", route="answer")
            return IssueResult(status="completed", ticket=ticket, run_id=trace.run_id, trace=trace.steps)

    calls = []

    def answer(self, request, trace, *, history):
        calls.append((request.description, history))
        trace.add("rag_qa_start")
        return IssueResult(status="completed", message="Answer", run_id=trace.run_id, trace=trace.steps)

    monkeypatch.setattr(graph, "create_issue_agent", lambda *args, **kwargs: Triage())
    monkeypatch.setattr(rag_agent.QAAgent, "run", answer)
    summary = dict.fromkeys(SECTIONS, "None recorded") | {"Goal": "Understand the Atlas parser"}
    llm = FakeLLM([summary, {"route": route}])
    llm.name = "test-live"
    question = "Dự án này làm gì?"
    history = [{"role": "user", "content": "Earlier question " * 120}]
    outcome = run_chat_turn(
        ChatTurn(question, history, str(tmp_path)), llm=llm, checkpoint_path=tmp_path / "turn.db",
        compaction=CompactionPolicy(context_window=300),
    )

    assert llm.call_count == 2
    assert "[ROUTER]" in llm.calls[1][0].content
    assert outcome.reply == "Answer" and len(calls) == 1
    assert calls[0][0] == question
    assert "Understand the Atlas parser" in calls[0][1][0]["content"]
    assert "Earlier question" not in calls[0][1][0]["content"]
    assert sum(step["step"] == "rag_qa_start" for step in outcome.trace) == 1
    assert outcome.trace[-1]["step"] == "run_summary"


def test_chat_and_ask_share_only_the_selected_repository_history(tmp_path, monkeypatch):
    first, second = tmp_path / "left" / "app", tmp_path / "right" / "app"
    for path in (first, second):
        path.mkdir(parents=True)
        (path / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
    db = str(tmp_path / "sessions.db")
    store = server.SessionStore(db_path=db)
    sid = store.create(repo_path=str(first)).id
    seen = []

    def answer(self, request, trace, *, history):
        seen.append([entry["content"] for entry in history])
        return IssueResult(status="completed", message="Build image `Dockerfile:L1-L1`", run_id=trace.run_id)

    def chat(turn):
        seen.append([entry["content"] for entry in turn.history])
        return ChatOutcome(route=RAG, reply="Dockerfile", run_id="chat-run")

    llm = FakeLLM(["Unused"])
    llm.name = "test-live"
    monkeypatch.setattr("agent_system.orchestrator.process.get_llm_client", lambda: llm)
    monkeypatch.setattr(rag_agent.QAAgent, "run", answer)
    server.handle_send_message(sid, {"content": "First repository"}, store=store, chat_fn=chat)
    response = server.handle_rag_query({"session_id": sid, "query": "How?"}, store=store)
    assert seen[-1] == ["First repository", "Dockerfile"]
    assert response["grounded"] and response["citations"][0]["snippet"] == "FROM scratch"
    assert response["run_id"] and store.get(sid).messages[-1]["result"]["run_id"] == response["run_id"]

    store = server.SessionStore(db_path=db)
    server.handle_update_session(sid, {"repo_path": str(second)}, store=store)
    server.handle_rag_query({"session_id": sid, "query": "Second repository"}, store=store)
    assert seen[-1] == []
    server.handle_send_message(sid, {"content": "Follow up"}, store=store, chat_fn=chat)
    assert seen[-1] == ["/ask Second repository", response["answer"]]

    server.handle_send_message(
        sid, {"repo_path": str(first), "content": "Back to first"}, store=store, chat_fn=chat,
    )
    assert seen[-1] == ["First repository", "Dockerfile", "/ask How?", response["answer"]]
    for i in range(HISTORY_CONTEXT_MESSAGES):
        server.handle_rag_query({"session_id": sid, "query": str(i)}, store=store)
    assert len(seen[-1]) == HISTORY_CONTEXT_MESSAGES
    assert "First repository" not in seen[-1]

    # Existing injected backends still receive only their original three arguments.
    server.handle_rag_query(
        {"session_id": sid, "query": "Legacy"}, store=store,
        rag_fn=lambda query, repo_path, top_k: {"answer": "Legacy"},
    )


def test_qa_validates_quoted_paths_once_and_discards_unsafe_sources(tmp_path, monkeypatch):
    folder = tmp_path / "thư mục"
    folder.mkdir()
    (folder / "Dữ liệu.ts").write_text("export const n = 1;\nexport default n;\n", encoding="utf-8")
    (tmp_path / "Dockerfile").write_text("FROM scratch\nCOPY . /app\n", encoding="utf-8")
    (tmp_path / "alias.ts").symlink_to(folder / "Dữ liệu.ts")
    (tmp_path / "binary.ts").write_bytes(b"data\0more")
    answer = (
        "See `thư mục/Dữ liệu.ts:L1-L2`, `Dockerfile:L1-L2`, `thư mục/Dữ liệu.ts:L1-L2`.\n"
        "```\nexample.py:L30-L50\n```\n"
        "`alias.ts:L1-L2` `binary.ts:L1-L1`"
    )
    monkeypatch.setattr(rag_agent, "query_codebase", lambda **kwargs: {"answer": answer})
    result = server.handle_rag_query({"query": "Where?", "repo_path": str(tmp_path)})
    assert [c["file_path"] for c in result["citations"]] == ["thư mục/Dữ liệu.ts", "Dockerfile"]
    assert {c["file_path"] for c in result["invalid_citations"]} == {"alias.ts", "binary.ts"}
    assert not result["grounded"]
