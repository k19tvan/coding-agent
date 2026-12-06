"""Pure-AST Python public API snapshot and compatibility diff engine (shared by T14 and T15).

Security guarantee:
- NEVER imports, evaluates, or executes target repository source code.
- Relies strictly on Python's standard `ast` module (`ast.parse`, `ast.unparse`, `ast.dump`).
"""

from __future__ import annotations

import ast
import hashlib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from agent_system.analysis.contracts import (
    APIChangeItem,
    APISymbolKind,
    CallableSignature,
    ClassPublicAPI,
    DecoratorKind,
    ModuleAPISnapshot,
    ParameterSpec,
    PublicAPIDiff,
    PublicAPISnapshot,
)
from agent_system.core.security.policy import SecurityPolicy

_MAX_SOURCE_BYTES = 1_000_000
_ALL_MUTATING_METHODS = frozenset({
    "append",
    "extend",
    "insert",
    "remove",
    "pop",
    "clear",
    "sort",
    "reverse",
})


def _normalize_posix_path(file_path: str | Path) -> str:
    raw = str(file_path).strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    raw = raw.lstrip("/")
    return raw or "<unknown>"


def _derive_module_name(posix_path: str) -> str:
    cleaned = posix_path
    for suffix in (".pyi", ".py"):
        if cleaned.lower().endswith(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    if cleaned.endswith("/__init__"):
        cleaned = cleaned[: -len("/__init__")]
    module_name = cleaned.replace("/", ".").strip(".")
    return module_name or "__init__"


def _is_public_module_path(posix_path: str) -> bool:
    """Return True if no package/module segment is private (allowing __init__.py)."""
    parts = [p for p in posix_path.split("/") if p]
    if not parts:
        return False
    for idx, part in enumerate(parts):
        stem = part
        if idx == len(parts) - 1:
            for suffix in (".pyi", ".py"):
                if stem.lower().endswith(suffix):
                    stem = stem[: -len(suffix)]
                    break
        if stem == "__init__":
            continue
        if stem.startswith("_"):
            return False
    return True


def _iter_module_scope_statements(
    stmts: list[ast.stmt], *, top_level: bool = True
) -> Iterable[tuple[ast.stmt, bool]]:
    """Yield `(stmt, is_direct_toplevel)` across module-level control blocks without entering defs/classes."""
    for stmt in stmts:
        yield stmt, top_level
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(stmt, ast.If):
            yield from _iter_module_scope_statements(stmt.body, top_level=False)
            yield from _iter_module_scope_statements(stmt.orelse, top_level=False)
        elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
            yield from _iter_module_scope_statements(stmt.body, top_level=False)
            yield from _iter_module_scope_statements(stmt.orelse, top_level=False)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            yield from _iter_module_scope_statements(stmt.body, top_level=False)
        elif isinstance(stmt, ast.Try):
            yield from _iter_module_scope_statements(stmt.body, top_level=False)
            for handler in stmt.handlers:
                yield from _iter_module_scope_statements(handler.body, top_level=False)
            yield from _iter_module_scope_statements(stmt.orelse, top_level=False)
            yield from _iter_module_scope_statements(stmt.finalbody, top_level=False)
        elif hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar):  # pragma: no cover
            yield from _iter_module_scope_statements(stmt.body, top_level=False)
            for handler in stmt.handlers:
                yield from _iter_module_scope_statements(handler.body, top_level=False)
            yield from _iter_module_scope_statements(stmt.orelse, top_level=False)
            yield from _iter_module_scope_statements(stmt.finalbody, top_level=False)
        elif isinstance(stmt, ast.Match):
            for case in stmt.cases:
                yield from _iter_module_scope_statements(case.body, top_level=False)


def _target_mentions_dunder_all(target: ast.AST) -> bool:
    for node in ast.walk(target):
        if isinstance(node, ast.Name) and node.id == "__all__":
            return True
    return False


def _extract_static_str_sequence(expr: ast.expr | None) -> list[str] | None:
    """Extract a static list/tuple of string literals; return None if dynamic."""
    if expr is None:
        return None
    if isinstance(expr, (ast.List, ast.Tuple)):
        items: list[str] = []
        for elt in expr.elts:
            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                items.append(elt.value)
            else:
                return None
        return items
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        left = _extract_static_str_sequence(expr.left)
        right = _extract_static_str_sequence(expr.right)
        if left is not None and right is not None:
            return left + right
    return None


def _inspect_dunder_all(
    tree: ast.Module, posix_path: str
) -> tuple[list[str] | None, bool, list[str]]:
    """Inspect module-level `__all__` and detect static vs dynamic definitions/mutations."""
    static_values: list[list[str]] = []
    dynamic = False

    for stmt, is_direct_top in _iter_module_scope_statements(tree.body, top_level=True):
        if isinstance(stmt, ast.Assign):
            if any(_target_mentions_dunder_all(t) for t in stmt.targets):
                if (
                    not is_direct_top
                    or len(stmt.targets) != 1
                    or not isinstance(stmt.targets[0], ast.Name)
                    or stmt.targets[0].id != "__all__"
                ):
                    dynamic = True
                else:
                    parsed = _extract_static_str_sequence(stmt.value)
                    if parsed is None:
                        dynamic = True
                    else:
                        static_values.append(parsed)
        elif isinstance(stmt, ast.AnnAssign):
            if _target_mentions_dunder_all(stmt.target):
                if (
                    not is_direct_top
                    or not isinstance(stmt.target, ast.Name)
                    or stmt.target.id != "__all__"
                    or stmt.value is None
                ):
                    dynamic = True
                else:
                    parsed = _extract_static_str_sequence(stmt.value)
                    if parsed is None:
                        dynamic = True
                    else:
                        static_values.append(parsed)
        elif isinstance(stmt, (ast.AugAssign, ast.Delete)):
            targets = [stmt.target] if isinstance(stmt, ast.AugAssign) else list(stmt.targets)
            if any(_target_mentions_dunder_all(t) for t in targets):
                dynamic = True

        # Detect in-place mutations like `__all__.extend(...)` or `__all__.append(...)`
        for subnode in ast.walk(stmt):
            if isinstance(subnode, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and subnode is not stmt:
                continue
            if (
                isinstance(subnode, ast.Call)
                and isinstance(subnode.func, ast.Attribute)
                and isinstance(subnode.func.value, ast.Name)
                and subnode.func.value.id == "__all__"
                and subnode.func.attr in _ALL_MUTATING_METHODS
            ):
                dynamic = True

    if len(static_values) > 1:
        dynamic = True

    if dynamic:
        return (
            None,
            True,
            [
                f"Module '{posix_path}' defines or mutates __all__ dynamically; "
                "public export surface cannot be statically determined with certainty."
            ],
        )
    if len(static_values) == 1:
        return list(dict.fromkeys(static_values[0])), False, []
    return None, False, []


def _decorator_raw_name(dec: ast.expr) -> str:
    if isinstance(dec, ast.Name):
        return dec.id
    if isinstance(dec, ast.Attribute):
        return dec.attr
    if isinstance(dec, ast.Call):
        return _decorator_raw_name(dec.func)
    return ""


def _classify_decorator(dec: ast.expr) -> DecoratorKind:
    name = _decorator_raw_name(dec)
    if name == "staticmethod":
        return "staticmethod"
    if name == "classmethod":
        return "classmethod"
    if name in {"property", "cached_property"}:
        return "property"
    if name == "abstractmethod":
        return "abstractmethod"
    return "other"


def _is_overload_decorated(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(_decorator_raw_name(d) == "overload" for d in node.decorator_list)


def _is_property_accessor_mutation(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(d, ast.Attribute) and d.attr in {"setter", "deleter"}
        for d in node.decorator_list
    )


def _unparse_safe(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:  # pragma: no cover
        return "<unparseable>"


def _compute_body_fingerprint(body: list[ast.stmt]) -> str:
    """Compute a line-independent AST hash of non-trivial function body statements."""
    stmts = list(body)
    if (
        stmts
        and isinstance(stmts[0], ast.Expr)
        and isinstance(stmts[0].value, ast.Constant)
        and isinstance(stmts[0].value.value, str)
    ):
        stmts = stmts[1:]

    if not stmts:
        return ""
    if len(stmts) == 1:
        only = stmts[0]
        if isinstance(only, ast.Pass):
            return ""
        if (
            isinstance(only, ast.Expr)
            and isinstance(only.value, ast.Constant)
            and only.value.value is Ellipsis
        ):
            return ""

    dumped = "\n".join(
        ast.dump(stmt, annotate_fields=True, include_attributes=False)
        for stmt in stmts
    )
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()[:16]


def _extract_callable_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    qualname: str,
) -> CallableSignature:
    args = node.args
    positional_nodes: list[tuple[ast.arg, str]] = [
        *((a, "posonly") for a in args.posonlyargs),
        *((a, "pos_or_kw") for a in args.args),
    ]
    num_pos = len(positional_nodes)
    num_defaults = len(args.defaults)
    first_default_idx = num_pos - num_defaults

    params: list[ParameterSpec] = []
    for idx, (arg_node, kind) in enumerate(positional_nodes):
        has_default = idx >= first_default_idx
        default_node = args.defaults[idx - first_default_idx] if has_default else None
        params.append(
            ParameterSpec(
                name=arg_node.arg,
                kind=kind,  # type: ignore[arg-type]
                required=not has_default,
                default_repr=_unparse_safe(default_node) if has_default else None,
                annotation=_unparse_safe(arg_node.annotation),
            )
        )

    if args.vararg is not None:
        params.append(
            ParameterSpec(
                name=args.vararg.arg,
                kind="vararg",
                required=False,
                default_repr=None,
                annotation=_unparse_safe(args.vararg.annotation),
            )
        )

    for kw_arg, kw_default in zip(args.kwonlyargs, args.kw_defaults):
        has_kw_default = kw_default is not None
        params.append(
            ParameterSpec(
                name=kw_arg.arg,
                kind="kwonly",
                required=not has_kw_default,
                default_repr=_unparse_safe(kw_default) if has_kw_default else None,
                annotation=_unparse_safe(kw_arg.annotation),
            )
        )

    if args.kwarg is not None:
        params.append(
            ParameterSpec(
                name=args.kwarg.arg,
                kind="kwarg",
                required=False,
                default_repr=None,
                annotation=_unparse_safe(args.kwarg.annotation),
            )
        )

    return CallableSignature(
        name=node.name,
        qualname=qualname,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        decorator_kinds=[_classify_decorator(d) for d in node.decorator_list],
        parameters=params,
        return_annotation=_unparse_safe(node.returns),
        lineno=max(1, getattr(node, "lineno", 1)),
        body_fingerprint=_compute_body_fingerprint(node.body),
    )


def _extract_class_api(node: ast.ClassDef) -> ClassPublicAPI:
    qualname = node.name
    bases = [_unparse_safe(b) or "<expr>" for b in node.bases]
    init_signature: CallableSignature | None = None
    methods: dict[str, CallableSignature] = {}
    method_overloads: set[str] = set()
    properties: list[str] = []

    for item in node.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_overload = _is_overload_decorated(item)
        if item.name == "__init__":
            if init_signature is None or not is_overload:
                init_signature = _extract_callable_signature(item, f"{qualname}.__init__")
            continue

        if _is_property_accessor_mutation(item):
            continue

        dec_kinds = [_classify_decorator(d) for d in item.decorator_list]
        if "property" in dec_kinds:
            if not item.name.startswith("_") and item.name not in properties:
                properties.append(item.name)
            continue

        if item.name == "__call__" or not item.name.startswith("_"):
            if item.name in methods and is_overload and item.name not in method_overloads:
                continue
            methods[item.name] = _extract_callable_signature(item, f"{qualname}.{item.name}")
            if is_overload:
                method_overloads.add(item.name)
            else:
                method_overloads.discard(item.name)

    return ClassPublicAPI(
        name=node.name,
        qualname=qualname,
        bases=bases,
        init_signature=init_signature,
        methods=methods,
        properties=properties,
        lineno=max(1, getattr(node, "lineno", 1)),
    )


def _is_public_toplevel(
    name: str, all_exports: list[str] | None, dynamic_all: bool
) -> bool:
    if all_exports is not None and not dynamic_all:
        return name in all_exports
    return not name.startswith("_")


def snapshot_python_source(source: str, *, file_path: str) -> ModuleAPISnapshot:
    """Parse a single Python module source into a normalized `ModuleAPISnapshot` using AST only."""
    norm_path = _normalize_posix_path(file_path)
    module_name = _derive_module_name(norm_path)

    if not norm_path.lower().endswith((".py", ".pyi")):
        return ModuleAPISnapshot(
            file_path=norm_path,
            module_name=module_name,
            status="unsupported_language",
            warnings=[f"Unsupported file type for Python AST public API analysis: '{norm_path}'."],
        )

    if not isinstance(source, str) or "\x00" in source:
        return ModuleAPISnapshot(
            file_path=norm_path,
            module_name=module_name,
            status="binary_or_unparseable",
            error="Source contains null bytes or binary content.",
        )

    try:
        tree = ast.parse(source, filename=norm_path)
    except SyntaxError as exc:
        return ModuleAPISnapshot(
            file_path=norm_path,
            module_name=module_name,
            status="syntax_error",
            error=f"SyntaxError at line {exc.lineno}: {exc.msg}",
        )
    except (ValueError, RecursionError, MemoryError) as exc:
        return ModuleAPISnapshot(
            file_path=norm_path,
            module_name=module_name,
            status="binary_or_unparseable",
            error=f"Unparseable Python source: {exc}",
        )

    all_exports, dynamic_all, warnings = _inspect_dunder_all(tree, norm_path)

    functions: dict[str, CallableSignature] = {}
    fn_overloads: set[str] = set()
    classes: dict[str, ClassPublicAPI] = {}
    candidate_constants: list[str] = []

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not _is_public_toplevel(stmt.name, all_exports, dynamic_all):
                continue
            is_ov = _is_overload_decorated(stmt)
            if stmt.name in functions and is_ov and stmt.name not in fn_overloads:
                continue
            functions[stmt.name] = _extract_callable_signature(stmt, stmt.name)
            if is_ov:
                fn_overloads.add(stmt.name)
            else:
                fn_overloads.discard(stmt.name)
        elif isinstance(stmt, ast.ClassDef):
            if not _is_public_toplevel(stmt.name, all_exports, dynamic_all):
                continue
            classes[stmt.name] = _extract_class_api(stmt)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id != "__all__":
                    if _is_public_toplevel(target.id, all_exports, dynamic_all):
                        candidate_constants.append(target.id)
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id != "__all__":
                if _is_public_toplevel(stmt.target.id, all_exports, dynamic_all):
                    candidate_constants.append(stmt.target.id)

    constants = [
        c
        for c in dict.fromkeys(candidate_constants)
        if c not in functions and c not in classes
    ]

    return ModuleAPISnapshot(
        file_path=norm_path,
        module_name=module_name,
        status="parsed",
        all_exports=all_exports,
        dynamic_all=dynamic_all,
        functions=functions,
        classes=classes,
        constants=constants,
        warnings=warnings,
    )


def public_api_snapshot(
    paths_or_blobs: Mapping[str, str | bytes | None] | Sequence[str | Path] | Iterable[str | Path],
    *,
    root: str | Path | None = None,
) -> PublicAPISnapshot:
    """Build a `PublicAPISnapshot` from either `{path: source_or_none}` blobs (T14) or disk paths under `root` (T15)."""
    modules: dict[str, ModuleAPISnapshot] = {}
    all_warnings: list[str] = []

    if isinstance(paths_or_blobs, Mapping):
        for raw_path, blob in paths_or_blobs.items():
            norm_path = _normalize_posix_path(raw_path)
            module_name = _derive_module_name(norm_path)
            if not norm_path.lower().endswith((".py", ".pyi")):
                mod = ModuleAPISnapshot(
                    file_path=norm_path,
                    module_name=module_name,
                    status="unsupported_language",
                    warnings=[f"Unsupported file type for Python AST public API analysis: '{norm_path}'."],
                )
            elif blob is None:
                mod = ModuleAPISnapshot(
                    file_path=norm_path,
                    module_name=module_name,
                    status="missing_blob",
                    error=f"Source blob for '{norm_path}' is missing or exceeded size limits.",
                )
            elif isinstance(blob, bytes):
                if b"\x00" in blob:
                    mod = ModuleAPISnapshot(
                        file_path=norm_path,
                        module_name=module_name,
                        status="binary_or_unparseable",
                        error=f"Source blob for '{norm_path}' contains binary null bytes.",
                    )
                else:
                    try:
                        decoded = blob.decode("utf-8")
                    except UnicodeDecodeError:
                        try:
                            decoded = blob.decode("utf-8-sig")
                        except UnicodeDecodeError:
                            mod = ModuleAPISnapshot(
                                file_path=norm_path,
                                module_name=module_name,
                                status="binary_or_unparseable",
                                error=f"Source blob for '{norm_path}' is not valid UTF-8.",
                            )
                            modules[norm_path] = mod
                            continue
                    mod = snapshot_python_source(decoded, file_path=norm_path)
            else:
                mod = snapshot_python_source(blob, file_path=norm_path)

            modules[norm_path] = mod
            all_warnings.extend(mod.warnings)
        return PublicAPISnapshot(modules=modules, warnings=list(dict.fromkeys(all_warnings)))

    base_root = Path(root).expanduser().resolve() if root is not None else None
    policy = SecurityPolicy(base_root) if base_root is not None else None

    for item in paths_or_blobs:
        if base_root is not None:
            raw_item = Path(item)
            if raw_item.is_absolute():
                try:
                    rel_posix = raw_item.resolve().relative_to(base_root).as_posix()
                except (ValueError, OSError):
                    norm_bad = _normalize_posix_path(item)
                    modules[norm_bad] = ModuleAPISnapshot(
                        file_path=norm_bad,
                        module_name=_derive_module_name(norm_bad),
                        status="missing_blob",
                        error="Path traversal outside the workspace is prohibited.",
                    )
                    continue
            else:
                rel_posix = _normalize_posix_path(item)

            if policy is not None and (reason := policy.check_path(rel_posix)):
                modules[rel_posix] = ModuleAPISnapshot(
                    file_path=rel_posix,
                    module_name=_derive_module_name(rel_posix),
                    status="missing_blob",
                    error=reason,
                )
                continue

            full_path = (base_root / rel_posix).resolve()
            norm_path = rel_posix
        else:
            full_path = Path(item).expanduser().resolve()
            norm_path = _normalize_posix_path(item)

        module_name = _derive_module_name(norm_path)
        if not norm_path.lower().endswith((".py", ".pyi")):
            mod = ModuleAPISnapshot(
                file_path=norm_path,
                module_name=module_name,
                status="unsupported_language",
                warnings=[f"Unsupported file type for Python AST public API analysis: '{norm_path}'."],
            )
            modules[norm_path] = mod
            all_warnings.extend(mod.warnings)
            continue

        if not full_path.exists() or not full_path.is_file():
            modules[norm_path] = ModuleAPISnapshot(
                file_path=norm_path,
                module_name=module_name,
                status="missing_blob",
                error=f"File does not exist: '{norm_path}'.",
            )
            continue

        try:
            stat_size = full_path.stat().st_size
            if stat_size > _MAX_SOURCE_BYTES:
                modules[norm_path] = ModuleAPISnapshot(
                    file_path=norm_path,
                    module_name=module_name,
                    status="missing_blob",
                    error=f"File '{norm_path}' ({stat_size} bytes) exceeds {_MAX_SOURCE_BYTES} byte limit.",
                )
                continue
            raw_bytes = full_path.read_bytes()
        except OSError as exc:
            modules[norm_path] = ModuleAPISnapshot(
                file_path=norm_path,
                module_name=module_name,
                status="missing_blob",
                error=f"Cannot read file '{norm_path}': {exc}",
            )
            continue

        if b"\x00" in raw_bytes:
            modules[norm_path] = ModuleAPISnapshot(
                file_path=norm_path,
                module_name=module_name,
                status="binary_or_unparseable",
                error=f"File '{norm_path}' contains binary null bytes.",
            )
            continue

        try:
            text_source = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text_source = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                modules[norm_path] = ModuleAPISnapshot(
                    file_path=norm_path,
                    module_name=module_name,
                    status="binary_or_unparseable",
                    error=f"File '{norm_path}' is not valid UTF-8.",
                )
                continue

        mod = snapshot_python_source(text_source, file_path=norm_path)
        modules[norm_path] = mod
        all_warnings.extend(mod.warnings)

    return PublicAPISnapshot(modules=modules, warnings=list(dict.fromkeys(all_warnings)))


def _method_binding_kind(sig: CallableSignature) -> str:
    if "staticmethod" in sig.decorator_kinds:
        return "staticmethod"
    if "classmethod" in sig.decorator_kinds:
        return "classmethod"
    return "instance"


def _effective_parameters(sig: CallableSignature, *, is_method: bool) -> list[ParameterSpec]:
    params = list(sig.parameters)
    if not is_method:
        return params
    binding = _method_binding_kind(sig)
    if binding in {"instance", "classmethod"}:
        if params and params[0].kind in {"posonly", "pos_or_kw", "vararg"}:
            if params[0].kind != "vararg":
                return params[1:]
    return params


def _compare_signatures(
    before_sig: CallableSignature,
    after_sig: CallableSignature,
    *,
    symbol: str,
    symbol_kind: APISymbolKind,
    is_method: bool,
    file_path: str,
    old_file_path: str | None = None,
    evidence_refs: list[str] | None = None,
) -> APIChangeItem | None:
    """Compare two `CallableSignature` objects for positional, keyword, async, and binding compatibility."""
    refs = list(evidence_refs or [])

    if before_sig.is_async != after_sig.is_async:
        direction = "sync to async" if after_sig.is_async else "async to sync"
        return APIChangeItem(
            change_type="async_sync_change",
            classification="breaking",
            symbol=symbol,
            symbol_kind=symbol_kind,
            file_path=file_path,
            old_file_path=old_file_path,
            before_signature=before_sig.format_signature(),
            after_signature=after_sig.format_signature(),
            reason=f"Callable '{symbol}' changed from {direction}.",
            evidence_refs=refs,
        )

    breaking_reasons: list[str] = []
    compatible_notes: list[str] = []

    if is_method:
        b_bind = _method_binding_kind(before_sig)
        a_bind = _method_binding_kind(after_sig)
        if b_bind != a_bind:
            breaking_reasons.append(
                f"Method '{symbol}' descriptor changed from {b_bind} to {a_bind}."
            )

    b_params = _effective_parameters(before_sig, is_method=is_method)
    a_params = _effective_parameters(after_sig, is_method=is_method)

    b_pos = [p for p in b_params if p.kind in {"posonly", "pos_or_kw"}]
    a_pos = [p for p in a_params if p.kind in {"posonly", "pos_or_kw"}]
    b_vararg = next((p for p in b_params if p.kind == "vararg"), None)
    a_vararg = next((p for p in a_params if p.kind == "vararg"), None)
    b_kwonly = {p.name: p for p in b_params if p.kind == "kwonly"}
    a_kwonly = {p.name: p for p in a_params if p.kind == "kwonly"}
    b_kwarg = next((p for p in b_params if p.kind == "kwarg"), None)
    a_kwarg = next((p for p in a_params if p.kind == "kwarg"), None)

    a_pos_names = [p.name for p in a_pos]
    a_kw_callable_names = {p.name for p in a_pos if p.kind == "pos_or_kw"} | set(a_kwonly.keys())

    # 1. Variadic removals
    if b_vararg is not None and a_vararg is None:
        breaking_reasons.append(f"Removed variadic positional parameter '*{b_vararg.name}'.")
    if b_kwarg is not None and a_kwarg is None:
        breaking_reasons.append(f"Removed variadic keyword parameter '**{b_kwarg.name}'.")

    # 2. Positional removal / truncation
    if len(a_pos) < len(b_pos) and a_vararg is None:
        removed_names = ", ".join(f"'{p.name}'" for p in b_pos[len(a_pos) :])
        breaking_reasons.append(f"Removed positional parameter(s): {removed_names}.")

    # 3. Positional-by-index checks (renames, reorderings, optional->required, pos_or_kw->posonly)
    shared_len = min(len(b_pos), len(a_pos))
    for idx in range(shared_len):
        bp = b_pos[idx]
        ap = a_pos[idx]

        if not bp.required and ap.required:
            breaking_reasons.append(
                f"Parameter '{ap.name}' at position {idx + 1} changed from optional to required."
            )
        elif bp.required and not ap.required:
            compatible_notes.append(
                f"Parameter '{ap.name}' became optional (default={ap.default_repr})."
            )

        if bp.kind == "pos_or_kw" and ap.kind == "posonly":
            breaking_reasons.append(
                f"Parameter '{bp.name}' became positional-only ('/'), breaking keyword callers."
            )
        elif bp.kind == "posonly" and ap.kind == "pos_or_kw" and bp.name == ap.name:
            compatible_notes.append(
                f"Parameter '{ap.name}' changed from positional-only to positional-or-keyword."
            )

        if bp.name != ap.name:
            if bp.kind == "pos_or_kw":
                if bp.name in a_pos_names:
                    new_idx = a_pos_names.index(bp.name)
                    breaking_reasons.append(
                        f"Positional parameter '{bp.name}' moved from position {idx + 1} to {new_idx + 1}."
                    )
                elif bp.name in a_kwonly:
                    breaking_reasons.append(
                        f"Parameter '{bp.name}' changed from positional-or-keyword to keyword-only."
                    )
                else:
                    breaking_reasons.append(
                        f"Parameter '{bp.name}' at position {idx + 1} was renamed to '{ap.name}'."
                    )
            else:
                # bp.kind == "posonly"
                if bp.name in a_pos_names:
                    new_idx = a_pos_names.index(bp.name)
                    breaking_reasons.append(
                        f"Positional-only parameter '{bp.name}' moved from position {idx + 1} to {new_idx + 1}."
                    )
                else:
                    compatible_notes.append(
                        f"Positional-only parameter '{bp.name}' was renamed to '{ap.name}'."
                    )
        else:
            if not bp.required and not ap.required and bp.default_repr != ap.default_repr:
                compatible_notes.append(
                    f"Default value of optional parameter '{ap.name}' changed from {bp.default_repr} to {ap.default_repr}."
                )
            if bp.annotation != ap.annotation:
                compatible_notes.append(
                    f"Annotation of parameter '{ap.name}' changed from {bp.annotation!r} to {ap.annotation!r}."
                )

    # 4. Check removed pos_or_kw parameters when len(a_pos) < len(b_pos) (even if *args was added)
    for bp in b_pos[shared_len:]:
        if bp.name in a_kwonly:
            breaking_reasons.append(
                f"Parameter '{bp.name}' changed from positional-or-keyword to keyword-only."
            )
        elif bp.kind == "pos_or_kw" and bp.name not in a_kw_callable_names and a_kwarg is None:
            breaking_reasons.append(f"Keyword parameter '{bp.name}' is no longer accepted.")

    # 5. Added trailing positional parameters
    for ap in a_pos[shared_len:]:
        if ap.required:
            breaking_reasons.append(f"Added required positional parameter '{ap.name}'.")
        elif b_vararg is not None:
            breaking_reasons.append(
                f"Added positional parameter '{ap.name}' before variadic '*{b_vararg.name}', shifting positional arguments."
            )
        elif ap.name in b_kwonly:
            bp_kw = b_kwonly[ap.name]
            if not bp_kw.required and ap.required:  # pragma: no cover
                breaking_reasons.append(f"Parameter '{ap.name}' changed from optional to required.")
            else:
                compatible_notes.append(
                    f"Parameter '{ap.name}' changed from keyword-only to optional positional-or-keyword."
                )
        else:
            compatible_notes.append(
                f"Added optional parameter '{ap.name}' (default={ap.default_repr})."
            )

    # 6. Existing keyword-only parameters
    for kname, bp in b_kwonly.items():
        if kname in a_kwonly:
            ap = a_kwonly[kname]
            if not bp.required and ap.required:
                breaking_reasons.append(
                    f"Keyword-only parameter '{kname}' changed from optional to required."
                )
            elif bp.required and not ap.required:
                compatible_notes.append(
                    f"Keyword-only parameter '{kname}' became optional (default={ap.default_repr})."
                )
            elif not bp.required and not ap.required and bp.default_repr != ap.default_repr:
                compatible_notes.append(
                    f"Default value of keyword-only parameter '{kname}' changed from {bp.default_repr} to {ap.default_repr}."
                )
            if bp.annotation != ap.annotation:
                compatible_notes.append(
                    f"Annotation of keyword-only parameter '{kname}' changed from {bp.annotation!r} to {ap.annotation!r}."
                )
        elif kname in {p.name for p in a_pos if p.kind == "pos_or_kw"}:
            ap_pos = next(p for p in a_pos if p.name == kname)
            if not bp.required and ap_pos.required:
                breaking_reasons.append(
                    f"Parameter '{kname}' changed from optional keyword-only to required."
                )
        elif a_kwarg is None:
            breaking_reasons.append(f"Removed keyword-only parameter '{kname}'.")

    # 7. Newly added keyword-only parameters
    b_all_param_names = {p.name for p in b_pos} | set(b_kwonly.keys())
    for kname, ap in a_kwonly.items():
        if kname in b_all_param_names:
            continue
        if ap.required:
            breaking_reasons.append(f"Added required keyword-only parameter '{kname}'.")
        else:
            compatible_notes.append(
                f"Added optional keyword-only parameter '{kname}' (default={ap.default_repr})."
            )

    # 8. Variadic additions & return annotation updates
    if b_vararg is None and a_vararg is not None:
        compatible_notes.append(f"Added variadic positional parameter '*{a_vararg.name}'.")
    elif b_vararg is not None and a_vararg is not None and b_vararg.annotation != a_vararg.annotation:
        compatible_notes.append(
            f"Annotation of '*{a_vararg.name}' changed from {b_vararg.annotation!r} to {a_vararg.annotation!r}."
        )

    if b_kwarg is None and a_kwarg is not None:
        compatible_notes.append(f"Added variadic keyword parameter '**{a_kwarg.name}'.")
    elif b_kwarg is not None and a_kwarg is not None and b_kwarg.annotation != a_kwarg.annotation:
        compatible_notes.append(
            f"Annotation of '**{a_kwarg.name}' changed from {b_kwarg.annotation!r} to {a_kwarg.annotation!r}."
        )

    if before_sig.return_annotation != after_sig.return_annotation:
        compatible_notes.append(
            f"Return annotation changed from {before_sig.return_annotation!r} to {after_sig.return_annotation!r}."
        )

    if breaking_reasons:
        return APIChangeItem(
            change_type="incompatible_signature_change",
            classification="breaking",
            symbol=symbol,
            symbol_kind=symbol_kind,
            file_path=file_path,
            old_file_path=old_file_path,
            before_signature=before_sig.format_signature(),
            after_signature=after_sig.format_signature(),
            reason="; ".join(dict.fromkeys(breaking_reasons)),
            evidence_refs=refs,
        )

    if compatible_notes:
        return APIChangeItem(
            change_type="compatible_signature_change",
            classification="non_breaking",
            symbol=symbol,
            symbol_kind=symbol_kind,
            file_path=file_path,
            old_file_path=old_file_path,
            before_signature=before_sig.format_signature(),
            after_signature=after_sig.format_signature(),
            reason="; ".join(dict.fromkeys(compatible_notes)),
            evidence_refs=refs,
        )

    return None


def _pair_callable_renames(
    removed_names: list[str],
    added_names: list[str],
    before_map: Mapping[str, CallableSignature],
    after_map: Mapping[str, CallableSignature],
    *,
    is_method: bool,
) -> list[tuple[str, str]]:
    """Identify 1-to-1 renamed callables within the same module/class scope."""
    pairs: list[tuple[str, str]] = []
    remaining_removed = list(removed_names)
    remaining_added = list(added_names)

    # Pass 1: unique non-empty body_fingerprint match
    for r_name in list(remaining_removed):
        fp = before_map[r_name].body_fingerprint
        if not fp:
            continue
        r_matches = [n for n in remaining_removed if before_map[n].body_fingerprint == fp]
        a_matches = [n for n in remaining_added if after_map[n].body_fingerprint == fp]
        if len(r_matches) == 1 and len(a_matches) == 1:
            a_name = a_matches[0]
            pairs.append((r_name, a_name))
            remaining_removed.remove(r_name)
            remaining_added.remove(a_name)

    # Pass 2: single removed + single added in same scope with identical non-empty parameter signature
    if len(remaining_removed) == 1 and len(remaining_added) == 1:
        r_name = remaining_removed[0]
        a_name = remaining_added[0]
        b_sig = before_map[r_name]
        a_sig = after_map[a_name]
        b_eff = _effective_parameters(b_sig, is_method=is_method)
        a_eff = _effective_parameters(a_sig, is_method=is_method)
        if (
            b_sig.is_async == a_sig.is_async
            and len(b_eff) >= 1
            and [(p.name, p.kind, p.required, p.annotation) for p in b_eff]
            == [(p.name, p.kind, p.required, p.annotation) for p in a_eff]
            and b_sig.return_annotation == a_sig.return_annotation
        ):
            pairs.append((r_name, a_name))

    return pairs


def _diff_class_apis(
    before_cls: ClassPublicAPI,
    after_cls: ClassPublicAPI,
    *,
    file_path: str,
    old_file_path: str | None,
    evidence_refs: list[str],
) -> list[APIChangeItem]:
    items: list[APIChangeItem] = []
    cls_label = after_cls.name

    # 1. Compare __init__
    b_init = before_cls.init_signature
    a_init = after_cls.init_signature
    if b_init is not None and a_init is not None:
        init_item = _compare_signatures(
            b_init,
            a_init,
            symbol=f"{cls_label}.__init__",
            symbol_kind="method",
            is_method=True,
            file_path=file_path,
            old_file_path=old_file_path,
            evidence_refs=evidence_refs,
        )
        if init_item is not None:
            items.append(init_item)
    elif b_init is None and a_init is not None:
        eff_a = _effective_parameters(a_init, is_method=True)
        req_added = [p.name for p in eff_a if p.required]
        if req_added:
            items.append(
                APIChangeItem(
                    change_type="incompatible_signature_change",
                    classification="breaking",
                    symbol=f"{cls_label}.__init__",
                    symbol_kind="method",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    before_signature=f"def {before_cls.name}.__init__(self)",
                    after_signature=a_init.format_signature(),
                    reason=f"Class '{cls_label}' added __init__ with required parameter(s): {', '.join(req_added)}.",
                    evidence_refs=evidence_refs,
                )
            )
        elif eff_a:
            items.append(
                APIChangeItem(
                    change_type="compatible_signature_change",
                    classification="non_breaking",
                    symbol=f"{cls_label}.__init__",
                    symbol_kind="method",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    before_signature=f"def {before_cls.name}.__init__(self)",
                    after_signature=a_init.format_signature(),
                    reason=f"Class '{cls_label}' added __init__ with optional parameter(s).",
                    evidence_refs=evidence_refs,
                )
            )
    elif b_init is not None and a_init is None:
        eff_b = _effective_parameters(b_init, is_method=True)
        if eff_b and not after_cls.bases:
            items.append(
                APIChangeItem(
                    change_type="incompatible_signature_change",
                    classification="breaking",
                    symbol=f"{cls_label}.__init__",
                    symbol_kind="method",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    before_signature=b_init.format_signature(),
                    after_signature=f"def {cls_label}.__init__(self)",
                    reason=f"Class '{cls_label}' removed custom __init__ previously accepting parameters.",
                    evidence_refs=evidence_refs,
                )
            )

    # 2. Compare properties
    b_props = set(before_cls.properties)
    a_props = set(after_cls.properties)
    for prop in before_cls.properties:
        if prop not in a_props:
            note = (
                f"Public property '{cls_label}.{prop}' was converted to a method, breaking attribute access."
                if prop in after_cls.methods
                else f"Public property '{cls_label}.{prop}' was removed."
            )
            items.append(
                APIChangeItem(
                    change_type="removed_symbol",
                    classification="breaking",
                    symbol=f"{cls_label}.{prop}",
                    symbol_kind="property",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    reason=note,
                    evidence_refs=evidence_refs,
                )
            )
    for prop in after_cls.properties:
        if prop not in b_props and prop not in before_cls.methods:
            items.append(
                APIChangeItem(
                    change_type="added_symbol",
                    classification="non_breaking",
                    symbol=f"{cls_label}.{prop}",
                    symbol_kind="property",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    reason=f"Public property '{cls_label}.{prop}' was added.",
                    evidence_refs=evidence_refs,
                )
            )

    # 3. Compare public methods (including rename detection)
    removed_m = [m for m in before_cls.methods if m not in after_cls.methods]
    added_m = [m for m in after_cls.methods if m not in before_cls.methods]
    common_m = [m for m in before_cls.methods if m in after_cls.methods]

    renamed_m_pairs = _pair_callable_renames(
        [m for m in removed_m if m not in a_props],
        [m for m in added_m if m not in b_props],
        before_cls.methods,
        after_cls.methods,
        is_method=True,
    )
    paired_old_m = {o for o, _ in renamed_m_pairs}
    paired_new_m = {n for _, n in renamed_m_pairs}

    for old_m, new_m in renamed_m_pairs:
        b_msig = before_cls.methods[old_m]
        a_msig = after_cls.methods[new_m]
        items.append(
            APIChangeItem(
                change_type="renamed_symbol",
                classification="breaking",
                symbol=f"{cls_label}.{old_m} -> {cls_label}.{new_m}",
                symbol_kind="method",
                file_path=file_path,
                old_file_path=old_file_path,
                before_signature=b_msig.format_signature(),
                after_signature=a_msig.format_signature(),
                reason=f"Public method '{cls_label}.{old_m}' was renamed to '{cls_label}.{new_m}'.",
                evidence_refs=evidence_refs,
            )
        )

    for m in removed_m:
        if m in paired_old_m:
            continue
        b_msig = before_cls.methods[m]
        reason = (
            f"Public method '{cls_label}.{m}' was converted to a property, breaking method calls."
            if m in a_props
            else f"Public method '{cls_label}.{m}' was removed."
        )
        items.append(
            APIChangeItem(
                change_type="removed_symbol",
                classification="breaking",
                symbol=f"{cls_label}.{m}",
                symbol_kind="method",
                file_path=file_path,
                old_file_path=old_file_path,
                before_signature=b_msig.format_signature(),
                reason=reason,
                evidence_refs=evidence_refs,
            )
        )

    for m in added_m:
        if m in paired_new_m or m in b_props:
            continue
        a_msig = after_cls.methods[m]
        items.append(
            APIChangeItem(
                change_type="added_symbol",
                classification="non_breaking",
                symbol=f"{cls_label}.{m}",
                symbol_kind="method",
                file_path=file_path,
                old_file_path=old_file_path,
                after_signature=a_msig.format_signature(),
                reason=f"Public method '{cls_label}.{m}' was added.",
                evidence_refs=evidence_refs,
            )
        )

    for m in common_m:
        m_item = _compare_signatures(
            before_cls.methods[m],
            after_cls.methods[m],
            symbol=f"{cls_label}.{m}",
            symbol_kind="method",
            is_method=True,
            file_path=file_path,
            old_file_path=old_file_path,
            evidence_refs=evidence_refs,
        )
        if m_item is not None:
            items.append(m_item)

    return items


def _diff_parsed_modules(
    before_mod: ModuleAPISnapshot,
    after_mod: ModuleAPISnapshot,
    *,
    file_path: str,
    old_file_path: str | None,
    evidence_refs: list[str],
) -> list[APIChangeItem]:
    items: list[APIChangeItem] = []

    if before_mod.dynamic_all or after_mod.dynamic_all:
        items.append(
            APIChangeItem(
                change_type="indeterminate",
                classification="unknown",
                symbol="__all__",
                symbol_kind="export",
                file_path=file_path,
                old_file_path=old_file_path,
                reason="Module constructs or mutates __all__ dynamically; full public export compatibility cannot be verified statically.",
                evidence_refs=evidence_refs,
            )
        )

    # 1. Explicit __all__ export list comparison
    if before_mod.all_exports is not None and after_mod.all_exports is not None:
        b_exports = set(before_mod.all_exports)
        a_exports = set(after_mod.all_exports)
        for exp in before_mod.all_exports:
            if exp not in a_exports:
                items.append(
                    APIChangeItem(
                        change_type="export_removed",
                        classification="breaking",
                        symbol=exp,
                        symbol_kind="export",
                        file_path=file_path,
                        old_file_path=old_file_path,
                        reason=f"Symbol '{exp}' was removed from __all__ in '{file_path}'.",
                        evidence_refs=evidence_refs,
                    )
                )
        for exp in after_mod.all_exports:
            if exp not in b_exports:
                items.append(
                    APIChangeItem(
                        change_type="export_added",
                        classification="non_breaking",
                        symbol=exp,
                        symbol_kind="export",
                        file_path=file_path,
                        old_file_path=old_file_path,
                        reason=f"Symbol '{exp}' was added to __all__ in '{file_path}'.",
                        evidence_refs=evidence_refs,
                    )
                )

    # 2. Top-level functions (with rename detection)
    removed_fns = [f for f in before_mod.functions if f not in after_mod.functions]
    added_fns = [f for f in after_mod.functions if f not in before_mod.functions]
    common_fns = [f for f in before_mod.functions if f in after_mod.functions]

    fn_rename_pairs = _pair_callable_renames(
        removed_fns,
        added_fns,
        before_mod.functions,
        after_mod.functions,
        is_method=False,
    )
    paired_old_fn = {o for o, _ in fn_rename_pairs}
    paired_new_fn = {n for _, n in fn_rename_pairs}

    for old_fn, new_fn in fn_rename_pairs:
        b_sig = before_mod.functions[old_fn]
        a_sig = after_mod.functions[new_fn]
        items.append(
            APIChangeItem(
                change_type="renamed_symbol",
                classification="breaking",
                symbol=f"{old_fn} -> {new_fn}",
                symbol_kind="function",
                file_path=file_path,
                old_file_path=old_file_path,
                before_signature=b_sig.format_signature(),
                after_signature=a_sig.format_signature(),
                reason=f"Public function '{old_fn}' was renamed to '{new_fn}'.",
                evidence_refs=evidence_refs,
            )
        )

    for fn_name in removed_fns:
        if fn_name in paired_old_fn:
            continue
        b_sig = before_mod.functions[fn_name]
        items.append(
            APIChangeItem(
                change_type="removed_symbol",
                classification="breaking",
                symbol=fn_name,
                symbol_kind="function",
                file_path=file_path,
                old_file_path=old_file_path,
                before_signature=b_sig.format_signature(),
                reason=f"Public function '{fn_name}' was removed.",
                evidence_refs=evidence_refs,
            )
        )

    for fn_name in added_fns:
        if fn_name in paired_new_fn:
            continue
        a_sig = after_mod.functions[fn_name]
        items.append(
            APIChangeItem(
                change_type="added_symbol",
                classification="non_breaking",
                symbol=fn_name,
                symbol_kind="function",
                file_path=file_path,
                old_file_path=old_file_path,
                after_signature=a_sig.format_signature(),
                reason=f"Public function '{fn_name}' was added.",
                evidence_refs=evidence_refs,
            )
        )

    for fn_name in common_fns:
        sig_item = _compare_signatures(
            before_mod.functions[fn_name],
            after_mod.functions[fn_name],
            symbol=fn_name,
            symbol_kind="function",
            is_method=False,
            file_path=file_path,
            old_file_path=old_file_path,
            evidence_refs=evidence_refs,
        )
        if sig_item is not None:
            items.append(sig_item)

    # 3. Top-level classes (with single-class rename detection when methods match)
    removed_cls = [c for c in before_mod.classes if c not in after_mod.classes]
    added_cls = [c for c in after_mod.classes if c not in before_mod.classes]
    common_cls = [c for c in before_mod.classes if c in after_mod.classes]

    paired_cls: list[tuple[str, str]] = []
    if len(removed_cls) == 1 and len(added_cls) == 1:
        b_c = before_mod.classes[removed_cls[0]]
        a_c = after_mod.classes[added_cls[0]]
        b_mset = set(b_c.methods.keys()) | set(b_c.properties)
        a_mset = set(a_c.methods.keys()) | set(a_c.properties)
        if b_mset and b_mset == a_mset:
            paired_cls.append((removed_cls[0], added_cls[0]))

    paired_old_cls = {o for o, _ in paired_cls}
    paired_new_cls = {n for _, n in paired_cls}

    for old_c, new_c in paired_cls:
        items.append(
            APIChangeItem(
                change_type="renamed_symbol",
                classification="breaking",
                symbol=f"{old_c} -> {new_c}",
                symbol_kind="class",
                file_path=file_path,
                old_file_path=old_file_path,
                reason=f"Public class '{old_c}' was renamed to '{new_c}'.",
                evidence_refs=evidence_refs,
            )
        )
        items.extend(
            _diff_class_apis(
                before_mod.classes[old_c],
                after_mod.classes[new_c],
                file_path=file_path,
                old_file_path=old_file_path,
                evidence_refs=evidence_refs,
            )
        )

    for c_name in removed_cls:
        if c_name in paired_old_cls:
            continue
        items.append(
            APIChangeItem(
                change_type="removed_symbol",
                classification="breaking",
                symbol=c_name,
                symbol_kind="class",
                file_path=file_path,
                old_file_path=old_file_path,
                reason=f"Public class '{c_name}' was removed.",
                evidence_refs=evidence_refs,
            )
        )

    for c_name in added_cls:
        if c_name in paired_new_cls:
            continue
        items.append(
            APIChangeItem(
                change_type="added_symbol",
                classification="non_breaking",
                symbol=c_name,
                symbol_kind="class",
                file_path=file_path,
                old_file_path=old_file_path,
                reason=f"Public class '{c_name}' was added.",
                evidence_refs=evidence_refs,
            )
        )

    for c_name in common_cls:
        items.extend(
            _diff_class_apis(
                before_mod.classes[c_name],
                after_mod.classes[c_name],
                file_path=file_path,
                old_file_path=old_file_path,
                evidence_refs=evidence_refs,
            )
        )

    # 4. Module-level public constants
    b_consts = set(before_mod.constants)
    a_consts = set(after_mod.constants)
    for const_name in before_mod.constants:
        if (
            const_name not in a_consts
            and const_name not in after_mod.functions
            and const_name not in after_mod.classes
        ):
            items.append(
                APIChangeItem(
                    change_type="removed_symbol",
                    classification="breaking",
                    symbol=const_name,
                    symbol_kind="export",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    reason=f"Public module constant '{const_name}' was removed.",
                    evidence_refs=evidence_refs,
                )
            )
    for const_name in after_mod.constants:
        if (
            const_name not in b_consts
            and const_name not in before_mod.functions
            and const_name not in before_mod.classes
        ):
            items.append(
                APIChangeItem(
                    change_type="added_symbol",
                    classification="non_breaking",
                    symbol=const_name,
                    symbol_kind="export",
                    file_path=file_path,
                    old_file_path=old_file_path,
                    reason=f"Public module constant '{const_name}' was added.",
                    evidence_refs=evidence_refs,
                )
            )

    return items


def public_api_diff(
    before: PublicAPISnapshot,
    after: PublicAPISnapshot,
    *,
    file_renames: Mapping[str, str] | None = None,
    file_commits: Mapping[str, Sequence[str]] | None = None,
) -> PublicAPIDiff:
    """Compare `before` and `after` `PublicAPISnapshot`s to detect breaking, non-breaking, and unknown API changes.

    `file_renames` maps `{new_path: old_path}` (also gracefully accepts `{old_path: new_path}` when unambiguous).
    """
    normalized_commits: dict[str, list[str]] = {}
    if file_commits:
        for raw_p, shas in file_commits.items():
            normalized_commits[_normalize_posix_path(raw_p)] = list(dict.fromkeys(shas))

    def _refs_for(*paths: str | None) -> list[str]:
        collected: list[str] = []
        for p in paths:
            if p:
                collected.extend(normalized_commits.get(p, []))
        return list(dict.fromkeys(collected))

    # Normalize rename pairs -> list of (old_path, new_path)
    rename_pairs: list[tuple[str, str]] = []
    consumed_before: set[str] = set()
    consumed_after: set[str] = set()

    if file_renames:
        for raw_k, raw_v in file_renames.items():
            k = _normalize_posix_path(raw_k)
            v = _normalize_posix_path(raw_v)
            if k == v:
                continue
            if k in after.modules and v in before.modules:
                old_p, new_p = v, k
            elif k in before.modules and v in after.modules and k not in after.modules:
                old_p, new_p = k, v
            else:
                old_p, new_p = v, k
            if old_p in before.modules and new_p in after.modules:
                rename_pairs.append((old_p, new_p))
                consumed_before.add(old_p)
                consumed_after.add(new_p)

    all_items: list[APIChangeItem] = []

    # 1. Renamed modules
    for old_p, new_p in sorted(rename_pairs):
        b_mod = before.modules[old_p]
        a_mod = after.modules[new_p]
        refs = _refs_for(new_p, old_p)

        if _is_public_module_path(old_p):
            all_items.append(
                APIChangeItem(
                    change_type="module_renamed",
                    classification="breaking",
                    symbol=f"{b_mod.module_name} -> {a_mod.module_name}",
                    symbol_kind="module",
                    file_path=new_p,
                    old_file_path=old_p,
                    reason=(
                        f"Public module '{b_mod.module_name}' ('{old_p}') was renamed to "
                        f"'{a_mod.module_name}' ('{new_p}'), breaking existing imports."
                    ),
                    evidence_refs=refs,
                )
            )

        if b_mod.status != "parsed" or a_mod.status != "parsed":
            bad = b_mod if b_mod.status != "parsed" else a_mod
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol=a_mod.module_name,
                    symbol_kind="module",
                    file_path=new_p,
                    old_file_path=old_p,
                    reason=(
                        f"Cannot compare symbols across renamed module '{old_p}' -> '{new_p}' "
                        f"({bad.status}): {bad.error or 'unparseable module'}."
                    ),
                    evidence_refs=refs,
                )
            )
            continue

        all_items.extend(
            _diff_parsed_modules(
                b_mod,
                a_mod,
                file_path=new_p,
                old_file_path=old_p,
                evidence_refs=refs,
            )
        )

    # 2. Deleted modules (present only in `before`)
    for path in sorted(before.modules.keys()):
        if path in consumed_before or path in after.modules:
            continue
        b_mod = before.modules[path]
        refs = _refs_for(path)

        if b_mod.status != "parsed":
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol=b_mod.module_name,
                    symbol_kind="module",
                    file_path=path,
                    reason=(
                        f"Deleted file '{path}' could not be statically parsed in base revision "
                        f"({b_mod.status}): {b_mod.error or 'unavailable'}."
                    ),
                    evidence_refs=refs,
                )
            )
            continue

        if b_mod.dynamic_all:
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol="__all__",
                    symbol_kind="export",
                    file_path=path,
                    reason=f"Removed module '{path}' used dynamic __all__.",
                    evidence_refs=refs,
                )
            )

        if not _is_public_module_path(path):
            continue

        all_items.append(
            APIChangeItem(
                change_type="module_removed",
                classification="breaking",
                symbol=b_mod.module_name,
                symbol_kind="module",
                file_path=path,
                reason=f"Public module '{b_mod.module_name}' ('{path}') was removed.",
                evidence_refs=refs,
            )
        )
        for fn_name, b_sig in b_mod.functions.items():
            all_items.append(
                APIChangeItem(
                    change_type="removed_symbol",
                    classification="breaking",
                    symbol=fn_name,
                    symbol_kind="function",
                    file_path=path,
                    before_signature=b_sig.format_signature(),
                    reason=f"Public function '{fn_name}' was removed with deleted module '{path}'.",
                    evidence_refs=refs,
                )
            )
        for cls_name in b_mod.classes:
            all_items.append(
                APIChangeItem(
                    change_type="removed_symbol",
                    classification="breaking",
                    symbol=cls_name,
                    symbol_kind="class",
                    file_path=path,
                    reason=f"Public class '{cls_name}' was removed with deleted module '{path}'.",
                    evidence_refs=refs,
                )
            )

    # 3. Added modules (present only in `after`)
    for path in sorted(after.modules.keys()):
        if path in consumed_after or path in before.modules:
            continue
        a_mod = after.modules[path]
        refs = _refs_for(path)

        if a_mod.status != "parsed":
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol=a_mod.module_name,
                    symbol_kind="module",
                    file_path=path,
                    reason=(
                        f"Added file '{path}' could not be statically parsed "
                        f"({a_mod.status}): {a_mod.error or 'unavailable'}."
                    ),
                    evidence_refs=refs,
                )
            )
            continue

        if a_mod.dynamic_all:
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol="__all__",
                    symbol_kind="export",
                    file_path=path,
                    reason=f"Added module '{path}' constructs or mutates __all__ dynamically.",
                    evidence_refs=refs,
                )
            )

        if not _is_public_module_path(path):
            continue

        for fn_name, a_sig in a_mod.functions.items():
            all_items.append(
                APIChangeItem(
                    change_type="added_symbol",
                    classification="non_breaking",
                    symbol=fn_name,
                    symbol_kind="function",
                    file_path=path,
                    after_signature=a_sig.format_signature(),
                    reason=f"Public function '{fn_name}' was added in new module '{path}'.",
                    evidence_refs=refs,
                )
            )
        for cls_name in a_mod.classes:
            all_items.append(
                APIChangeItem(
                    change_type="added_symbol",
                    classification="non_breaking",
                    symbol=cls_name,
                    symbol_kind="class",
                    file_path=path,
                    reason=f"Public class '{cls_name}' was added in new module '{path}'.",
                    evidence_refs=refs,
                )
            )
        for const_name in a_mod.constants:
            all_items.append(
                APIChangeItem(
                    change_type="added_symbol",
                    classification="non_breaking",
                    symbol=const_name,
                    symbol_kind="export",
                    file_path=path,
                    reason=f"Public module constant '{const_name}' was added in new module '{path}'.",
                    evidence_refs=refs,
                )
            )

    # 4. Modified modules (present in both `before` and `after`)
    for path in sorted(set(before.modules.keys()) & set(after.modules.keys())):
        if path in consumed_before or path in consumed_after:
            continue
        b_mod = before.modules[path]
        a_mod = after.modules[path]
        refs = _refs_for(path)

        if b_mod.status != "parsed" or a_mod.status != "parsed":
            bad_parts: list[str] = []
            if b_mod.status != "parsed":
                bad_parts.append(f"before={b_mod.status} ({b_mod.error or 'unparseable'})")
            if a_mod.status != "parsed":
                bad_parts.append(f"after={a_mod.status} ({a_mod.error or 'unparseable'})")
            all_items.append(
                APIChangeItem(
                    change_type="indeterminate",
                    classification="unknown",
                    symbol=a_mod.module_name,
                    symbol_kind="module",
                    file_path=path,
                    reason=f"Cannot verify public API compatibility for '{path}': {'; '.join(bad_parts)}.",
                    evidence_refs=refs,
                )
            )
            continue

        if not _is_public_module_path(path):
            if b_mod.dynamic_all or a_mod.dynamic_all:
                all_items.append(
                    APIChangeItem(
                        change_type="indeterminate",
                        classification="unknown",
                        symbol="__all__",
                        symbol_kind="export",
                        file_path=path,
                        reason=f"Module '{path}' uses dynamic __all__.",
                        evidence_refs=refs,
                    )
                )
            continue

        all_items.extend(
            _diff_parsed_modules(
                b_mod,
                a_mod,
                file_path=path,
                old_file_path=None,
                evidence_refs=refs,
            )
        )

    breaking = [i for i in all_items if i.classification == "breaking"]
    non_breaking = [i for i in all_items if i.classification == "non_breaking"]
    unknown = [i for i in all_items if i.classification == "unknown"]

    if not all_items:
        summary = "No public API changes detected."
    else:
        summary = (
            f"Detected {len(breaking)} breaking, {len(non_breaking)} non-breaking, "
            f"and {len(unknown)} indeterminate public API change(s)."
        )

    return PublicAPIDiff(
        has_breaking_changes=bool(breaking),
        has_unknown_changes=bool(unknown),
        breaking_changes=breaking,
        non_breaking_changes=non_breaking,
        unknown_changes=unknown,
        summary=summary,
    )
