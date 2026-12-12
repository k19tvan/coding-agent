"""Regression tests for overview questions and requests for specific code."""
from pathlib import Path

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.orchestrator import ChatTurn, run_chat_turn
from agent_system.subagents.rag_agent import NOT_FOUND_MESSAGE, QAAgent
from agent_system.subagents.rag_agent.overview import is_project_overview


@pytest.mark.parametrize("question", [
    "project này làm gì ở trong này",
    "thư mục này làm gì",
    "PROJECT NAY LAM GI O TRONG DAY?",
    "folder này làm gì vậy?",
    "Bạn có thể cho mình biết dự án này dùng để làm gì được không?",
    "Mục đích chính của repo này là gì?",
    "Hãy giới thiệu sơ qua về dự án này cho tôi nhé",
    "code ở trong thư mục này làm gì",
    "đây là dự án gì?",
    "Atlas2 làm gì?",
    "Project Atlas2 được xây dựng để làm gì?",
    "What is the purpose of this repository?",
    "Please describe this project.",
])
def test_overview_paraphrases(question):
    assert is_project_overview(question, Path("uploads/Atlas2"))


@pytest.mark.parametrize("question", [
    "Project này làm gì ở trong file main.py?",
    "Thư mục src trong dự án này làm gì?",
    "Hàm plan_route trong project này làm gì?",
    "Project này có OAuth2 không?",
    "Atlas2/src làm gì?",
    "What does this project do with private keys?",
    "Tóm tắt dự án này và sửa lỗi add()",
    "Tóm tắt dự án khác",
])
def test_specific_questions_do_not_use_the_overview_shortcut(question):
    assert not is_project_overview(question, Path("uploads/Atlas2"))


@pytest.mark.parametrize("readme", ["README.md", "Readme.markdown", "README.rst", "README.txt"])
def test_overview_uses_the_selected_root_and_deduplicates_the_title(tmp_path, readme):
    (tmp_path / readme).write_text("Maps ocean currents.\n", encoding="utf-8")
    (tmp_path / "nested").mkdir()
    (tmp_path / "nested/README.md").write_text("Other project.\n", encoding="utf-8")
    question = "Bạn có thể cho mình biết\nthư mục này dùng để làm gì ở trong này được không?"
    trace = TraceRecorder("readme")
    answer = QAAgent().run(IssueRequest(
        title=question.splitlines()[0], description=question, repo_path=str(tmp_path),
    ), trace)
    assert answer.ticket.affected_files == [readme]
    assert "Maps ocean currents." in answer.message and f"{readme}:L1-L1" in answer.message
    retrieval = next(step for step in trace.steps if step["step"] == "rag_retrieval")
    assert retrieval["query"] == question
    assert retrieval["fusion"] == "root_readme"


def test_overview_without_evidence_does_not_invent_an_answer(tmp_path):
    trace = TraceRecorder("empty")
    result = QAAgent().run(IssueRequest(
        title="thư mục này làm gì", description="", repo_path=str(tmp_path),
    ), trace)
    assert result.message == NOT_FOUND_MESSAGE
    assert not result.ticket.affected_files


def test_router_selected_rag_runs_once_for_specific_question(tmp_path):
    repo = tmp_path / "sample"
    repo.mkdir()
    (repo / "calc.py").write_text("def subtract(a, b):\n    return a - b\n", encoding="utf-8")
    turn = ChatTurn(user_text="Where is subtract defined?", history=[], repo_path=str(repo))
    outcome = run_chat_turn(turn, llm=FakeLLM(['{"route":"rag"}']), checkpoint_path=tmp_path / "chat.db")
    assert outcome.route == "rag_agent"
    assert "calc.py:L1-L2" in outcome.reply
    assert sum(e["step"] == "rag_qa_start" for e in outcome.trace) == 1
