"""SQLite-vec cosine search with source metadata and content-addressed reuse."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

import sqlite_vec

from .chunking import CodeChunk
from .embeddings import Embedder, normalize


class SQLiteVectorStore:
    def __init__(self, embedder: Embedder, path: str | Path = ":memory:"):
        self.embedder = embedder
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        try:
            self._initialize(embedder)
        except Exception:
            self.db.close()
            raise

    def _initialize(self, embedder: Embedder) -> None:
        self.db.enable_load_extension(True)
        sqlite_vec.load(self.db)
        self.db.enable_load_extension(False)
        self.db.execute("CREATE TABLE IF NOT EXISTS config (identity TEXT)")
        identity = f"{embedder.name}:{embedder.dimensions}"
        old = self.db.execute("SELECT identity FROM config").fetchone()
        if old and old[0] != identity:
            raise ValueError("Vector cache model/dimensions changed; choose a new cache path")
        if not old:
            self.db.execute("INSERT INTO config VALUES (?)", (identity,))
        self.db.execute("CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, chunk_id TEXT UNIQUE, digest TEXT, metadata TEXT)")
        self.db.execute("CREATE INDEX IF NOT EXISTS chunks_by_path ON chunks(json_extract(metadata, '$.file_path'))")
        self.db.execute(f"CREATE VIRTUAL TABLE IF NOT EXISTS vectors USING vec0(embedding float[{int(embedder.dimensions)}] distance_metric=cosine)")
        self.db.commit()

    def replace_file(self, file_path: str, chunks: list[CodeChunk]) -> int:
        records = self.db.execute(
            "SELECT id, chunk_id, digest FROM chunks WHERE json_extract(metadata, '$.file_path') = ?",
            (file_path,),
        )
        old = {cid: (row, digest) for row, cid, digest in records}
        changed = []
        for chunk in chunks:
            digest = hashlib.sha256(json.dumps(asdict(chunk), sort_keys=True).encode()).hexdigest()
            if chunk.chunk_id not in old or old[chunk.chunk_id][1] != digest:
                changed.append((chunk, digest))
        vectors = self.embedder.embed([f"{c.file_path}\n{c.symbol_name}\n{c.content}" for c, _ in changed]) if changed else []
        if len(vectors) != len(changed) or any(len(v) != self.embedder.dimensions for v in vectors):
            raise ValueError("Embedder returned an invalid vector batch")
        vectors = [normalize(v) for v in vectors]
        current = {c.chunk_id for c in chunks}
        replacements = {c.chunk_id for c, _ in changed}
        with self.db:
            for cid, (row, _) in old.items():
                if cid not in current or cid in replacements:
                    self.db.execute("DELETE FROM vectors WHERE rowid=?", (row,))
                    self.db.execute("DELETE FROM chunks WHERE id=?", (row,))
            for (chunk, digest), vector in zip(changed, vectors):
                # Store locations and digests only. The current source remains authoritative.
                metadata = asdict(chunk)
                del metadata["content"]
                metadata["file_type"] = Path(chunk.file_path).suffix
                cursor = self.db.execute(
                    "INSERT INTO chunks(chunk_id,digest,metadata) VALUES (?,?,?)",
                    (chunk.chunk_id, digest, json.dumps(metadata)),
                )
                self.db.execute("INSERT INTO vectors(rowid,embedding) VALUES (?,?)", (cursor.lastrowid, sqlite_vec.serialize_float32(vector)))
        return len(changed)

    def prune(self, live_paths: set[str]) -> None:
        with self.db:
            for row, metadata in self.db.execute("SELECT id, metadata FROM chunks").fetchall():
                if json.loads(metadata)["file_path"] not in live_paths:
                    self.db.execute("DELETE FROM vectors WHERE rowid=?", (row,))
                    self.db.execute("DELETE FROM chunks WHERE id=?", (row,))

    def search(self, query: str, top_k: int = 5) -> list[tuple[str, float]]:
        vector = self.embedder.embed([query], is_query=True)[0]
        if len(vector) != self.embedder.dimensions:
            raise ValueError("Query embedding dimensions mismatch")
        rows = self.db.execute(
            "SELECT chunks.chunk_id, matches.distance FROM (SELECT rowid,distance FROM vectors WHERE embedding MATCH ? AND k=? ORDER BY distance) matches JOIN chunks ON chunks.id=matches.rowid ORDER BY matches.distance, chunks.chunk_id",
            (sqlite_vec.serialize_float32(normalize(vector)), top_k),
        ).fetchall()
        return [(cid, max(0.0, 1.0 - distance)) for cid, distance in rows]

    def close(self) -> None:
        self.db.close()
