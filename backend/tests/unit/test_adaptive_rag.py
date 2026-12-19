"""Exercise the live reader without network credentials."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.rag_agent import NOT_FOUND_MESSAGE, QAAgent
from agent_system.subagents.rag_agent import live_dense


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_STRATEGY", "adaptive")
    monkeypatch.delenv("RAG_LIVE_DENSE", raising=False)
    (tmp_path / "total.py").write_text("def invoice_total():\n    return 42\n")
    (tmp_path / "unused.py").write_text("other_value = 77\n")
    (tmp_path / ".env").write_text("secret-canary")
    return tmp_path


def ask(root, *responses, query="Where is invoice_total defined?", history=()):
    model = FakeLLM(responses)
    model.name = "live-test"
    request = IssueRequest(repo_path=str(root), title=query, description=query)
    result = QAAgent(llm=model).run(request, TraceRecorder("adaptive"), history=history)
    assert "secret-canary" not in repr(model.calls)
    return result, model


def steps(result, name):
    return [step for step in result.trace if step["step"] == name]


def test_focused_question_only_sends_selected_source(project):
    result, model = ask(project, "Returns 42 [S1]")
    assert result.status == "completed" and "total.py:L1-L2" in result.message
    assert "other_value" not in repr(model.calls)
    assert model.call_count == 1
    assert steps(result, "rag_retrieval")[0]["fusion"] == "adaptive"


@pytest.mark.parametrize("answer", [
    "NO_EVIDENCE", "Wrong [S999]", "Nothing found `unused.py:L1-L1`",
    "Not implemented [S1]", "Không tìm thấy [S1]", "Incorrect [S1, L100]",
    "The implementation is incomplete and ends abruptly [S1]",
    "There are no visible methods in the provided snippet [S1]",
])
def test_unsupported_partial_retries_full_repository(project, answer):
    result, model = ask(project, answer, "Total is 42 `total.py:L1-L2`")
    assert model.call_count == 2 and "other_value" in repr(model.calls[-1])
    assert steps(result, "rag_expand_full")
    assert steps(result, "rag_retrieval")[0]["fusion"] == "whole_repository"
    assert result.status == "completed" and "Total is 42" in result.message


def test_expand_before_full_read(project):
    for n in range(15):
        (project / f"v{n}.py").write_text(f"def invoice_total():\n    return {n}\n")
    result, model = ask(project, "NO_EVIDENCE", "Found [S9]")
    contexts = steps(result, "rag_context")
    assert 8 == contexts[0]["passages"] < contexts[1]["passages"]
    assert all(c["source_bytes"] <= 24000 for c in contexts)
    assert model.call_count == 2 and not steps(result, "rag_expand_full")
    assert result.status == "completed"


@pytest.mark.parametrize("mode,query", [
    ("full", "Where is invoice_total defined?"),
    ("unknown", "Where is invoice_total defined?"),
    ("adaptive", "Explain the architecture of invoice_total"),
    ("adaptive", "Dự án này làm gì?"),
    ("adaptive", "Can you find bugs in this repo?"),
    ("adaptive", "Tìm lỗi trong repo này"),
])
def test_full_scan_for_broad_questions_or_opt_out(project, monkeypatch, mode, query):
    monkeypatch.setenv("RAG_STRATEGY", mode)
    result, model = ask(project, "NO_EVIDENCE", query=query)
    assert "other_value" in repr(model.calls) and not steps(result, "rag_context")
    assert result.message == NOT_FOUND_MESSAGE


def test_recheck_snapshot_before_returning_answer(project):
    def edit(messages):
        (project / "total.py").write_text("deleted = True")
        return "42 [S1]"

    result, _ = ask(project, edit)
    assert result.status == "failed" and "42" not in result.message


def test_followup_uses_prior_user_question_for_selection(project):
    history = [{"role": "user", "content": "Where is invoice_total?"},
               {"role": "assistant", "content": "See unused.py:L1-L1"}]
    result, model = ask(project, "42 [S1]", query="Vậy kết quả là gì?", history=history)
    assert "total.py:L1-L2" in result.message and model.call_count == 1
    assert steps(result, "rag_context")


def test_local_weights_reused_until_configuration_changes(monkeypatch):
    monkeypatch.setenv("RAG_EMBEDDER", "local")
    monkeypatch.setattr(live_dense, "create_embedder", object)
    live_dense._local_model.cache_clear()
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            models = list(pool.map(lambda _: live_dense._live_embedder(), range(8)))
        assert all(model is models[0] for model in models)
        monkeypatch.setenv("RAG_EMBEDDING_REVISION", "new-model")
        assert live_dense._live_embedder() is not models[0]
        monkeypatch.setenv("RAG_EMBEDDER", "api")
        assert live_dense._live_embedder() is not live_dense._live_embedder()
    finally:
        live_dense._local_model.cache_clear()


def test_explicit_path_beats_constructor_matches(project):
    for n in range(15):
        (project / f"noise{n}.py").write_text("class Stub:\n    def __init__(self): pass\n")
    (project / "__init__.py").write_text("def split(): return 42\n")
    (project / "another.py").write_text("def split(): return 0\n")
    result, _ = ask(project, "42 [S1]", query="Trong __init__.py hàm split trả về gì?")
    assert "__init__.py:L1-L1" in result.message


def test_context_byte_budget_with_multibyte_text(project, monkeypatch):
    monkeypatch.setenv("RAG_BATCH_BYTES", "8192")
    (project / "total.py").write_text("def invoice_total():\n" + "    # " + "đ" * 18000 + "\n    return 42\n")
    result, _ = ask(project, "Defined here [S1]")
    assert steps(result, "rag_context")[0]["source_bytes"] <= 8192


def test_embedding_outage_still_uses_lexical_search(project, monkeypatch):
    monkeypatch.setenv("RAG_LIVE_DENSE", "1")
    monkeypatch.setenv("RAG_EMBEDDER", "api")

    def unavailable():
        raise TimeoutError("offline")

    monkeypatch.setattr(live_dense, "create_embedder", unavailable)
    result, model = ask(project, "42 [S1]")
    assert steps(result, "rag_dense_fallback")
    assert result.status == "completed" and model.call_count == 1
    assert "total.py:L1-L2" in result.message


def test_no_negative_answer_after_incomplete_scan(project):
    from agent_system.core.llm.client import LLMTimeoutError

    result, _ = ask(project, "NO_EVIDENCE", LLMTimeoutError("interrupted"))
    assert result.status == "failed"
    assert result.message != NOT_FOUND_MESSAGE


def test_coverage_probe_requires_both_files():
    from evals.uc02_adaptive import cases, probe
    from agent_system.core.llm.client import LLMMessage

    dataset = list(cases())
    assert len({case["id"] for case in dataset}) == len(dataset) == 30
    client = probe([dict(path="a.py", start_line=2, end_line=2),
                    dict(path="b.py", start_line=7, end_line=7)])
    system = LLMMessage(role="system", content="Answer")
    packet = "[S1] [Source: a.py:L1-L3]"
    assert client.complete([system, LLMMessage(role="user", content=packet)]).text == "NO_EVIDENCE"
    packet += "\n[S2] [Source: b.py:L7-L9]"
    assert client.complete([system, LLMMessage(role="user", content=packet)]).text == "Visible [S1] [S2]"


def test_exact_command_beats_generic_run_method(project):
    (project / "cli.py").write_text("def run():\n    return 42\n")
    (project / "README.md").write_text("# Getting started\n" + "\n" * 49 + "invoice --round --currency EUR\n")
    result, _ = ask(project, "Use invoice --round --currency EUR [S1]",
                    query="How do I run invoice with round and currency EUR?")
    assert "README.md:L49-L51" in result.message


def test_short_definition_stays_with_body_across_block_boundary(project):
    (project / "total.py").write_text("# module\n" * 23 + "def invoice_total():\n    return 42\n")
    result, _ = ask(project, "Returns 42 [S1]")
    assert "total.py:L24-L25" in result.message


def test_unnamed_short_function_is_not_chopped_at_line_24(project):
    from agent_system.subagents.rag_agent.indexer import IncrementalIndexer
    from agent_system.subagents.rag_agent.repository_qa import RepositoryReader

    (project / "calc.py").write_text(
        "# header\n" * 21
        + "def divide(a, b):\n    if b == 0:\n        raise ZeroDivisionError('zero')\n    return a / b\n"
    )
    indexer = IncrementalIndexer()
    indexer.index_repo(project)
    reader = RepositoryReader(FakeLLM(["NO_EVIDENCE"]), TraceRecorder("blocks"), "How does calc.py work?", (), 5)
    blocks = list(reader._verified_blocks(indexer, project, "calc.py"))
    assert [b.ranges[0] for b in blocks] == [("calc.py", 1, 21), ("calc.py", 22, 25)]

    result, model = ask(project, "divide checks b == 0 and returns a / b [S1]", query="How does divide work?")
    sent = model.calls[0][-1].content
    assert "22|def divide(a, b):" in sent
    assert "24|        raise ZeroDivisionError('zero')" in sent
    assert "25|    return a / b" in sent
    assert result.status == "completed"


def test_multi_symbol_question_rechecks_incomplete_answer(project):
    (project / "run.py").write_text("def compute():\n    return invoice_total()\n")
    result, model = ask(project, "Calls invoice_total [S1]", "Calls invoice_total [S1] returning 42 [S2]",
                        query="How does compute call invoice_total?")
    assert model.call_count == 2
    assert "total.py:L1-L2" in result.message and "run.py:L1-L2" in result.message
    assert steps(result, "rag_citation_fallback")


def test_bounded_search_never_promotes_unverified_absence(project, monkeypatch):
    monkeypatch.setenv("RAG_STRATEGY", "bounded")
    result, model = ask(project, "NO_EVIDENCE", query="Where is invoice_total defined?")
    assert 1 <= model.call_count <= 2
    assert "Chưa đủ bằng chứng" in result.message
    assert steps(result, "rag_local_search")
    assert not steps(result, "rag_expand_full")


def test_bounded_budget_stops_before_provider_call(project, monkeypatch):
    monkeypatch.setenv("RAG_STRATEGY", "bounded")
    monkeypatch.setenv("RAG_TOKEN_BUDGET", "32")
    result, model = ask(project, "Unexpected [S1]")
    assert model.call_count == 0
    assert steps(result, "rag_budget_exhausted")
    assert result.message != NOT_FOUND_MESSAGE


def test_bounded_search_rechecks_changed_citation(project, monkeypatch):
    monkeypatch.setenv("RAG_STRATEGY", "bounded")

    def edit(_):
        (project / "total.py").write_text("deleted = True")
        return "42 [S1]"

    result, _ = ask(project, edit)
    assert result.status == "failed" and "42" not in result.message


def test_bounded_command_prefers_documentation(project, monkeypatch):
    monkeypatch.setenv("RAG_STRATEGY", "bounded")
    (project / "cli.py").write_text("def run():\n    pass\ndef invoice():\n    pass\n")
    (project / "README.md").write_text("# Usage\ninvoice --round --currency EUR\n")
    result, model = ask(project, "Use invoice --round --currency EUR [S1]",
                        query="How do I run invoice with round and currency EUR?")
    assert "README.md" in result.message and model.call_count == 1
