"""Unit tests for AST and Markdown code chunker."""

from __future__ import annotations

from pathlib import Path
import pytest

from agent_system.subagents.rag_agent.chunking import ASTChunker, CodeChunk


@pytest.fixture
def chunker() -> ASTChunker:
    return ASTChunker()


def test_chunk_python_functions(chunker: ASTChunker):
    code = '''\
def add(a: int, b: int) -> int:
    """Add two numbers."""
    return a + b

def subtract(a: int, b: int) -> int:
    return a - b
'''
    chunks = chunker.chunk_python(code, file_path="math_ops.py")
    functions = [c for c in chunks if c.chunk_type == "function"]
    assert len(functions) == 2

    add_chunk = next(c for c in functions if c.symbol_name == "add")
    assert add_chunk.start_line == 1
    assert add_chunk.end_line == 3
    assert "return a + b" in add_chunk.content
    assert add_chunk.citation == "math_ops.py:L1-L3"

    sub_chunk = next(c for c in functions if c.symbol_name == "subtract")
    assert sub_chunk.start_line == 5
    assert sub_chunk.end_line == 6


def test_chunk_python_classes_and_methods(chunker: ASTChunker):
    code = '''\
class Calculator:
    """Calculator service."""

    def multiply(self, a: float, b: float) -> float:
        return a * b

    def divide(self, a: float, b: float) -> float:
        if b == 0:
            raise ZeroDivisionError("division by zero")
        return a / b
'''
    chunks = chunker.chunk_python(code, file_path="calc.py")

    # Should contain class chunk
    class_chunks = [c for c in chunks if c.chunk_type == "class"]
    assert len(class_chunks) == 1
    assert class_chunks[0].symbol_name == "Calculator"
    assert class_chunks[0].start_line == 1
    assert class_chunks[0].end_line == 10

    # Should contain method chunks
    method_chunks = [c for c in chunks if c.chunk_type == "function"]
    method_names = {c.symbol_name for c in method_chunks}
    assert "Calculator.multiply" in method_names
    assert "Calculator.divide" in method_names

    divide_chunk = next(c for c in method_chunks if c.symbol_name == "Calculator.divide")
    assert divide_chunk.start_line == 7
    assert divide_chunk.end_line == 10
    assert "raise ZeroDivisionError" in divide_chunk.content


def test_chunk_python_syntax_error_resilience(chunker: ASTChunker):
    broken_code = "def invalid_syntax(a, b:\n    return a +"
    chunks = chunker.chunk_python(broken_code, file_path="broken.py")
    assert len(chunks) == 1
    assert chunks[0].chunk_type == "module"
    assert chunks[0].file_path == "broken.py"
    assert "def invalid_syntax" in chunks[0].content


def test_chunk_markdown_headings(chunker: ASTChunker):
    md = """\
# Project Title

Introductory overview of the project.

## Installation

Run `pip install -r requirements.txt` to install.

### Configuration

Set `API_KEY` in environment.

## Usage

Run `python main.py` to start.
"""
    chunks = chunker.chunk_markdown(md, file_path="DOCS.md")
    assert len(chunks) >= 3

    symbols = [c.symbol_name for c in chunks]
    assert any("Installation" in s for s in symbols)
    assert any("Usage" in s for s in symbols)

    install_chunk = next(c for c in chunks if "Installation" in c.symbol_name)
    assert "pip install" in install_chunk.content
    assert install_chunk.chunk_type == "markdown_section"


def test_chunk_file_integration(tmp_path: Path):
    calc_file = tmp_path / "calculator.py"
    calc_file.write_text(
        """\
def compute(x):
    return x * 2
""",
        encoding="utf-8",
    )

    chunker = ASTChunker(base_dir=tmp_path)
    chunks = chunker.chunk_file(calc_file)
    assert len(chunks) >= 1
    assert chunks[0].file_path == "calculator.py"
    assert chunks[0].symbol_name == "compute"
