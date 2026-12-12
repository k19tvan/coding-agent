"""Explicit, thread-safe public API shared by HTTP, CLI, chat and evaluations."""
from __future__ import annotations

import hashlib
import os
import threading
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

from agent_system.core.contracts import IssueRequest
from agent_system.core.trace import TraceRecorder
from .agent import QAAgent, uses_live_model, validate_answer_citations
from .embeddings import create_embedder
from .indexer import IncrementalIndexer
from .prompts import NOT_FOUND_MESSAGE
from .vector_store import SQLiteVectorStore

_lock = threading.RLock()
_cache: OrderedDict[tuple, tuple[QAAgent, threading.RLock]] = OrderedDict()
_embedders: dict[tuple, object] = {}

# Live requests borrow an index exclusively. Never retain a client, prompt or
# conversation in this cache, and never hold the lock during indexing or HTTP.
_live_lock = threading.Lock()
_live_indexes: OrderedDict[tuple, IncrementalIndexer] = OrderedDict()
_live_generation = 0
_LIVE_CACHE_CHARS = 2_000_000


def clear_rag_cache() -> None:
    global _live_generation
    with _live_lock:
        _live_indexes.clear()
        _live_generation += 1
    with _lock:
        for agent, _ in _cache.values():
            agent.indexer.dense_store.close()
        _cache.clear()
        _embedders.clear()


def query_codebase(
    query: str, repo_path: str, top_k: int = 5, *, trace: TraceRecorder | None = None,
    llm=None, history: Sequence[dict[str, str]] = (),
) -> dict:
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query is required")
    if not repo_path or not Path(repo_path).is_dir():
        raise ValueError("repo_path must be an existing directory")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or not 1 <= top_k <= 50:
        raise ValueError("top_k must be between 1 and 50")
    from agent_system.orchestrator.process import get_llm_client
    root = Path(repo_path).resolve()
    client = llm or get_llm_client()
    trace = trace or TraceRecorder(str(uuid.uuid4()))
    request = IssueRequest(title=query.strip().splitlines()[0][:200], description=query, repo_path=str(root))
    if uses_live_model(client):
        # Live QA reads the source tree on each turn. No optional local embedding
        # model or process-wide cache lock should gate calls to the LLM.
        metadata = root.stat()
        identity = (str(root), metadata.st_dev, metadata.st_ino)
        with _live_lock:
            generation = _live_generation
            index = _live_indexes.pop(identity, None)
        index = index or IncrementalIndexer(root)
        # index_repo still revalidates the paths and hashes every file on each turn.
        result = QAAgent(llm=client, indexer=index, top_k=top_k).run(request, trace, history=history)
        size = sum(len(chunk.content) for chunk in index.vector_index.chunks.values())
        with _live_lock:
            if size <= _LIVE_CACHE_CHARS and generation == _live_generation and identity not in _live_indexes:
                _live_indexes[identity] = index
                while len(_live_indexes) > 2:
                    _live_indexes.popitem(last=False)
    else:
        result = _offline_query(request, trace, client, top_k)
    trace.finish_run(result.status)
    trace.write()
    answer = result.message
    citations = validate_answer_citations(answer, root)
    return {
        "answer": answer, "ticket": result.ticket.model_dump() if result.ticket else None,
        "citations": citations, "grounded": bool(citations) and result.status == "completed",
        "insufficient_evidence": result.status != "completed" or answer == NOT_FOUND_MESSAGE or not citations,
        "trace": trace.steps, "run_id": trace.run_id,
    }


def _offline_query(request: IssueRequest, trace: TraceRecorder, client, top_k: int):
    root = Path(request.repo_path)
    key = (str(root), *(os.getenv(k, "") for k in ("LLM_PROVIDER", "RAG_EMBEDDER", "RAG_EMBEDDING_MODEL", "RAG_EMBEDDING_BASE_URL", "RAG_EMBEDDING_DIMENSIONS", "RAG_EMBEDDING_OFFLINE", "RAG_CACHE_DIR", "RAG_EMBEDDING_DEVICE", "RAG_EMBEDDING_MAX_LENGTH", "RAG_EMBEDDING_REVISION")))
    # Lock protects eviction as well as lookup; no connection can close during a query.
    with _lock:
        if key not in _cache:
            # Repositories share model weights, while each keeps an isolated vector database.
            if key[1:] not in _embedders:
                _embedders[key[1:]] = create_embedder()
            embedder = _embedders[key[1:]]
            cache_dir = Path(os.getenv("RAG_CACHE_DIR", str(Path.home() / ".cache" / "nhom20-rag")))
            cache_dir.mkdir(parents=True, exist_ok=True)
            identity = hashlib.sha256(repr((str(root), embedder.name, embedder.dimensions)).encode()).hexdigest()
            store = SQLiteVectorStore(embedder, cache_dir / f"{identity}.sqlite3")
            _cache[key] = (QAAgent(indexer=IncrementalIndexer(root, dense_store=store)), threading.RLock())
            while len(_cache) > 8:
                _, (old, _) = _cache.popitem(last=False)
                old.indexer.dense_store.close()
        _cache.move_to_end(key)
        agent, run_lock = _cache[key]
        with run_lock:
            agent.llm = client
            agent.top_k = top_k
            return agent.run(request, trace)
