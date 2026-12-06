"""Dense retrieval contracts, incremental invalidation and grounded-output regressions."""
import json
import os
from pathlib import Path

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.rag_agent.agent import QAAgent, validate_answer_citations
from agent_system.subagents.rag_agent.embeddings import APIEmbedder, HashEmbedder
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer
from agent_system.subagents.rag_agent.service import clear_rag_cache, query_codebase
from agent_system.subagents.rag_agent.vector_store import SQLiteVectorStore


class CountingEmbedder(HashEmbedder):
    def __init__(self):
        self.texts = []

    def embed(self, texts, *, is_query=False):
        if not is_query:
            self.texts.extend(texts)
        return super().embed(texts, is_query=is_query)


def test_incremental_dense_preserved_mtime_delete_and_disk_reuse(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    first = repo / "a.py"
    first.write_text("def alpha():\n    return 1\n")
    (repo / "b.py").write_text("def bravo():\n    return 2\n")
    embedder = CountingEmbedder()
    path = tmp_path / "vectors.db"
    store = SQLiteVectorStore(embedder, path)
    index = IncrementalIndexer(repo, dense_store=store)
    assert index.index_repo(repo).embedded_chunks == 2
    assert index.index_repo(repo).embedded_chunks == 0
    original = first.stat()
    first.write_text("def gamma():\n    return 3\n")
    os.utime(first, ns=(original.st_atime_ns, original.st_mtime_ns))
    stats = index.index_repo(repo)
    assert stats.indexed_paths == ["a.py"] and stats.embedded_chunks == 1
    assert all("alpha" not in chunk.content for chunk in index.all_chunks())
    (repo / "b.py").unlink()
    assert index.index_repo(repo).deleted_paths == ["b.py"]
    assert store.db.execute("SELECT count(*) FROM chunks").fetchone()[0] == 1
    store.close()
    reopened = SQLiteVectorStore(embedder, path)
    assert IncrementalIndexer(repo, dense_store=reopened).index_repo(repo).embedded_chunks == 0
    assert len(embedder.texts) == 3
    reopened.close()


def test_index_never_follows_source_symlinks_or_hardlinks(tmp_path):
    outside = tmp_path / "outside.py"
    outside.write_text("SECRET = 'do-not-index'\n")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "link.py").symlink_to(outside)
    os.link(outside, repo / "hard.py")
    (repo / "docs").symlink_to(tmp_path, target_is_directory=True)
    (repo / "CONTRIBUTING").write_text("Use pytest to run checks\n")
    index = IncrementalIndexer(repo)
    index.index_repo(repo)
    assert [c.file_path for c in index.all_chunks()] == ["CONTRIBUTING"]


def test_api_embedding_reorders_and_validates_provider_batch(monkeypatch):
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps({"data": [{"index": 1, "embedding": [0, 2]}, {"index": 0, "embedding": [3, 0]}]}).encode()
    monkeypatch.setattr("urllib.request.urlopen", lambda request, timeout: Response())
    embedder = APIEmbedder("model", 2, "https://example.invalid/v1", "test")
    assert embedder.embed(["a", "b"]) == [[1, 0], [0, 1]]
    with pytest.raises(ValueError, match="indices"):
        embedder.embed(["a"])


def test_hallucinated_source_replaced_with_retrieved_evidence(tmp_path):
    (tmp_path / "maths.py").write_text("def divide(a, b):\n    return a / b\n")
    llm = FakeLLM(["This is defined in `maths.py:L1-L9999`. And `../secret.py:L1-L2`."])
    llm.name = "test-live"
    agent = QAAgent(llm=llm)
    answer = agent.run(IssueRequest(title="divide", description="divide", repo_path=str(tmp_path)), TraceRecorder("hallucination-test"))
    assert "9999" not in answer.message and "secret.py" not in answer.message
    assert validate_answer_citations(answer.message, tmp_path)
    assert any(s["step"] == "rag_citation_fallback" for s in answer.trace)


def test_service_caches_per_repo_and_reindexes_one_file(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("RAG_EMBEDDER", "hash")
    clear_rag_cache()
    repo = tmp_path / "repo"
    repo.mkdir()
    source = repo / "pricing.py"
    source.write_text("def discount():\n    return 10\n")
    try:
        first = query_codebase("discount", str(repo))
        again = query_codebase("discount", str(repo))
        assert first["grounded"] and again["grounded"]
        stats = next(s for s in again["trace"] if s["step"] == "rag_index_stats")
        assert stats["indexed_files"] == stats["embedded_chunks"] == 0
        source.write_text("def discount():\n    return 99\n")
        updated = query_codebase("discount", str(repo))
        assert "return 99" in updated["answer"] and "return 10" not in updated["answer"]
    finally:
        clear_rag_cache()


def test_vietnamese_unknown_feature_does_not_use_security_docs(tmp_path):
    (tmp_path / "SECURITY.md").write_text("## Security\nReport vulnerabilities by opening an issue.\n")
    (tmp_path / "source.py").write_text("def parse_sql():\n    return 'SQL'\n")
    agent = QAAgent()
    unknown = agent.run(IssueRequest(title="Repo có đăng nhập OAuth2 và làm mới JWT bằng Redis không?", description="", repo_path=str(tmp_path)), TraceRecorder("unknown-feature-vn"))
    assert "Không tìm thấy trong repo" in unknown.message
    assert not unknown.ticket.affected_files
    assert any(step["step"] == "rag_missing_identifiers" for step in unknown.trace)
    known = agent.run(IssueRequest(title="Hàm parse_sql trả về gì?", description="", repo_path=str(tmp_path)), TraceRecorder("known-function-vn"))
    assert "source.py:L" in known.message and "return 'SQL'" in known.message
