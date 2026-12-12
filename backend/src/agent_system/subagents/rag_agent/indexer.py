"""
Vector index builder and incremental re-indexer for RAG Codebase QA (UC-02).

Checks repository paths and content before indexing. Uses SHA-256 hashes to
avoid re-chunking or re-embedding unchanged files.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from agent_system.core.security.policy import denied_path_reason
from agent_system.subagents.rag_agent.chunking import ASTChunker, CodeChunk

# Match the size limits for repositories selected in the browser.
MAX_FILES = 3_000
MAX_FILE_BYTES = 2_000_000
MAX_TOTAL_BYTES = 32_000_000

IGNORE_DIRS = {
    "__pycache__", "venv", "env", "site-packages", "node_modules", "bower_components",
    "vendor", "dist", "build", "out", "target", "coverage", "htmlcov", "cache", "caches",
    "__macosx", "third_party", "third-party",
}

INDEXABLE_EXTENSIONS = {
    ".py", ".pyi", ".pyw", ".pyx", ".pxd", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx",
    ".mts", ".cts", ".vue", ".svelte", ".astro", ".html", ".htm", ".css", ".scss", ".less",
    ".sass", ".styl", ".jinja", ".jinja2", ".j2", ".hbs", ".ejs", ".njk", ".pug", ".twig",
    ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hxx", ".hh", ".inl", ".cu", ".cuh",
    ".m", ".mm", ".swift", ".java", ".kt", ".kts", ".gradle", ".groovy", ".scala",
    ".cs", ".fs", ".fsx", ".vb", ".razor", ".cshtml", ".go", ".rs", ".dart", ".zig",
    ".php", ".rb", ".pl", ".pm", ".lua", ".r", ".jl", ".ex", ".exs", ".erl", ".hs",
    ".ml", ".clj", ".cljs", ".sol", ".asm", ".s", ".v", ".vhd", ".f", ".f90",
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1", ".cmd", ".bat", ".mk", ".cmake",
    ".sql", ".graphql", ".gql", ".proto", ".prisma", ".tf", ".hcl", ".dockerfile",
    ".md", ".markdown", ".mdx", ".rst", ".txt", ".adoc", ".tex", ".org", ".feature",
    ".toml", ".yaml", ".yml", ".json", ".jsonc", ".json5", ".xml", ".ini", ".properties",
    ".conf", ".config", ".cfg", ".csproj", ".fsproj", ".sln", ".mod", ".gemspec",
}
_INDEXABLE_NAMES = {
    "readme", "contributing", "agents", "conventions", "changelog", "license", "copying",
    "dockerfile", "containerfile", "makefile", "gnumakefile", "justfile", "jenkinsfile",
    "procfile", "pipfile", "gemfile", "rakefile", "gradlew", "mvnw",
    ".gitignore", ".gitattributes", ".dockerignore", ".editorconfig", ".prettierrc",
    ".eslintrc", ".flake8",
}
_GENERATED_FILES = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml"}
_SENSITIVE_NAME = re.compile(
    r"(?:^|[._-])(?:credentials?|secrets?|service[-_]?account|client[-_]?secret|private[-_]?key|"
    r"id_(?:rsa|ed25519|ecdsa|dsa)|passwords?|api[-_]?keys?|access[-_]?tokens?)(?:[._-]|$)", re.I
)
# A source can have a benign filename and still contain a credential. Match
# literals in code and also bare values in config files and shell assignments.
_CREDENTIAL_KEY = (
    r"(?:api[_-]?key|(?:access|refresh|auth)[_-]?token|client[_-]?secret|secret(?:[_-]?key)?|"
    r"password|passwd|pwd|private[_-]?key|\btoken|credentials?)"
)
_SECRET = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|(?:\bsk[-_]|gh[pousr]_|github_pat_|xox[baprs]-|uit_RSE_)[\w-]{12,}|"
    r"\bAKIA[A-Z0-9]{16}|Bearer\s+[\w.~+/=-]{12,}|://[^/\s:@]+:[^/\s@]+@|"
    rf"""<{_CREDENTIAL_KEY}>\s*[^<\s]|{_CREDENTIAL_KEY}["']?\s*[:=]\s*["'\x60][^"'\x60\r\n]""", re.I
)
_UNQUOTED_SECRET = re.compile(rf"""{_CREDENTIAL_KEY}["']?\s*[:=]\s*[^\s"']""", re.I)
_CONFIG_AND_SCRIPTS = {
    ".yaml", ".yml", ".toml", ".conf", ".config", ".ini", ".cfg", ".properties", ".tf",
    ".json", ".json5", ".jsonc", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".cmd", ".bat",
    ".txt", ".mk", ".dockerfile",
}
_BINARY_CONTROL = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]")


def _ignored_dir(name: str) -> bool:
    name = name.casefold()
    return name.startswith(".") or name in IGNORE_DIRS or name.endswith(".egg-info")


def _is_source(relative: Path) -> bool:
    name = relative.name.casefold()
    if (not name or name in _GENERATED_FILES or name.endswith((".min.css", ".min.js"))
            or (name.startswith(".") and name not in _INDEXABLE_NAMES)
            or any(_ignored_dir(d) for d in relative.parts[:-1])
            or denied_path_reason(relative) or any(_SENSITIVE_NAME.search(part) for part in relative.parts)
            or not relative.as_posix().isprintable() or _SECRET.search(relative.as_posix())):
        return False
    return (relative.suffix.casefold() in INDEXABLE_EXTENSIONS or name in _INDEXABLE_NAMES
            or name.startswith(("dockerfile.", "containerfile.")) or "." not in name)


def _read_source(root: Path, path: Path, remaining: int) -> tuple[os.stat_result, bytes] | None:
    """Read a single bounded snapshot. Never follow directory aliases or open special files."""
    try:
        if denied_path_reason(root) or not _is_source(path.relative_to(root)):
            return None
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve() != path:
            return None
        limit = min(MAX_FILE_BYTES, remaining)
        if info.st_size > limit:
            return info, b""
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            opened = os.fstat(source.fileno())
            if not os.path.samestat(info, opened) or opened.st_nlink != 1:
                return None
            return opened, source.read(limit + 1)
    except (OSError, RuntimeError, ValueError):
        return None


def _safe_text(path: Path, data: bytes) -> str | None:
    if not data or len(data) > MAX_FILE_BYTES or _BINARY_CONTROL.search(data):
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if (not path.suffix and path.name.casefold() not in _INDEXABLE_NAMES
            and not text.startswith(("#!", "\ufeff#!"))):
        return None
    if not text.strip() or _SECRET.search(text):
        return None
    if (not path.suffix or path.suffix.casefold() in _CONFIG_AND_SCRIPTS) and _UNQUOTED_SECRET.search(text):
        return None
    return text


def read_indexable_text(root: Path, path: Path) -> str | None:
    """Apply the same repository and content checks to a proposed source citation."""
    snapshot = _read_source(root, path, MAX_FILE_BYTES)
    return _safe_text(path, snapshot[1]) if snapshot else None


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
    embedded_chunks: int = 0
    indexed_paths: list[str] = field(default_factory=list)
    deleted_paths: list[str] = field(default_factory=list)
    truncated: bool = False

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


_TOKEN_PATTERN = re.compile(r"\w+", re.UNICODE)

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
    Provides deterministic lexical search; dense embeddings are stored separately.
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
        self._norms_dirty = True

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
        self._norms_dirty = True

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

        if getattr(self, "_norms_dirty", False):
            self._recompute_norms()
            self._norms_dirty = False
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
    Re-check each source on every pass, but only re-chunk content that changed.
    """

    def __init__(self, base_dir: Path | str | None = None, *, dense_store=None) -> None:
        self.base_dir = Path(base_dir).resolve() if base_dir else None
        self.chunker = ASTChunker(base_dir=self.base_dir)
        self.dense_store = dense_store
        self.last_indexed_paths: list[str] = []
        self.last_deleted_paths: list[str] = []
        self.vector_index = SparseVectorIndex()
        self.files: dict[str, FileMeta] = {}

    def _discover_files(self, repo_path: Path) -> Iterator[Path]:
        for root, dirs, files in os.walk(repo_path, followlinks=False):
            parent = Path(root)
            dirs[:] = sorted(
                d for d in dirs if not _ignored_dir(d) and not _SENSITIVE_NAME.search(d)
                and not (parent / d).is_symlink()
            )
            for name in sorted(files):
                yield parent / name

    def index_repo(self, repo_path: Path | str, force_full: bool = False, *, on_file_indexed=None) -> IndexStats:
        repo_p = Path(repo_path).resolve()
        if not repo_p.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {repo_p}")
        if self.base_dir is not None and self.base_dir != repo_p:
            raise ValueError("An indexer belongs to exactly one repository")
        self.base_dir = repo_p
        self.chunker = ASTChunker(base_dir=repo_p)
        live_paths: set[str] = set()
        pending: dict[str, tuple[FileMeta, str]] = {}
        remaining = MAX_TOTAL_BYTES
        truncated = False
        for path in self._discover_files(repo_p):
            snapshot = _read_source(repo_p, path, remaining)
            if snapshot is None:
                continue
            info, raw = snapshot
            if max(info.st_size, len(raw)) > min(remaining, MAX_FILE_BYTES):
                truncated = True
                continue
            remaining -= len(raw)
            content = _safe_text(path, raw)
            if content is None:
                continue
            if len(live_paths) >= MAX_FILES:
                truncated = True
                break
            rel = path.relative_to(repo_p).as_posix()
            live_paths.add(rel)
            # Editors may preserve mtime and size. Hash the exact bytes we inspected.
            digest = hashlib.sha256(raw).hexdigest()
            previous = self.files.get(rel)
            if not force_full and previous and digest == previous.sha256:
                previous.mtime = info.st_mtime
                continue
            pending[rel] = FileMeta(rel, info.st_mtime, digest), content

        # A source that became sensitive, unreadable or binary must also leave the cache.
        self.last_indexed_paths = []
        self.last_deleted_paths = sorted(self.files.keys() - live_paths)
        if self.dense_store:
            self.dense_store.prune(live_paths)
        for rel in self.last_deleted_paths:
            for cid in self.files.pop(rel).chunk_ids:
                self.vector_index.remove_chunk(cid)
        embedded = 0
        for rel, (meta, content) in pending.items():
            chunks = self.chunker.chunk_text(content, rel)
            # Embed before changing sparse state; a provider failure leaves this file retryable.
            if self.dense_store:
                embedded += self.dense_store.replace_file(rel, chunks)
            if previous := self.files.get(rel):
                for cid in previous.chunk_ids:
                    self.vector_index.remove_chunk(cid)
            for chunk in chunks:
                self.vector_index.add_chunk(chunk)
            meta.chunk_ids = [c.chunk_id for c in chunks]
            self.files[rel] = meta
            self.last_indexed_paths.append(rel)
            if on_file_indexed is not None:
                on_file_indexed(rel, len(chunks))
        return IndexStats(
            total_files=len(live_paths), indexed_files=len(pending),
            skipped_files=len(live_paths) - len(pending), total_chunks=len(self.vector_index.chunks),
            embedded_chunks=embedded, indexed_paths=self.last_indexed_paths,
            deleted_paths=self.last_deleted_paths, truncated=truncated,
        )

    def get_chunk(self, chunk_id: str) -> CodeChunk | None:
        return self.vector_index.chunks.get(chunk_id)

    def all_chunks(self) -> list[CodeChunk]:
        return list(self.vector_index.chunks.values())
