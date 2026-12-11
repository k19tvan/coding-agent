"""Public API invariant checker for UC-10 Safe Refactor (T15).

Reuses T14's pure-AST `public_api_snapshot` and `public_api_diff` directly,
supplemented with transitive API surface discovery and static multi-hop
re-export / alias signature resolution across packages and public facades.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agent_system.analysis import (
    APIChangeItem,
    CallableSignature,
    ClassPublicAPI,
    ModuleAPISnapshot,
    PublicAPISnapshot,
    public_api_diff,
    public_api_snapshot,
)
from agent_system.analysis.public_api import (
    _extract_callable_signature,
    _extract_class_api,
    _inspect_dunder_all,
    _is_overload_decorated,
    _is_public_module_path,
)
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
_MAX_REEXPORT_DEPTH = 16
_MAX_DISCOVERY_ITERS = 64
_REEXPORT_UNKNOWN_PREFIX = "[uc10-reexport-unknown] "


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
    return ".".join(pkg_parts)


def _module_matches_targets(
    candidate: str | None,
    targets: set[str],
    target_prefixes: set[str] | None = None,
    *,
    allow_parent_package_match: bool = False,
) -> bool:
    if not candidate:
        return False
    candidates = [candidate]
    if candidate.startswith("src.") and len(candidate) > 4:
        candidates.append(candidate[4:])
    for cand in candidates:
        if cand in targets:
            return True
        if target_prefixes:
            for prefix in target_prefixes:
                if cand == prefix or cand.startswith(prefix + "."):
                    return True
        if allow_parent_package_match:
            for target in targets:
                if target.startswith(cand + "."):
                    return True
    return False


def _imports_from_targets(
    source: str,
    importer_posix: str,
    targets: set[str],
    target_prefixes: set[str] | None = None,
    *,
    tree: ast.Module | None = None,
) -> bool:
    """Return True if `source` contains an import referencing any module in `targets`."""
    if tree is None:
        try:
            tree = ast.parse(source, filename=importer_posix)
        except (SyntaxError, ValueError, RecursionError):
            return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _module_matches_targets(
                    alias.name,
                    targets,
                    target_prefixes,
                    allow_parent_package_match=True,
                ):
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue
            has_star = any(alias.name == "*" for alias in node.names)
            if node.level == 0:
                if _module_matches_targets(
                    node.module,
                    targets,
                    target_prefixes,
                    allow_parent_package_match=has_star,
                ):
                    return True
                if node.module:
                    for alias in node.names:
                        if alias.name != "*" and _module_matches_targets(
                            f"{node.module}.{alias.name}",
                            targets,
                            target_prefixes,
                            allow_parent_package_match=True,
                        ):
                            return True
            else:
                resolved = _resolve_relative_module(importer_posix, node.level, node.module)
                if _module_matches_targets(
                    resolved,
                    targets,
                    target_prefixes,
                    allow_parent_package_match=has_star,
                ):
                    return True
                for alias in node.names:
                    if alias.name != "*":
                        sub = f"{resolved}.{alias.name}" if resolved else alias.name
                        if _module_matches_targets(
                            sub,
                            targets,
                            target_prefixes,
                            allow_parent_package_match=True,
                        ):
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
    *, diagnostics: list[str] | None = None,
) -> list[str]:
    """Discover non-test `.py`/`.pyi` paths forming the relevant public API surface."""
    all_files = _collect_non_test_python_files(workspace_root)
    if not scope_paths:
        return all_files

    root = Path(workspace_root).resolve()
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
            if (root / s).is_file():
                selected.add(s)
                if s not in scoped_files:
                    scoped_files.append(s)

    target_modules = _derive_candidate_module_names(scoped_files)
    target_prefixes: set[str] = set()
    for s in normalized_scopes:
        if not s.lower().endswith((".py", ".pyi")):
            mod = s.replace("/", ".").strip(".")
            if mod:
                target_modules.add(mod)
                target_prefixes.add(mod)
                if mod.startswith("src.") and len(mod) > 4:
                    target_modules.add(mod[4:])
                    target_prefixes.add(mod[4:])

    if target_modules or target_prefixes:
        propagated: set[str] = set(scoped_files)
        parsed_cache: dict[str, tuple[str, ast.Module | None]] = {}
        max_iters = max(1, min(len(all_files) + 1, _MAX_DISCOVERY_ITERS))
        for _ in range(max_iters):
            newly_reached: list[str] = []
            for rel in all_files:
                if rel in propagated:
                    continue
                if rel not in parsed_cache:
                    text = _read_python_text(root / rel)
                    if text is None:
                        parsed_cache[rel] = ("", None)
                    else:
                        try:
                            tree = ast.parse(text, filename=rel)
                        except (SyntaxError, ValueError, RecursionError):
                            tree = None
                        parsed_cache[rel] = (text, tree)
                text, tree = parsed_cache[rel]
                if tree is not None and _imports_from_targets(
                    text,
                    rel,
                    target_modules,
                    target_prefixes,
                    tree=tree,
                ):
                    selected.add(rel)
                    newly_reached.append(rel)
            if not newly_reached:
                break
            propagated.update(newly_reached)
            target_modules.update(_derive_candidate_module_names(newly_reached))
        else:
            if newly_reached and diagnostics is not None:
                diagnostics.append(f"API surface discovery reached {_MAX_DISCOVERY_ITERS} iterations with a nonempty frontier; analysis is incomplete.")

    return sorted(selected)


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
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            collected.append(stmt)
            continue
        if isinstance(stmt, ast.If):
            if not _is_type_checking_guard(stmt.test):
                collected.extend(_iter_runtime_module_stmts(stmt.body))
            collected.extend(_iter_runtime_module_stmts(stmt.orelse))
        elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
            collected.extend(_iter_runtime_module_stmts(stmt.body))
            collected.extend(_iter_runtime_module_stmts(stmt.orelse))
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            collected.extend(_iter_runtime_module_stmts(stmt.body))
        elif isinstance(stmt, ast.Try):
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
        elif isinstance(stmt, ast.Match):
            for case in stmt.cases:
                collected.extend(_iter_runtime_module_stmts(case.body))
        else:
            collected.append(stmt)
    return collected


@dataclass(frozen=True)
class _FunctionBinding:
    sig: CallableSignature


@dataclass(frozen=True)
class _ClassBinding:
    cls_api: ClassPublicAPI


@dataclass(frozen=True)
class _ConstantBinding:
    pass


@dataclass(frozen=True)
class _ImportFromBinding:
    level: int
    module: str | None
    orig_name: str
    has_asname: bool


@dataclass(frozen=True)
class _ImportModuleBinding:
    module: str


@dataclass(frozen=True)
class _NameAliasBinding:
    target_name: str
    captured_binding: _Binding | None


@dataclass(frozen=True)
class _AttrAliasBinding:
    base_name: str
    attr_name: str
    captured_binding: _Binding | None


_Binding = (
    _FunctionBinding
    | _ClassBinding
    | _ConstantBinding
    | _ImportFromBinding
    | _ImportModuleBinding
    | _NameAliasBinding
    | _AttrAliasBinding
)


@dataclass
class _ParsedModuleInfo:
    status: Literal["ok", "missing", "unreadable", "syntax_error"]
    tree: ast.Module | None = None
    error: str | None = None


@dataclass
class _ModuleIndex:
    posix_path: str
    all_exports: list[str] | None
    dynamic_all: bool
    bindings: dict[str, _Binding]
    prior_bindings_on_import: dict[tuple[str, int], _Binding | None]
    star_imports: list[tuple[int, str | None]]
    exported_candidates: list[str]


@dataclass
class _ResolutionResult:
    kind: Literal["function", "class", "constant", "submodule", "external", "unknown"]
    func_sig: CallableSignature | None = None
    class_api: ClassPublicAPI | None = None
    reason: str = ""


def _is_private_import_module(module: str | None) -> bool:
    if not module:
        return False
    return any(seg.startswith("_") for seg in module.split(".") if seg)


def _rebind_callable_signature(sig: CallableSignature, exported_name: str) -> CallableSignature:
    return sig.model_copy(update={"name": exported_name, "qualname": exported_name})


def _rebind_class_api(cls_api: ClassPublicAPI, exported_name: str) -> ClassPublicAPI:
    new_init = (
        cls_api.init_signature.model_copy(update={"qualname": f"{exported_name}.__init__"})
        if cls_api.init_signature is not None
        else None
    )
    new_methods = {
        m_name: m_sig.model_copy(update={"qualname": f"{exported_name}.{m_name}"})
        for m_name, m_sig in cls_api.methods.items()
    }
    return cls_api.model_copy(
        update={
            "name": exported_name,
            "qualname": exported_name,
            "init_signature": new_init,
            "methods": new_methods,
        }
    )


class _WorkspaceReexportResolver:
    """Pure-AST multi-hop re-export and alias resolver scoped strictly to workspace_root."""

    def __init__(self, workspace_root: Path) -> None:
        self.root = Path(workspace_root).resolve()
        self.policy = SecurityPolicy(self.root)
        self._module_cache: dict[str, _ParsedModuleInfo] = {}
        self._index_cache: dict[str, _ModuleIndex] = {}
        self._top_pkg_prefix_cache: dict[str, list[list[str]]] = {}

    def _is_safe_file(self, rel_posix: str) -> bool:
        if self.policy.check_path(rel_posix) is not None or denied_path_reason(rel_posix) is not None:
            return False
        full_path = self.root / rel_posix
        if self.policy.check_path(full_path) is not None:
            return False
        try:
            resolved = full_path.resolve()
            resolved.relative_to(self.root)
        except (ValueError, OSError):
            return False
        return resolved.is_file()

    def _is_safe_dir_with_python(self, rel_posix: str) -> bool:
        if not rel_posix:
            return False
        if self.policy.check_path(rel_posix) is not None or denied_path_reason(rel_posix) is not None:
            return False
        full_path = self.root / rel_posix
        if self.policy.check_path(full_path) is not None:
            return False
        try:
            resolved = full_path.resolve()
            resolved.relative_to(self.root)
        except (ValueError, OSError):
            return False
        if not resolved.is_dir():
            return False
        for init_name in ("__init__.py", "__init__.pyi"):
            if (resolved / init_name).is_file():
                return True
        try:
            for _, dirnames, filenames in os.walk(resolved, followlinks=False):
                dirnames[:] = [
                    d
                    for d in dirnames
                    if not _is_ignored_dir(d) and self.policy.check_path(Path(resolved) / d) is None
                ]
                if any(fn.lower().endswith((".py", ".pyi")) for fn in filenames):
                    return True
        except OSError:
            return False
        return False

    def _find_module_file(self, parts: list[str]) -> str | None:
        cleaned = [p for p in parts if p]
        if not cleaned:
            return None
        stem = "/".join(cleaned)
        candidates = (
            f"{stem}/__init__.py",
            f"{stem}/__init__.pyi",
            f"{stem}.py",
            f"{stem}.pyi",
        )
        for cand in candidates:
            if self._is_safe_file(cand):
                return cand
        return None

    def _find_top_pkg_prefixes(self, top_pkg: str) -> list[list[str]]:
        if top_pkg in self._top_pkg_prefix_cache:
            return self._top_pkg_prefix_cache[top_pkg]
        prefixes: list[list[str]] = []
        for prefix in ([], ["src"]):
            parts = [*prefix, top_pkg]
            stem = "/".join(parts)
            if (
                self._is_safe_file(f"{stem}.py")
                or self._is_safe_file(f"{stem}.pyi")
                or self._is_safe_dir_with_python(stem)
            ):
                prefixes.append(prefix)
        self._top_pkg_prefix_cache[top_pkg] = prefixes
        return prefixes

    def _load_module(self, posix_path: str) -> _ParsedModuleInfo:
        if posix_path in self._module_cache:
            return self._module_cache[posix_path]

        if (
            self.policy.check_path(posix_path) is not None
            or denied_path_reason(posix_path) is not None
        ):
            info = _ParsedModuleInfo(
                status="unreadable",
                error=f"Access to '{posix_path}' is denied by workspace security policy.",
            )
            self._module_cache[posix_path] = info
            return info

        full_path = self.root / posix_path
        try:
            resolved = full_path.resolve()
            resolved.relative_to(self.root)
        except (ValueError, OSError):
            info = _ParsedModuleInfo(
                status="unreadable",
                error=f"Module path '{posix_path}' escapes workspace root.",
            )
            self._module_cache[posix_path] = info
            return info

        if not resolved.exists() or not resolved.is_file():
            info = _ParsedModuleInfo(
                status="missing",
                error=f"Module '{posix_path}' does not exist.",
            )
            self._module_cache[posix_path] = info
            return info

        text = _read_python_text(resolved)
        if text is None:
            info = _ParsedModuleInfo(
                status="unreadable",
                error=f"Module '{posix_path}' could not be read or contains invalid encoding/binary data.",
            )
            self._module_cache[posix_path] = info
            return info

        try:
            tree = ast.parse(text, filename=posix_path)
        except (SyntaxError, ValueError, RecursionError) as exc:
            info = _ParsedModuleInfo(
                status="syntax_error",
                error=f"Module '{posix_path}' failed AST parse: {exc}.",
            )
            self._module_cache[posix_path] = info
            return info

        info = _ParsedModuleInfo(status="ok", tree=tree)
        self._module_cache[posix_path] = info
        return info

    def _build_index(self, posix_path: str, tree: ast.Module) -> _ModuleIndex:
        if posix_path in self._index_cache:
            return self._index_cache[posix_path]

        all_exports, dynamic_all, _ = _inspect_dunder_all(tree, posix_path)
        all_set = set(all_exports) if all_exports is not None and not dynamic_all else None
        is_init = posix_path.lower().endswith(("__init__.py", "__init__.pyi"))

        bindings: dict[str, _Binding] = {}
        prior_bindings_on_import: dict[tuple[str, int], _Binding | None] = {}
        fn_overloads: set[str] = set()
        star_imports: list[tuple[int, str | None]] = []
        exported_candidates: list[str] = []

        for stmt_idx, stmt in enumerate(_iter_runtime_module_stmts(tree.body)):
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_ov = _is_overload_decorated(stmt)
                if (
                    isinstance(bindings.get(stmt.name), _FunctionBinding)
                    and is_ov
                    and stmt.name not in fn_overloads
                ):
                    continue
                sig = _extract_callable_signature(stmt, stmt.name)
                bindings[stmt.name] = _FunctionBinding(sig=sig)
                if is_ov:
                    fn_overloads.add(stmt.name)
                else:
                    fn_overloads.discard(stmt.name)
            elif isinstance(stmt, ast.ClassDef):
                fn_overloads.discard(stmt.name)
                bindings[stmt.name] = _ClassBinding(cls_api=_extract_class_api(stmt))
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.module == "__future__":
                    continue
                for alias in stmt.names:
                    if alias.name == "*":
                        star_imports.append((stmt.level, stmt.module))
                        continue
                    bound_name = alias.asname or alias.name
                    fn_overloads.discard(bound_name)
                    if stmt.level >= 1 and stmt.module is None:
                        prior_bindings_on_import[(bound_name, stmt_idx)] = bindings.get(bound_name)
                    bindings[bound_name] = _ImportFromBinding(
                        level=stmt.level,
                        module=stmt.module,
                        orig_name=alias.name,
                        has_asname=alias.asname is not None,
                    )
                    if all_set is None and not bound_name.startswith("_"):
                        if is_init:
                            exported_candidates.append(bound_name)
                        elif alias.asname is not None or (
                            stmt.level >= 1 and _is_private_import_module(stmt.module)
                        ) or (
                            stmt.level == 0 and _is_private_import_module(stmt.module)
                        ):
                            exported_candidates.append(bound_name)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    bound_name = alias.asname or alias.name.split(".", 1)[0]
                    fn_overloads.discard(bound_name)
                    bindings[bound_name] = _ImportModuleBinding(module=alias.name)
            elif isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if not isinstance(target, ast.Name) or target.id == "__all__":
                        continue
                    fn_overloads.discard(target.id)
                    if isinstance(stmt.value, ast.Name):
                        rhs = stmt.value.id
                        bindings[target.id] = _NameAliasBinding(
                            target_name=rhs,
                            captured_binding=bindings.get(rhs),
                        )
                        if all_set is None and not target.id.startswith("_"):
                            exported_candidates.append(target.id)
                    elif (
                        isinstance(stmt.value, ast.Attribute)
                        and isinstance(stmt.value.value, ast.Name)
                    ):
                        base_id = stmt.value.value.id
                        bindings[target.id] = _AttrAliasBinding(
                            base_name=base_id,
                            attr_name=stmt.value.attr,
                            captured_binding=bindings.get(base_id),
                        )
                        if all_set is None and not target.id.startswith("_"):
                            exported_candidates.append(target.id)
                    else:
                        bindings[target.id] = _ConstantBinding()
            elif isinstance(stmt, ast.AnnAssign):
                if isinstance(stmt.target, ast.Name) and stmt.target.id != "__all__" and stmt.value is not None:
                    t_name = stmt.target.id
                    fn_overloads.discard(t_name)
                    if isinstance(stmt.value, ast.Name):
                        rhs = stmt.value.id
                        bindings[t_name] = _NameAliasBinding(
                            target_name=rhs,
                            captured_binding=bindings.get(rhs),
                        )
                        if all_set is None and not t_name.startswith("_"):
                            exported_candidates.append(t_name)
                    elif (
                        isinstance(stmt.value, ast.Attribute)
                        and isinstance(stmt.value.value, ast.Name)
                    ):
                        base_id = stmt.value.value.id
                        bindings[t_name] = _AttrAliasBinding(
                            base_name=base_id,
                            attr_name=stmt.value.attr,
                            captured_binding=bindings.get(base_id),
                        )
                        if all_set is None and not t_name.startswith("_"):
                            exported_candidates.append(t_name)
                    else:
                        bindings[t_name] = _ConstantBinding()

        index = _ModuleIndex(
            posix_path=posix_path,
            all_exports=all_exports,
            dynamic_all=dynamic_all,
            bindings=bindings,
            prior_bindings_on_import=prior_bindings_on_import,
            star_imports=star_imports,
            exported_candidates=list(dict.fromkeys(exported_candidates)),
        )
        self._index_cache[posix_path] = index
        return index

    def _resolve_import_target(
        self,
        importer_posix: str,
        level: int,
        module: str | None,
    ) -> tuple[str, str | None, str | None]:
        """Resolve an ImportFrom target to `(status, posix_or_dir, error_reason)`."""
        if level >= 1:
            importer_parts = [p for p in importer_posix.split("/") if p]
            pkg_parts = importer_parts[:-1]
            ascend = level - 1
            if ascend > len(pkg_parts):
                return (
                    "invalid_relative",
                    None,
                    f"Relative import (level={level}) escapes repository root in '{importer_posix}'.",
                )
            base_parts = pkg_parts[: len(pkg_parts) - ascend]
            target_parts = base_parts + (module.split(".") if module else [])
            if not target_parts:
                return (
                    "invalid_relative",
                    None,
                    f"Relative import in '{importer_posix}' has empty target package.",
                )
            found = self._find_module_file(target_parts)
            if found is not None:
                return ("found", found, None)
            stem = "/".join(target_parts)
            if self._is_safe_dir_with_python(stem):
                return ("namespace_pkg", stem, None)
            return (
                "missing_in_repo",
                stem,
                f"Relative import target '{'.' * level}{module or ''}' in '{importer_posix}' could not be found.",
            )

        # level == 0 (absolute)
        if not module or module == "__future__":
            return ("external", None, None)
        mod_parts = [p for p in module.split(".") if p]
        if not mod_parts:
            return ("external", None, None)
        prefixes = self._find_top_pkg_prefixes(mod_parts[0])
        if not prefixes:
            return ("external", None, None)

        for prefix in prefixes:
            candidate_parts = [*prefix, *mod_parts]
            found = self._find_module_file(candidate_parts)
            if found is not None:
                return ("found", found, None)
            stem = "/".join(candidate_parts)
            if self._is_safe_dir_with_python(stem):
                return ("namespace_pkg", stem, None)

        return (
            "missing_in_repo",
            module,
            f"In-repo import target '{module}' in '{importer_posix}' could not be found.",
        )

    def _validate_submodule_export(self, pkg_dir_parts: list[str], sub_name: str) -> _ResolutionResult:
        target_parts = [*pkg_dir_parts, sub_name]
        found = self._find_module_file(target_parts)
        if found is not None:
            info = self._load_module(found)
            if info.status != "ok":
                return _ResolutionResult(
                    kind="unknown",
                    reason=info.error or f"Submodule '{found}' could not be parsed.",
                )
            return _ResolutionResult(kind="submodule")
        stem = "/".join(target_parts)
        if self._is_safe_dir_with_python(stem):
            return _ResolutionResult(kind="submodule")
        return _ResolutionResult(
            kind="unknown",
            reason=f"Submodule or symbol '{sub_name}' could not be found under '{'/'.join(pkg_dir_parts)}'.",
        )

    def _resolve_binding(
        self,
        mod_path: str,
        binding: _Binding,
        visited: frozenset[tuple[str, str]],
        depth: int,
    ) -> _ResolutionResult:
        if isinstance(binding, _FunctionBinding):
            return _ResolutionResult(kind="function", func_sig=binding.sig)
        if isinstance(binding, _ClassBinding):
            return _ResolutionResult(kind="class", class_api=binding.cls_api)
        if isinstance(binding, _ConstantBinding):
            return _ResolutionResult(kind="constant")
        if isinstance(binding, _NameAliasBinding):
            if binding.captured_binding is not None:
                if depth + 1 > _MAX_REEXPORT_DEPTH:
                    return _ResolutionResult(
                        kind="unknown",
                        reason=f"Re-export resolution exceeded max depth ({_MAX_REEXPORT_DEPTH}) at '{mod_path}'.",
                    )
                return self._resolve_binding(mod_path, binding.captured_binding, visited, depth + 1)
            return self.resolve_symbol(mod_path, binding.target_name, visited, depth + 1)
        if isinstance(binding, _ImportModuleBinding):
            mod_parts = [p for p in binding.module.split(".") if p]
            if not mod_parts:
                return _ResolutionResult(kind="external")
            prefixes = self._find_top_pkg_prefixes(mod_parts[0])
            if not prefixes:
                return _ResolutionResult(kind="external")
            for prefix in prefixes:
                found = self._find_module_file([*prefix, *mod_parts])
                if found is not None:
                    info = self._load_module(found)
                    if info.status != "ok":
                        return _ResolutionResult(
                            kind="unknown",
                            reason=info.error or f"Imported module '{found}' could not be parsed.",
                        )
                    return _ResolutionResult(kind="submodule")
                stem = "/".join([*prefix, *mod_parts])
                if self._is_safe_dir_with_python(stem):
                    return _ResolutionResult(kind="submodule")
            return _ResolutionResult(
                kind="unknown",
                reason=f"In-repo imported module '{binding.module}' in '{mod_path}' could not be found.",
            )
        if isinstance(binding, _AttrAliasBinding):
            base_binding = binding.captured_binding
            if isinstance(base_binding, _ImportModuleBinding):
                mod_parts = [p for p in base_binding.module.split(".") if p]
                if not mod_parts:
                    return _ResolutionResult(kind="external")
                prefixes = self._find_top_pkg_prefixes(mod_parts[0])
                if not prefixes:
                    return _ResolutionResult(kind="external")
                for prefix in prefixes:
                    found = self._find_module_file([*prefix, *mod_parts])
                    if found is not None:
                        return self.resolve_symbol(found, binding.attr_name, visited, depth + 1)
            return _ResolutionResult(kind="constant")

        # _ImportFromBinding
        assert isinstance(binding, _ImportFromBinding)
        status, target, err = self._resolve_import_target(mod_path, binding.level, binding.module)
        if status == "external":
            return _ResolutionResult(kind="external")
        if status in {"invalid_relative", "missing_in_repo"} or target is None:
            return _ResolutionResult(kind="unknown", reason=err or f"Unresolved import in '{mod_path}'.")
        if status == "namespace_pkg":
            return self._validate_submodule_export(target.split("/"), binding.orig_name)

        # status == "found"
        target_posix = target
        if target_posix == mod_path and binding.level >= 1 and binding.module is None:
            # `from . import submod` inside `__init__.py` -> check submodule in package dir
            pkg_dir_parts = [p for p in mod_path.split("/") if p][:-1]
            return self._validate_submodule_export(pkg_dir_parts, binding.orig_name)

        res = self.resolve_symbol(target_posix, binding.orig_name, visited, depth + 1)
        if res.kind == "unknown" and target_posix.endswith(("__init__.py", "__init__.pyi")):
            pkg_dir_parts = [p for p in target_posix.split("/") if p][:-1]
            sub_res = self._validate_submodule_export(pkg_dir_parts, binding.orig_name)
            if sub_res.kind == "submodule" or (
                sub_res.kind == "unknown" and "could not be parsed" in sub_res.reason
            ):
                return sub_res
        return res

    def resolve_symbol(
        self,
        mod_path: str,
        orig_name: str,
        visited: frozenset[tuple[str, str]] | None = None,
        depth: int = 0,
    ) -> _ResolutionResult:
        if depth > _MAX_REEXPORT_DEPTH:
            return _ResolutionResult(
                kind="unknown",
                reason=f"Re-export resolution exceeded max depth ({_MAX_REEXPORT_DEPTH}) at '{mod_path}:{orig_name}'.",
            )
        cur_visited = visited or frozenset()
        state_key = (mod_path, orig_name)
        if state_key in cur_visited:
            return _ResolutionResult(
                kind="unknown",
                reason=f"Circular re-export detected at '{mod_path}:{orig_name}'.",
            )
        next_visited = cur_visited | {state_key}

        info = self._load_module(mod_path)
        if info.status != "ok" or info.tree is None:
            return _ResolutionResult(
                kind="unknown",
                reason=info.error or f"Target module '{mod_path}' could not be parsed.",
            )

        index = self._build_index(mod_path, info.tree)
        if orig_name in index.bindings:
            return self._resolve_binding(mod_path, index.bindings[orig_name], next_visited, depth)

        # Fallback 1: submodule inside package if `mod_path` is `__init__.py`
        if mod_path.endswith(("__init__.py", "__init__.pyi")):
            pkg_dir_parts = [p for p in mod_path.split("/") if p][:-1]
            sub_res = self._validate_submodule_export(pkg_dir_parts, orig_name)
            if sub_res.kind == "submodule" or (
                sub_res.kind == "unknown" and "could not be parsed" in sub_res.reason
            ):
                return sub_res

        # Fallback 2: star imports in reverse source order
        saw_external_star = False
        for level, module in reversed(index.star_imports):
            status, target, err = self._resolve_import_target(mod_path, level, module)
            if status == "external":
                saw_external_star = True
                continue
            if status != "found" or target is None:
                return _ResolutionResult(
                    kind="unknown",
                    reason=err or f"Wildcard import target in '{mod_path}' could not be resolved.",
                )
            star_info = self._load_module(target)
            if star_info.status != "ok" or star_info.tree is None:
                return _ResolutionResult(
                    kind="unknown",
                    reason=star_info.error or f"Wildcard import target '{target}' could not be parsed.",
                )
            star_index = self._build_index(target, star_info.tree)
            if star_index.dynamic_all or star_index.all_exports is None:
                return _ResolutionResult(
                    kind="unknown",
                    reason=f"Wildcard import from '{target}' in '{mod_path}' has no static __all__.",
                )
            if orig_name in star_index.all_exports:
                return self.resolve_symbol(target, orig_name, next_visited, depth + 1)

        if saw_external_star:
            return _ResolutionResult(kind="external")

        return _ResolutionResult(
            kind="unknown",
            reason=f"Symbol '{orig_name}' is not statically defined in '{mod_path}'.",
        )

    def _add_unknown_warning(
        self,
        mod: ModuleAPISnapshot,
        snapshot: PublicAPISnapshot,
        exported_name: str,
        reason: str,
    ) -> None:
        clean_reason = " ".join(reason.splitlines()).strip()
        msg = f"{_REEXPORT_UNKNOWN_PREFIX}{exported_name}|{clean_reason}"
        if msg not in mod.warnings:
            mod.warnings.append(msg)
        if msg not in snapshot.warnings:
            snapshot.warnings.append(msg)

    def _apply_resolved_export(
        self,
        mod: ModuleAPISnapshot,
        snapshot: PublicAPISnapshot,
        exported_name: str,
        res: _ResolutionResult,
    ) -> None:
        if res.kind == "function" and res.func_sig is not None:
            mod.functions[exported_name] = _rebind_callable_signature(res.func_sig, exported_name)
            mod.classes.pop(exported_name, None)
            if exported_name in mod.constants:
                mod.constants = [c for c in mod.constants if c != exported_name]
        elif res.kind == "class" and res.class_api is not None:
            mod.classes[exported_name] = _rebind_class_api(res.class_api, exported_name)
            mod.functions.pop(exported_name, None)
            if exported_name in mod.constants:
                mod.constants = [c for c in mod.constants if c != exported_name]
        elif res.kind == "constant":
            if (
                exported_name not in mod.functions
                and exported_name not in mod.classes
                and exported_name not in mod.constants
            ):
                mod.constants.append(exported_name)
        elif res.kind in {"submodule", "external"}:
            return
        elif res.kind == "unknown":
            self._add_unknown_warning(mod, snapshot, exported_name, res.reason)

    def resolve_snapshot(self, snapshot: PublicAPISnapshot) -> PublicAPISnapshot:
        for posix_path in sorted(snapshot.modules.keys()):
            mod = snapshot.modules[posix_path]
            if mod.status != "parsed" or mod.dynamic_all or not _is_public_module_path(posix_path):
                continue

            info = self._load_module(posix_path)
            if info.status != "ok" or info.tree is None:
                continue
            index = self._build_index(posix_path, info.tree)

            if mod.all_exports is not None:
                # Static __all__: ONLY export symbols listed in __all__.
                # First, verify no in-repo wildcard import has syntax error if needed,
                # and resolve every symbol in all_exports.
                for sym in mod.all_exports:
                    binding = index.bindings.get(sym)
                    if binding is not None:
                        if isinstance(binding, (_FunctionBinding, _ClassBinding)):
                            # T14 already extracted direct local defs/classes accurately.
                            continue
                        if isinstance(binding, _ConstantBinding):
                            continue
                        res = self._resolve_binding(
                            posix_path,
                            binding,
                            frozenset({(posix_path, sym)}),
                            depth=0,
                        )
                        self._apply_resolved_export(mod, snapshot, sym, res)
                    else:
                        # Could come from wildcard import in `index.star_imports`
                        if index.star_imports:
                            res = self.resolve_symbol(posix_path, sym, visited=frozenset(), depth=0)
                            self._apply_resolved_export(mod, snapshot, sym, res)
                continue

            # __all__ is absent: resolve eligible re-exports and local aliases.
            for sym in index.exported_candidates:
                binding = index.bindings.get(sym)
                if binding is None:
                    continue
                if isinstance(binding, _NameAliasBinding):
                    # Only resolve assignment alias `pub = _priv` when RHS points to a known
                    # imported or local definition (not an unknown/builtin constant expression).
                    rhs_binding = binding.captured_binding or index.bindings.get(binding.target_name)
                    if rhs_binding is None:
                        continue
                    res = self._resolve_binding(
                        posix_path,
                        binding,
                        frozenset({(posix_path, sym)}),
                        depth=0,
                    )
                    self._apply_resolved_export(mod, snapshot, sym, res)
                elif isinstance(binding, _AttrAliasBinding):
                    rhs_binding = binding.captured_binding or index.bindings.get(binding.base_name)
                    if not isinstance(rhs_binding, _ImportModuleBinding):
                        continue
                    res = self._resolve_binding(
                        posix_path,
                        binding,
                        frozenset({(posix_path, sym)}),
                        depth=0,
                    )
                    self._apply_resolved_export(mod, snapshot, sym, res)
                elif isinstance(binding, _ImportFromBinding):
                    res = self._resolve_binding(
                        posix_path,
                        binding,
                        frozenset({(posix_path, sym)}),
                        depth=0,
                    )
                    self._apply_resolved_export(mod, snapshot, sym, res)

            # Star imports when __all__ is absent
            for level, module in index.star_imports:
                status, target, err = self._resolve_import_target(posix_path, level, module)
                if status == "external":
                    continue
                if status != "found" or target is None:
                    self._add_unknown_warning(
                        mod,
                        snapshot,
                        "*",
                        err or f"Wildcard import in '{posix_path}' could not be resolved.",
                    )
                    continue
                star_info = self._load_module(target)
                if star_info.status != "ok" or star_info.tree is None:
                    self._add_unknown_warning(
                        mod,
                        snapshot,
                        "*",
                        star_info.error or f"Wildcard import target '{target}' could not be parsed.",
                    )
                    continue
                star_index = self._build_index(target, star_info.tree)
                if star_index.dynamic_all or star_index.all_exports is None:
                    self._add_unknown_warning(
                        mod,
                        snapshot,
                        "*",
                        f"Wildcard import from '{target}' in '{posix_path}' has no static __all__.",
                    )
                    continue
                for star_sym in star_index.all_exports:
                    # Explicit bindings in `posix_path` take precedence if bound later,
                    # otherwise resolve from star target.
                    if star_sym in index.bindings:
                        continue
                    res = self.resolve_symbol(target, star_sym, visited=frozenset(), depth=0)
                    self._apply_resolved_export(mod, snapshot, star_sym, res)

        return snapshot


def snapshot_workspace_api(
    workspace_root: Path,
    paths: list[str] | None = None,
    *, scope_paths: list[str] | None = None,
) -> PublicAPISnapshot:
    """Build a `PublicAPISnapshot` for `workspace_root` using T14 plus static re-export resolution."""
    paths_to_scan = discover_api_surface_paths(workspace_root) if paths is None else list(paths)
    snapshot = public_api_snapshot(paths_to_scan, root=workspace_root)
    snapshot = _WorkspaceReexportResolver(workspace_root).resolve_snapshot(snapshot)
    notes: list[str] = []
    discover_api_surface_paths(workspace_root, scope_paths, diagnostics=notes)
    for rel in _collect_non_test_python_files(workspace_root):
        if _read_python_text(Path(workspace_root) / rel) is None:
            notes.append(f"API source {rel!r} was unreadable or exceeded {_MAX_SOURCE_BYTES} bytes; analysis is incomplete.")
    for mod in snapshot.modules.values():
        notes.extend(w for w in mod.warnings if "exceeded max depth" in w)
    snapshot.warnings.extend("UC10_ANALYSIS_TRUNCATED: " + note for note in dict.fromkeys(notes))
    return snapshot


def _extract_package_reexports(
    workspace_root: Path,
    paths: list[str],
) -> dict[str, set[str]]:
    """Extract public `ImportFrom` re-exports per package `__init__.py` / public module.

    T14 `public_api.py` inspects defs/classes/constants and static `__all__`, but skips
    `ast.ImportFrom` statements when `__all__` is absent. This helper supplements it by
    capturing public re-exports in `__init__.py` (and explicit/all-listed/private-module
    re-exports in public modules), excluding `_`-prefixed names unless listed in static `__all__`.
    """
    resolver = _WorkspaceReexportResolver(workspace_root)
    reexports: dict[str, set[str]] = {}

    for raw_path in paths:
        posix_path = raw_path.strip().replace("\\", "/").lstrip("./")
        if not posix_path.lower().endswith((".py", ".pyi")):
            continue
        if not _is_public_module_path(posix_path):
            continue

        info = resolver._load_module(posix_path)
        if info.status != "ok" or info.tree is None:
            continue

        all_exports, dynamic_all, _ = _inspect_dunder_all(info.tree, posix_path)
        if dynamic_all:
            continue

        is_init = posix_path.lower().endswith(("__init__.py", "__init__.pyi"))
        all_set = set(all_exports) if all_exports is not None else None
        exported_names: set[str] = set()

        for stmt in _iter_runtime_module_stmts(info.tree.body):
            if not isinstance(stmt, ast.ImportFrom):
                continue
            if stmt.module == "__future__":
                continue
            if stmt.level == 0 and stmt.module:
                top_pkg = stmt.module.split(".", 1)[0]
                if not resolver._find_top_pkg_prefixes(top_pkg):
                    # External third-party/stdlib import
                    continue
            for alias in stmt.names:
                if alias.name == "*":
                    status, target, _ = resolver._resolve_import_target(
                        posix_path, stmt.level, stmt.module
                    )
                    if status == "found" and target is not None:
                        star_info = resolver._load_module(target)
                        if star_info.status == "ok" and star_info.tree is not None:
                            star_all, star_dyn, _ = _inspect_dunder_all(star_info.tree, target)
                            if not star_dyn and star_all is not None:
                                for star_sym in star_all:
                                    if all_set is not None:
                                        if star_sym in all_set:
                                            exported_names.add(star_sym)
                                    elif not star_sym.startswith("_"):
                                        exported_names.add(star_sym)
                    continue

                exported_name = alias.asname or alias.name
                if all_set is not None:
                    if exported_name in all_set:
                        exported_names.add(exported_name)
                elif is_init:
                    if not exported_name.startswith("_"):
                        exported_names.add(exported_name)
                elif not exported_name.startswith("_") and (
                    alias.asname is not None or _is_private_import_module(stmt.module)
                ):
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


def _module_has_public_symbol(mod: ModuleAPISnapshot | None, symbol: str) -> bool:
    if mod is None or mod.status != "parsed":
        return False
    return symbol in mod.functions or symbol in mod.classes or symbol in mod.constants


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

    existing_unknown = {(c.change_type, c.symbol, c.file_path) for c in unknown}
    for source_label, snap in (("before", before), ("after", after)):
        for path in sorted(snap.modules.keys()):
            mod = snap.modules[path]
            for warning in mod.warnings:
                if not warning.startswith(_REEXPORT_UNKNOWN_PREFIX):
                    continue
                payload = warning[len(_REEXPORT_UNKNOWN_PREFIX) :]
                if "|" in payload:
                    sym_part, reason_part = payload.split("|", 1)
                else:
                    sym_part, reason_part = mod.module_name, payload
                sym_name = sym_part.strip() or mod.module_name
                reason_text = (
                    reason_part.strip()
                    or f"Unresolved re-export '{sym_name}' in '{path}' ({source_label})."
                )
                key = ("indeterminate", sym_name, path)
                if key not in existing_unknown:
                    unknown.append(
                        APIChangeSummary(
                            change_type="indeterminate",
                            classification="unknown",
                            symbol=sym_name,
                            symbol_kind="export",
                            file_path=path,
                            reason=reason_text,
                        )
                    )
                    existing_unknown.add(key)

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
            after_mod = after.modules.get(path)
            for sym in sorted(before_syms - after_syms):
                if _module_has_public_symbol(after_mod, sym):
                    continue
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
            before_mod = before.modules.get(path)
            for sym in sorted(after_syms - before_syms):
                if _module_has_public_symbol(before_mod, sym):
                    continue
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

    truncation_notes = list(dict.fromkeys(
        warning.removeprefix("UC10_ANALYSIS_TRUNCATED: ")
        for snap in (before, after) for warning in snap.warnings
        if warning.startswith("UC10_ANALYSIS_TRUNCATED: ")
    ))
    truncation_notes.extend(c.reason for c in unknown if "exceeded max depth" in c.reason and c.reason not in truncation_notes)
    return APICheckResult(
        analysis_truncated=bool(truncation_notes), truncation_notes=truncation_notes,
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
