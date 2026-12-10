"""
Unit and benchmark tests for RAG Codebase QA Agent (UC-02).

Tests:
1. Incremental indexing (mtime/hash caching and selective re-indexing).
2. Hybrid retrieval and Recall@5 benchmark (≥ 0.8).
3. Citation generation and validation format (file.py:L10-L25).
4. Nonexistent symbol fallback ("Not found in repository").
5. QAAgent Subagent protocol compliance.
"""

from __future__ import annotations

import time
from pathlib import Path
import pytest

from agent_system.core.contracts import IssueRequest, IssueResult
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.rag_agent import (
    HybridRetriever,
    IncrementalIndexer,
    NOT_FOUND_MESSAGE,
    QAAgent,
)

SAMPLE_REPO_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo"


# ---------------------------------------------------------------------------
# 1. Incremental Indexer Tests
# ---------------------------------------------------------------------------

def test_incremental_indexing_skips_unchanged_files(tmp_path: Path):
    # Setup test repo
    f1 = tmp_path / "module_a.py"
    f1.write_text("def func_a():\n    return 'A'\n", encoding="utf-8")
    f2 = tmp_path / "module_b.py"
    f2.write_text("def func_b():\n    return 'B'\n", encoding="utf-8")

    indexer = IncrementalIndexer(base_dir=tmp_path)

    # First pass: both files indexed
    stats_1 = indexer.index_repo(tmp_path)
    assert stats_1.total_files == 2
    assert stats_1.indexed_files == 2
    assert stats_1.skipped_files == 0
    assert stats_1.total_chunks >= 2

    # Second pass without changes: both files skipped
    stats_2 = indexer.index_repo(tmp_path)
    assert stats_2.total_files == 2
    assert stats_2.indexed_files == 0
    assert stats_2.skipped_files == 2


def test_incremental_indexing_reindexes_modified_file(tmp_path: Path):
    f1 = tmp_path / "mod1.py"
    f1.write_text("def hello():\n    return 'hello'\n", encoding="utf-8")
    f2 = tmp_path / "mod2.py"
    f2.write_text("def world():\n    return 'world'\n", encoding="utf-8")

    indexer = IncrementalIndexer(base_dir=tmp_path)
    indexer.index_repo(tmp_path)

    # Modify mod1.py
    time.sleep(0.05)  # Ensure mtime updates
    f1.write_text("def hello_v2():\n    return 'hello v2'\n", encoding="utf-8")

    stats = indexer.index_repo(tmp_path)
    assert stats.total_files == 2
    assert stats.indexed_files == 1  # Only mod1 reindexed!
    assert stats.skipped_files == 1  # mod2 skipped!

    # Verify updated chunk
    all_symbols = [c.symbol_name for c in indexer.all_chunks()]
    assert "hello_v2" in all_symbols
    assert "hello" not in all_symbols


def test_incremental_indexing_handles_deleted_file(tmp_path: Path):
    f1 = tmp_path / "temp.py"
    f1.write_text("def temporary():\n    pass\n", encoding="utf-8")

    indexer = IncrementalIndexer(base_dir=tmp_path)
    indexer.index_repo(tmp_path)
    assert len(indexer.all_chunks()) >= 1

    # Delete file
    f1.unlink()
    stats = indexer.index_repo(tmp_path)
    assert stats.total_files == 0
    assert len(indexer.all_chunks()) == 0


# ---------------------------------------------------------------------------
# 2. Hybrid Retrieval & Recall@5 Benchmark Tests
# ---------------------------------------------------------------------------

def test_hybrid_retriever_symbol_and_vector():
    indexer = IncrementalIndexer(base_dir=SAMPLE_REPO_PATH)
    indexer.index_repo(SAMPLE_REPO_PATH)
    retriever = HybridRetriever(indexer)

    # Query for exact symbol
    results = retriever.retrieve("Where is calculate_average defined?", top_k=5)
    assert len(results) > 0
    top_chunk = results[0].chunk
    assert "calculate_average" in top_chunk.symbol_name
    assert top_chunk.file_path == "calculator.py"
    assert "calculator.py:L" in results[0].citation


def test_hybrid_retriever_recall_benchmark():
    """
    Benchmark test evaluating Recall@5 on sample_repo across 10 varied queries.
    Acceptance criteria requires Recall@5 >= 0.8.
    """
    indexer = IncrementalIndexer(base_dir=SAMPLE_REPO_PATH)
    indexer.index_repo(SAMPLE_REPO_PATH)
    retriever = HybridRetriever(indexer)

    benchmark_queries = [
        ("How does calculate_average handle an empty list?", "calculator.py"),
        ("What exception does divide raise on zero?", "calculator.py"),
        ("Where is get_discount_rate defined?", "calculator.py"),
        ("Sum a list of numbers in calculate_total", "calculator.py"),
        ("How to create a user in UserService?", "user_service.py"),
        ("What roles does User dataclass have?", "user_service.py"),
        ("Deactivate user account in UserService", "user_service.py"),
        ("Simple calculation module for sample repo", "calculator.py"),
        ("Multiply two numbers implementation", "calculator.py"),
        ("User management service for sample repo fixture", "user_service.py"),
    ]

    hits = 0
    for query, expected_file in benchmark_queries:
        results = retriever.retrieve(query, top_k=5)
        retrieved_files = [r.chunk.file_path for r in results]
        if expected_file in retrieved_files:
            hits += 1

    recall_at_5 = hits / len(benchmark_queries)
    assert recall_at_5 >= 0.8, f"Recall@5 was {recall_at_5:.2f}, expected >= 0.8"


# ---------------------------------------------------------------------------
# 3. Grounded QAAgent & Citation Tests
# ---------------------------------------------------------------------------

def test_qa_agent_valid_citations_format():
    indexer = IncrementalIndexer(base_dir=SAMPLE_REPO_PATH)
    agent = QAAgent(indexer=indexer)

    request = IssueRequest(
        title="Check discount rate calculation",
        description="Where is get_discount_rate located and what check does it perform?",
        repo_path=str(SAMPLE_REPO_PATH),
    )
    trace = TraceRecorder("test-run-1")
    result: IssueResult = agent.run(request, trace)

    assert result.status == "completed"
    assert result.ticket is not None
    assert result.ticket.type == "question"
    assert result.ticket.route == "answer"
    assert "calculator.py" in result.ticket.affected_files

    # Check citation format in message
    assert "calculator.py:L" in result.message


def test_qa_agent_nonexistent_symbol_fallback():
    indexer = IncrementalIndexer(base_dir=SAMPLE_REPO_PATH)
    agent = QAAgent(indexer=indexer, min_relevance_score=0.25)

    request = IssueRequest(
        title="Bitcoin crypto blockchain wallet",
        description="Explain how the cryptocurrency blockchain payment processor validates transactions.",
        repo_path=str(SAMPLE_REPO_PATH),
    )
    trace = TraceRecorder("test-run-2")
    result: IssueResult = agent.run(request, trace)

    assert result.status == "completed"
    assert result.message == NOT_FOUND_MESSAGE
    assert result.ticket is not None
    assert result.ticket.affected_files == []


def test_qa_agent_subagent_protocol_compliance():
    """Verify QAAgent implements Subagent protocol with real FakeLLM response."""
    fake_llm = FakeLLM([
        "The `divide` function is defined in `calculator.py:L22-L26`. It raises ZeroDivisionError if b == 0."
    ])

    indexer = IncrementalIndexer(base_dir=SAMPLE_REPO_PATH)
    agent = QAAgent(llm=fake_llm, indexer=indexer)

    request = IssueRequest(
        title="Division error handling",
        description="How does divide handle zero denominator in calculator?",
        repo_path=str(SAMPLE_REPO_PATH),
    )
    trace = TraceRecorder("test-run-3")
    result = agent.run(request, trace)

    assert isinstance(result, IssueResult)
    assert result.status == "completed"
    assert "calculator.py:L22-L26" in result.message
    assert "calculator.py" in result.ticket.affected_files
    assert any(step["step"] == "rag_qa_finish" for step in trace.steps)


@pytest.mark.parametrize("query", [
    "project làm gì trong này?",
    "ý tưởng project code gì trong project {root}",
    "what does this repository do?",
    "Hãy mô tả tổng quan về dự án này",
    "Mục đích của dự án này là gì?",
])
def test_project_overview_uses_root_readme(tmp_path, query):
    root = tmp_path / "NAM_3" / "robot"
    root.mkdir(parents=True)
    (root / "README.md").write_text("# Rover\n\nMaps rocky terrain.\n", encoding="utf-8")
    result = QAAgent().run(IssueRequest(title=query.format(root=root), description="", repo_path=str(root)),
                           TraceRecorder("overview"))
    assert "Maps rocky terrain." in result.message
    assert "README.md:L1-L3" in result.message


def test_feature_question_does_not_use_overview(tmp_path):
    (tmp_path / "README.md").write_text("# Rover\nMaps rocky terrain.\n", encoding="utf-8")
    result = QAAgent().run(IssueRequest(title="Project này có OAuth2 không?", description="", repo_path=str(tmp_path)),
                           TraceRecorder("feature"))
    assert result.message == NOT_FOUND_MESSAGE
