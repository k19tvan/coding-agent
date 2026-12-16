"""Optional semantic ranking of the same sources the live reader will inspect."""
from __future__ import annotations

import hashlib
import os
import threading
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from agent_system.core.trace import TraceRecorder

from .embeddings import Embedder, create_embedder
from .indexer import IncrementalIndexer
from .retrieval import HybridRetriever
from .vector_store import SQLiteVectorStore

# A turn opens its own SQLite handle. Serialize updates and search of a given
# cache, then release the lock before any chat completions or follow-up calls.
_LOCKS = tuple(threading.Lock() for _ in range(64))
Priority = dict[str, list[tuple[int, int]]]


_MODEL_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _local_model(settings: tuple[str | None, ...]) -> Embedder:
    # Local weights are shared; repository contents stay in separate stores.
    return create_embedder()


def _live_embedder() -> Embedder:
    if os.getenv("RAG_EMBEDDER") != "local":
        return create_embedder()
    settings = tuple(os.getenv("RAG_EMBEDDING_" + key) for key in
                     ("MODEL", "REVISION", "DEVICE", "OFFLINE", "MAX_LENGTH"))
    # Serialize cold starts too; lru_cache alone can invoke the loader twice.
    with _MODEL_LOCK:
        return _local_model(settings)


def rank_sources(indexer: IncrementalIndexer, query: str, top_k: int, trace: TraceRecorder) -> Priority:
    if os.getenv("RAG_LIVE_DENSE") != "1":
        return {}
    try:
        if os.getenv("RAG_EMBEDDER") not in {"api", "local"}:
            raise ValueError("Live dense ranking requires an embedding model")
        embedder = _live_embedder()
        cache = Path(os.getenv("RAG_CACHE_DIR", str(Path.home() / ".cache" / "nhom20-rag")))
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = (str(indexer.base_dir), embedder.name, embedder.dimensions,
               os.getenv("RAG_EMBEDDING_REVISION"), os.getenv("RAG_EMBEDDING_MAX_LENGTH"))
        identity = hashlib.sha256(repr(key).encode()).hexdigest()
        path = cache / f"live-{identity}.sqlite3"
        with _LOCKS[int(identity[:2], 16) % len(_LOCKS)], closing(SQLiteVectorStore(embedder, path)) as store:
            store.prune(set(indexer.files))
            embedded = 0
            # Reuse the filtered, hash-checked snapshot. No second directory walk.
            for name, meta in indexer.files.items():
                chunks = [indexer.vector_index.chunks[cid] for cid in meta.chunk_ids]
                embedded += store.replace_file(name, chunks)
            # Live scores set reading order only. Broad or multilingual queries
            # can have useful nearest neighbours below the offline cutoff.
            hits = HybridRetriever(indexer).retrieve(query, top_k, dense_store=store, min_dense=0.0)
    except Exception as exc:
        # Do not expose service addresses, authorization headers or source text.
        trace.add("rag_dense_fallback", error_type=type(exc).__name__)
        return {}

    priority: Priority = {}
    for hit in hits:
        chunk = hit.chunk
        priority.setdefault(chunk.file_path, []).append((chunk.start_line, chunk.end_line))
    trace.add("rag_dense_ranking", model=os.getenv("RAG_EMBEDDING_MODEL", getattr(embedder, "model_id", "")),
              dimensions=embedder.dimensions, count=len(hits), embedded_chunks=embedded,
              top_files=list(priority), top_citations=[hit.citation for hit in hits], fusion="rrf")
    return priority
