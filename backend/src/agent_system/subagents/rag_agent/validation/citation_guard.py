"""Citation validator for verifying file existence, line bounds, and content relevance.

Complies with UC-02 acceptance criteria:
1. 100% of generated citations are verified against real repo files.
2. Invalid citations (nonexistent files, out-of-bounds line ranges, path traversal)
   are identified and rejected with explicit warnings.
3. Content snippets are verified against the cited lines when provided.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from agent_system.core.contracts import Citation

# Regex matching:
# 1. path/to/file.ext:L10-L20 or :L10
# 2. path/to/file.ext:10-20 or :10
# 3. optional leading backticks, brackets, quotes or ./ prefixes
_CITATION_REGEX = re.compile(
    r"""
    (?:\b|[`'"\[(]|\s|^)
    ([a-zA-Z0-9_\-./\\]+\.[a-zA-Z0-9_]+)   # Group 1: File path with extension
    :                                      # Separator colon
    L?(\d+)                                # Group 2: Start line
    (?:-L?(\d+))?                          # Group 3: Optional end line
    (?=[\]`'")\s,;:!?.]|$)                  # Lookahead boundary (including sentence ending period)
    """,
    re.VERBOSE,
)


@dataclass
class CitationValidationOutcome:
    """Aggregated outcome of validating a set of citations against a repository."""

    is_valid: bool
    valid_citations: list[Citation] = field(default_factory=list)
    invalid_citations: list[Citation] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def total_count(self) -> int:
        return len(self.valid_citations) + len(self.invalid_citations)

    @property
    def validity_rate(self) -> float:
        if self.total_count == 0:
            return 1.0
        return len(self.valid_citations) / self.total_count


def parse_citations_from_text(text: str) -> list[Citation]:
    """
    Extract all inline code citations from unstructured text.

    Supported patterns:
        - `path/to/file.py:L10-L20`
        - `path/to/file.py:L15`
        - `path/to/file.py:10-20`
        - `path/to/file.py:15`
        - Inline code formatting: `` `utils/helpers.py:L3-L9` ``

    Returns:
        Deduplicated list of `Citation` models in order of appearance.
    """
    if not text or not isinstance(text, str):
        return []

    seen: set[tuple[str, int, int]] = set()
    citations: list[Citation] = []

    for match in _CITATION_REGEX.finditer(text):
        raw_path = match.group(1).replace("\\", "/").strip()
        while raw_path.startswith("./"):
            raw_path = raw_path[2:]

        # Skip paths that don't look like code/doc files or are pure numbers
        if not raw_path or "/" not in raw_path and "." not in raw_path:
            continue

        try:
            start_line = int(match.group(2))
            end_line = int(match.group(3)) if match.group(3) else start_line
        except (ValueError, TypeError):
            continue

        if start_line <= 0:
            continue

        # Swap if start_line > end_line
        if start_line > end_line:
            start_line, end_line = end_line, start_line

        key = (raw_path, start_line, end_line)
        if key in seen:
            continue
        seen.add(key)

        raw_match = match.group(0).strip("`'\"[]()")
        citations.append(
            Citation(
                file_path=raw_path,
                start_line=start_line,
                end_line=end_line,
                raw=raw_match,
            )
        )

    return citations


def _normalize_path(raw_path: str, repo_root: Path) -> tuple[Path | None, str | None]:
    """
    Validate and resolve a relative file path against the repository root.

    Blocks:
        - Null characters
        - Absolute paths and drive letters
        - Path traversal sequences ('..')
        - Symlinks pointing outside the repository tree

    Returns:
        Tuple of (resolved_path, error_reason).
    """
    if not isinstance(raw_path, str) or not raw_path.strip():
        return None, "File path is empty or not a string"
    if "\x00" in raw_path:
        return None, "File path contains a null character"

    clean = raw_path.strip().replace("\\", "/")
    while clean.startswith("./"):
        clean = clean[2:]

    if PurePosixPath(clean).is_absolute() or PureWindowsPath(raw_path.strip()).is_absolute():
        return None, f"File path '{raw_path}' must not be absolute"
    if PureWindowsPath(raw_path.strip()).drive:
        return None, f"File path '{raw_path}' must not contain a drive letter"

    parts = [p for p in clean.split("/") if p not in ("", ".")]
    if not parts:
        return None, f"File path '{raw_path}' does not point to any file"
    if ".." in parts:
        return None, f"File path '{raw_path}' contains path traversal ('..')"

    try:
        resolved = (repo_root / clean).resolve()
    except (OSError, RuntimeError) as exc:
        return None, f"Could not resolve path '{raw_path}': {exc}"

    try:
        resolved.relative_to(repo_root)
    except ValueError:
        return None, f"File path '{raw_path}' resolves outside repository root"

    return resolved, None


class FileLineCache:
    """In-memory cache for file line counts and content to prevent redundant disk I/O."""

    def __init__(self, max_size: int = 128) -> None:
        self._cache: dict[Path, list[str]] = {}
        self._max_size = max_size

    def get_lines(self, path: Path) -> list[str]:
        if path in self._cache:
            return self._cache[path]
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
            lines = content.splitlines()
        except OSError:
            lines = []
        if len(self._cache) >= self._max_size:
            self._cache.clear()
        self._cache[path] = lines
        return lines

    def get_line_count(self, path: Path) -> int:
        return len(self.get_lines(path))


def validate_single_citation(
    citation: Citation | Mapping[str, Any],
    repo_path: str | Path,
    *,
    file_cache: FileLineCache | None = None,
    verify_snippet: bool = True,
) -> tuple[bool, str | None]:
    """
    Validate a single citation against a repository path.

    Checks:
        1. Repository path existence and directory status.
        2. Safe relative path without path traversal.
        3. Target file existence and regular file status.
        4. Line number boundaries: 1 <= start_line <= end_line <= total_lines.
        5. Content snippet matching (if snippet is specified and verify_snippet=True).

    Returns:
        (is_valid, error_reason). error_reason is None when is_valid is True.
    """
    try:
        repo_root = Path(repo_path).resolve(strict=True)
    except (OSError, RuntimeError):
        return False, f"Repository path does not exist or cannot be resolved: '{repo_path}'"

    if not repo_root.is_dir():
        return False, f"Repository path is not a directory: '{repo_path}'"

    if isinstance(citation, Citation):
        raw_path = citation.file_path
        start_line = citation.start_line
        end_line = citation.end_line
        snippet = citation.snippet
    elif isinstance(citation, Mapping):
        raw_path = citation.get("file_path") or citation.get("path")
        start_line = citation.get("start_line")
        end_line = citation.get("end_line")
        snippet = citation.get("snippet")
    else:
        return False, f"Citation must be a Citation instance or dict mapping, got {type(citation).__name__}"

    if not raw_path or not isinstance(raw_path, str):
        return False, "Citation file_path is missing or not a string"

    resolved_file, err = _normalize_path(raw_path, repo_root)
    if resolved_file is None:
        return False, f"Invalid citation path '{raw_path}': {err}"

    if not resolved_file.exists():
        return False, f"Cited file does not exist in repo: '{raw_path}'"
    if not resolved_file.is_file():
        return False, f"Cited path is not a regular file: '{raw_path}'"

    if (
        not isinstance(start_line, int)
        or isinstance(start_line, bool)
        or not isinstance(end_line, int)
        or isinstance(end_line, bool)
    ):
        return False, f"Citation line numbers must be integers, got start={start_line!r}, end={end_line!r}"

    if start_line < 1:
        return False, f"Citation start_line must be >= 1, got {start_line}"
    if end_line < start_line:
        return False, f"Citation start_line ({start_line}) cannot exceed end_line ({end_line})"

    cache = file_cache or FileLineCache()
    lines = cache.get_lines(resolved_file)
    total_lines = len(lines)

    # Empty files have 0 lines
    if total_lines == 0:
        return False, f"Cited file '{raw_path}' is empty (0 lines)"

    if end_line > total_lines:
        return (
            False,
            f"Citation line range {start_line}-{end_line} exceeds file length ({total_lines} lines) in '{raw_path}'",
        )

    # Verify snippet relevance if provided
    if verify_snippet and snippet and isinstance(snippet, str) and snippet.strip():
        cited_content = "\n".join(lines[start_line - 1 : end_line])
        clean_snippet = snippet.strip()
        # Check direct substring or normalized whitespace match
        if clean_snippet not in cited_content:
            norm_cited = " ".join(cited_content.split())
            norm_snippet = " ".join(clean_snippet.split())
            if norm_snippet not in norm_cited:
                return (
                    False,
                    f"Cited snippet does not match content in '{raw_path}:L{start_line}-L{end_line}'",
                )

    return True, None


def validate_citations(
    citations: Sequence[Citation | Mapping[str, Any]],
    repo_path: str | Path,
    *,
    verify_snippets: bool = True,
) -> CitationValidationOutcome:
    """
    Validate a sequence of citations against the target repository.

    Partitions citations into valid and invalid collections with descriptive warnings.
    """
    valid: list[Citation] = []
    invalid: list[Citation] = []
    warnings: list[str] = []
    cache = FileLineCache()

    for item in citations:
        if isinstance(item, Citation):
            cit_obj = item
        elif isinstance(item, Mapping):
            try:
                raw_start = int(item.get("start_line", 1))
                raw_end = int(item.get("end_line", raw_start))
                cit_obj = Citation(
                    file_path=str(item.get("file_path") or item.get("path") or ""),
                    start_line=raw_start,
                    end_line=raw_end,
                    snippet=item.get("snippet"),
                    symbol=item.get("symbol"),
                    raw=item.get("raw"),
                )
            except Exception as e:
                warnings.append(f"Could not parse citation dictionary {item}: {e}")
                continue
        else:
            continue

        is_valid, reason = validate_single_citation(
            cit_obj, repo_path, file_cache=cache, verify_snippet=verify_snippets
        )
        if is_valid:
            valid.append(cit_obj)
        else:
            invalid.append(cit_obj)
            warnings.append(f"Rejected citation {cit_obj.format_citation()}: {reason}")

    return CitationValidationOutcome(
        is_valid=len(invalid) == 0 and len(valid) > 0,
        valid_citations=valid,
        invalid_citations=invalid,
        warnings=warnings,
    )


def verify_llm_response(
    response_text: str,
    repo_path: str | Path,
    *,
    verify_snippets: bool = True,
) -> CitationValidationOutcome:
    """
    Parse all citations in an LLM response and validate each against the repository.
    """
    parsed = parse_citations_from_text(response_text)
    if not parsed:
        return CitationValidationOutcome(
            is_valid=True,
            valid_citations=[],
            invalid_citations=[],
            warnings=["No code citations detected in response text."],
        )
    return validate_citations(parsed, repo_path, verify_snippets=verify_snippets)


class CitationGuard:
    """
    Reusable, high-level citation verification guard for agent pipelines and API endpoints.
    """

    def __init__(
        self,
        repo_path: str | Path,
        *,
        verify_snippets: bool = True,
    ) -> None:
        self.repo_path = Path(repo_path)
        self.verify_snippets = verify_snippets
        self._cache = FileLineCache()

    def parse(self, text: str) -> list[Citation]:
        return parse_citations_from_text(text)

    def validate_single(self, citation: Citation | Mapping[str, Any]) -> tuple[bool, str | None]:
        return validate_single_citation(
            citation,
            self.repo_path,
            file_cache=self._cache,
            verify_snippet=self.verify_snippets,
        )

    def validate_all(
        self, citations: Sequence[Citation | Mapping[str, Any]]
    ) -> CitationValidationOutcome:
        return validate_citations(
            citations,
            self.repo_path,
            verify_snippets=self.verify_snippets,
        )

    def verify_response(self, text: str) -> CitationValidationOutcome:
        return verify_llm_response(
            text,
            self.repo_path,
            verify_snippets=self.verify_snippets,
        )
