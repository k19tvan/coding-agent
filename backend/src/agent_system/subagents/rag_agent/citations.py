"""Parse source references from QA text, without treating code examples as evidence."""
from __future__ import annotations

import re

_RANGE = re.compile(
    r"(?:`(?P<quoted>[^`\n\r:]{1,768})|(?<![\w./\\-])(?P<plain>[\w./\\-]{1,768}))"
    r":L(?P<start>\d{1,9})(?:-L?(?P<end>\d{1,9}))?(?![\w-])"
)


def normalize_citation_brackets(text: str) -> str:
    """Accept both `[path:L1-L2]` and `path:L1-L2` without changing the ranges."""
    return re.sub(r"`\[([^`\[\]\r\n:]+:L\d+(?:-L?\d+)?)\]`", r"`\1`", text)


def without_citation_labels(text: str) -> str:
    """Prior answers can resolve pronouns, but must not supply stale sources."""
    return _RANGE.sub("", normalize_citation_brackets(text)).replace("``", "")


def extract_source_ranges(text: str) -> list[tuple[str, int, int]]:
    ranges: list[tuple[str, int, int]] = []
    body = re.sub(r"```.*?```|~~~.*?~~~", "", text, flags=re.S)
    for match in _RANGE.finditer(normalize_citation_brackets(body)):
        path = (match["quoted"] or match["plain"]).strip().replace("\\", "/")
        while path.startswith("./"):
            path = path[2:]
        ranges.append((path, int(match["start"]), int(match["end"] or match["start"])))
    return ranges
