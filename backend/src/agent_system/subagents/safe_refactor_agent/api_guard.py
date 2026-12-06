"""Public API invariant checker for UC-10 Safe Refactor (T15).

Reuses T14's pure-AST `public_api_snapshot` and `public_api_diff` directly,
supplemented with package `__init__.py` / re-export inspection.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Iterable, Mapping
from pathlib import Path

from agent_system.analysis import (
    APIChangeItem,
    PublicAPISnapshot,
    public_api_diff,
    public_api_snapshot,
)
from agent_system.analysis.public_api import _inspect_dunder_all, _is_public_module_path
from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.safe_refactor_agent.contracts import (
    APIChangeSummary,
    APICheckResult,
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
    "tests",
    "test",
})

_MAX_SOURCE_BYTES = 1_000_000


def _is_ignored_dir(name: str) -> bool:
    return name in _IGNORED_DIRS or name.endswith(".egg-info")


def _is_test_filename(filename: str) -> bool:
    lower = filename.lower()
    if not lower.endswith((".py", ".pyi")):
        return False
    stem = lower[:-4] if lower.endswith(".pyi") else lower[:-3]
    return stem == "conftest" or stem.startswith("test_") or stem.endswith("_test")


def _is_test_rel_path(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.split("/") if p]
    if not parts:
        return False
    if any(part in {"tests", "test"} for part in parts[:-1]):
        return True
    return _is_test_filename(parts[-1])


def _read_python_text(full_path: Path) -> str | None:
    try:
        if not full_path.is_file() or full_path.stat().st_size > _MAX_SOURCE_BYTES:
            return None
        raw = full_path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw:
        return None
    for enc in ("utf-8", "utf-8-sig"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def _derive_candidate_module_names(posix_paths: list[str]) -> set[str]:
    """Derive possible importable module/package names for a set of POSIX file paths."""
    names: set[str] = set()
    for rel in posix_paths:
        cleaned = rel
        for suffix in (".pyi", ".py"):
            if cleaned.lower().endswith(suffix):
                cleaned = cleaned[: -len(suffix)]
                break
        if cleaned.endswith("/__init__"):
            cleaned = cleaned[: -len("/__init__")]
        mod = cleaned.replace("/", ".").strip(".")
        if mod:
            names.add(mod)
            if mod.startswith("src.") and len(mod) > 4:
                names.add(mod[4:])
    return names


def _resolve_relative_module(importer_posix: str, level: int, module: str | None) -> str | None:
    """Resolve a relative `from ... import ...` target to an approximate dotted module name."""
    parts = [p for p in importer_posix.split("/") if p]
    if not parts:
        return module
    # Drop filename to get package parts; __init__.py represents its package directory.
    pkg_parts = parts[:-1]
    if level > 1:
        ascend = level - 1
        if ascend > len(pkg_parts):
            return module
        pkg_parts = pkg_parts[: len(pkg_parts) - ascend]
    if module:
        pkg_parts = [*pkg_parts, *module.split(".")]
    if not pkg_parts:
        return None
    dotted = ".".join(pkg_parts)
    return dotted


def _module_matches_targets(candidate: str | None, targets: set[str]) -> bool:
    if not candidate:
        return False
    if candidate in targets:
        return True
    if candidate.startswith("src.") and candidate[4:] in targets:
        return True
    for target in targets:
        if target.startswith(candidate + ".") or candidate.startswith(target + "."):
            return True
    return False


def _imports_from_targets(source: str, importer_posix: str, targets: set[str]) -> bool:
    """Return True if `source` contains an import referencing any module in `targets`."""
    try:
        tree = ast.parse(source, filename=importer_posix)
    except (SyntaxError, ValueError, RecursionError):
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _module_matches_targets(alias.name, targets):
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            if node.level == 0:
                if _module_matches_targets(node.module, targets):
                    return True
                if node.module:
                    for alias in node.names:
                        if alias.name != "*" and _module_matches_targets(
                            f"{node.module}.{alias.name}", targets
                        ):
                            return True
            else:
                resolved = _resolve_relative_module(importer_posix, node.level, node.module)
                if _module_matches_targets(resolved, targets):
                    return True
                for alias in node.names:
                    if alias.name != "*":
                        sub = f"{resolved}.{alias.name}" if resolved else alias.name
                        if _module_matches_targets(sub, targets):
                            return True
    return False


def _collect_non_test_python_files(workspace_root: Path) -> list[str]:
    root = Path(workspace_root).resolve()
    if not root.exists() or not root.is_dir():
        return []
    policy = SecurityPolicy(root)
    discovered: list[str] = []

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if not _is_ignored_dir(d) and policy.check_path(Path(dirpath) / d) is None
        )
        for filename in sorted(filenames):
            if not filename.lower().endswith((".py", ".pyi")):
                continue
            if _is_test_filename(filename):
                continue
            full_path = Path(dirpath) / filename
            if policy.check_path(full_path) is not None:
                continue
            try:
                rel_posix = full_path.resolve().relative_to(root).as_posix()
            except (ValueError, OSError):
                continue
            if denied_path_reason(rel_posix) is not None or _is_test_rel_path(rel_posix):
                continue
            discovered.append(rel_posix)

    return sorted(dict.fromkeys(discovered))


def discover_api_surface_paths(
    workspace_root: Path,
    scope_paths: list[str] | None = None,
) -> list[str]:
    """Discover non-test `.py`/`.pyi` paths forming the relevant public API surface."""
    all_files = _collect_non_test_python_files(workspace_root)
    if not scope_paths:
        return all_files

    normalized_scopes = [validate_relative_scope_path(p) for p in scope_paths]
    selected: set[str] = set()
    scoped_files: list[str] = []

    for rel in all_files:
        if any(rel == s or rel.startswith(f"{s}/") for s in normalized_scopes):
            selected.add(rel)
            scoped_files.append(rel)
        elif rel.endswith(("__init__.py", "__init__.pyi")):
            selected.add(rel)

    # Also capture explicit scoped file paths even if missing on one side, when safe.
    for s in normalized_scopes:
        if s.lower().endswith((".py", ".pyi")) and not _is_test_rel_path(s):
            if (Path(workspace_root).resolve() / s).is_file():
                selected.add(s)
                if s not in scoped_files:
                    scoped_files.append(s)

    target_modules = _derive_candidate_module_names(scoped_files)
    for s in normalized_scopes:
        if not s.lower().endswith((".py", ".pyi")):
            mod = s.replace("/", ".").strip(".")
            if mod:
                target_modules.add(mod)
                if mod.startswith("src.") and len(mod) > 4:
                    target_modules.add(mod[4:])

    if target_modules:
        root = Path(workspace_root).resolve()
        for rel in all_files:
            if rel in selected:
                continue
            text = _read_python_text(root / rel)
            if text is not None and _imports_from_targets(text, rel, target_modules):
                selected.add(rel)

    return sorted(selected)


def snapshot_workspace_api(
    workspace_root: Path,
    paths: list[str] | None = None,
) -> PublicAPISnapshot:
    """Build a `PublicAPISnapshot` for `workspace_root` using T14 `public_api_snapshot`."""
    paths_to_scan = discover_api_surface_paths(workspace_root) if paths is None else list(paths)
    return public_api_snapshot(paths_to_scan, root=workspace_root)


def _is_type_checking_guard(test: ast.expr) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return True
    return False


def _iter_runtime_module_stmts(stmts: list[ast.stmt]) -> list[ast.stmt]:
    """Collect module-scope statements excluding `if TYPE_CHECKING:` blocks and def/class bodies."""
    collected: list[ast.stmt] = []
    for stmt in stmts:
        collected.append(stmt)
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(stmt, ast.If):
            if not _is_type_checking_guard(stmt.test):
                collected.extend(_iter_runtime_module_stmts(stmt.body))
            collected.extend(_iter_runtime_module_stmts(stmt.orelse))
        elif isinstance(stmt, (ast.Try,)):
            collected.extend(_iter_runtime_module_stmts(stmt.body))
            for handler in stmt.handlers:
                collected.extend(_iter_runtime_module_stmts(handler.body))
            collected.extend(_iter_runtime_module_stmts(stmt.orelse))
            collected.extend(_iter_runtime_module_stmts(stmt.finalbody))
        elif hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar):  # pragma: no cover
            collected.extend(_iter_runtime_module_stmts(stmt.body))
            for handler in stmt.handlers:
                collected.extend(_iter_runtime_module_stmts(handler.body))
            collected.extend(_iter_runtime_module_stmts(stmt.orelse))
            collected.extend(_iter_runtime_module_stmts(stmt.finalbody))
    return collected


def _extract_package_reexports(
    workspace_root: Path,
    paths: list[str],
) -> dict[str, set[str]]:
    """Extract public `ImportFrom` re-exports per package `__init__.py` / public module.

    T14 `public_api.py` inspects defs/classes/constants and static `__all__`, but skips
    `ast.ImportFrom` statements when `__all__` is absent. This helper supplements it by
    capturing public re-exports in `__init__.py` (and explicit/all-listed re-exports in
    public modules), excluding `_`-prefixed names unless listed in static `__all__`.
    """
    root = Path(workspace_root).resolve()
    reexports: dict[str, set[str]] = {}

    for raw_path in paths:
        posix_path = raw_path.strip().replace("\\", "/").lstrip("./")
        if not posix_path.lower().endswith((".py", ".pyi")):
            continue
        if not _is_public_module_path(posix_path):
            continue

        text = _read_python_text(root / posix_path)
        if text is None:
            continue
        try:
            tree = ast.parse(text, filename=posix_path)
        except (SyntaxError, ValueError, RecursionError):
            continue

        all_exports, dynamic_all, _ = _inspect_dunder_all(tree, posix_path)
        if dynamic_all:
            continue

        is_init = posix_path.lower().endswith(("__init__.py", "__init__.pyi"))
        all_set = set(all_exports) if all_exports is not None else None
        exported_names: set[str] = set()

        for stmt in _iter_runtime_module_stmts(tree.body):
            if not isinstance(stmt, ast.ImportFrom):
                continue
            if stmt.module == "__future__":
                continue
            for alias in stmt.names:
                if alias.name == "*":
                    continue
                exported_name = alias.asname or alias.name
                if all_set is not None:
                    if exported_name in all_set:
                        exported_names.add(exported_name)
                elif is_init:
                    if not exported_name.startswith("_"):
                        exported_names.add(exported_name)
                elif alias.asname == alias.name and not exported_name.startswith("_"):
                    # PEP 484 explicit re-export (`from .sub import sym as sym`)
                    exported_names.add(exported_name)

        if exported_names:
            reexports[posix_path] = exported_names

    return reexports


def _to_summary(item: APIChangeItem) -> APIChangeSummary:
    return APIChangeSummary(
        change_type=item.change_type,
        classification=item.classification,
        symbol=item.symbol,
        symbol_kind=item.symbol_kind,
        file_path=item.file_path,
        before_signature=item.before_signature,
        after_signature=item.after_signature,
        reason=item.reason,
    )


def extract_package_reexports(workspace_root: Path, paths: list[str]) -> dict[str, list[str]]:
    """Extract sorted public re-export symbol names keyed by POSIX path."""
    raw = _extract_package_reexports(workspace_root, paths)
    return {path: sorted(syms) for path, syms in raw.items()}


def evaluate_api_invariant(
    before: PublicAPISnapshot,
    after: PublicAPISnapshot,
    *,
    workspace_before: Path | None = None,
    workspace_after: Path | None = None,
    reexports_before: Mapping[str, Iterable[str]] | None = None,
    reexports_after: Mapping[str, Iterable[str]] | None = None,
    strict_no_new_public_symbols: bool = True,
) -> APICheckResult:
    """Evaluate public API invariance using T14 `public_api_diff` plus re-export checks."""
    api_diff = public_api_diff(before, after)

    breaking = [_to_summary(item) for item in api_diff.breaking_changes]
    non_breaking = [_to_summary(item) for item in api_diff.non_breaking_changes]
    unknown = [_to_summary(item) for item in api_diff.unknown_changes]
    reexport_warnings: list[str] = []

    resolved_before: dict[str, set[str]] | None = (
        {k: set(v) for k, v in reexports_before.items()}
        if reexports_before is not None
        else (
            _extract_package_reexports(workspace_before, sorted(before.modules.keys()))
            if workspace_before is not None
            else None
        )
    )
    resolved_after: dict[str, set[str]] | None = (
        {k: set(v) for k, v in reexports_after.items()}
        if reexports_after is not None
        else (
            _extract_package_reexports(workspace_after, sorted(after.modules.keys()))
            if workspace_after is not None
            else None
        )
    )

    if resolved_before is not None and resolved_after is not None:
        existing_breaking = {(c.change_type, c.symbol, c.file_path) for c in breaking}
        existing_non_breaking = {(c.change_type, c.symbol, c.file_path) for c in non_breaking}

        for path in sorted(resolved_before.keys()):
            before_syms = resolved_before[path]
            after_syms = resolved_after.get(path, set())
            for sym in sorted(before_syms - after_syms):
                key = ("export_removed", sym, path)
                if key not in existing_breaking:
                    breaking.append(
                        APIChangeSummary(
                            change_type="export_removed",
                            classification="breaking",
                            symbol=sym,
                            symbol_kind="export",
                            file_path=path,
                            reason=f"Public re-export '{sym}' was removed or renamed in '{path}'.",
                        )
                    )
                    existing_breaking.add(key)
                    reexport_warnings.append(
                        f"Package re-export '{sym}' removed from '{path}'."
                    )

        for path in sorted(resolved_after.keys()):
            after_syms = resolved_after[path]
            before_syms = resolved_before.get(path, set())
            for sym in sorted(after_syms - before_syms):
                key = ("export_added", sym, path)
                if key not in existing_non_breaking:
                    non_breaking.append(
                        APIChangeSummary(
                            change_type="export_added",
                            classification="non_breaking",
                            symbol=sym,
                            symbol_kind="export",
                            file_path=path,
                            reason=f"Public re-export '{sym}' was added to '{path}'.",
                        )
                    )
                    existing_non_breaking.add(key)

    has_unknown = bool(unknown)
    has_breaking = bool(breaking)

    if has_unknown:
        invariant_status = "unknown"
        requires_approval = False
    elif has_breaking:
        invariant_status = "changed"
        requires_approval = True
    elif strict_no_new_public_symbols and non_breaking:
        invariant_status = "changed"
        requires_approval = True
    else:
        invariant_status = "preserved"
        requires_approval = False

    summary = (
        f"API invariant status: {invariant_status} "
        f"({len(breaking)} breaking, {len(non_breaking)} non-breaking, {len(unknown)} unknown)."
    )

    return APICheckResult(
        invariant_status=invariant_status,
        requires_approval=requires_approval,
        has_breaking_changes=has_breaking,
        has_unknown_changes=has_unknown,
        breaking_changes=breaking,
        non_breaking_changes=non_breaking,
        unknown_changes=unknown,
        reexport_warnings=reexport_warnings,
        summary=summary,
    )
