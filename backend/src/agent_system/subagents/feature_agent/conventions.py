"""Derive repository conventions from evidence in the repository itself.

Only facts that can be observed are returned: a linter that is configured, naming used consistently by
existing code, and logging practice with no ``print`` calls. Nothing here reads issue text, so a task
description cannot plant a convention.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

SKIPPED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".agent_memory", "build", "dist", ".tox"}
MAX_FILES = 200
MAX_FILE_BYTES = 200_000
MIN_FUNCTIONS = 3
CONSISTENCY = 0.9

SNAKE_CASE = re.compile(r"^_{0,2}[a-z][a-z0-9]*(?:_[a-z0-9]+)*_{0,2}$")
PASCAL_CASE = re.compile(r"^_?[A-Z][A-Za-z0-9]*$")
LINTERS = (
    ("ruff", "ruff check ."),
    ("flake8", "flake8"),
    ("pylint", "pylint"),
    ("black", "black --check ."),
)


def python_files(root: Path) -> list[Path]:
    found = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if any(part in SKIPPED_DIRS for part in relative.parts):
            continue
        found.append(path)
        if len(found) >= MAX_FILES:
            break
    return found


def _is_test_file(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    return "tests" in relative.parts or "test" in relative.parts or relative.name.startswith("test_")


def _parse(path: Path) -> ast.AST | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None


def detect_linter(root: Path) -> str:
    text = ""
    for name in ("pyproject.toml", "setup.cfg", "tox.ini", ".flake8", "ruff.toml", ".ruff.toml", ".pylintrc"):
        path = root / name
        if path.is_file():
            try:
                text += f"\n[{name}]\n" + path.read_text(encoding="utf-8")[:MAX_FILE_BYTES]
            except (OSError, UnicodeDecodeError):
                continue
    lowered = text.lower()
    for tool, command in LINTERS:
        configured = (
            f"[tool.{tool}" in lowered
            or f"[{tool}]" in lowered
            or (tool == "ruff" and ("[ruff.toml]" in lowered or "[.ruff.toml]" in lowered))
            or (tool == "flake8" and "[.flake8]" in lowered)
            or (tool == "pylint" and "[.pylintrc]" in lowered)
        )
        if configured:
            return command
    return ""


def detect_naming_and_logging(root: Path) -> tuple[str, str]:
    functions: list[str] = []
    classes: list[str] = []
    uses_logging = False
    prints = 0
    for path in python_files(root):
        tree = _parse(path)
        if tree is None:
            continue
        is_test = _is_test_file(path, root)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not is_test:
                    functions.append(node.name)
            elif isinstance(node, ast.ClassDef):
                if not is_test:
                    classes.append(node.name)
            elif not is_test and isinstance(node, ast.Import) and any(a.name == "logging" for a in node.names):
                uses_logging = True
            elif not is_test and isinstance(node, ast.ImportFrom) and node.module == "logging":
                uses_logging = True
            elif (
                not is_test
                and isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "print"
            ):
                prints += 1
    return _naming(functions, classes), _logging(uses_logging, prints)


def _consistent(names: list[str], pattern: re.Pattern[str]) -> bool:
    return bool(names) and sum(bool(pattern.match(name)) for name in names) / len(names) >= CONSISTENCY


def _naming(functions: list[str], classes: list[str]) -> str:
    parts = []
    public = [name for name in functions if not (name.startswith("__") and name.endswith("__"))]
    if len(public) >= MIN_FUNCTIONS and _consistent(public, SNAKE_CASE):
        parts.append("snake_case for functions and methods")
    if classes and _consistent(classes, PASCAL_CASE):
        parts.append("PascalCase for classes")
    return "; ".join(parts)


def _logging(uses_logging: bool, prints: int) -> str:
    return "log with the logging module; do not use print" if uses_logging and prints == 0 else ""


def extract_conventions(root: str | Path, *, tests_passed: bool = False) -> dict[str, str]:
    """Return the conventions that the repository at `root` demonstrates."""
    base = Path(root)
    conventions: dict[str, str] = {}
    if tests_passed:
        conventions["test_command"] = "pytest -q"
    if linter := detect_linter(base):
        conventions["lint_command"] = linter
    naming, logging_rule = detect_naming_and_logging(base)
    if naming:
        conventions["naming"] = naming
    if logging_rule:
        conventions["logging"] = logging_rule
    return conventions
