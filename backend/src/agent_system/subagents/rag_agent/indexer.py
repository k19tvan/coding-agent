"""
Vector index builder and incremental re-indexer for RAG Codebase QA (UC-02).

Tracks file modification timestamps (mtime) and SHA-256 hashes to re-index only
modified files, avoiding unnecessary rescans of unchanged files.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from agent_system.subagents.rag_agent.chunking import ASTChunker, CodeChunk

IGNORE_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "build",
    ".egg-info",
}

INDEXABLE_EXTENSIONS = {".py", ".md", ".markdown"}


@dataclass
class FileMeta:
    """Metadata recorded for each indexed file to support incremental updates."""

    file_path: str
    mtime: float
    sha256: str
    chunk_ids: list[str] = field(default_factory=list)


@dataclass
class IndexStats:
    """Statistics returned by an indexing pass."""

    total_files: int
    indexed_files: int
    skipped_files: int
    total_chunks: int

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+")

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "as", "at", "be", "because", "been", "before", "being", "below",
    "between", "both", "but", "by", "can", "did", "do", "does", "doing", "down",
    "during", "each", "few", "for", "from", "further", "had", "has", "have", "having",
    "he", "her", "here", "hers", "herself", "him", "himself", "his", "how", "i",
    "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most",
    "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only",
    "or", "other", "our", "ours", "ourselves", "out", "over", "own", "same", "she",
    "should", "so", "some", "such", "than", "that", "the", "their", "theirs", "them",
    "themselves", "then", "there", "these", "they", "this", "those", "through", "to",
    "too", "under", "until", "up", "very", "was", "we", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "with", "you", "your", "yours",
    "yourself", "yourselves", "please", "explain"
}


def tokenize_code(text: str) -> list[str]:
    """
    Tokenize code text, breaking snake_case and CamelCase while preserving whole identifiers.
    Filters out common language stopwords and single-character tokens.
    """
    raw_tokens = _TOKEN_PATTERN.findall(text.lower())
    sub_tokens: list[str] = []
    for token in raw_tokens:
        if token in STOPWORDS or len(token) <= 1:
            continue
        sub_tokens.append(token)
        # Split snake_case
        if "_" in token:
            for part in token.split("_"):
                if len(part) > 1 and part not in STOPWORDS:
                    sub_tokens.append(part)
        # Split CamelCase if any uppercase was present
        camel_parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\W|$)|\d+", token)
        if len(camel_parts) > 1:
            for part in camel_parts:
                p = part.lower()
                if len(p) > 1 and p not in STOPWORDS:
                    sub_tokens.append(p)
    return sub_tokens


class SparseVectorIndex:
    """
    Pure-Python TF-IDF vector index with cosine similarity search.
    Provides fast, deterministic, zero-dependency semantic vector search.
    """

    def __init__(self) -> None:
        self.chunks: dict[str, CodeChunk] = {}
        self.chunk_vectors: dict[str, dict[str, float]] = {}
        self.chunk_norms: dict[str, float] = {}
        self.doc_freqs: Counter[str] = Counter()
        self.total_docs: int = 0

    def add_chunk(self, chunk: CodeChunk) -> None:
        """Add a single chunk to the index."""
        if chunk.chunk_id in self.chunks:
            self.remove_chunk(chunk.chunk_id)

        tokens = tokenize_code(f"{chunk.symbol_name} {chunk.content}")
        term_counts = Counter(tokens)

        self.chunks[chunk.chunk_id] = chunk
        self.chunk_vectors[chunk.chunk_id] = dict(term_counts)

        unique_tokens = set(term_counts.keys())
        for token in unique_tokens:
            self.doc_freqs[token] += 1
        self.total_docs += 1
        self._recompute_norms()

    def remove_chunk(self, chunk_id: str) -> None:
        """Remove a chunk from the index."""
        if chunk_id not in self.chunks:
            return

        term_counts = self.chunk_vectors.pop(chunk_id, {})
        self.chunk_norms.pop(chunk_id, None)
        del self.chunks[chunk_id]

        for token in term_counts:
            self.doc_freqs[token] -= 1
            if self.doc_freqs[token] <= 0:
                del self.doc_freqs[token]

        self.total_docs = max(0, self.total_docs - 1)
        self._recompute_norms()

    def _recompute_norms(self) -> None:
        """Recompute TF-IDF vector norms for all documents."""
        self.chunk_norms.clear()
        if self.total_docs == 0:
            return

        for chunk_id, tf_map in self.chunk_vectors.items():
            norm_sq = 0.0
            for term, count in tf_map.items():
                df = self.doc_freqs.get(term, 1)
                idf = math.log((self.total_docs + 1) / (df + 0.5)) + 1.0
                tfidf = count * idf
                norm_sq += tfidf * tfidf
            self.chunk_norms[chunk_id] = math.sqrt(norm_sq) if norm_sq > 0 else 1.0

    def search(self, query: str, top_k: int = 5) -> list[tuple[CodeChunk, float]]:
        """
        Search chunks using cosine similarity between query TF-IDF vector and document vectors.
        """
        if not self.chunks or self.total_docs == 0:
            return []

        query_tokens = tokenize_code(query)
        if not query_tokens:
            return []

        query_counts = Counter(query_tokens)
        query_tfidf: dict[str, float] = {}
        q_norm_sq = 0.0

        for term, count in query_counts.items():
            df = self.doc_freqs.get(term, 0)
            if df > 0:
                idf = math.log((self.total_docs + 1) / (df + 0.5)) + 1.0
                val = count * idf
                query_tfidf[term] = val
                q_norm_sq += val * val

        if q_norm_sq == 0.0:
            return []

        query_norm = math.sqrt(q_norm_sq)
        scores: list[tuple[CodeChunk, float]] = []

        for chunk_id, tf_map in self.chunk_vectors.items():
            dot_product = 0.0
            for term, q_val in query_tfidf.items():
                if term in tf_map:
                    df = self.doc_freqs.get(term, 1)
                    idf = math.log((self.total_docs + 1) / (df + 0.5)) + 1.0
                    doc_val = tf_map[term] * idf
                    dot_product += q_val * doc_val

            if dot_product > 0:
                doc_norm = self.chunk_norms.get(chunk_id, 1.0)
                sim = dot_product / (query_norm * doc_norm)
                scores.append((self.chunks[chunk_id], sim))

        scores.sort(key=lambda item: item[1], reverse=True)
        return scores[:top_k]


class IncrementalIndexer:
    """
    Builds and incrementally maintains an index of codebase chunks.
    Only re-reads and re-chunks files whose mtime or SHA-256 hash has changed.
    """

    def __init__(self, base_dir: Path | str | None = None) -> None:
        self.base_dir = Path(base_dir).resolve() if base_dir else None
        self.chunker = ASTChunker(base_dir=self.base_dir)
        self.vector_index = SparseVectorIndex()
        self.files: dict[str, FileMeta] = {}

    def _is_ignored(self, path: Path) -> bool:
        for part in path.parts:
            if part in IGNORE_DIRS or part.startswith("."):
                return True
        return False

    def _discover_files(self, repo_path: Path) -> list[Path]:
        """Discover indexable source and documentation files."""
        discovered: list[Path] = []
        for root, dirs, files in os.walk(repo_path):
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".")]
            for file_name in files:
                ext = Path(file_name).suffix.lower()
                if ext in INDEXABLE_EXTENSIONS:
                    file_p = Path(root) / file_name
                    if not self._is_ignored(file_p.relative_to(repo_path)):
                        discovered.append(file_p)
        return discovered

    def _relative_path(self, path: Path, repo_path: Path) -> str:
        try:
            return str(path.resolve().relative_to(repo_path.resolve()))
        except ValueError:
            return str(path)

    def index_repo(self, repo_path: Path | str, force_full: bool = False) -> IndexStats:
        """
        Incrementally index the repository.
        Skips unchanged files whose mtime and content hash match previous scan.
        """
        repo_p = Path(repo_path).resolve()
        if not repo_p.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {repo_p}")

        if self.base_dir is None:
            self.base_dir = repo_p
            self.chunker = ASTChunker(base_dir=repo_p)

        discovered = self._discover_files(repo_p)
        current_rel_paths = {self._relative_path(p, repo_p): p for p in discovered}

        # 1. Handle deleted files
        deleted_paths = [p for p in self.files if p not in current_rel_paths]
        for rel_p in deleted_paths:
            old_meta = self.files.pop(rel_p)
            for c_id in old_meta.chunk_ids:
                self.vector_index.remove_chunk(c_id)

        # 2. Process discovered files
        indexed_count = 0
        skipped_count = 0

        for rel_p, abs_p in current_rel_paths.items():
            stat = abs_p.stat()
            current_mtime = stat.st_mtime

            if not force_full and rel_p in self.files:
                cached = self.files[rel_p]
                if cached.mtime == current_mtime:
                    skipped_count += 1
                    continue

                # mtime changed: compute SHA-256 to confirm content modification
                try:
                    content_bytes = abs_p.read_bytes()
                except OSError:
                    skipped_count += 1
                    continue

                sha256 = hashlib.sha256(content_bytes).hexdigest()
                if sha256 == cached.sha256:
                    # Content unchanged despite mtime change (e.g. touch)
                    cached.mtime = current_mtime
                    skipped_count += 1
                    continue

                # File was genuinely modified: replace its chunks
                for c_id in cached.chunk_ids:
                    self.vector_index.remove_chunk(c_id)

                chunks = self.chunker.chunk_file(abs_p)
                for chunk in chunks:
                    self.vector_index.add_chunk(chunk)

                self.files[rel_p] = FileMeta(
                    file_path=rel_p,
                    mtime=current_mtime,
                    sha256=sha256,
                    chunk_ids=[c.chunk_id for c in chunks],
                )
                indexed_count += 1

            else:
                # New file
                try:
                    content_bytes = abs_p.read_bytes()
                except OSError:
                    continue

                sha256 = hashlib.sha256(content_bytes).hexdigest()
                chunks = self.chunker.chunk_file(abs_p)
                for chunk in chunks:
                    self.vector_index.add_chunk(chunk)

                self.files[rel_p] = FileMeta(
                    file_path=rel_p,
                    mtime=current_mtime,
                    sha256=sha256,
                    chunk_ids=[c.chunk_id for c in chunks],
                )
                indexed_count += 1

        return IndexStats(
            total_files=len(current_rel_paths),
            indexed_files=indexed_count,
            skipped_files=skipped_count,
            total_chunks=len(self.vector_index.chunks),
        )

    def get_chunk(self, chunk_id: str) -> CodeChunk | None:
        """Retrieve chunk by its ID."""
        return self.vector_index.chunks.get(chunk_id)

    def all_chunks(self) -> list[CodeChunk]:
        """Return all indexed chunks."""
        return list(self.vector_index.chunks.values())
