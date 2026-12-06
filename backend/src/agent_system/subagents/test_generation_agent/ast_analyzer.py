"""Pure-AST target module resolver and static analyzer for UC-07.

CRITICAL SECURITY INVARIANT:
This module uses `ast.parse()` and `tomllib` ONLY. It NEVER imports, executes,
evals, or compiles target repository Python code.
"""

from __future__ import annotations

import ast
import hashlib
import math
import os
import re
import stat
import tomllib
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from agent_system.core.security.policy import denied_path_reason
from agent_system.subagents.issue_agent.tools.apply_patch import is_test_file
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.test_generation_agent.contracts import (
    BranchInfo,
    ClassSymbolInfo,
    ExceptionSpec,
    ExistingTestConventions,
    FixtureEvidence,
    FunctionSymbolInfo,
    IODependencyInfo,
    ModuleASTAnalysis,
    ParameterInfo,
    SymbolGroup,
    TestGenerationError,
)

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DOTTED_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
_IGNORED_SCAN_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        ".nox",
        "build",
        "dist",
    }
)

_NETWORK_ROOTS = frozenset({"urllib", "requests", "httpx", "aiohttp", "socket", "http", "smtplib", "ftplib"})
_SUBPROCESS_ROOTS = frozenset({"subprocess"})
_OS_SUBPROCESS_FUNCS = frozenset({"os.system", "os.popen", "os.spawnl", "os.spawnv", "os.execl", "os.execv"})
_DATABASE_ROOTS = frozenset({"sqlite3", "psycopg", "psycopg2", "pymysql", "sqlalchemy"})
_TIME_CALLS = frozenset(
    {
        "time.sleep",
        "time.time",
        "time.monotonic",
        "time.perf_counter",
        "datetime.now",
        "datetime.utcnow",
        "datetime.datetime.now",
        "datetime.datetime.utcnow",
        "asyncio.sleep",
    }
)
_FS_PATH_METHODS = frozenset({"read_text", "write_text", "read_bytes", "write_bytes", "open", "unlink", "mkdir", "rmdir"})
_FS_OS_FUNCS = frozenset({"os.remove", "os.unlink", "os.mkdir", "os.makedirs", "os.rmdir", "os.listdir", "os.scandir", "os.replace", "os.rename"})
_STDLIB_NON_COLLABORATOR_ROOTS = frozenset(
    {
        "abc",
        "ast",
        "collections",
        "contextlib",
        "copy",
        "dataclasses",
        "datetime",
        "decimal",
        "enum",
        "fractions",
        "functools",
        "hashlib",
        "heapq",
        "inspect",
        "itertools",
        "json",
        "logging",
        "math",
        "numbers",
        "operator",
        "pathlib",
        "re",
        "statistics",
        "string",
        "textwrap",
        "typing",
        "types",
        "uuid",
        "warnings",
        "__future__",
    }
)
_BUILTIN_NAMES = frozenset(dir(__builtins__)) if isinstance(__builtins__, dict) else frozenset(dir(__builtins__))


class ResolvedTarget(BaseModel):
    """Resolved target Python module metadata within a confined workspace."""

    model_config = ConfigDict(extra="forbid")

    target_file: str
    import_module: str
    cov_target: str
    pythonpath_entries: list[str] = Field(default_factory=list)
    generated_test_path: str
    source_sha256: str = Field(min_length=64, max_length=64)


def _validate_relative_input_path(raw: str) -> str:
    """Reject absolute paths, drive letters, traversal, null bytes, and empty strings."""
    cleaned = raw.strip()
    if not cleaned:
        raise TestGenerationError("Target file path must not be empty", code="invalid_target_module", status="failed")
    if "\x00" in cleaned:
        raise TestGenerationError("Target file path contains null byte", code="invalid_target_module", status="failed")
    if cleaned.startswith(("/", "\\")):
        raise TestGenerationError(
            f"Absolute target path '{raw}' is not allowed; use a workspace-relative path",
            code="invalid_target_module",
            status="failed",
        )
    if PureWindowsPath(cleaned).drive or ":" in cleaned or Path(cleaned).is_absolute():
        raise TestGenerationError(
            f"Drive-qualified or absolute target path '{raw}' is not allowed",
            code="invalid_target_module",
            status="failed",
        )
    normalized = cleaned.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if ".." in parts:
        raise TestGenerationError(
            f"Path traversal in target path '{raw}' is not allowed",
            code="invalid_target_module",
            status="failed",
        )
    return normalized


def _resolve_confined(ws: Workspace, relative: str) -> Path:
    """Resolve `relative` inside `ws` while enforcing symlink, junction, and denylist checks."""
    normalized = _validate_relative_input_path(relative)
    try:
        resolved = ws.resolve(normalized)
    except WorkspaceError as exc:
        raise TestGenerationError(str(exc), code="invalid_target_module", status="failed") from exc

    # Extra defense for Windows junctions or nested symlinks (compatible with Python 3.11+).
    candidate = ws.root / normalized
    is_junction = getattr(os.path, "isjunction", None)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    for component in (candidate, *candidate.parents):
        if component == ws.root:
            break
        is_reparse = component.is_symlink() or (callable(is_junction) and is_junction(component))
        if not is_reparse and reparse_flag:
            try:
                st = os.lstat(component)
                is_reparse = bool(getattr(st, "st_file_attributes", 0) & reparse_flag)
            except OSError:
                is_reparse = True
        if is_reparse:
            try:
                comp_resolved = component.resolve()
                comp_resolved.relative_to(ws.root)
            except (OSError, ValueError, RuntimeError) as exc:
                raise TestGenerationError(
                    f"Symlink/junction escape outside workspace is prohibited: '{relative}'",
                    code="invalid_target_module",
                    status="failed",
                ) from exc
            if reason := denied_path_reason(comp_resolved):
                raise TestGenerationError(reason, code="invalid_target_module", status="failed")

    try:
        resolved.relative_to(ws.root)
    except ValueError as exc:
        raise TestGenerationError(
            f"Resolved target '{relative}' escapes workspace root",
            code="invalid_target_module",
            status="failed",
        ) from exc

    if reason := denied_path_reason(resolved):
        raise TestGenerationError(reason, code="invalid_target_module", status="failed")
    return resolved


def _read_pyproject_pythonpath(ws: Workspace) -> list[str]:
    """Read `[tool.pytest.ini_options].pythonpath` from workspace pyproject.toml if present."""
    pyproject_candidate = ws.root / "pyproject.toml"
    if not pyproject_candidate.exists():
        return []
    try:
        pyproject_path = _resolve_confined(ws, "pyproject.toml")
        if not pyproject_path.is_file():
            return []
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (TestGenerationError, OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []

    raw_pp = data.get("tool", {}).get("pytest", {}).get("ini_options", {}).get("pythonpath")
    if isinstance(raw_pp, str):
        items = [raw_pp]
    elif isinstance(raw_pp, list):
        items = [item for item in raw_pp if isinstance(item, str)]
    else:
        return []

    entries: list[str] = []
    for item in items:
        cleaned = item.strip().replace("\\", "/")
        if not cleaned:
            continue
        if cleaned == ".":
            if "." not in entries:
                entries.append(".")
            continue
        try:
            resolved_dir = _resolve_confined(ws, cleaned)
        except TestGenerationError:
            continue
        if resolved_dir.is_dir():
            rel = resolved_dir.relative_to(ws.root).as_posix() or "."
            if rel not in entries:
                entries.append(rel)
    return entries


def _candidate_pythonpath_roots(ws: Workspace) -> list[str]:
    """Build ordered list of candidate pythonpath roots relative to workspace root."""
    roots = _read_pyproject_pythonpath(ws)
    src_dir = ws.root / "src"
    if src_dir.is_dir() and not src_dir.is_symlink() and "src" not in roots:
        roots.append("src")
    if "." not in roots:
        roots.append(".")
    return roots


def _infer_module_from_file(ws: Workspace, resolved_target: Path, configured_roots: list[str]) -> tuple[str, list[str]]:
    """Infer `(import_module, pythonpath_entries)` purely from filesystem layout + pyproject."""
    rel_target = resolved_target.relative_to(ws.root).as_posix()

    # Prefer the deepest configured pythonpath root that contains the target file.
    matching_roots: list[tuple[int, str, Path]] = []
    for entry in configured_roots:
        root_path = ws.root if entry == "." else (ws.root / entry).resolve()
        try:
            sub_rel = resolved_target.relative_to(root_path)
            matching_roots.append((len(root_path.parts), entry, Path(sub_rel)))
        except ValueError:
            continue

    # Walk upward through __init__.py directories to find the natural package root.
    pkg_parts: list[str] = []
    if resolved_target.name == "__init__.py":
        cur_dir = resolved_target.parent
    else:
        pkg_parts.append(resolved_target.stem)
        cur_dir = resolved_target.parent

    while cur_dir != ws.root and (cur_dir / "__init__.py").is_file():
        if not _IDENTIFIER_RE.fullmatch(cur_dir.name):
            raise TestGenerationError(
                f"Package directory '{cur_dir.name}' in '{rel_target}' is not a valid Python identifier",
                code="invalid_target_module",
                status="failed",
            )
        pkg_parts.append(cur_dir.name)
        cur_dir = cur_dir.parent

    if resolved_target.name == "__init__.py" and not pkg_parts:
        raise TestGenerationError(
            f"Root '{rel_target}' is not an importable named package",
            code="invalid_target_module",
            status="failed",
        )

    # Check if the deepest configured pythonpath root agrees with the __init__.py root or namespace layout.
    inferred_root_rel = "." if cur_dir == ws.root else cur_dir.relative_to(ws.root).as_posix()
    import_parts = list(reversed(pkg_parts))

    if matching_roots:
        matching_roots.sort(key=lambda item: item[0], reverse=True)
        _, best_entry, sub_rel = matching_roots[0]
        sub_parts = list(sub_rel.parts)
        if sub_parts[-1] == "__init__.py":
            candidate_parts = sub_parts[:-1]
        else:
            candidate_parts = [*sub_parts[:-1], Path(sub_parts[-1]).stem]

        # If target sits under a deeper package root (e.g. backend/src/pkg/mod.py with root='.'),
        # prefer the __init__.py-bounded package root when '.' isn't an explicit package.
        if best_entry == "." and inferred_root_rel != "." and not all(_IDENTIFIER_RE.fullmatch(p) for p in candidate_parts):
            pass
        elif best_entry == "." and inferred_root_rel not in {".", ""} and Path(inferred_root_rel).name == "src":
            pass
        elif candidate_parts and all(_IDENTIFIER_RE.fullmatch(p) for p in candidate_parts):
            # If inferred_root_rel is deeper than best_entry (e.g. subproject/src), keep inferred_root_rel.
            best_depth = 0 if best_entry == "." else len(Path(best_entry).parts)
            inferred_depth = 0 if inferred_root_rel == "." else len(Path(inferred_root_rel).parts)
            if inferred_depth <= best_depth or best_entry != ".":
                import_parts = candidate_parts
                inferred_root_rel = best_entry

    if not import_parts or not all(_IDENTIFIER_RE.fullmatch(p) for p in import_parts):
        raise TestGenerationError(
            f"Target file '{rel_target}' cannot be mapped to a valid Python import module",
            code="invalid_target_module",
            status="failed",
        )

    pythonpath_entries: list[str] = []
    for entry in [inferred_root_rel, *configured_roots]:
        if entry and entry not in pythonpath_entries:
            pythonpath_entries.append(entry)

    return ".".join(import_parts), pythonpath_entries


def _scan_workspace_python_files(ws: Workspace) -> tuple[list[str], list[str]]:
    """Return `(non_test_py_files, existing_test_files)` as workspace-relative POSIX paths."""
    non_tests: list[str] = []
    tests: list[str] = []
    for dirpath, dirnames, filenames in os.walk(ws.root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _IGNORED_SCAN_DIRS and not (Path(dirpath) / d).is_symlink())
        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            full = Path(dirpath) / fname
            if full.is_symlink():
                continue
            rel = full.relative_to(ws.root).as_posix()
            if is_test_file(rel):
                tests.append(rel)
            else:
                non_tests.append(rel)
    return non_tests, tests


def _compute_generated_test_path(ws: Workspace, rel_target: str, import_module: str) -> str:
    """Compute collision-safe `tests/test_<...>_generated.py` path and fail if it already exists."""
    mod_parts = import_module.split(".")
    stem = mod_parts[-1]
    pkg_parts = mod_parts[:-1]

    if not pkg_parts:
        candidate = f"tests/test_{stem}_generated.py"
    else:
        non_tests, existing_tests = _scan_workspace_python_files(ws)
        same_stem_elsewhere = any(
            rel != rel_target and (Path(rel).parent.name if Path(rel).name == "__init__.py" else Path(rel).stem) == stem
            for rel in non_tests
        )
        colliding_subdir_generated = any(
            rel != f"tests/test_{stem}_generated.py" and Path(rel).name == f"test_{stem}_generated.py"
            for rel in existing_tests
        )
        if same_stem_elsewhere or colliding_subdir_generated:
            candidate = f"tests/test_{'_'.join(pkg_parts)}_{stem}_generated.py"
        else:
            candidate = f"tests/test_{stem}_generated.py"

    # Validate candidate via Workspace confinement rules.
    resolved_gen = _resolve_confined(ws, candidate)
    if resolved_gen.exists() or resolved_gen.is_symlink():
        raise TestGenerationError(
            f"Generated test path '{candidate}' already exists; refusing to overwrite or collide",
            code="test_file_exists_conflict",
            status="blocked",
            details={"generated_test_path": candidate},
        )
    return candidate


def resolve_target_module(
    ws: Workspace,
    *,
    target_file: str | None = None,
    dotted_module: str | None = None,
) -> ResolvedTarget:
    """Resolve either `target_file` or `dotted_module` strictly inside `ws` without executing code."""
    if not target_file and not dotted_module:
        raise TestGenerationError(
            "Either 'target_file' or 'dotted_module' must be provided",
            code="invalid_target_module",
            status="failed",
        )

    configured_roots = _candidate_pythonpath_roots(ws)
    resolved_target: Path | None = None

    if target_file:
        candidate_path = _resolve_confined(ws, target_file)
        if not candidate_path.is_file():
            raise TestGenerationError(
                f"Target file does not exist or is not a file: '{target_file}'",
                code="invalid_target_module",
                status="failed",
            )
        if candidate_path.suffix != ".py":
            raise TestGenerationError(
                f"Target file must be a '.py' Python source file: '{target_file}'",
                code="invalid_target_module",
                status="failed",
            )
        resolved_target = candidate_path

    if dotted_module:
        cleaned_mod = dotted_module.strip()
        if not _DOTTED_MODULE_RE.fullmatch(cleaned_mod):
            raise TestGenerationError(
                f"Invalid dotted_module identifier: '{dotted_module}'",
                code="invalid_target_module",
                status="failed",
            )
        mod_rel_parts = cleaned_mod.split(".")
        found_from_mod: Path | None = None
        for root_entry in configured_roots:
            prefix = "" if root_entry == "." else f"{root_entry}/"
            file_rel = f"{prefix}{'/'.join(mod_rel_parts)}.py"
            pkg_rel = f"{prefix}{'/'.join(mod_rel_parts)}/__init__.py"
            for probe in (file_rel, pkg_rel):
                try:
                    probe_resolved = _resolve_confined(ws, probe)
                except TestGenerationError:
                    continue
                if probe_resolved.is_file():
                    found_from_mod = probe_resolved
                    break
            if found_from_mod is not None:
                break

        if found_from_mod is None:
            raise TestGenerationError(
                f"Could not resolve dotted_module '{cleaned_mod}' to a Python file in workspace",
                code="invalid_target_module",
                status="failed",
            )
        if resolved_target is not None and resolved_target != found_from_mod:
            raise TestGenerationError(
                f"target_file '{target_file}' does not match dotted_module '{cleaned_mod}'",
                code="invalid_target_module",
                status="failed",
            )
        resolved_target = found_from_mod

    assert resolved_target is not None
    rel_target = resolved_target.relative_to(ws.root).as_posix()
    if is_test_file(rel_target):
        raise TestGenerationError(
            f"Target '{rel_target}' is a test file; cannot target test files for generation",
            code="invalid_target_module",
            status="failed",
        )

    try:
        raw_bytes = resolved_target.read_bytes()
        raw_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise TestGenerationError(
            f"Failed to read UTF-8 Python source '{rel_target}': {exc}",
            code="invalid_target_module",
            status="failed",
        ) from exc

    source_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    import_module, pythonpath_entries = _infer_module_from_file(ws, resolved_target, configured_roots)
    if dotted_module and dotted_module.strip() != import_module:
        # Honor explicit dotted_module if it resolves cleanly via configured pythonpath.
        import_module = dotted_module.strip()

    generated_test_path = _compute_generated_test_path(ws, rel_target, import_module)
    return ResolvedTarget(
        target_file=rel_target,
        import_module=import_module,
        cov_target=import_module,
        pythonpath_entries=pythonpath_entries,
        generated_test_path=generated_test_path,
        source_sha256=source_sha256,
    )


def _safe_unparse(node: ast.AST | None, max_len: int = 160) -> str:
    if node is None:
        return ""
    text = ast.unparse(node)
    return text if len(text) <= max_len else f"{text[:max_len - 3]}..."


def _extract_static_all(tree: ast.Module, warnings: list[str]) -> list[str]:
    """Extract static `__all__` string entries from module-level assignments."""
    exports: list[str] = []
    found_all = False
    for stmt in tree.body:
        target_name = ""
        value: ast.AST | None = None
        is_aug = False
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            target_name = stmt.targets[0].id
            value = stmt.value
        elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target_name = stmt.target.id
            value = stmt.value
        elif isinstance(stmt, ast.AugAssign) and isinstance(stmt.target, ast.Name) and isinstance(stmt.op, ast.Add):
            target_name = stmt.target.id
            value = stmt.value
            is_aug = True

        if target_name != "__all__" or value is None:
            continue
        found_all = True
        if not is_aug:
            exports = []
        if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
            for elt in value.elts:
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                    if elt.value not in exports:
                        exports.append(elt.value)
                else:
                    warnings.append("Dynamic element found in __all__; ignored non-literal entry.")
        else:
            warnings.append("Dynamic __all__ assignment detected; falling back to public naming rules.")
    return exports if found_all else []


def _extract_parameters(args: ast.arguments) -> list[ParameterInfo]:
    params: list[ParameterInfo] = []
    positional = [*args.posonlyargs, *args.args]
    num_no_default = len(positional) - len(args.defaults)
    posonly_count = len(args.posonlyargs)

    for idx, arg in enumerate(positional):
        kind: Literal[
            "positional_only",
            "positional_or_keyword",
            "var_positional",
            "keyword_only",
            "var_keyword",
        ] = "positional_only" if idx < posonly_count else "positional_or_keyword"
        has_default = idx >= num_no_default
        default_node = args.defaults[idx - num_no_default] if has_default else None
        params.append(
            ParameterInfo(
                name=arg.arg,
                kind=kind,
                annotation=_safe_unparse(arg.annotation, 120) or None,
                has_default=has_default,
                default_repr=_safe_unparse(default_node, 120) if has_default else None,
            )
        )

    if args.vararg is not None:
        params.append(
            ParameterInfo(
                name=args.vararg.arg,
                kind="var_positional",
                annotation=_safe_unparse(args.vararg.annotation, 120) or None,
            )
        )

    for kwarg, default_node in zip(args.kwonlyargs, args.kw_defaults):
        has_default = default_node is not None
        params.append(
            ParameterInfo(
                name=kwarg.arg,
                kind="keyword_only",
                annotation=_safe_unparse(kwarg.annotation, 120) or None,
                has_default=has_default,
                default_repr=_safe_unparse(default_node, 120) if has_default else None,
            )
        )

    if args.kwarg is not None:
        params.append(
            ParameterInfo(
                name=args.kwarg.arg,
                kind="var_keyword",
                annotation=_safe_unparse(args.kwarg.annotation, 120) or None,
            )
        )
    return params


def _collect_module_imports(tree: ast.Module) -> dict[str, str]:
    """Map local imported names inside the target module to their canonical dotted source path."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".", 1)[0]
                aliases[local] = alias.name if alias.asname else alias.name.split(".", 1)[0]
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            prefix = ("." * node.level) + mod
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{prefix}.{alias.name}" if prefix else alias.name
    return aliases


def _resolve_dotted_expr(node: ast.AST, import_aliases: dict[str, str]) -> str:
    """Resolve an Attribute/Name chain using module import aliases."""
    parts: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        base = import_aliases.get(cur.id, cur.id)
        parts.append(base)
        return ".".join(reversed(parts))
    return _safe_unparse(node, 120)


def _classify_io_node(
    node: ast.AST,
    *,
    symbol_qualname: str,
    import_module: str,
    import_aliases: dict[str, str],
) -> IODependencyInfo | None:
    """Classify a Call or os.environ Subscript/Attribute as an I/O or collaborator dependency."""
    if isinstance(node, ast.Subscript):
        resolved = _resolve_dotted_expr(node.value, import_aliases)
        if resolved == "os.environ" or resolved.startswith("os.environ."):
            return IODependencyInfo(
                symbol=symbol_qualname,
                kind="env",
                target="os.environ",
                lineno=node.lineno,
                suggested_mock_target=f"{import_module}.os.environ" if "os" in import_aliases else "os.environ",
            )
        return None

    if not isinstance(node, ast.Call):
        return None

    resolved = _resolve_dotted_expr(node.func, import_aliases)
    local_root = _root_name(node.func)
    root_pkg = resolved.lstrip(".").split(".", 1)[0]

    # Network
    if root_pkg in _NETWORK_ROOTS:
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="network",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )

    # Subprocess
    if root_pkg in _SUBPROCESS_ROOTS or resolved in _OS_SUBPROCESS_FUNCS:
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="subprocess",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )

    # Database
    if root_pkg in _DATABASE_ROOTS:
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="database",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )

    # Env
    if resolved in {"os.getenv", "os.putenv", "os.unsetenv"} or resolved.startswith("os.environ."):
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="env",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )

    # Time
    if resolved in _TIME_CALLS:
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="time",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )

    # Filesystem
    if resolved in {"open", "builtins.open", "io.open"}:
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="filesystem",
            target="open",
            lineno=node.lineno,
            suggested_mock_target=f"{import_module}.open",
        )
    if resolved in _FS_OS_FUNCS or root_pkg == "shutil":
        mock_target = f"{import_module}.{local_root}" if local_root in import_aliases and import_aliases[local_root] == resolved else resolved
        return IODependencyInfo(
            symbol=symbol_qualname,
            kind="filesystem",
            target=resolved,
            lineno=node.lineno,
            suggested_mock_target=mock_target,
        )
    if isinstance(node.func, ast.Attribute) and node.func.attr in _FS_PATH_METHODS:
        if resolved.startswith("pathlib.Path.") or isinstance(node.func.value, (ast.Call, ast.Name, ast.Attribute, ast.BinOp)):
            # Only flag Path-like calls when root is pathlib.Path or method is distinctively Path I/O
            if resolved.startswith("pathlib.Path.") or node.func.attr in {"read_text", "write_text", "read_bytes", "write_bytes"}:
                return IODependencyInfo(
                    symbol=symbol_qualname,
                    kind="filesystem",
                    target=f"Path.{node.func.attr}",
                    lineno=node.lineno,
                    suggested_mock_target=f"pathlib.Path.{node.func.attr}",
                )

    # Collaborator calls: imported non-stdlib, non-builtin functions/classes
    if local_root and local_root in import_aliases:
        origin = import_aliases[local_root]
        origin_root = origin.lstrip(".").split(".", 1)[0]
        if (
            origin_root
            and origin_root not in _STDLIB_NON_COLLABORATOR_ROOTS
            and origin_root not in _BUILTIN_NAMES
            and not origin.startswith("typing.")
        ):
            mock_target = f"{import_module}.{local_root}" if "." not in resolved or resolved == origin else f"{import_module}.{local_root}"
            return IODependencyInfo(
                symbol=symbol_qualname,
                kind="collaborator",
                target=resolved,
                lineno=node.lineno,
                suggested_mock_target=mock_target,
            )

    return None


def _root_name(node: ast.AST) -> str | None:
    cur = node
    while isinstance(cur, ast.Attribute):
        cur = cur.value
    return cur.id if isinstance(cur, ast.Name) else None


def _inspect_function_body(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    qualname: str,
    import_module: str,
    import_aliases: dict[str, str],
) -> tuple[list[BranchInfo], list[ExceptionSpec], list[IODependencyInfo]]:
    """Extract branches, raised exceptions, and I/O dependencies from a function AST."""
    branches: list[BranchInfo] = []
    exceptions: list[ExceptionSpec] = []
    io_deps: list[IODependencyInfo] = []
    elif_ids: set[int] = set()
    seen_io: set[tuple[str, int, str]] = set()

    def visit(node: ast.AST, cond_hint: str) -> None:
        if isinstance(node, ast.If):
            kind: Literal["if", "elif"] = "elif" if id(node) in elif_ids else "if"
            test_text = _safe_unparse(node.test, 120)
            branches.append(BranchInfo(symbol=qualname, kind=kind, lineno=node.lineno, condition_summary=test_text))
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                elif_ids.add(id(node.orelse[0]))
            visit(node.test, cond_hint)
            for child in node.body:
                visit(child, test_text)
            for child in node.orelse:
                else_hint = cond_hint if id(child) in elif_ids else f"not ({test_text})"
                visit(child, else_hint)
            return

        if isinstance(node, ast.Match):
            subj = _safe_unparse(node.subject, 120)
            branches.append(BranchInfo(symbol=qualname, kind="match", lineno=node.lineno, condition_summary=subj))
            visit(node.subject, cond_hint)
            for case in node.cases:
                case_hint = f"match {subj} case {_safe_unparse(case.pattern, 80)}"
                if case.guard is not None:
                    visit(case.guard, case_hint)
                for child in case.body:
                    visit(child, case_hint)
            return

        if isinstance(node, (ast.For, ast.AsyncFor)):
            summary = f"{_safe_unparse(node.target, 60)} in {_safe_unparse(node.iter, 80)}"
            branches.append(BranchInfo(symbol=qualname, kind="for", lineno=node.lineno, condition_summary=summary))
        elif isinstance(node, ast.While):
            summary = _safe_unparse(node.test, 120)
            branches.append(BranchInfo(symbol=qualname, kind="while", lineno=node.lineno, condition_summary=summary))
        elif isinstance(node, ast.Try) or (hasattr(ast, "TryStar") and isinstance(node, ast.TryStar)):
            branches.append(BranchInfo(symbol=qualname, kind="try", lineno=node.lineno, condition_summary="try"))
        elif isinstance(node, ast.ExceptHandler):
            exc_label = _safe_unparse(node.type, 100) if node.type else "bare except"
            branches.append(BranchInfo(symbol=qualname, kind="except", lineno=node.lineno, condition_summary=exc_label))
            next_hint = f"except {exc_label}"
            for child in node.body:
                visit(child, next_hint)
            return
        elif isinstance(node, ast.IfExp):
            branches.append(
                BranchInfo(symbol=qualname, kind="ternary", lineno=node.lineno, condition_summary=_safe_unparse(node.test, 120))
            )
        elif isinstance(node, ast.BoolOp):
            branches.append(
                BranchInfo(symbol=qualname, kind="bool_op", lineno=node.lineno, condition_summary=_safe_unparse(node, 120))
            )
        elif isinstance(node, ast.Raise):
            if node.exc is None:
                exc_type = "re-raise"
            elif isinstance(node.exc, ast.Call):
                exc_type = _safe_unparse(node.exc.func, 100)
            else:
                exc_type = _safe_unparse(node.exc, 100)
            exceptions.append(
                ExceptionSpec(
                    symbol=qualname,
                    exception_type=exc_type,
                    lineno=node.lineno,
                    condition_hint=cond_hint,
                )
            )

        if isinstance(node, (ast.Call, ast.Subscript)):
            io_info = _classify_io_node(
                node,
                symbol_qualname=qualname,
                import_module=import_module,
                import_aliases=import_aliases,
            )
            if io_info is not None:
                key = (io_info.kind, io_info.lineno, io_info.target)
                if key not in seen_io:
                    seen_io.add(key)
                    io_deps.append(io_info)

        for child in ast.iter_child_nodes(node):
            visit(child, cond_hint)

    for stmt in fn_node.body:
        visit(stmt, "")

    return branches, exceptions, io_deps


def _build_function_info(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    class_name: str | None,
    import_module: str,
    import_aliases: dict[str, str],
) -> tuple[FunctionSymbolInfo, list[BranchInfo], list[ExceptionSpec], list[IODependencyInfo]]:
    is_method = class_name is not None
    qualname = f"{class_name}.{fn_node.name}" if is_method else fn_node.name
    branches, exceptions, io_deps = _inspect_function_body(
        fn_node,
        qualname=qualname,
        import_module=import_module,
        import_aliases=import_aliases,
    )
    raised_names: list[str] = []
    for exc in exceptions:
        if exc.exception_type not in raised_names:
            raised_names.append(exc.exception_type)
    io_targets: list[str] = []
    for dep in io_deps:
        if dep.target not in io_targets:
            io_targets.append(dep.target)

    info = FunctionSymbolInfo(
        name=fn_node.name,
        qualname=qualname,
        lineno=fn_node.lineno,
        end_lineno=fn_node.end_lineno or fn_node.lineno,
        is_async=isinstance(fn_node, ast.AsyncFunctionDef),
        is_method=is_method,
        class_name=class_name,
        decorators=[_safe_unparse(d, 120) for d in fn_node.decorator_list],
        parameters=_extract_parameters(fn_node.args),
        return_annotation=_safe_unparse(fn_node.returns, 120) or None,
        docstring=ast.get_docstring(fn_node),
        branches_count=len(branches),
        raised_exceptions=raised_names,
        io_dependencies=io_targets,
        complexity_score=1 + len(branches),
    )
    return info, branches, exceptions, io_deps


def _count_statement_lines(tree: ast.Module) -> int:
    """Count distinct line numbers occupied by non-docstring AST statements."""
    docstring_expr_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstring_expr_ids.add(id(first))

    lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and id(node) not in docstring_expr_ids:
            lines.add(node.lineno)
    return len(lines)


def _extract_fixture_scope(decorator: ast.AST) -> str:
    if isinstance(decorator, ast.Call):
        for kw in decorator.keywords:
            if kw.arg == "scope" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                return kw.value.value
    return "function"


def _is_fixture_decorator(decorator: ast.AST) -> bool:
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(target, ast.Name):
        return target.id == "fixture"
    if isinstance(target, ast.Attribute):
        return target.attr == "fixture"
    return False


def _scan_existing_conventions(ws: Workspace) -> ExistingTestConventions:
    """Inspect existing test files and conftest.py purely via AST (never imports/executes tests)."""
    _, all_tests = _scan_workspace_python_files(ws)
    conftest_files = sorted(p for p in all_tests if Path(p).name == "conftest.py")
    existing_test_files = sorted(p for p in all_tests if Path(p).name != "conftest.py")
    test_dirs = sorted({Path(p).parent.as_posix() for p in all_tests if Path(p).parent.as_posix() != "."})

    fixtures: list[FixtureEvidence] = []
    module_import_votes = 0
    from_import_votes = 0
    sample_snippet = ""

    for rel in [*conftest_files, *existing_test_files]:
        try:
            full = _resolve_confined(ws, rel)
            src = full.read_text(encoding="utf-8")
            parsed = ast.parse(src, filename=rel)
        except (TestGenerationError, OSError, UnicodeDecodeError, SyntaxError):
            continue

        for node in ast.walk(parsed):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if _is_fixture_decorator(dec):
                        fixtures.append(
                            FixtureEvidence(
                                name=node.name,
                                file_path=rel,
                                lineno=node.lineno,
                                scope=_extract_fixture_scope(dec),
                            )
                        )
                        break

        if rel in existing_test_files:
            for stmt in parsed.body:
                if isinstance(stmt, ast.Import):
                    module_import_votes += len(stmt.names)
                elif isinstance(stmt, ast.ImportFrom) and stmt.module != "pytest":
                    from_import_votes += len(stmt.names)
            if not sample_snippet and src.strip():
                lines = src.splitlines()
                snippet = "\n".join(lines[:35])
                sample_snippet = snippet[:1500]

    import_style = "from_import" if from_import_votes > module_import_votes else "module_import"
    return ExistingTestConventions(
        test_framework="pytest",
        test_directories=test_dirs,
        existing_test_files=existing_test_files,
        conftest_files=conftest_files,
        fixtures=fixtures,
        import_style=import_style,
        sample_test_snippet=sample_snippet,
    )


def _partition_symbol_groups(
    symbols_with_branches: list[tuple[str, int]],
    max_symbols_per_group: int,
) -> list[SymbolGroup]:
    """Partition public symbols into bounded groups of <= `max_symbols_per_group`, balanced by branches."""
    if not symbols_with_branches:
        return []
    limit = max(1, max_symbols_per_group)
    num_groups = math.ceil(len(symbols_with_branches) / limit)
    if num_groups == 1:
        total = sum(b for _, b in symbols_with_branches)
        return [
            SymbolGroup(
                group_id="group_1",
                symbols=[s for s, _ in symbols_with_branches],
                total_branches=total,
                rationale="All target public symbols fit within a single bounded group.",
            )
        ]

    # Longest-processing-time-first balancing by branch count while keeping <= limit per group.
    indexed = [(name, branches, idx) for idx, (name, branches) in enumerate(symbols_with_branches)]
    indexed.sort(key=lambda item: (-item[1], item[2]))

    buckets: list[list[tuple[str, int, int]]] = [[] for _ in range(num_groups)]
    bucket_totals = [0 for _ in range(num_groups)]

    for item in indexed:
        eligible = [g for g in range(num_groups) if len(buckets[g]) < limit]
        best_idx = min(eligible, key=lambda g: (bucket_totals[g], len(buckets[g]), g))
        buckets[best_idx].append(item)
        bucket_totals[best_idx] += item[1]

    groups: list[SymbolGroup] = []
    for idx, bucket in enumerate(buckets):
        if not bucket:
            continue
        bucket.sort(key=lambda item: item[2])
        groups.append(
            SymbolGroup(
                group_id=f"group_{idx + 1}",
                symbols=[name for name, _, _ in bucket],
                total_branches=bucket_totals[idx],
                rationale=f"Balanced branch-weight group ({bucket_totals[idx]} branches across {len(bucket)} symbols).",
            )
        )
    return groups


def analyze_python_module(
    ws: Workspace,
    *,
    target_file: str | None = None,
    dotted_module: str | None = None,
    target_symbols: list[str] | None = None,
    max_symbols_per_group: int = 5,
) -> ModuleASTAnalysis:
    """Perform pure-AST static analysis of the target module and existing test conventions."""
    resolved = resolve_target_module(ws, target_file=target_file, dotted_module=dotted_module)
    abs_target = _resolve_confined(ws, resolved.target_file)
    source_text = abs_target.read_text(encoding="utf-8")

    try:
        tree = ast.parse(source_text, filename=resolved.target_file)
    except SyntaxError as exc:
        raise TestGenerationError(
            f"Syntax error in target module '{resolved.target_file}' at line {exc.lineno}: {exc.msg}",
            code="syntax_error_in_target",
            status="failed",
            details={"lineno": exc.lineno, "offset": exc.offset, "msg": exc.msg},
        ) from exc

    warnings: list[str] = []
    exports = _extract_static_all(tree, warnings)
    export_set = set(exports)
    import_aliases = _collect_module_imports(tree)

    public_functions: list[FunctionSymbolInfo] = []
    public_classes: list[ClassSymbolInfo] = []
    all_branches: list[BranchInfo] = []
    all_exceptions: list[ExceptionSpec] = []
    all_io_deps: list[IODependencyInfo] = []
    symbol_branch_weights: dict[str, int] = {}

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if stmt.name.startswith("_") and stmt.name not in export_set:
                continue
            fn_info, branches, exceptions, io_deps = _build_function_info(
                stmt,
                class_name=None,
                import_module=resolved.import_module,
                import_aliases=import_aliases,
            )
            public_functions.append(fn_info)
            all_branches.extend(branches)
            all_exceptions.extend(exceptions)
            all_io_deps.extend(io_deps)
            symbol_branch_weights[fn_info.name] = fn_info.branches_count

        elif isinstance(stmt, ast.ClassDef):
            if stmt.name.startswith("_") and stmt.name not in export_set:
                continue
            methods: list[FunctionSymbolInfo] = []
            class_branch_total = 0
            for member in stmt.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if member.name != "__init__" and member.name.startswith("_") and member.name not in export_set:
                        continue
                    m_info, branches, exceptions, io_deps = _build_function_info(
                        member,
                        class_name=stmt.name,
                        import_module=resolved.import_module,
                        import_aliases=import_aliases,
                    )
                    methods.append(m_info)
                    all_branches.extend(branches)
                    all_exceptions.extend(exceptions)
                    all_io_deps.extend(io_deps)
                    class_branch_total += m_info.branches_count

            cls_info = ClassSymbolInfo(
                name=stmt.name,
                lineno=stmt.lineno,
                end_lineno=stmt.end_lineno or stmt.lineno,
                bases=[_safe_unparse(b, 120) for b in stmt.bases],
                docstring=ast.get_docstring(stmt),
                methods=methods,
            )
            public_classes.append(cls_info)
            symbol_branch_weights[cls_info.name] = class_branch_total

    available_symbols = {f.name for f in public_functions} | {c.name for c in public_classes}
    if target_symbols is not None:
        missing = [sym for sym in target_symbols if sym not in available_symbols]
        if missing:
            raise TestGenerationError(
                f"Requested target symbol(s) not found among public symbols of '{resolved.target_file}': {missing}",
                code="symbol_not_found",
                status="failed",
                details={"missing_symbols": missing, "available_symbols": sorted(available_symbols)},
            )
        ordered_symbols = [(sym, symbol_branch_weights[sym]) for sym in target_symbols]
    else:
        ordered_symbols = [
            *[(f.name, f.branches_count) for f in public_functions],
            *[(c.name, symbol_branch_weights[c.name]) for c in public_classes],
        ]

    if not ordered_symbols:
        warnings.append("No public functions or classes found in target module.")

    symbol_groups = _partition_symbol_groups(ordered_symbols, max_symbols_per_group)
    conventions = _scan_existing_conventions(ws)
    total_lines = max(1, len(source_text.splitlines()))
    statement_lines = _count_statement_lines(tree)

    return ModuleASTAnalysis(
        target_file=resolved.target_file,
        import_module=resolved.import_module,
        cov_target=resolved.cov_target,
        pythonpath_entries=resolved.pythonpath_entries,
        generated_test_path=resolved.generated_test_path,
        source_sha256=resolved.source_sha256,
        total_lines=total_lines,
        statement_lines=statement_lines,
        exports=exports,
        public_functions=public_functions,
        public_classes=public_classes,
        branches=all_branches,
        raised_exceptions=all_exceptions,
        io_dependencies=all_io_deps,
        existing_conventions=conventions,
        symbol_groups=symbol_groups,
        warnings=warnings,
    )
