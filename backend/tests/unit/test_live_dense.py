"""Live-model path with a deterministic local embedding transport."""
import io
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.rag_agent import QAAgent, query_codebase
from agent_system.subagents.rag_agent.embeddings import create_embedder


@pytest.fixture
def configured(tmp_path, monkeypatch):
    values = {
        "TRACE_DIR": str(tmp_path / "traces"),
        "RAG_CACHE_DIR": str(tmp_path / "cache"),
        "RAG_LIVE_DENSE": "1",
        "RAG_EMBEDDER": "api",
        "RAG_EMBEDDING_MODEL": "Qwen/Qwen3-Embedding-0.6B",
        "RAG_EMBEDDING_DIMENSIONS": "2",
        "RAG_EMBEDDING_BASE_URL": "http://internal.invalid/v1",
        "RAG_EMBEDDING_BATCH_SIZE": "4",
        "RAG_EMBEDDING_API_KEY": "",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    requests = []

    def serve(request, timeout):
        assert timeout == 30 and request.get_header("Authorization") is None
        payload = json.loads(request.data)
        assert payload["model"] == values["RAG_EMBEDDING_MODEL"]
        inputs = payload["input"]
        requests.append(inputs)
        rows = [
            {"index": i, "embedding": [1, 0] if "receivable" in text or text.startswith("Instruct:") else [0, 1]}
            for i, text in enumerate(inputs)
        ]
        return io.BytesIO(json.dumps({"data": rows[::-1]}).encode())

    monkeypatch.setattr("urllib.request.urlopen", serve)
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.py").write_text("first = 77\n")
    (root / "z.py").write_text("receivable = 42\n")
    (root / ".env").write_text("IGNORE=private_value\n")
    return root, requests


def _llm():
    llm = FakeLLM(["Amount due is 42. `z.py:L1-L1`"])
    llm.name = "test-live"
    return llm


def _ask(root, llm):
    request = IssueRequest(title="Amount due?", description="", repo_path=str(root))
    return QAAgent(llm=llm, top_k=1).run(request, TraceRecorder("test-ranking"))


def _step(trace, name="rag_dense_ranking"):
    return next(step for step in trace if step["step"] == name)


def test_chat_and_query_api_share_ranking_without_filtering_other_sources(configured, tmp_path):
    root, requests = configured
    llm = _llm()
    result = _ask(root, llm)
    dense = _step(result.trace)
    assert dense["top_files"] == ["z.py"] and dense["count"] == 1
    assert dense["top_citations"] == ["z.py:L1-L1"]
    assert dense["embedded_chunks"] == dense["dimensions"] == 2
    assert dense["model"] == "Qwen/Qwen3-Embedding-0.6B"
    assert "internal.invalid" not in repr(dense) and "receivable" not in repr(dense)
    assert "private_value" not in repr(requests)
    assert requests[-1][0].endswith("\nQuery: Amount due?")
    assert _step(result.trace, "rag_retrieval")["files_read"] == 2
    system, user = llm.calls[-1]
    assert "first: [S1]" in system.content
    assert user.content.index("receivable = 42") < user.content.index("first = 77")
    second = query_codebase("Amount due?", str(root), llm=llm)
    assert second["grounded"] and _step(second["trace"])["embedded_chunks"] == 0
    assert len(requests) == 4  # two file vectors then one query vector on each turn

    (root / "z.py").write_text("receivable = 43\n")
    (root / "a.py").unlink()
    updated = _ask(root, _llm())
    assert _step(updated.trace)["embedded_chunks"] == 1
    cache, = (tmp_path / "cache").glob("live-*.sqlite3")
    db = sqlite3.connect(cache)
    try:
        (record,), = db.execute("SELECT metadata FROM chunks")
        assert json.loads(record)["file_path"] == "z.py"
        assert "content" not in json.loads(record)
    finally:
        db.close()


def test_ranking_failure_still_reads_every_source_and_can_recover(configured, monkeypatch):
    root, _ = configured
    llm = _llm()

    def fail(*args, **kwargs):
        raise TimeoutError("private diagnostic")

    with monkeypatch.context() as patch:
        patch.setattr("urllib.request.urlopen", fail)
        result = _ask(root, llm)
    assert result.status == "completed"
    assert _step(result.trace, "rag_dense_fallback")["error_type"] == "TimeoutError"
    assert "private diagnostic" not in repr(result)
    assert _step(result.trace, "rag_retrieval")["files_read"] == 2
    assert _step(_ask(root, llm).trace)["embedded_chunks"] == 2


def test_same_repository_concurrent_turns_share_committed_vectors(configured):
    root, _ = configured
    with ThreadPoolExecutor(max_workers=3) as pool:
        turns = list(pool.map(lambda _: _ask(root, _llm()), range(3)))
    assert sorted(_step(r.trace)["embedded_chunks"] for r in turns) == [0, 0, 2]
    assert all(_step(r.trace)["top_files"] == ["z.py"] for r in turns)


def test_api_batches_are_bounded_and_only_queries_get_instructions(configured):
    _, requests = configured
    texts = ["receivable" if i % 3 == 0 else "unrelated" for i in range(10)]
    embedder = create_embedder()
    assert embedder.embed(texts) == [[1, 0] if i % 3 == 0 else [0, 1] for i in range(10)]
    assert [len(batch) for batch in requests] == [4, 4, 2]
    assert sum(requests, []) == texts
    assert embedder.embed(["Amount due?"], is_query=True) == [[1, 0]]
    assert requests[-1][0].startswith("Instruct: Given a question")


def test_disabled_ranking_omits_embedding_requests(configured, monkeypatch):
    root, requests = configured
    monkeypatch.delenv("RAG_LIVE_DENSE")
    result = _ask(root, _llm())
    assert not requests and not any(step["step"].startswith("rag_dense") for step in result.trace)
    assert _step(result.trace, "rag_retrieval")["files_read"] == 2


def test_live_ranking_does_not_discard_low_similarity_neighbours(configured, monkeypatch):
    root, _ = configured
    from agent_system.subagents.rag_agent.vector_store import SQLiteVectorStore

    def low_similarity(self, query, k):
        return [(cid, 0.22) for (cid,) in self.db.execute("SELECT chunk_id FROM chunks ORDER BY id DESC")]

    monkeypatch.setattr(SQLiteVectorStore, "search", low_similarity)
    result = _ask(root, _llm())
    assert _step(result.trace)["count"] == 1
    assert _step(result.trace, "rag_retrieval")["files_read"] == 2


def test_live_index_reuses_unchanged_files_and_isolates_repositories(tmp_path, monkeypatch):
    from agent_system.core.llm.client import FakeLLM
    from agent_system.subagents.rag_agent import query_codebase

    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("RAG_LIVE_DENSE", "0")
    client = FakeLLM(["Found `calc.py:L1-L1`"] * 3)
    client.name = "live-fixture"

    def indexed(root):
        result = query_codebase("Where is add?", str(root), llm=client)
        return next(e["indexed_paths"] for e in result["trace"] if e["step"] == "rag_index_stats")

    for name in ["a", "b"]:
        repo = tmp_path / name
        repo.mkdir()
        (repo / "calc.py").write_text("def add(): return 1")
        (repo / "other.py").write_text("VALUE = 2")
        assert set(indexed(repo)) == {"calc.py", "other.py"}
    (tmp_path / "a/calc.py").write_text("def add(): return 3")
    assert indexed(tmp_path / "a") == ["calc.py"]


def test_preindex_reuses_vectors_after_memory_cache_clear(configured):
    from agent_system.subagents.rag_agent.service import clear_rag_cache, preindex_repository

    root, requests = configured
    assert preindex_repository(root)["embedded_chunks"] == 2
    assert "private_value" not in repr(requests)
    clear_rag_cache()
    assert preindex_repository(root)["embedded_chunks"] == 0
    (root / "z.py").write_text("receivable = 43\n")
    assert preindex_repository(root)["embedded_chunks"] == 1
    assert not any(text.startswith("Instruct:") for batch in requests for text in batch)


def test_preindex_upload_is_opt_in_and_bounded(tmp_path, monkeypatch):
    import threading
    from agent_system.subagents.rag_agent import service

    started = threading.Event()
    finish = threading.Event()

    def warm(root):
        started.set()
        finish.wait(3)
        return {}

    monkeypatch.setattr(service, "preindex_repository", warm)
    monkeypatch.delenv("RAG_PREINDEX_ON_UPLOAD", raising=False)
    assert not service.schedule_preindex(tmp_path)
    monkeypatch.setenv("RAG_PREINDEX_ON_UPLOAD", "1")
    try:
        assert service.schedule_preindex(tmp_path)
        assert started.wait(2)
        assert not service.schedule_preindex(tmp_path)
    finally:
        finish.set()
