"""Select candidate line ranges from the already screened live index."""

from __future__ import annotations

import re
from pathlib import Path

from .indexer import IncrementalIndexer
from .live_dense import Priority
from .overview import is_project_overview
from .retrieval import HybridRetriever

Span = tuple[str, int, int]

# An answer about absence or repository-wide coverage requires the full reader.
_WIDE = re.compile(
    r"\b(overview|architecture|entire|every|all|absence|missing|not implemented|"
    r"tổng quan|kiến trúc|toàn bộ|tất cả|không có|không tồn tại)\b", re.I,
)
_NEGATIVE = re.compile(
    r"\b(no evidence|no such|not found|not implemented|does not exist|"
    r"không (?:tìm thấy|có bằng chứng|tồn tại|được triển khai))\b", re.I,
)


def needs_full_scan(query: str, root: Path) -> bool:
    return bool(_WIDE.search(query)) or is_project_overview(query, root)


def needs_more_evidence(answer: str) -> bool:
    return bool(_NEGATIVE.search(answer))


def direct_hits(indexer: IncrementalIndexer, query: str) -> list[Span]:
    """Match symbols and documented examples before fuzzy retrieval."""
    # A path like pkg/__init__.py must not promote every __init__ method
    # ahead of the explicitly named function. Match before truncating hits.
    text = query.casefold()
    symbol_text = re.sub(r"[\w./-]+\.py\b", " ", text)
    names = set(re.findall(r"\b\w+\b", symbol_text))
    names.difference_update({"is", "and", "in", "or", "with", "return", "from"})
    terms = {name for name in names if len(name) >= 3} - {
        "the", "and", "for", "how", "with", "does", "what", "where", "from", "this",
    }
    exact = []
    examples = []
    for chunk in indexer.all_chunks():
        if chunk.chunk_type == "markdown_section" and len(terms) >= 3:
            # A command and its flags usually appear on one line. A long
            # document that mentions the terms separately is weaker evidence.
            for offset, line in enumerate(chunk.content.splitlines()):
                hits = terms.intersection(re.findall(r"\w+", line.casefold()))
                if len(hits) >= max(3, len(terms) - 1):
                    line_no = chunk.start_line + offset
                    if line_no <= chunk.end_line:
                        examples.append((-len(hits), (chunk.file_path, line_no, line_no)))
        symbol = chunk.symbol_name.casefold()
        if chunk.chunk_type not in ("function", "class") or symbol.split(".")[-1] not in names:
            continue
        span = (chunk.file_path, chunk.start_line, chunk.end_line)
        exact.append((chunk.file_path.casefold() not in text, symbol not in symbol_text, span))
    return [span for _, span in sorted(examples)[:2]] + [span for _, _, span in sorted(exact)]


def candidates(indexer: IncrementalIndexer, query: str, priority: Priority, limit: int) -> list[Span]:
    """Prefer named definitions, then interleave dense and lexical hits.

    Lexical search remains available when the optional embedding service is down.
    Never accept paths from user text as source paths.
    """
    ranked = direct_hits(indexer, query)
    hits = HybridRetriever(indexer).retrieve(query, top_k=limit)
    lexical = [(h.chunk.file_path, h.chunk.start_line, h.chunk.end_line) for h in hits]
    dense = [(path, lo, hi) for path, spans in priority.items() for lo, hi in spans]
    for i in range(max(len(dense), len(lexical))):
        ranked.extend(dense[i:i + 1])
        ranked.extend(lexical[i:i + 1])
    return list(dict.fromkeys(ranked))[:limit]
