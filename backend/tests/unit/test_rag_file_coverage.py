"""Coverage and safety checks for repository-wide QA indexing."""

import hashlib
import os
from pathlib import Path

import pytest

from agent_system.subagents.rag_agent import indexer
from agent_system.subagents.rag_agent.embeddings import HashEmbedder
from agent_system.subagents.rag_agent.indexer import IncrementalIndexer, read_indexable_text
from agent_system.subagents.rag_agent.vector_store import SQLiteVectorStore


def _write(root: Path, files: dict[str, str | bytes]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))


def test_all_supported_sources_keep_relative_paths_and_verified_bytes(tmp_path):
    files = {
        "README": "Dự án tính giá",
        "src/Tính giá.ts": "export const tínhGiá = (n: number) => n * 2",
        "src/Cart.tsx": "export const Cart = () => <h1>Giỏ hàng</h1>",
        "src/checkout.JS": "export function checkout(cart) { return cart.total; }",
        "include/price.hpp": "#pragma once\nint price();",
        "src/price.cpp": "int price() { return 2; }",
        "src/Main.java": "public class Main {}",
        "cmd/main.go": "package main\nfunc main() {}",
        "lib.rs": "pub fn sum(a: u32, b: u32) -> u32 { a + b }",
        "pricing.py": "def price(n):\n    return n * 2",
        "index.html": "<html><title>Giá</title></html>",
        "theme.css": "h1 { color: blue; }",
        "package.json": '{"scripts":{"build":"tsc"}}',
        "settings.yaml": "port: 3100",
        "go.mod": "module pricing",
        "Dockerfile": "FROM scratch",
        "Makefile": "build:\n\tgo build ./...",
        "run.sh": "#!/bin/sh\necho ready",
        "bin/deploy": "#!/usr/bin/env bash\nmake build",
        "schema.sql": "SELECT price FROM products;",
    }
    _write(tmp_path, files)
    indexed = []
    index = IncrementalIndexer(tmp_path)
    stats = index.index_repo(tmp_path, on_file_indexed=lambda path, count: indexed.append((path, count)))

    assert not stats.truncated
    assert stats.total_files == stats.indexed_files == len(files)
    assert set(indexed) == {(name, 1) for name in files}
    assert {chunk.file_path: chunk.content for chunk in index.all_chunks()} == files
    for name, content in files.items():
        assert read_indexable_text(tmp_path, tmp_path / name) == content
        assert index.files[name].sha256 == hashlib.sha256(content.encode("utf-8")).hexdigest()
    assert index.index_repo(tmp_path).indexed_files == 0


def test_long_non_python_source_has_contiguous_citable_ranges(tmp_path):
    lines = [f"  const value{i} = {i};" for i in range(340)]
    _write(tmp_path, {"src/main.ts": "\r\n".join(lines)})
    index = IncrementalIndexer(tmp_path)
    index.index_repo(tmp_path)
    chunks = index.all_chunks()
    assert len(chunks) > 1
    assert "\n".join(c.content for c in chunks) == "\n".join(lines)
    assert chunks[0].start_line == 1 and chunks[-1].end_line == len(lines)
    for chunk in chunks:
        assert chunk.content == "\n".join(lines[chunk.start_line - 1:chunk.end_line])
        assert chunk.citation == f"src/main.ts:L{chunk.start_line}-L{chunk.end_line}"


def test_chunking_uses_the_bytes_that_passed_screening(tmp_path, monkeypatch):
    source = tmp_path / "math.py"
    original = "\ufeffdef add(a, b):\r\n    return a + b\r\n".encode()
    source.write_bytes(original)
    screen = indexer._safe_text

    def edit_after_screening(path, raw):
        text = screen(path, raw)
        path.write_text("password = 'sensitive'\n", encoding="utf-8")
        return text

    monkeypatch.setattr(indexer, "_safe_text", edit_after_screening)
    index = IncrementalIndexer(tmp_path)
    index.index_repo(tmp_path)
    assert index.files["math.py"].sha256 == hashlib.sha256(original).hexdigest()
    chunk, = index.all_chunks()
    assert chunk.symbol_name == "add"
    assert chunk.content == "def add(a, b):\n    return a + b"
    assert index.index_repo(tmp_path).deleted_paths == ["math.py"]


def test_excluded_files_never_reach_embeddings_or_citations(tmp_path):
    class RecordingEmbedder(HashEmbedder):
        def __init__(self):
            self.sent = []

        def embed(self, texts, *, is_query=False):
            self.sent.extend(texts)
            return super().embed(texts, is_query=is_query)

    excluded = {
        "node_modules/pkg/index.js": "dependency",
        "Vendor/client.go": "vendored",
        "dist/app.js": "output",
        ".cache/a.py": "cache",
        "data.egg-info/README.md": "metadata",
        "target/debug/main.rs": "output",
        "app.min.js": "generated",
        "package-lock.json": "{}",
        ".env.local": "do not include",
        "credentials.json": "{}",
        "ops/secrets/local.json": "{}",
        "service-account-dev.json": "{}",
        "docs/key.md": "-----BEGIN RSA PRIVATE KEY-----",
        "client.ts": "export const apiKey = 'sensitive';",
        "bin/deploy": "#!/bin/sh\nexport AUTH_TOKEN=sensitive",
        "config.json": '{"nested":{"password":"sensitive"}}',
        "login.json": '{"access_token":"sensitive"}',
        "login.xml": "<settings><password>sensitive</password></settings>",
        "settings.json": '{"credential":"sensitive"}',
        "app.yaml": "database_password: sensitive",
        "log.txt": "Bearer abcdefghijklmnopqrst",
        "database.toml": 'url = "postgres://me:password@example/db"',
        "bad.js": b"\xff\xfefoo",
        "bad.py": b"print('x')\x00",
        "bad.ts": b"\x01\x02\x03",
        "bad.png": b"readable bytes with a binary extension",
        "bad.unknown": "unrecognized file",
    }
    _write(tmp_path, {**excluded, "main.go": "package main"})
    embedder = RecordingEmbedder()
    store = SQLiteVectorStore(embedder)
    try:
        index = IncrementalIndexer(tmp_path, dense_store=store)
        assert index.index_repo(tmp_path).indexed_paths == ["main.go"]
        assert embedder.sent == ["main.go\nmain.go\npackage main"]
        for name in excluded:
            assert read_indexable_text(tmp_path, tmp_path / name) is None, name

        # A once-safe file must disappear from both caches after it gains credentials.
        _write(tmp_path, {"main.go": 'const password = "sensitive"'})
        assert index.index_repo(tmp_path).deleted_paths == ["main.go"]
        assert not index.files and not index.all_chunks()
        assert store.db.execute("SELECT count(*) FROM chunks").fetchone()[0] == 0
        assert len(embedder.sent) == 1
    finally:
        store.close()


def test_citation_reader_and_index_reject_aliases_and_special_files(tmp_path):
    repo = tmp_path / "repo"
    _write(tmp_path, {"outside/a.ts": "outside", "repo/src/b.ts": "inside"})
    (repo / "linked").symlink_to(tmp_path / "outside", target_is_directory=True)
    (repo / "alias").symlink_to(repo / "src", target_is_directory=True)
    (repo / "link.ts").symlink_to(tmp_path / "outside/a.ts")
    os.link(tmp_path / "outside/a.ts", repo / "hard.ts")
    blocked = ["linked/a.ts", "alias/b.ts", "../outside/a.ts", "link.ts", "hard.ts"]
    if hasattr(os, "mkfifo"):
        os.mkfifo(repo / "pipe.ts")
        blocked.append("pipe.ts")
    for name in blocked:
        assert read_indexable_text(repo, repo / name) is None
    assert IncrementalIndexer(repo).index_repo(repo).indexed_paths == ["src/b.ts"]


@pytest.mark.parametrize(("limit", "threshold", "expected"), [
    ("MAX_FILES", 1, ["a.js"]),
    ("MAX_FILE_BYTES", 5, ["b.js", "c.js"]),
    ("MAX_TOTAL_BYTES", 11, ["a.js", "b.js"]),
])
def test_limits_are_reported_and_never_keep_partial_or_stale_content(
    tmp_path, monkeypatch, limit, threshold, expected,
):
    _write(tmp_path, {"a.js": "123456", "b.js": "12345", "c.js": "1234"})
    index = IncrementalIndexer(tmp_path)
    assert not index.index_repo(tmp_path).truncated
    monkeypatch.setattr(indexer, limit, threshold)
    stats = index.index_repo(tmp_path)
    assert stats.truncated
    assert list(index.files) == expected
    assert [c.file_path for c in index.all_chunks()] == expected
