"""Live service calls reuse unchanged chunks but never an active query's client or state."""
from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.rag_agent.service import clear_rag_cache, query_codebase


def test_live_reindex_tracks_edits_deletion_and_root_boundaries(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    monkeypatch.setenv("RAG_STRATEGY", "full")
    clear_rag_cache()

    def query(root):
        llm = FakeLLM(["Summary [S1]."])
        llm.name = "live-test"
        result = query_codebase("What is defined?", str(root), llm=llm)
        return next(event for event in result["trace"] if event["step"] == "rag_index_stats")

    first, second = tmp_path / "first", tmp_path / "second"
    for folder in first, second:
        folder.mkdir()
        (folder / "lib.py").write_text("a = 1\n")
        (folder / "api.py").write_text("b = 2\n")
    try:
        assert sorted(query(first)["indexed_paths"]) == ["api.py", "lib.py"]
        assert query(first)["indexed_paths"] == []
        (first / "api.py").write_text("b = 3\n")
        assert query(first)["indexed_paths"] == ["api.py"]
        assert sorted(query(second)["indexed_paths"]) == ["api.py", "lib.py"]
        (first / "lib.py").unlink()
        assert query(first)["deleted_paths"] == ["lib.py"]
        clear_rag_cache()
        assert query(first)["indexed_paths"] == ["api.py"]
    finally:
        clear_rag_cache()


def test_large_snapshot_does_not_stay_cached(tmp_path, monkeypatch):
    from agent_system.subagents.rag_agent import service

    root = tmp_path / "sample"
    root.mkdir()
    (root / "lib.py").write_text("a = 1\n")
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "trace"))
    monkeypatch.setattr(service, "_LIVE_CACHE_CHARS", 1)
    clear_rag_cache()
    for _ in range(2):
        model = FakeLLM(["Summary [S1]."])
        model.name = "live-test"
        result = query_codebase("Describe this module", str(root), llm=model)
        stats = next(e for e in result["trace"] if e["step"] == "rag_index_stats")
        assert stats["indexed_paths"] == ["lib.py"]
    assert not service._live_indexes
