"""
Hybrid retriever combining semantic vector similarity and exact symbol matching (UC-02).

Performs score fusion across AST symbol matches and TF-IDF vector similarity
to ensure high recall and precision on codebase inquiries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

from agent_system.subagents.rag_agent.chunking import CodeChunk
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer

_IDENTIFIER_PATTERN = re.compile(r"\b[^\W\d]\w*\b", re.UNICODE)


@dataclass
class ScoredChunk:
    """A retrieved chunk with its composite score breakdown."""

    chunk: CodeChunk
    score: float
    symbol_score: float
    semantic_score: float
    dense_score: float = 0.0

    @property
    def citation(self) -> str:
        return self.chunk.citation


class HybridRetriever:
    """
    Hybrid retriever that blends exact symbol matching with vector semantic search.
    """

    def __init__(
        self,
        indexer: IncrementalIndexer,
        symbol_weight: float = 0.55,
        vector_weight: float = 0.45,
    ) -> None:
        self.indexer = indexer
        self.symbol_weight = symbol_weight
        self.vector_weight = vector_weight

    def _extract_query_symbols(self, query: str) -> set[str]:
        """Extract candidate symbol identifiers from the query string."""
        raw_tokens = set(_IDENTIFIER_PATTERN.findall(query))
        # Filter out trivial English stopwords that match identifier pattern
        stopwords = {
            "the", "a", "an", "is", "are", "in", "on", "at", "to", "for",
            "and", "or", "how", "what", "where", "why", "which", "does",
            "do", "when", "can", "if", "not", "please", "code", "function",
            "class", "method", "module", "file", "handle", "return", "raises"
        }
        return {t for t in raw_tokens if t.lower() not in stopwords and len(t) > 1}

    def _compute_symbol_score(self, chunk: CodeChunk, query_symbols: set[str], query: str) -> float:
        """
        Score a chunk based on exact and partial matches with query symbols.
        """
        if not query_symbols:
            return 0.0

        symbol = chunk.symbol_name
        symbol_lower = symbol.lower()
        q_lower = query.lower()

        # 1. Exact match of full symbol name in query
        if symbol_lower in {s.lower() for s in query_symbols} or re.search(rf"(?<!\w){re.escape(symbol_lower)}(?!\w)", q_lower):
            return 1.0

        # 2. Method matching: e.g. "Calculator.divide" matches "divide" or "Calculator"
        if "." in symbol:
            parts = symbol.split(".")
            for part in parts:
                if part in query_symbols:
                    return 0.85

        # 3. Partial symbol match or presence of target function signature
        for sym in query_symbols:
            sym_lower = sym.lower()
            if len(sym_lower) >= 3 and sym_lower in symbol_lower:
                return 0.75
            # Match def <symbol> or class <symbol> in chunk content
            if f"def {sym}" in chunk.content or f"class {sym}" in chunk.content:
                return 0.70

        # 4. Symbol token overlap
        chunk_tokens = set(_IDENTIFIER_PATTERN.findall(symbol_lower))
        query_tokens_lower = {s.lower() for s in query_symbols}
        overlap = chunk_tokens.intersection(query_tokens_lower)
        if overlap:
            return 0.5 * (len(overlap) / max(len(chunk_tokens), 1))

        return 0.0

    def retrieve(self, query: str, top_k: int = 5, *, dense_store=None, min_dense: float = 0.45) -> list[ScoredChunk]:
        """
        Perform hybrid retrieval combining exact symbol matches and vector semantic search.
        """
        all_chunks = self.indexer.all_chunks()
        if not all_chunks:
            return []

        query_symbols = self._extract_query_symbols(query)

        # 1. Vector semantic search
        vector_results = self.indexer.vector_index.search(query, top_k=max(top_k * 4, 20))
        vector_score_map: dict[str, float] = {chunk.chunk_id: score for chunk, score in vector_results}

        # 2. Evaluate all candidate chunks (those in vector top results OR matching symbols)
        # A dotted identifier is stronger evidence than either of its components.
        # Consecutive document words retain meaning that a bag-of-words index loses.
        dotted = set(re.findall(r"\b\w+(?:\.\w+)+\b", query.casefold()))
        words = _IDENTIFIER_PATTERN.findall(query.casefold())
        phrases = {" ".join(row) for row in zip(words, words[1:], words[2:])
                   if len(row[0]) > 2 and len(row[2]) > 2}
        exact_ids = set()
        candidate_ids: set[str] = set(vector_score_map.keys())
        for chunk in all_chunks:
            sym_score = self._compute_symbol_score(chunk, query_symbols, query)
            if chunk.symbol_name.casefold() in dotted:
                exact_ids.add(chunk.chunk_id)
            elif phrases and chunk.file_path.lower().endswith((".md", ".rst", ".txt")):
                tokens = _IDENTIFIER_PATTERN.findall(chunk.content.casefold())
                if any(" ".join(row) in phrases for row in zip(tokens, tokens[1:], tokens[2:])):
                    exact_ids.add(chunk.chunk_id)
            if sym_score > 0.4 or chunk.chunk_id in exact_ids:
                candidate_ids.add(chunk.chunk_id)

        scored: list[ScoredChunk] = []
        for cid in candidate_ids:
            chunk = self.indexer.get_chunk(cid)
            if not chunk:
                continue

            sym_score = self._compute_symbol_score(chunk, query_symbols, query)
            if cid in exact_ids:
                sym_score = 1.0
            sem_score = vector_score_map.get(cid, 0.0)

            # Combined hybrid fusion score
            final_score = (self.symbol_weight * sym_score) + (self.vector_weight * sem_score)
            if final_score > 0.10:
                scored.append(
                    ScoredChunk(
                        chunk=chunk,
                        score=final_score,
                        symbol_score=sym_score,
                        semantic_score=sem_score,
                    )
                )

        # Preserve relevance scores for abstention; rank candidates with RRF.
        # A dense hit alone is not sufficient evidence that a feature exists.
        if dense_store is None:
            dense_store = self.indexer.dense_store
        if dense_store is not None:
            dense_results = dense_store.search(query, max(top_k * 4, 20))
            dense_map = dict(dense_results)
            by_id = {sc.chunk.chunk_id: sc for sc in scored}
            for cid, similarity in dense_results:
                chunk = self.indexer.get_chunk(cid)
                if chunk and similarity >= min_dense and cid not in by_id:
                    by_id[cid] = ScoredChunk(chunk, similarity * 0.45, 0.0, 0.0)
            scored = list(by_id.values())
            for sc in scored:
                sc.dense_score = dense_map.get(sc.chunk.chunk_id, 0.0)
        else:
            dense_results = []
        ranks: dict[str, float] = {}
        symbol_results = sorted((sc for sc in scored if sc.symbol_score > 0.4), key=lambda sc: (-sc.symbol_score, sc.chunk.chunk_id))
        lists = [
            [sc.chunk.chunk_id for sc in symbol_results],
            [chunk.chunk_id for chunk, _ in vector_results],
            [cid for cid, similarity in dense_results if similarity >= min_dense],
        ]
        for ranking in lists:
            for rank, cid in enumerate(ranking, 1):
                ranks[cid] = ranks.get(cid, 0.0) + 1 / (60 + rank)
        scored.sort(key=lambda sc: (
            sc.chunk.chunk_id not in exact_ids, -ranks.get(sc.chunk.chunk_id, 0.0), -sc.score, sc.chunk.chunk_id
        ))
        return scored[:top_k]
