"""Multi-file semantic rename engine using Rope + AST pre-flight/post-check (UC-10 T15)."""

from __future__ import annotations

import ast
import builtins
import difflib
import hashlib
import io
import keyword
import os
import re
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rope.base.project import Project
from rope.refactor.rename import Rename

from agent_system.analysis.public_api import _inspect_dunder_all
from agent_system.core.contracts import SearchCodeInput
from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.safe_refactor_agent.contracts import (
    CandidateChange,
    ReferenceCheckReport,
    ReferenceMatch,
    validate_relative_scope_path,
)

_IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    ".venv",
    "venv",
    "env",
    ".env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".ropeproject",
    "node_modules",
    "dist",
    "build",
    ".eggs",
    "htmlcov",
})

_TEST_FILE_RE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")
_BUILTIN_NAMES: frozenset[str] = frozenset(dir(builtins))
_DYNAMIC_ATTR_FUNCS: frozenset[str] = frozenset({"getattr", "setattr", "hasattr", "delattr"})
_MAX_SOURCE_BYTES = 2_000_000


class RenamePlanError(ValueError):
    """Raised when semantic rename inputs are structurally invalid."""


@dataclass
class _SymbolDef:
    rel_posix: str
    tree: ast.Module
    node: ast.AST
    enclosing_class: ast.ClassDef | None
    is_method: bool


@dataclass
class _FileSnapshot:
    rel_posix: str
    raw_bytes: bytes
    norm_text: str
    line_ending: str


def _is_ignored_dir(name: str) -> bool:
    return name in _IGNORED_DIRS or name.endswith(".egg-info")


def _is_test_file(rel_posix: str) -> bool:
    return bool(_TEST_FILE_RE.search(rel_posix.replace("\\", "/")))


def _validate_identifier(name: str, *, label: str) -> str:
    if not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name):
        raise RenamePlanError(f"{label} must be a valid non-keyword Python identifier: {name!r}")
    return name


def _read_file_snapshot(full_path: Path, rel_posix: str) -> _FileSnapshot | None:
    try:
        if not full_path.is_file() or full_path.stat().st_size > _MAX_SOURCE_BYTES:
            return None
        raw = full_path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw:
        return None
    text: str | None = None
    for enc in ("utf-8", "utf-8-sig"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        return None
    line_ending = "\r\n" if "\r\n" in text else "\n"
    norm_text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _FileSnapshot(
        rel_posix=rel_posix,
        raw_bytes=raw,
        norm_text=norm_text,
        line_ending=line_ending,
    )


def _scan_python_files(root: Path, *, diagnostics: list[str] | None = None) -> dict[str, _FileSnapshot]:
    resolved_root = Path(root).resolve()
    policy = SecurityPolicy(resolved_root)
    snapshots: dict[str, _FileSnapshot] = {}

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not _is_ignored_dir(d) and policy.check_path(Path(dirpath) / d) is None
        )
        for filename in sorted(filenames):
            if not filename.lower().endswith(".py"):
                continue
            full_path = Path(dirpath) / filename
            if policy.check_path(full_path) is not None:
                continue
            try:
                rel_posix = full_path.resolve().relative_to(resolved_root).as_posix()
            except (ValueError, OSError):
                continue
            if denied_path_reason(rel_posix) is not None:
                continue
            snap = _read_file_snapshot(full_path, rel_posix)
            if snap is not None:
                snapshots[rel_posix] = snap
            elif diagnostics is not None:
                diagnostics.append(f"Python file {rel_posix!r} was unreadable or exceeded {_MAX_SOURCE_BYTES} bytes; rename analysis is incomplete.")

    return snapshots


def _line_start_offsets(norm_text: str) -> list[int]:
    starts = [0]
    for idx, ch in enumerate(norm_text):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def _ast_pos_to_char_offset(
    norm_text: str,
    lines: list[str],
    line_starts: list[int],
    lineno: int,
    byte_col: int,
) -> int:
    line_idx = max(0, min(lineno - 1, len(lines) - 1))
    line_bytes = lines[line_idx].encode("utf-8")
    char_col = len(line_bytes[:byte_col].decode("utf-8", errors="replace"))
    return line_starts[line_idx] + char_col


def _find_definition_name_offset(norm_text: str, def_node: ast.AST, symbol: str) -> int:
    """Locate the exact character offset of `symbol` inside `norm_text` for Rope."""
    lines = norm_text.splitlines()
    line_starts = _line_start_offsets(norm_text)

    if isinstance(def_node, ast.Name):
        return _ast_pos_to_char_offset(
            norm_text, lines, line_starts, def_node.lineno, def_node.col_offset
        )

    if isinstance(def_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        target_line = def_node.lineno
        target_byte_col = def_node.col_offset
        seen_keyword = False
        try:
            for tok in tokenize.generate_tokens(io.StringIO(norm_text).readline):
                if tok.start[0] < target_line:
                    continue
                if tok.start[0] == target_line:
                    tok_byte_col = len(lines[target_line - 1][: tok.start[1]].encode("utf-8"))
                    if tok_byte_col < target_byte_col:
                        continue
                if tok.type == tokenize.NAME:
                    if not seen_keyword and tok.string in {"def", "class"}:
                        seen_keyword = True
                        continue
                    if seen_keyword and tok.string == symbol:
                        return line_starts[tok.start[0] - 1] + tok.start[1]
        except tokenize.TokenError:
            pass

    # Fallback: search starting at def_node.lineno
    start_line = max(1, getattr(def_node, "lineno", 1))
    base_offset = line_starts[start_line - 1]
    match = re.search(rf"\b{re.escape(symbol)}\b", norm_text[base_offset:])
    if match:
        return base_offset + match.start()
    raise RenamePlanError(f"Could not resolve offset for symbol '{symbol}' at line {start_line}.")


def _collect_definitions(
    parsed: dict[str, ast.Module],
    symbol: str,
    candidate_paths: list[str],
) -> list[_SymbolDef]:
    defs: list[_SymbolDef] = []
    for rel in candidate_paths:
        tree = parsed.get(rel)
        if tree is None:
            continue
        for stmt in tree.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if stmt.name == symbol:
                    defs.append(
                        _SymbolDef(
                            rel_posix=rel,
                            tree=tree,
                            node=stmt,
                            enclosing_class=None,
                            is_method=False,
                        )
                    )
                if isinstance(stmt, ast.ClassDef):
                    for item in stmt.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if item.name == symbol:
                                defs.append(
                                    _SymbolDef(
                                        rel_posix=rel,
                                        tree=tree,
                                        node=item,
                                        enclosing_class=stmt,
                                        is_method=True,
                                    )
                                )
                        elif isinstance(item, ast.Assign):
                            for target in item.targets:
                                if isinstance(target, ast.Name) and target.id == symbol:
                                    defs.append(
                                        _SymbolDef(
                                            rel_posix=rel,
                                            tree=tree,
                                            node=target,
                                            enclosing_class=stmt,
                                            is_method=False,
                                        )
                                    )
                        elif isinstance(item, ast.AnnAssign):
                            if isinstance(item.target, ast.Name) and item.target.id == symbol:
                                defs.append(
                                    _SymbolDef(
                                        rel_posix=rel,
                                        tree=tree,
                                        node=item.target,
                                        enclosing_class=stmt,
                                        is_method=False,
                                    )
                                )
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name) and target.id == symbol:
                        defs.append(
                            _SymbolDef(
                                rel_posix=rel,
                                tree=tree,
                                node=target,
                                enclosing_class=None,
                                is_method=False,
                            )
                        )
            elif isinstance(stmt, ast.AnnAssign):
                if isinstance(stmt.target, ast.Name) and stmt.target.id == symbol:
                    defs.append(
                        _SymbolDef(
                            rel_posix=rel,
                            tree=tree,
                            node=stmt.target,
                            enclosing_class=None,
                            is_method=False,
                        )
                    )
    return defs


def _base_names(cls_node: ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for base in cls_node.bases:
        if isinstance(base, ast.Name):
            names.add(base.id)
        elif isinstance(base, ast.Attribute):
            names.add(base.attr)
    return names


def _resolve_single_definition(defs: list[_SymbolDef]) -> tuple[_SymbolDef | None, str | None]:
    if not defs:
        return None, "Symbol definition was not found in target scope."
    if len(defs) == 1:
        return defs[0], None

    # Allow multiple method definitions if they belong to one inheritance hierarchy.
    if all(d.is_method and d.enclosing_class is not None for d in defs):
        class_names = {d.enclosing_class.name for d in defs if d.enclosing_class is not None}
        roots = [
            d
            for d in defs
            if d.enclosing_class is not None
            and not (_base_names(d.enclosing_class) & class_names)
        ]
        if len(roots) == 1:
            return roots[0], None

    locations = ", ".join(
        f"{d.rel_posix}:{getattr(d.node, 'lineno', 1)}" for d in defs[:5]
    )
    return None, (
        f"Symbol is ambiguous across {len(defs)} definitions ({locations}); "
        "provide scope_paths to disambiguate."
    )


def _extract_module_bindings(tree: ast.Module) -> set[str]:
    bound: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                for node in ast.walk(target):
                    if isinstance(node, ast.Name):
                        bound.add(node.id)
        elif isinstance(stmt, ast.AnnAssign):
            for node in ast.walk(stmt.target):
                if isinstance(node, ast.Name):
                    bound.add(node.id)
        elif isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bound.add(alias.asname or alias.name.split(".", 1)[0])
        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                if alias.name != "*":
                    bound.add(alias.asname or alias.name)
    return bound


def _extract_class_bindings(cls_node: ast.ClassDef) -> set[str]:
    bound: set[str] = set()
    for stmt in cls_node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                for node in ast.walk(target):
                    if isinstance(node, ast.Name):
                        bound.add(node.id)
        elif isinstance(stmt, ast.AnnAssign):
            for node in ast.walk(stmt.target):
                if isinstance(node, ast.Name):
                    bound.add(node.id)
    return bound


def _function_local_names(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    include_imports: bool = True,
) -> set[str]:
    locals_: set[str] = set()
    for arg in (
        *fn.args.posonlyargs,
        *fn.args.args,
        *fn.args.kwonlyargs,
        *([fn.args.vararg] if fn.args.vararg else []),
        *([fn.args.kwarg] if fn.args.kwarg else []),
    ):
        locals_.add(arg.arg)

    globals_in_fn: set[str] = set()
    for node in ast.walk(fn):
        if node is not fn and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            locals_.add(node.name)
            continue
        if isinstance(node, ast.Global):
            globals_in_fn.update(node.names)
        elif isinstance(node, ast.Nonlocal):
            globals_in_fn.update(node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            locals_.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            locals_.add(node.name)
        elif include_imports and isinstance(node, ast.Import):
            for alias in node.names:
                locals_.add(alias.asname or alias.name.split(".", 1)[0])
        elif include_imports and isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    locals_.add(alias.asname or alias.name)
    return locals_ - globals_in_fn


def _module_uses_builtin(tree: ast.Module, name: str) -> bool:
    """Return True if `name` is loaded as an unbound/builtin name anywhere in `tree`."""
    module_bound = _extract_module_bindings(tree)
    if name in module_bound:
        return False

    def _visit(stmts: list[ast.stmt], bound: set[str]) -> bool:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fn_bound = bound | _function_local_names(stmt)
                if _visit(stmt.body, fn_bound):
                    return True
            elif isinstance(stmt, ast.ClassDef):
                cls_bound = bound | _extract_class_bindings(stmt)
                if _visit(stmt.body, cls_bound):
                    return True
            else:
                for node in ast.walk(stmt):
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                        if node.id == name and name not in bound:
                            return True
        return False

    return _visit(tree.body, module_bound)


def _function_uses_free_symbol(fn: ast.FunctionDef | ast.AsyncFunctionDef, symbol: str) -> bool:
    locals_ = _function_local_names(fn)
    if symbol in locals_:
        return False
    for node in ast.walk(fn):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id == symbol:
            return True
    return False


def _imports_symbol_unaliased(tree: ast.Module, symbol: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == symbol and alias.asname is None:
                    return True
    return False


def _check_collisions(
    def_info: _SymbolDef,
    parsed: dict[str, ast.Module],
    old_symbol: str,
    new_symbol: str,
) -> list[str]:
    reasons: list[str] = []

    if def_info.enclosing_class is not None:
        cls_bound = _extract_class_bindings(def_info.enclosing_class)
        if new_symbol in cls_bound:
            reasons.append(
                f"Target name collision: '{new_symbol}' is already defined in class "
                f"'{def_info.enclosing_class.name}' ({def_info.rel_posix})."
            )
        return reasons

    def_bound = _extract_module_bindings(def_info.tree)
    if new_symbol in def_bound:
        reasons.append(
            f"Target name collision: '{new_symbol}' is already defined or imported in "
            f"'{def_info.rel_posix}'."
        )

    if new_symbol in _BUILTIN_NAMES and _module_uses_builtin(def_info.tree, new_symbol):
        reasons.append(
            f"Target name shadowing: '{new_symbol}' shadows Python builtin '{new_symbol}' "
            f"used in '{def_info.rel_posix}'."
        )

    for rel, tree in sorted(parsed.items()):
        is_relevant = rel == def_info.rel_posix or _imports_symbol_unaliased(tree, old_symbol)
        if not is_relevant:
            continue
        if rel != def_info.rel_posix:
            mod_bound = _extract_module_bindings(tree)
            if new_symbol in mod_bound:
                reasons.append(
                    f"Target name collision: '{new_symbol}' is already defined or imported in "
                    f"importing module '{rel}'."
                )
            if new_symbol in _BUILTIN_NAMES and _module_uses_builtin(tree, new_symbol):
                reasons.append(
                    f"Target name shadowing: '{new_symbol}' shadows Python builtin "
                    f"used in importing module '{rel}'."
                )
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                local_names = _function_local_names(node)
                if new_symbol in local_names and _function_uses_free_symbol(node, old_symbol):
                    reasons.append(
                        f"Target scope shadowing: local '{new_symbol}' in '{rel}:{node.name}' "
                        f"would shadow renamed '{old_symbol}'."
                    )

    return list(dict.fromkeys(reasons))


def _call_name(func: ast.expr) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        prefix = _call_name(func.value)
        return f"{prefix}.{func.attr}" if prefix else func.attr
    return ""


def _string_mentions_symbol(text: str, symbol: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(symbol)}(?![A-Za-z0-9_])", text))


def _scan_dynamic_references(
    parsed: dict[str, ast.Module],
    old_symbol: str,
) -> list[str]:
    warnings: list[str] = []
    symbol_attr_pattern = re.compile(rf"(^|\.){re.escape(old_symbol)}$")

    for rel, tree in sorted(parsed.items()):
        _, dynamic_all, _ = _inspect_dunder_all(tree, rel)
        if dynamic_all:
            warnings.append(
                f"Dynamic __all__ detected in '{rel}'; export list cannot be statically updated."
            )

        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                cname = _call_name(node.func)
                leaf = cname.rsplit(".", 1)[-1]
                lineno = getattr(node, "lineno", 1)

                if cname in _DYNAMIC_ATTR_FUNCS:
                    attr_arg: ast.expr | None = node.args[1] if len(node.args) >= 2 else None
                    if attr_arg is None:
                        for kw in node.keywords:
                            if kw.arg == "name":
                                attr_arg = kw.value
                                break
                    if isinstance(attr_arg, ast.Constant) and isinstance(attr_arg.value, str):
                        if attr_arg.value == old_symbol:
                            warnings.append(
                                f"Decision required / unsupported dynamic reference: "
                                f"{cname}(..., '{old_symbol}') at {rel}:{lineno} will not be "
                                f"updated automatically."
                            )
                    elif attr_arg is not None:
                        warnings.append(
                            f"Dynamic attribute call {cname}(...) at {rel}:{lineno} uses a "
                            f"non-constant attribute name."
                        )

                elif cname in {"globals", "locals"}:
                    warnings.append(
                        f"Dynamic scope lookup '{cname}()' at {rel}:{lineno} may reference "
                        f"'{old_symbol}' dynamically."
                    )

                elif cname == "import_module" or cname.endswith(".import_module"):
                    warnings.append(
                        f"Dynamic import '{cname}(...)' at {rel}:{lineno} may reference "
                        f"'{old_symbol}' dynamically."
                    )

                elif leaf in {"patch", "object"} and ("patch" in cname):
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            if symbol_attr_pattern.search(arg.value) or _string_mentions_symbol(
                                arg.value, old_symbol
                            ):
                                warnings.append(
                                    f"Decision required / unsupported dynamic reference: "
                                    f"mock patch target '{arg.value}' at {rel}:{lineno} mentions "
                                    f"'{old_symbol}'."
                                )
                    for kw in node.keywords:
                        if isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            if kw.arg in {"target", "attribute"} and _string_mentions_symbol(
                                kw.value.value, old_symbol
                            ):
                                warnings.append(
                                    f"Decision required / unsupported dynamic reference: "
                                    f"mock patch argument '{kw.value.value}' at {rel}:{lineno} "
                                    f"mentions '{old_symbol}'."
                                )

            elif isinstance(node, ast.Attribute) and node.attr == "__dict__":
                lineno = getattr(node, "lineno", 1)
                warnings.append(
                    f"Dynamic '__dict__' access at {rel}:{lineno} may bypass static rename."
                )
            elif isinstance(node, ast.Name) and node.id == "__dict__":
                lineno = getattr(node, "lineno", 1)
                warnings.append(
                    f"Dynamic '__dict__' reference at {rel}:{lineno} may bypass static rename."
                )

    return list(dict.fromkeys(warnings))


def _resolve_unsure_method_occurrence(
    occ: Any,
    *,
    def_info: _SymbolDef,
    parsed: dict[str, ast.Module],
    snapshots: dict[str, _FileSnapshot],
    old_symbol: str,
    dynamic_warnings: list[str],
) -> bool:
    """Resolve Rope's `unsure` method call occurrences using explicit type annotations."""
    rel = occ.resource.path.replace("\\", "/")
    lineno = occ.lineno
    target_cls = def_info.enclosing_class.name if def_info.enclosing_class else None
    if not target_cls:
        return False

    tree = parsed.get(rel)
    snap = snapshots.get(rel)
    if tree is None or snap is None:
        return False

    # Collect target class and any subclasses in repo.
    hierarchy_names = {target_cls}
    changed = True
    while changed:
        changed = False
        for mod_tree in parsed.values():
            for node in ast.walk(mod_tree):
                if isinstance(node, ast.ClassDef) and node.name not in hierarchy_names:
                    if _base_names(node) & hierarchy_names:
                        hierarchy_names.add(node.name)
                        changed = True

    lines = snap.norm_text.splitlines()
    if not (1 <= lineno <= len(lines)):
        return False
    line_text = lines[lineno - 1]
    match = re.search(rf"([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*{re.escape(old_symbol)}\b", line_text)
    if not match:
        return False
    recv_name = match.group(1)

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = getattr(node, "lineno", 0)
        end = getattr(node, "end_lineno", start)
        if not (start <= lineno <= end):
            continue
        annotations: dict[str, str] = {}
        for arg in (
            *node.args.posonlyargs,
            *node.args.args,
            *node.args.kwonlyargs,
        ):
            if arg.annotation is not None:
                annotations[arg.arg] = ast.unparse(arg.annotation)
        for sub in ast.walk(node):
            if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                annotations[sub.target.id] = ast.unparse(sub.annotation)
        if recv_name in annotations:
            ann_text = annotations[recv_name]
            ann_parts = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", ann_text))
            return bool(ann_parts & hierarchy_names)

    warning = (
        f"Uncertain method reference '{recv_name}.{old_symbol}' at {rel}:{lineno} "
        "could not be statically resolved and was left untouched."
    )
    if warning not in dynamic_warnings:
        dynamic_warnings.append(warning)
    return False


def _collect_dunder_all_string_nodes(expr: ast.expr | None, symbol: str) -> list[ast.Constant]:
    if expr is None:
        return []
    if isinstance(expr, (ast.List, ast.Tuple)):
        nodes: list[ast.Constant] = []
        for elt in expr.elts:
            if isinstance(elt, ast.Constant) and elt.value == symbol:
                nodes.append(elt)
        return nodes
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return _collect_dunder_all_string_nodes(expr.left, symbol) + _collect_dunder_all_string_nodes(
            expr.right, symbol
        )
    return []


def _update_static_dunder_all_in_text(
    norm_text: str,
    rel_posix: str,
    old_symbol: str,
    new_symbol: str,
) -> str:
    """Update static `__all__` string literals matching `old_symbol` preserving formatting."""
    try:
        tree = ast.parse(norm_text, filename=rel_posix)
    except (SyntaxError, ValueError, RecursionError):
        return norm_text

    _, dynamic_all, _ = _inspect_dunder_all(tree, rel_posix)
    if dynamic_all:
        return norm_text

    targets: list[ast.Constant] = []
    for stmt in tree.body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == "__all__"
        ):
            targets.extend(_collect_dunder_all_string_nodes(stmt.value, old_symbol))
        elif (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
            and stmt.value is not None
        ):
            targets.extend(_collect_dunder_all_string_nodes(stmt.value, old_symbol))

    if not targets:
        return norm_text

    lines = norm_text.splitlines()
    line_starts = _line_start_offsets(norm_text)
    replacements: list[tuple[int, int, str]] = []

    for node in targets:
        if node.end_lineno is None or node.end_col_offset is None:
            continue
        start_char = _ast_pos_to_char_offset(
            norm_text, lines, line_starts, node.lineno, node.col_offset
        )
        end_char = _ast_pos_to_char_offset(
            norm_text, lines, line_starts, node.end_lineno, node.end_col_offset
        )
        raw_literal = norm_text[start_char:end_char]
        # Preserve original quote characters when simple string literal.
        for quote in ('"""', "'''", '"', "'"):
            if raw_literal.startswith(quote) and raw_literal.endswith(quote) and len(raw_literal) >= 2 * len(quote):
                replacements.append((start_char, end_char, f"{quote}{new_symbol}{quote}"))
                break
        else:
            replacements.append((start_char, end_char, repr(new_symbol)))

    updated = norm_text
    for start_char, end_char, rep in sorted(replacements, key=lambda item: item[0], reverse=True):
        updated = updated[:start_char] + rep + updated[end_char:]
    return updated


def _module_imports_from_defining_module(
    tree: ast.Module,
    importer_posix: str,
    defining_posix: str,
) -> bool:
    def_mod = defining_posix[:-3].replace("/", ".")
    if def_mod.endswith(".__init__"):
        def_mod = def_mod[: -len(".__init__")]
    def_candidates = {def_mod}
    if def_mod.startswith("src.") and len(def_mod) > 4:
        def_candidates.add(def_mod[4:])

    importer_pkg = importer_posix.split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                if node.module in def_candidates:
                    return True
            elif node.level > 0:
                ascend = node.level - 1
                base = importer_pkg[: len(importer_pkg) - ascend] if ascend <= len(importer_pkg) else []
                resolved = ".".join([*base, *(node.module.split(".") if node.module else [])])
                if resolved in def_candidates:
                    return True
    return False


def _write_preserving_line_ending(full_path: Path, norm_text: str, line_ending: str) -> None:
    content = norm_text.replace("\n", line_ending) if line_ending != "\n" else norm_text
    with full_path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(content)


def _make_unified_diff(rel_posix: str, before_norm: str, after_norm: str) -> str:
    if before_norm == after_norm:
        return ""
    before_lines = before_norm.splitlines(keepends=True)
    after_lines = after_norm.splitlines(keepends=True)
    diff_lines = list(
        difflib.unified_diff(
            before_lines,
            after_lines,
            fromfile=f"a/{rel_posix}",
            tofile=f"b/{rel_posix}",
            lineterm="\n",
        )
    )
    rendered: list[str] = []
    for line in diff_lines:
        if line.endswith("\n"):
            rendered.append(line)
        else:
            rendered.append(line + "\n\\ No newline at end of file\n")
    return "".join(rendered)


def compute_semantic_rename_diff(
    staging_root: Path,
    *,
    old_symbol: str,
    new_symbol: str,
    scope_paths: list[str] | None = None,
    step_id: str = "semantic-rename",
) -> CandidateChange:
    """Compute a multi-file semantic rename diff inside `staging_root` using Rope + AST checks."""
    _validate_identifier(old_symbol, label="old_symbol")
    _validate_identifier(new_symbol, label="new_symbol")
    if old_symbol == new_symbol:
        raise RenamePlanError("old_symbol and new_symbol must differ")

    root = Path(staging_root).resolve()
    if not root.exists() or not root.is_dir():
        raise RenamePlanError(f"staging_root does not exist or is not a directory: {staging_root}")

    truncation_notes: list[str] = []
    snapshots = _scan_python_files(root, diagnostics=truncation_notes)
    total_matches = sum(old_symbol in line for snap in snapshots.values() for line in snap.norm_text.splitlines())
    if total_matches > 200:
        truncation_notes.append(
            f"Workspace references to '{old_symbol}' exceed bounded search limit ({total_matches} > 200); rename completeness cannot be verified statically."
        )
    parsed: dict[str, ast.Module] = {}
    syntax_errors: list[str] = []
    for rel, snap in snapshots.items():
        try:
            parsed[rel] = ast.parse(snap.norm_text, filename=rel)
        except SyntaxError as exc:
            syntax_errors.append(f"SyntaxError in '{rel}' line {exc.lineno}: {exc.msg}")

    if scope_paths:
        normalized_scopes = [validate_relative_scope_path(p) for p in scope_paths]
        candidate_paths = [
            rel
            for rel in sorted(snapshots.keys())
            if any(rel == s or rel.startswith(f"{s}/") for s in normalized_scopes)
        ]
    else:
        non_test = [rel for rel in sorted(snapshots.keys()) if not _is_test_file(rel)]
        candidate_paths = non_test or sorted(snapshots.keys())

    # Check if any candidate scope file failed to parse
    for rel in candidate_paths:
        if rel not in parsed:
            return CandidateChange(
                step_id=step_id,
                operation_kind="semantic_rename",
                rename_symbol=old_symbol,
                new_symbol_name=new_symbol,
                unsupported_reasons=[
                    err for err in syntax_errors if f"'{rel}'" in err
                ] or [f"Cannot parse '{rel}'."],
                rationale=f"Semantic rename {old_symbol} -> {new_symbol} blocked due to parse error.",
            )

    defs = _collect_definitions(parsed, old_symbol, candidate_paths)
    def_info, def_err = _resolve_single_definition(defs)
    dynamic_warnings = _scan_dynamic_references(parsed, old_symbol)

    if def_info is None:
        return CandidateChange(
            step_id=step_id,
            operation_kind="semantic_rename",
            rename_symbol=old_symbol,
            new_symbol_name=new_symbol,
            dynamic_warnings=dynamic_warnings,
            unsupported_reasons=[def_err or f"Symbol '{old_symbol}' cannot be resolved."],
            rationale=f"Semantic rename {old_symbol} -> {new_symbol} could not locate unique target.",
        )

    collisions = _check_collisions(def_info, parsed, old_symbol, new_symbol)
    if collisions:
        return CandidateChange(
            step_id=step_id,
            operation_kind="semantic_rename",
            rename_symbol=old_symbol,
            new_symbol_name=new_symbol,
            dynamic_warnings=dynamic_warnings,
            unsupported_reasons=collisions,
            rationale=f"Semantic rename {old_symbol} -> {new_symbol} rejected due to name collision.",
        )

    project = Project(str(root), ropefolder=None)
    try:
        resource = project.get_resource(def_info.rel_posix)
        res_text = resource.read()
        offset = _find_definition_name_offset(res_text, def_info.node, old_symbol)
        renamer = Rename(project, resource, offset)

        unsure_cb = None
        if def_info.is_method:
            def _unsure(occ: Any) -> bool:
                return _resolve_unsure_method_occurrence(
                    occ,
                    def_info=def_info,
                    parsed=parsed,
                    snapshots=snapshots,
                    old_symbol=old_symbol,
                    dynamic_warnings=dynamic_warnings,
                )
            unsure_cb = _unsure

        changes = renamer.get_changes(
            new_symbol,
            in_hierarchy=def_info.is_method,
            unsure=unsure_cb,
            docs=False,
        )
        project.do(changes)
    except Exception as exc:
        return CandidateChange(
            step_id=step_id,
            operation_kind="semantic_rename",
            rename_symbol=old_symbol,
            new_symbol_name=new_symbol,
            dynamic_warnings=dynamic_warnings,
            unsupported_reasons=[f"Rope rename failed: {exc}"],
            rationale=f"Semantic rename {old_symbol} -> {new_symbol} failed in Rope.",
        )
    finally:
        project.close()

    # Read back post-Rope files and determine which modules need static __all__ update.
    post_snapshots = _scan_python_files(root)
    rope_changed_paths: set[str] = set()
    for rel, before_snap in snapshots.items():
        after_snap = post_snapshots.get(rel)
        if after_snap is not None and after_snap.norm_text != before_snap.norm_text:
            rope_changed_paths.add(rel)

    dunder_all_candidates = {def_info.rel_posix, *rope_changed_paths}
    for rel, tree in parsed.items():
        if _module_imports_from_defining_module(tree, rel, def_info.rel_posix):
            dunder_all_candidates.add(rel)

    if def_info.enclosing_class is None:
        for rel in sorted(dunder_all_candidates):
            after_snap = post_snapshots.get(rel)
            if after_snap is None:
                continue
            updated_norm = _update_static_dunder_all_in_text(
                after_snap.norm_text, rel, old_symbol, new_symbol
            )
            if updated_norm != after_snap.norm_text:
                line_ending = snapshots[rel].line_ending if rel in snapshots else after_snap.line_ending
                _write_preserving_line_ending(root / rel, updated_norm, line_ending)
                post_snapshots[rel] = _FileSnapshot(
                    rel_posix=rel,
                    raw_bytes=(root / rel).read_bytes(),
                    norm_text=updated_norm,
                    line_ending=line_ending,
                )

    diff_chunks: list[str] = []
    changed_files: list[str] = []
    for rel in sorted(set(snapshots.keys()) | set(post_snapshots.keys())):
        before_norm = snapshots[rel].norm_text if rel in snapshots else ""
        after_norm = post_snapshots[rel].norm_text if rel in post_snapshots else ""
        if before_norm != after_norm:
            # Ensure original file line ending is preserved on disk
            if rel in snapshots and rel in post_snapshots:
                orig_ending = snapshots[rel].line_ending
                if post_snapshots[rel].line_ending != orig_ending:
                    _write_preserving_line_ending(root / rel, after_norm, orig_ending)
            changed_files.append(rel)
            diff_chunks.append(_make_unified_diff(rel, before_norm, after_norm))

    unified_diff = "".join(diff_chunks)
    diff_sha256 = hashlib.sha256(unified_diff.encode("utf-8")).hexdigest() if unified_diff else ""
    allow_test_updates = any(_is_test_file(rel) for rel in changed_files)

    return CandidateChange(
        step_id=step_id,
        operation_kind="semantic_rename",
        target_files=changed_files,
        unified_diff=unified_diff,
        diff_sha256=diff_sha256,
        rationale=(
            f"Semantic rename of '{old_symbol}' to '{new_symbol}' across "
            f"{len(changed_files)} file(s)."
        ),
        rename_symbol=old_symbol,
        new_symbol_name=new_symbol,
        dynamic_warnings=dynamic_warnings,
        unsupported_reasons=[],
        allow_rename_test_updates=allow_test_updates,
        analysis_truncated=bool(truncation_notes),
        truncation_notes=truncation_notes,
    )


class _ScopeIndex:
    """AST-based classifier for identifier, string, docstring, and dynamic occurrences."""

    def __init__(self, tree: ast.Module, lines: list[str], old_symbol: str) -> None:
        self.tree = tree
        self.lines = lines
        self.old_symbol = old_symbol
        self.docstring_positions: set[tuple[int, int]] = set()
        self.dunder_all_str_positions: set[tuple[int, int]] = set()
        self.dynamic_str_positions: dict[tuple[int, int], str] = {}
        self.import_positions: set[tuple[int, int]] = set()
        self.attribute_positions: set[tuple[int, int]] = set()
        self.kwarg_positions: set[tuple[int, int]] = set()
        self.shadowed_name_positions: set[tuple[int, int]] = set()
        self.dynamic_warnings: list[str] = []
        self._build()

    def _to_char_pos(self, lineno: int, byte_col: int) -> tuple[int, int]:
        if not self.lines:
            return (lineno, byte_col)
        line_idx = max(0, min(lineno - 1, len(self.lines) - 1))
        line_bytes = self.lines[line_idx].encode("utf-8")
        char_col = len(line_bytes[:byte_col].decode("utf-8", errors="replace"))
        return (lineno, char_col)

    def _mark_docstring(self, body: list[ast.stmt]) -> None:
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            const = body[0].value
            self.docstring_positions.add(self._to_char_pos(const.lineno, const.col_offset))

    def _build(self) -> None:
        self._mark_docstring(self.tree.body)

        # Static __all__ string literals
        for stmt in self.tree.body:
            if (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and stmt.targets[0].id == "__all__"
            ):
                for const in _collect_dunder_all_string_nodes(stmt.value, self.old_symbol):
                    self.dunder_all_str_positions.add(
                        self._to_char_pos(const.lineno, const.col_offset)
                    )
            elif (
                isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id == "__all__"
                and stmt.value is not None
            ):
                for const in _collect_dunder_all_string_nodes(stmt.value, self.old_symbol):
                    self.dunder_all_str_positions.add(
                        self._to_char_pos(const.lineno, const.col_offset)
                    )

        symbol_attr_pattern = re.compile(rf"(^|\.){re.escape(self.old_symbol)}$")
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                self._mark_docstring(node.body)
            elif isinstance(node, ast.Attribute) and node.attr == self.old_symbol:
                # Approximate char pos of `.attr` — attribute positions handled by end_col_offset
                if node.end_lineno is not None and node.end_col_offset is not None:
                    start_byte = node.end_col_offset - len(self.old_symbol.encode("utf-8"))
                    self.attribute_positions.add(self._to_char_pos(node.end_lineno, start_byte))
            elif isinstance(node, ast.Call):
                cname = _call_name(node.func)
                leaf = cname.rsplit(".", 1)[-1]
                if cname in _DYNAMIC_ATTR_FUNCS:
                    attr_arg: ast.expr | None = node.args[1] if len(node.args) >= 2 else None
                    if attr_arg is None:
                        for kw in node.keywords:
                            if kw.arg == "name":
                                attr_arg = kw.value
                                break
                    if (
                        isinstance(attr_arg, ast.Constant)
                        and isinstance(attr_arg.value, str)
                        and attr_arg.value == self.old_symbol
                    ):
                        pos = self._to_char_pos(attr_arg.lineno, attr_arg.col_offset)
                        self.dynamic_str_positions[pos] = (
                            f"Dynamic reference via {cname}(..., '{self.old_symbol}')"
                        )
                elif leaf in {"patch", "object"} and "patch" in cname:
                    for arg in node.args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            if symbol_attr_pattern.search(arg.value) or _string_mentions_symbol(
                                arg.value, self.old_symbol
                            ):
                                pos = self._to_char_pos(arg.lineno, arg.col_offset)
                                self.dynamic_str_positions[pos] = (
                                    f"Dynamic mock patch target '{arg.value}'"
                                )
                for kw in node.keywords:
                    if kw.arg == self.old_symbol and getattr(kw, "lineno", None):
                        self.kwarg_positions.add(self._to_char_pos(kw.lineno, kw.col_offset))

        self._visit_node(self.tree, enclosing_locals=set(), in_function=False)

    def _visit_node(
        self,
        node: ast.AST,
        *,
        enclosing_locals: set[str],
        in_function: bool,
    ) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                self._visit_node(dec, enclosing_locals=enclosing_locals, in_function=in_function)
            for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)):
                self._visit_node(default, enclosing_locals=enclosing_locals, in_function=in_function)
            for arg in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg else []),
                *([node.args.kwarg] if node.args.kwarg else []),
            ):
                if arg.arg == self.old_symbol:
                    self.shadowed_name_positions.add(self._to_char_pos(arg.lineno, arg.col_offset))
                if arg.annotation is not None:
                    self._visit_node(arg.annotation, enclosing_locals=enclosing_locals, in_function=in_function)
            if node.returns is not None:
                self._visit_node(node.returns, enclosing_locals=enclosing_locals, in_function=in_function)

            fn_locals = _function_local_names(node, include_imports=False)
            for stmt in node.body:
                self._visit_node(
                    stmt,
                    enclosing_locals=enclosing_locals | fn_locals,
                    in_function=True,
                )
            return

        if isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                self._visit_node(dec, enclosing_locals=enclosing_locals, in_function=in_function)
            for base in node.bases:
                self._visit_node(base, enclosing_locals=enclosing_locals, in_function=in_function)
            for kw in node.keywords:
                self._visit_node(kw, enclosing_locals=enclosing_locals, in_function=in_function)
            for stmt in node.body:
                self._visit_node(stmt, enclosing_locals=enclosing_locals, in_function=False)
            return

        if isinstance(node, ast.Lambda):
            for default in (*node.args.defaults, *(d for d in node.args.kw_defaults if d is not None)):
                self._visit_node(default, enclosing_locals=enclosing_locals, in_function=in_function)
            lam_params = set()
            for arg in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
                *([node.args.vararg] if node.args.vararg else []),
                *([node.args.kwarg] if node.args.kwarg else []),
            ):
                lam_params.add(arg.arg)
                if arg.arg == self.old_symbol:
                    self.shadowed_name_positions.add(self._to_char_pos(arg.lineno, arg.col_offset))
            self._visit_node(
                node.body,
                enclosing_locals=enclosing_locals | lam_params,
                in_function=True,
            )
            return

        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            comp_locals: set[str] = set()
            for idx, gen in enumerate(node.generators):
                iter_locals = enclosing_locals if idx == 0 else (enclosing_locals | comp_locals)
                self._visit_node(gen.iter, enclosing_locals=iter_locals, in_function=in_function)
                for target_sub in ast.walk(gen.target):
                    if isinstance(target_sub, ast.Name):
                        comp_locals.add(target_sub.id)
                self._visit_node(
                    gen.target,
                    enclosing_locals=enclosing_locals | comp_locals,
                    in_function=True,
                )
                for if_expr in gen.ifs:
                    self._visit_node(
                        if_expr,
                        enclosing_locals=enclosing_locals | comp_locals,
                        in_function=True,
                    )
            if isinstance(node, ast.DictComp):
                self._visit_node(node.key, enclosing_locals=enclosing_locals | comp_locals, in_function=True)
                self._visit_node(node.value, enclosing_locals=enclosing_locals | comp_locals, in_function=True)
            else:
                self._visit_node(node.elt, enclosing_locals=enclosing_locals | comp_locals, in_function=True)
            return

        if isinstance(node, ast.Name) and node.id == self.old_symbol:
            pos = self._to_char_pos(node.lineno, node.col_offset)
            if pos not in self.attribute_positions and in_function and self.old_symbol in enclosing_locals:
                self.shadowed_name_positions.add(pos)
            return

        for child in ast.iter_child_nodes(node):
            self._visit_node(child, enclosing_locals=enclosing_locals, in_function=in_function)


def _classify_file_references(
    rel_posix: str,
    source_norm: str,
    old_symbol: str,
) -> tuple[list[ReferenceMatch], list[ReferenceMatch], list[str], list[str]]:
    remaining: list[ReferenceMatch] = []
    non_symbol: list[ReferenceMatch] = []
    dynamic_warnings: list[str] = []
    unsupported: list[str] = []

    lines = source_norm.splitlines()
    try:
        tree = ast.parse(source_norm, filename=rel_posix)
    except SyntaxError as exc:
        unsupported.append(f"SyntaxError in '{rel_posix}' line {exc.lineno}: {exc.msg}")
        return remaining, non_symbol, dynamic_warnings, unsupported

    scope_idx = _ScopeIndex(tree, lines, old_symbol)
    seen_keys: set[tuple[str, int, str]] = set()

    def _snippet(lineno: int) -> str:
        if 1 <= lineno <= len(lines):
            return lines[lineno - 1].strip()
        return ""

    def _add_match(target_list: list[ReferenceMatch], kind: str, lineno: int, reason: str) -> None:
        key = (rel_posix, lineno, kind)
        if key in seen_keys:
            return
        seen_keys.add(key)
        target_list.append(
            ReferenceMatch(
                file_path=rel_posix,
                line=lineno,
                kind=kind,  # type: ignore[arg-type]
                snippet=_snippet(lineno),
                reason=reason,
            )
        )

    fstring_middle_type = getattr(tokenize, "FSTRING_MIDDLE", None)
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source_norm).readline))
    except tokenize.TokenError as exc:
        unsupported.append(f"TokenError in '{rel_posix}': {exc}")
        return remaining, non_symbol, dynamic_warnings, unsupported

    for tok in tokens:
        pos = tok.start
        lineno = pos[0]

        if tok.type == tokenize.COMMENT:
            if _string_mentions_symbol(tok.string, old_symbol):
                _add_match(
                    non_symbol,
                    "comment_or_docstring",
                    lineno,
                    f"Comment mentions '{old_symbol}'.",
                )
        elif tok.type == tokenize.STRING:
            if pos in scope_idx.dunder_all_str_positions:
                _add_match(
                    remaining,
                    "symbol_reference",
                    lineno,
                    f"Static __all__ still exports '{old_symbol}'.",
                )
            elif pos in scope_idx.dynamic_str_positions:
                reason = scope_idx.dynamic_str_positions[pos]
                dynamic_warnings.append(f"{reason} at {rel_posix}:{lineno}.")
                _add_match(remaining, "dynamic_reference", lineno, reason)
            elif pos in scope_idx.docstring_positions:
                if _string_mentions_symbol(tok.string, old_symbol):
                    _add_match(
                        non_symbol,
                        "comment_or_docstring",
                        lineno,
                        f"Docstring mentions '{old_symbol}'.",
                    )
            elif _string_mentions_symbol(tok.string, old_symbol):
                _add_match(
                    non_symbol,
                    "string_literal",
                    lineno,
                    f"String literal contains '{old_symbol}'.",
                )
        elif fstring_middle_type is not None and tok.type == fstring_middle_type:
            if _string_mentions_symbol(tok.string, old_symbol):
                _add_match(
                    non_symbol,
                    "string_literal",
                    lineno,
                    f"F-string text contains '{old_symbol}'.",
                )
        elif tok.type == tokenize.NAME and tok.string == old_symbol:
            if pos in scope_idx.shadowed_name_positions:
                _add_match(
                    non_symbol,
                    "shadowed_local",
                    lineno,
                    f"Local variable or parameter '{old_symbol}' shadows outer symbol.",
                )
            elif pos in scope_idx.kwarg_positions:
                _add_match(
                    non_symbol,
                    "shadowed_local",
                    lineno,
                    f"Keyword argument '{old_symbol}' belongs to callee parameter.",
                )
            else:
                _add_match(
                    remaining,
                    "symbol_reference",
                    lineno,
                    f"Symbol/import/attribute reference to '{old_symbol}' remains.",
                )

    return remaining, non_symbol, dynamic_warnings, unsupported


def verify_old_references(
    registry: Any,
    workspace_root: Path,
    *,
    old_symbol: str,
    new_symbol: str,
    scope_paths: list[str] | None = None,
) -> ReferenceCheckReport:
    """Verify no active symbol references to `old_symbol` remain via `search_code` + AST."""
    _validate_identifier(old_symbol, label="old_symbol")
    _validate_identifier(new_symbol, label="new_symbol")

    root = Path(workspace_root).resolve()
    search_result = registry.call(
        "search_code",
        SearchCodeInput(
            repo_path=str(root),
            query=old_symbol,
            file_extensions=[".py"],
            case_sensitive=True,
            max_results=200,
        ),
    )

    remaining: list[ReferenceMatch] = []
    non_symbol: list[ReferenceMatch] = []
    dynamic_warnings: list[str] = []
    unsupported: list[str] = []

    if not getattr(search_result, "success", False):
        unsupported.append(
            getattr(search_result, "error", None) or "search_code execution failed."
        )
        return ReferenceCheckReport(
            old_symbol=old_symbol,
            new_symbol=new_symbol,
            unsupported_reasons=unsupported,
            zero_old_symbol_references=False,
        )

    if getattr(search_result, "truncated", False):
        unsupported.append(
            "search_code results were truncated at max_results=200; completeness cannot be verified."
        )

    matched_files = sorted({
        m.file_path.replace("\\", "/") for m in getattr(search_result, "matches", [])
    })

    for rel_posix in matched_files:
        snap = _read_file_snapshot(root / rel_posix, rel_posix)
        if snap is None:
            unsupported.append(f"Cannot read matched Python file '{rel_posix}'.")
            continue
        rem, non_sym, dyn, unsup = _classify_file_references(
            rel_posix, snap.norm_text, old_symbol
        )
        remaining.extend(rem)
        non_symbol.extend(non_sym)
        dynamic_warnings.extend(dyn)
        unsupported.extend(unsup)

    zero_refs = len(remaining) == 0 and len(unsupported) == 0
    return ReferenceCheckReport(
        old_symbol=old_symbol,
        new_symbol=new_symbol,
        remaining_symbol_references=remaining,
        non_symbol_candidates=non_symbol,
        dynamic_warnings=list(dict.fromkeys(dynamic_warnings)),
        unsupported_reasons=list(dict.fromkeys(unsupported)),
        zero_old_symbol_references=zero_refs,
        truncated=bool(getattr(search_result, "truncated", False)),
        total_matches=getattr(search_result, "total_matches", None),
        truncation_notes=[reason for reason in unsupported if "truncated at max_results=200" in reason],
    )
