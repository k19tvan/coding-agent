"""Embedding adapters. Hash embeddings are a deterministic smoke-test backend only."""
from __future__ import annotations

import hashlib
import json
import math
import os
import urllib.request
from typing import Protocol, Sequence

from agent_system.core.llm.client import LLMConfigError
from agent_system.core.llm.model_http import ModelRequestDenied, model_response


class Embedder(Protocol):
    name: str
    dimensions: int

    def embed(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]: ...


def normalize(vector: Sequence[float]) -> list[float]:
    values = [float(v) for v in vector]
    if not values or any(not math.isfinite(v) for v in values):
        raise ValueError("Embedding must contain finite numbers")
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values] if norm else values


class HashEmbedder:
    """Small offline test double; does not claim semantic understanding."""
    name = "hash-smoke-v2-unicode"
    dimensions = 256

    def embed(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]:
        from .indexer import tokenize_code
        output = []
        for text in texts:
            vector = [0.0] * self.dimensions
            for token in tokenize_code(text):
                digest = hashlib.sha256(token.encode()).digest()
                vector[int.from_bytes(digest[:4], "little") % self.dimensions] += 1 if digest[4] & 1 else -1
            output.append(normalize(vector))
        return output


def _qwen_query(text: str) -> str:
    return ("Instruct: Given a question about a software repository, retrieve relevant source code "
            f"or documentation that answers it.\nQuery: {text}")


class SentenceTransformerEmbedder:
    """Loads an explicitly cached model without networking by default."""
    def __init__(self, model: str = "Qwen/Qwen3-Embedding-0.6B", *, offline: bool = True):
        from sentence_transformers import SentenceTransformer
        # Keep GPU usage bounded on a shared server and preserve model-specific query formatting.
        revision = os.getenv("RAG_EMBEDDING_REVISION") or None
        self.model = SentenceTransformer(model, revision=revision, device=os.getenv("RAG_EMBEDDING_DEVICE", "cpu"), local_files_only=offline, trust_remote_code=False)
        self.model.max_seq_length = int(os.getenv("RAG_EMBEDDING_MAX_LENGTH", "1024"))
        self.model_id = model.lower()
        self.name = f"sentence-transformers:{model}:revision={revision or 'default'}:max{self.model.max_seq_length}:query-v1"
        self.dimensions = self.model.get_sentence_embedding_dimension()

    def embed(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]:
        if not texts:
            return []
        inputs = list(texts)
        if "qwen3-embedding" in self.model_id and is_query:
            inputs = [_qwen_query(text) for text in inputs]
        elif "e5" in self.model_id:
            inputs = [("query: " if is_query else "passage: ") + text for text in inputs]
        return self.model.encode(inputs, batch_size=int(os.getenv("RAG_EMBEDDING_BATCH_SIZE", "4")), normalize_embeddings=True, show_progress_bar=False).tolist()


class APIEmbedder:
    """OpenAI-compatible embeddings endpoint; preserves provider response ordering."""
    def __init__(self, model: str, dimensions: int, base_url: str, api_key: str):
        if dimensions < 1:
            raise ValueError("Embedding dimensions must be positive")
        self.name, self.dimensions = f"api:{base_url}:{model}", dimensions
        self.model, self.base_url, self.api_key = model, base_url.rstrip("/"), api_key

    def embed(self, texts: Sequence[str], *, is_query: bool = False) -> list[list[float]]:
        if is_query and "qwen3-embedding" in self.model.lower():
            texts = [_qwen_query(text) for text in texts]
        page_size = max(1, min(8, int(os.getenv("RAG_EMBEDDING_BATCH_SIZE", "4"))))
        vectors = []
        for start in range(0, len(texts), page_size):
            vectors.extend(self._embed_page(texts[start:start + page_size]))
        return vectors

    def _embed_page(self, texts: Sequence[str]) -> list[list[float]]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/embeddings",
            data=json.dumps({"model": self.model, "input": list(texts)}, ensure_ascii=False).encode(),
            headers=headers,
            method="POST",
        )
        try:
            with model_response(request, timeout=30) as response:
                data = json.load(response)["data"]
        except ModelRequestDenied as exc:
            raise LLMConfigError(str(exc)) from exc
        ordered = sorted(data, key=lambda item: item["index"])
        if [item["index"] for item in ordered] != list(range(len(texts))):
            raise ValueError("Embedding API returned missing or duplicate indices")
        vectors = [normalize(item["embedding"]) for item in ordered]
        if any(len(v) != self.dimensions for v in vectors):
            raise ValueError("Embedding API returned unexpected dimensions")
        return vectors


def create_embedder() -> Embedder:
    backend = os.getenv("RAG_EMBEDDER", "hash" if os.getenv("LLM_PROVIDER", "fake") == "fake" else "local")
    if backend == "hash":
        return HashEmbedder()
    if backend == "local":
        return SentenceTransformerEmbedder(
            os.getenv("RAG_EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B"),
            offline=os.getenv("RAG_EMBEDDING_OFFLINE", "1") != "0",
        )
    if backend == "api":
        return APIEmbedder(
            os.getenv("RAG_EMBEDDING_MODEL", "text-embedding-3-small"),
            int(os.getenv("RAG_EMBEDDING_DIMENSIONS", "1536")),
            os.getenv("RAG_EMBEDDING_BASE_URL", "https://api.openai.com/v1"),
            # Embedding and generation can use different providers (e.g. UIT vs OpenAI).
            os.getenv("RAG_EMBEDDING_API_KEY", ""),
        )
    raise ValueError(f"Unknown RAG_EMBEDDER: {backend}")
