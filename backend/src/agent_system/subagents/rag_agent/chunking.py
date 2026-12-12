"""
AST and symbol-based code and document chunking for RAG Codebase QA (UC-02).

Extracts semantic code chunks by function and class boundaries with exact line numbers
and symbol names, and markdown sections by heading hierarchy.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ChunkType = Literal["function", "class", "module", "markdown_section"]
_TEXT_CHUNK_LINES = 120
_TEXT_CHUNK_CHARS = 6_000


@dataclass(frozen=True)
class CodeChunk:
    """A semantic chunk of code or documentation."""

    chunk_id: str
    file_path: str
    symbol_name: str
    start_line: int
    end_line: int
    chunk_type: ChunkType
    content: str

    @property
    def citation(self) -> str:
        """Formatted source citation (e.g. calculator.py:L10-L25)."""
        return f"{self.file_path}:L{self.start_line}-L{self.end_line}"


class ASTChunker:
    """Chunks Python files by AST boundaries and Markdown files by headings."""

    def __init__(self, base_dir: Path | str | None = None) -> None:
        self.base_dir = Path(base_dir).resolve() if base_dir else None

    def _relative_path(self, path: Path | str) -> str:
        p = Path(path)
        if self.base_dir and p.is_absolute():
            try:
                return p.relative_to(self.base_dir).as_posix()
            except ValueError:
                return p.as_posix()
        return p.as_posix()

    def chunk_python(self, code: str, file_path: str = "module.py") -> list[CodeChunk]:
        """
        Parse Python source code using AST and return chunks for functions, classes,
        methods, and top-level module statements.
        """
        if not code.strip():
            return []

        rel_path = self._relative_path(file_path)
        lines = code.splitlines()
        chunks: list[CodeChunk] = []

        try:
            tree = ast.parse(code, filename=rel_path)
        except (SyntaxError, RecursionError, ValueError):
            # Fallback for code with syntax errors: chunk entire file as module
            return [
                CodeChunk(
                    chunk_id=f"{rel_path}:module:1-{len(lines)}",
                    file_path=rel_path,
                    symbol_name=f"{Path(rel_path).stem}:module",
                    start_line=1,
                    end_line=max(1, len(lines)),
                    chunk_type="module",
                    content=code.strip(),
                )
            ]

        # 1. Extract functions and classes
        covered_lines: set[int] = set()

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = node.lineno
                end = getattr(node, "end_lineno", node.lineno)
                content = "\n".join(lines[start - 1 : end])
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:{node.name}:{start}-{end}",
                        file_path=rel_path,
                        symbol_name=node.name,
                        start_line=start,
                        end_line=end,
                        chunk_type="function",
                        content=content,
                    )
                )
                covered_lines.update(range(start, end + 1))

            elif isinstance(node, ast.ClassDef):
                c_start = node.lineno
                c_end = getattr(node, "end_lineno", node.lineno)
                class_content = "\n".join(lines[c_start - 1 : c_end])
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:{node.name}:{c_start}-{c_end}",
                        file_path=rel_path,
                        symbol_name=node.name,
                        start_line=c_start,
                        end_line=c_end,
                        chunk_type="class",
                        content=class_content,
                    )
                )
                covered_lines.update(range(c_start, c_end + 1))

                # Extract individual methods inside the class for fine-grained retrieval
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_start = item.lineno
                        m_end = getattr(item, "end_lineno", item.lineno)
                        method_symbol = f"{node.name}.{item.name}"
                        m_content = "\n".join(lines[m_start - 1 : m_end])
                        chunks.append(
                            CodeChunk(
                                chunk_id=f"{rel_path}:{method_symbol}:{m_start}-{m_end}",
                                file_path=rel_path,
                                symbol_name=method_symbol,
                                start_line=m_start,
                                end_line=m_end,
                                chunk_type="function",
                                content=m_content,
                            )
                        )

        # 2. Extract top-level module statements (imports, docstrings, constants) not covered
        uncovered = [i + 1 for i in range(len(lines)) if (i + 1) not in covered_lines and lines[i].strip()]
        if uncovered:
            mod_start = min(uncovered)
            mod_end = max(uncovered)
            # Preserve source text across the existing module span for citation validation.
            mod_lines = lines[mod_start - 1:mod_end]
            if mod_lines:
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:module:{mod_start}-{mod_end}",
                        file_path=rel_path,
                        symbol_name=f"{Path(rel_path).stem}:module",
                        start_line=mod_start,
                        end_line=mod_end,
                        chunk_type="module",
                        content="\n".join(mod_lines).strip(),
                    )
                )

        return chunks

    def chunk_markdown(self, text: str, file_path: str = "README.md") -> list[CodeChunk]:
        """
        Parse Markdown text by heading hierarchy (#, ##, ###).
        """
        if not text.strip():
            return []

        rel_path = self._relative_path(file_path)
        lines = text.splitlines()
        chunks: list[CodeChunk] = []

        heading_pattern = re.compile(r"^(#{1,6})\s+(.+)$")
        section_starts: list[tuple[int, str]] = []  # (line_no_1_indexed, heading_text)

        for idx, line in enumerate(lines, start=1):
            match = heading_pattern.match(line.strip())
            if match:
                section_starts.append((idx, line.strip()))

        if not section_starts:
            # Entire markdown file is one chunk
            return [
                CodeChunk(
                    chunk_id=f"{rel_path}:section:1-{len(lines)}",
                    file_path=rel_path,
                    symbol_name=Path(rel_path).stem,
                    start_line=1,
                    end_line=max(1, len(lines)),
                    chunk_type="markdown_section",
                    content=text.strip(),
                )
            ]

        # Handle preamble before first header if non-empty
        first_header_line = section_starts[0][0]
        if first_header_line > 1:
            preamble = "\n".join(lines[: first_header_line - 1]).strip()
            if preamble:
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:preamble:1-{first_header_line - 1}",
                        file_path=rel_path,
                        symbol_name=f"{Path(rel_path).stem}:preamble",
                        start_line=1,
                        end_line=first_header_line - 1,
                        chunk_type="markdown_section",
                        content=preamble,
                    )
                )

        # Slice each section
        for i, (start_line, heading) in enumerate(section_starts):
            if i + 1 < len(section_starts):
                end_line = section_starts[i + 1][0] - 1
            else:
                end_line = len(lines)

            content = "\n".join(lines[start_line - 1 : end_line]).strip()
            if content:
                clean_symbol = heading.lstrip("#").strip()
                chunks.append(
                    CodeChunk(
                        chunk_id=f"{rel_path}:{clean_symbol}:{start_line}-{end_line}",
                        file_path=rel_path,
                        symbol_name=heading,
                        start_line=start_line,
                        end_line=end_line,
                        chunk_type="markdown_section",
                        content=content,
                    )
                )

        return chunks

    def chunk_file(self, file_path: Path | str) -> list[CodeChunk]:
        """Chunk a file based on its extension."""
        path = Path(file_path)
        if not path.is_file():
            return []

        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []

        return self.chunk_text(content, path)

    def chunk_text(self, content: str, file_path: Path | str) -> list[CodeChunk]:
        """Chunk the already inspected source without reopening a changing file."""
        path = Path(file_path)
        rel_path = self._relative_path(path)
        suffix = path.suffix.lower()
        content = content.removeprefix("\ufeff")

        if suffix in {".py", ".pyi", ".pyw"}:
            return self.chunk_python(content, file_path=rel_path)
        if suffix in {".md", ".markdown", ".mdx"}:
            return self.chunk_markdown(content, file_path=rel_path)

        # Keep line numbers stable for languages without an AST parser. A single
        # long line remains a single citation even if it exceeds the target size.
        lines = content.splitlines()
        chunks = []
        start = 0
        while start < len(lines):
            end = start + 1
            size = len(lines[start])
            while end < len(lines) and end - start < _TEXT_CHUNK_LINES:
                size += len(lines[end]) + 1
                if size > _TEXT_CHUNK_CHARS:
                    break
                end += 1
            text = "\n".join(lines[start:end])
            if text.strip():
                chunks.append(CodeChunk(
                    chunk_id=f"{rel_path}:file:{start + 1}-{end}",
                    file_path=rel_path,
                    symbol_name=path.name,
                    start_line=start + 1,
                    end_line=end,
                    chunk_type="module",
                    content=text,
                ))
            start = end
        return chunks
