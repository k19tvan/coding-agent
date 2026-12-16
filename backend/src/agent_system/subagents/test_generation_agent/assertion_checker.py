"""Static AST & sequential dataflow assertion quality gate for UC-07.

Enforces UC-07 anti-cheating, safety, and target-coupling rules using `ast.parse()`
and per-test sequential statement dataflow ONLY (never regex-only, never imports or
executes the generated test code).
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any

from agent_system.core.security.policy import denied_path_reason
from agent_system.subagents.test_generation_agent.contracts import (
    AssertionCheckResult,
    AssertionFinding,
    FunctionAssertionReport,
    ModuleASTAnalysis,
)

_UNSAFE_IMPORT_MODULES = frozenset({"subprocess", "ctypes", "socket"})
_UNSAFE_OS_ATTRS = frozenset(
    {
        "system",
        "popen",
        "spawnl",
        "spawnle",
        "spawnlp",
        "spawnlpe",
        "spawnv",
        "spawnve",
        "spawnvp",
        "spawnvpe",
        "execl",
        "execle",
        "execlp",
        "execlpe",
        "execv",
        "execve",
        "execvp",
        "execvpe",
    }
)
_UNSAFE_BUILTINS = frozenset({"eval", "exec", "compile", "__import__"})
_EXIT_NAMES = frozenset({"exit", "quit"})
_MOCK_FACTORY_NAMES = frozenset({"Mock", "MagicMock", "AsyncMock", "NonCallableMock", "NonCallableMagicMock"})
_PATCH_NAMES = frozenset({"patch"})
_MOCK_ASSERT_METHODS = frozenset(
    {
        "assert_called",
        "assert_called_once",
        "assert_called_with",
        "assert_called_once_with",
        "assert_any_call",
        "assert_has_calls",
        "assert_not_called",
    }
)
_TOP_LEVEL_SIDE_EFFECT_ROOTS = frozenset(
    {"subprocess", "requests", "httpx", "urllib", "socket", "sqlite3", "shutil"}
)
_TOP_LEVEL_SIDE_EFFECT_BUILTINS = frozenset({"open", "print"})


@dataclass
class _ImportContext:
    """Tracks imported bindings resolving to target module, target symbols, pytest, and mocks."""

    target_module: str
    target_public_functions: set[str]
    target_public_classes: set[str]
    target_class_methods: dict[str, set[str]]
    all_target_symbols: set[str]

    target_module_aliases: set[str] = field(default_factory=set)
    target_module_dotted_prefixes: set[str] = field(default_factory=set)
    target_symbol_aliases: dict[str, str] = field(default_factory=dict)

    pytest_aliases: set[str] = field(default_factory=set)
    raises_aliases: set[str] = field(default_factory=set)
    skip_aliases: set[str] = field(default_factory=set)
    xfail_aliases: set[str] = field(default_factory=set)
    importorskip_aliases: set[str] = field(default_factory=set)
    mark_aliases: set[str] = field(default_factory=set)
    unittest_aliases: set[str] = field(default_factory=set)
    sys_aliases: set[str] = field(default_factory=set)
    sys_exit_aliases: set[str] = field(default_factory=set)
    os_aliases: set[str] = field(default_factory=set)
    os_unsafe_aliases: dict[str, str] = field(default_factory=dict)
    subprocess_aliases: set[str] = field(default_factory=set)
    importlib_aliases: set[str] = field(default_factory=set)
    import_module_aliases: set[str] = field(default_factory=set)
    mock_factory_aliases: set[str] = field(default_factory=set)
    patch_aliases: set[str] = field(default_factory=set)
    mock_module_aliases: set[str] = field(default_factory=set)
    shadowed_symbols: set[str] = field(default_factory=set)


def _dotted_name(node: ast.AST) -> str | None:
    parts: list[str] = []
    cur: ast.AST = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return None


def _expr_contains_call(node: ast.AST) -> bool:
    return any(isinstance(child, ast.Call) for child in ast.walk(node))


def _expr_names(node: ast.AST) -> set[str]:
    return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


def _is_constant_only_expr(node: ast.AST) -> bool:
    """Return True if an expression contains no variable references, calls, attributes, or subscripts."""
    for child in ast.walk(node):
        if isinstance(child, (ast.Name, ast.Call, ast.Attribute, ast.Subscript)):
            return False
    return True


def _build_import_context(tree: ast.Module, analysis: ModuleASTAnalysis) -> _ImportContext:
    target_funcs = {f.name for f in analysis.public_functions}
    target_classes = {c.name for c in analysis.public_classes}
    class_methods = {c.name: {m.name for m in c.methods} for c in analysis.public_classes}
    all_symbols = target_funcs | target_classes

    ctx = _ImportContext(
        target_module=analysis.import_module,
        target_public_functions=target_funcs,
        target_public_classes=target_classes,
        target_class_methods=class_methods,
        all_target_symbols=all_symbols,
    )
    _ingest_imports_from_nodes(tree.body, ctx)
    return ctx


def _ingest_imports_from_nodes(stmts: list[ast.stmt], ctx: _ImportContext) -> None:
    for node in stmts:
        for child in ast.walk(node):
            if isinstance(child, ast.Import):
                for alias in child.names:
                    name = alias.name
                    local = alias.asname or name.split(".", 1)[0]
                    if name == ctx.target_module:
                        if alias.asname:
                            ctx.target_module_aliases.add(alias.asname)
                        elif "." in name:
                            ctx.target_module_dotted_prefixes.add(name)
                        else:
                            ctx.target_module_aliases.add(name)
                    if name == "pytest":
                        ctx.pytest_aliases.add(local)
                    elif name == "unittest":
                        ctx.unittest_aliases.add(local)
                    elif name == "sys":
                        ctx.sys_aliases.add(local)
                    elif name == "os":
                        ctx.os_aliases.add(local)
                    elif name == "subprocess":
                        ctx.subprocess_aliases.add(local)
                    elif name == "importlib":
                        ctx.importlib_aliases.add(local)
                    elif name == "unittest.mock":
                        if alias.asname:
                            ctx.mock_module_aliases.add(alias.asname)
                        else:
                            ctx.mock_module_aliases.add("unittest.mock")
            elif isinstance(child, ast.ImportFrom):
                mod = child.module or ""
                target_parts = ctx.target_module.rsplit(".", 1)
                target_parent = target_parts[0] if len(target_parts) == 2 else ""
                target_leaf = target_parts[-1]

                for alias in child.names:
                    local = alias.asname or alias.name
                    if mod == ctx.target_module:
                        if alias.name == "*":
                            for sym in ctx.all_target_symbols:
                                ctx.target_symbol_aliases[sym] = sym
                        elif alias.name in ctx.all_target_symbols:
                            ctx.target_symbol_aliases[local] = alias.name
                    elif mod == target_parent and target_parent and alias.name == target_leaf:
                        ctx.target_module_aliases.add(local)
                    elif mod == "pytest":
                        if alias.name == "raises":
                            ctx.raises_aliases.add(local)
                        elif alias.name == "skip":
                            ctx.skip_aliases.add(local)
                        elif alias.name == "xfail":
                            ctx.xfail_aliases.add(local)
                        elif alias.name == "importorskip":
                            ctx.importorskip_aliases.add(local)
                        elif alias.name == "mark":
                            ctx.mark_aliases.add(local)
                    elif mod == "sys" and alias.name == "exit":
                        ctx.sys_exit_aliases.add(local)
                    elif mod == "os":
                        if alias.name in _UNSAFE_OS_ATTRS or alias.name == "_exit":
                            ctx.os_unsafe_aliases[local] = f"os.{alias.name}"
                    elif mod == "importlib" and alias.name == "import_module":
                        ctx.import_module_aliases.add(local)
                    elif mod == "unittest.mock":
                        if alias.name in _MOCK_FACTORY_NAMES:
                            ctx.mock_factory_aliases.add(local)
                        elif alias.name in _PATCH_NAMES:
                            ctx.patch_aliases.add(local)


def _resolves_to_target_module(node: ast.AST, ctx: _ImportContext) -> bool:
    dotted = _dotted_name(node)
    if dotted is None:
        return False
    return dotted in ctx.target_module_aliases or dotted in ctx.target_module_dotted_prefixes


def _is_target_mock_string(target_str: str, ctx: _ImportContext) -> bool:
    """Return True if a patch/monkeypatch string targets the target module or one of its public symbols."""
    cleaned = target_str.strip()
    if cleaned == ctx.target_module:
        return True
    prefix = f"{ctx.target_module}."
    if not cleaned.startswith(prefix):
        return False
    remainder = cleaned[len(prefix) :]
    head = remainder.split(".", 1)[0]
    if head in ctx.all_target_symbols:
        return True
    return False


def _is_patch_call(node: ast.Call, ctx: _ImportContext) -> bool:
    dotted = _dotted_name(node.func)
    if not dotted:
        return False
    if dotted in ctx.patch_aliases or dotted == "unittest.mock.patch" or dotted.endswith(".patch"):
        return True
    if dotted in {"patch.object", "unittest.mock.patch.object"} or dotted.endswith(".patch.object"):
        return True
    if any(dotted == f"{m}.patch" or dotted == f"{m}.patch.object" for m in ctx.mock_module_aliases):
        return True
    if dotted in {"setattr", "delattr", "builtins.setattr", "builtins.delattr"}:
        return True
    if dotted == "monkeypatch.setattr" or dotted.endswith(".setattr") or dotted.endswith(".delattr"):
        return True
    return False


def _check_patch_or_monkeypatch_call(
    node: ast.Call,
    ctx: _ImportContext,
    target_instances: dict[str, str],
) -> AssertionFinding | None:
    """Return an error finding if `node` patches/monkeypatches the target module or target symbols."""
    dotted = _dotted_name(node.func) or ""
    if not _is_patch_call(node, ctx):
        return None

    is_patch_object = dotted.endswith(".patch.object") or dotted == "patch.object"
    is_setattr = (
        dotted in {"setattr", "delattr", "builtins.setattr", "builtins.delattr"}
        or dotted == "monkeypatch.setattr"
        or dotted.endswith(".setattr")
        or dotted.endswith(".delattr")
    )

    if is_patch_object or is_setattr:
        if len(node.args) >= 1 and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            if _is_target_mock_string(node.args[0].value, ctx):
                return AssertionFinding(
                    code="target_mocked_or_shadowed",
                    severity="error",
                    lineno=node.lineno,
                    message=f"Mocking/monkeypatching target symbol '{node.args[0].value}' is prohibited.",
                )
        if len(node.args) >= 2:
            obj_node = node.args[0]
            attr_node = node.args[1]
            attr_name = attr_node.value if (isinstance(attr_node, ast.Constant) and isinstance(attr_node.value, str)) else None
            if _resolves_to_target_module(obj_node, ctx):
                if attr_name is None or attr_name in ctx.all_target_symbols:
                    return AssertionFinding(
                        code="target_mocked_or_shadowed",
                        severity="error",
                        lineno=node.lineno,
                        message=f"Mocking/monkeypatching target symbol '{attr_name or '<dynamic>'}' on target module is prohibited.",
                    )
            if isinstance(obj_node, ast.Name):
                sym = ctx.target_symbol_aliases.get(obj_node.id)
                if sym in ctx.target_public_classes:
                    return AssertionFinding(
                        code="target_mocked_or_shadowed",
                        severity="error",
                        lineno=node.lineno,
                        message=f"Mocking/monkeypatching target class '{sym}.{attr_name or '<dynamic>'}' is prohibited.",
                    )
                if obj_node.id in target_instances:
                    return AssertionFinding(
                        code="target_mocked_or_shadowed",
                        severity="error",
                        lineno=node.lineno,
                        message=f"Mocking/monkeypatching target instance method '{attr_name or '<dynamic>'}' is prohibited.",
                    )
    else:
        target_arg = node.args[0] if node.args else None
        if target_arg is None:
            for kw in node.keywords:
                if kw.arg == "target":
                    target_arg = kw.value
                    break
        if isinstance(target_arg, ast.Constant) and isinstance(target_arg.value, str):
            if _is_target_mock_string(target_arg.value, ctx):
                return AssertionFinding(
                    code="target_mocked_or_shadowed",
                    severity="error",
                    lineno=node.lineno,
                    message=f"Patching target module or symbol '{target_arg.value}' is prohibited.",
                )
        elif target_arg is not None:
            return AssertionFinding(
                code="target_mocked_or_shadowed",
                severity="error",
                lineno=node.lineno,
                message="Dynamic patch target expression is prohibited in generated tests.",
            )
    return None


def _patch_targets_collaborator(node: ast.Call, ctx: _ImportContext) -> bool:
    """Return True if a patch/monkeypatch call patches a collaborator on target_module or external dep."""
    if not _is_patch_call(node, ctx):
        return False
    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
        return not _is_target_mock_string(node.args[0].value, ctx)
    if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
        if _resolves_to_target_module(node.args[0], ctx):
            return node.args[1].value not in ctx.all_target_symbols
    return True


def _check_unsafe_and_skip_nodes(
    tree: ast.Module,
    ctx: _ImportContext,
    findings: list[AssertionFinding],
) -> None:
    """Scan the entire AST for unsafe imports/calls, denylisted paths, skip/xfail/exit, and shadowing."""
    # 1. Module-level checks: unsafe imports, local shadowing defs/assigns, top-level side effects
    protected_module_names = (
        ctx.all_target_symbols | set(ctx.target_symbol_aliases.keys()) | ctx.target_module_aliases
    )
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not stmt.name.startswith("test_") and not stmt.name.startswith("Test") and stmt.name in protected_module_names:
                ctx.shadowed_symbols.add(stmt.name)
                findings.append(
                    AssertionFinding(
                        code="target_mocked_or_shadowed",
                        severity="error",
                        lineno=stmt.lineno,
                        message=f"Local definition '{stmt.name}' shadows target symbol '{stmt.name}'.",
                    )
                )
        elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            if not _is_skip_or_exit_call(stmt.value, ctx):
                findings.append(
                    AssertionFinding(
                        code="unsafe_test_code",
                        severity="error",
                        lineno=stmt.lineno,
                        message="Top-level executable side-effect call is prohibited in generated test files.",
                    )
                )
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for tgt in targets:
                for assigned_name in _assigned_target_names(tgt):
                    if assigned_name in protected_module_names:
                        ctx.shadowed_symbols.add(assigned_name)
                        findings.append(
                            AssertionFinding(
                                code="target_mocked_or_shadowed",
                                severity="error",
                                lineno=stmt.lineno,
                                message=f"Module-level assignment to '{assigned_name}' shadows target symbol or module.",
                            )
                        )
            val = getattr(stmt, "value", None)
            if val is not None and _contains_top_level_side_effect_call(val, ctx):
                findings.append(
                    AssertionFinding(
                        code="unsafe_test_code",
                        severity="error",
                        lineno=stmt.lineno,
                        message="Top-level I/O or side-effect call in module assignment is prohibited.",
                    )
                )

    # 2. Full AST scan
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in _UNSAFE_IMPORT_MODULES:
                    findings.append(
                        AssertionFinding(
                            code="unsafe_test_code",
                            severity="error",
                            lineno=node.lineno,
                            message=f"Unsafe import '{alias.name}' is prohibited in generated tests.",
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".", 1)[0]
            if root in _UNSAFE_IMPORT_MODULES:
                findings.append(
                    AssertionFinding(
                        code="unsafe_test_code",
                        severity="error",
                        lineno=node.lineno,
                        message=f"Unsafe import from '{node.module}' is prohibited in generated tests.",
                    )
                )
            elif root == "os":
                for alias in node.names:
                    if alias.name in _UNSAFE_OS_ATTRS:
                        findings.append(
                            AssertionFinding(
                                code="unsafe_test_code",
                                severity="error",
                                lineno=node.lineno,
                                message=f"Unsafe import 'from os import {alias.name}' is prohibited.",
                            )
                        )
                    elif alias.name == "_exit":
                        findings.append(
                            AssertionFinding(
                                code="forbidden_skip_or_exit",
                                severity="error",
                                lineno=node.lineno,
                                message="Importing 'os._exit' is prohibited in generated tests.",
                            )
                        )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            if len(val) <= 260 and "\n" not in val:
                if reason := denied_path_reason(val):
                    findings.append(
                        AssertionFinding(
                            code="unsafe_test_code",
                            severity="error",
                            lineno=node.lineno,
                            message=f"Denylisted path reference in test literal ({val!r}): {reason}",
                        )
                    )
                elif " " in val:
                    for token in re.split(r"[\s'\";|&<>()=]+", val):
                        if token and denied_path_reason(token):
                            findings.append(
                                AssertionFinding(
                                    code="unsafe_test_code",
                                    severity="error",
                                    lineno=node.lineno,
                                    message=f"Denylisted path token {token!r} in test literal is prohibited.",
                                )
                            )
                            break
        elif isinstance(node, ast.Call):
            if _is_skip_or_exit_call(node, ctx):
                findings.append(
                    AssertionFinding(
                        code="forbidden_skip_or_exit",
                        severity="error",
                        lineno=node.lineno,
                        message=f"Forbidden skip/xfail/exit call '{_dotted_name(node.func) or ''}' in generated test.",
                    )
                )
            elif unsafe_msg := _unsafe_call_reason(node, ctx):
                findings.append(
                    AssertionFinding(
                        code="unsafe_test_code",
                        severity="error",
                        lineno=node.lineno,
                        message=unsafe_msg,
                    )
                )
        elif isinstance(node, ast.Raise) and node.exc is not None:
            exc_name = _dotted_name(node.exc.func if isinstance(node.exc, ast.Call) else node.exc)
            if exc_name == "SystemExit":
                findings.append(
                    AssertionFinding(
                        code="forbidden_skip_or_exit",
                        severity="error",
                        lineno=node.lineno,
                        message="Raising SystemExit is prohibited in generated tests.",
                    )
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for dec in node.decorator_list:
                if _is_forbidden_skip_decorator(dec, ctx):
                    findings.append(
                        AssertionFinding(
                            code="forbidden_skip_or_exit",
                            severity="error",
                            lineno=dec.lineno,
                            message=f"Forbidden skip/xfail decorator on '{node.name}'.",
                        )
                    )


def _contains_top_level_side_effect_call(node: ast.AST, ctx: _ImportContext) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            dotted = _dotted_name(child.func) or ""
            root = dotted.split(".", 1)[0]
            if root in _TOP_LEVEL_SIDE_EFFECT_ROOTS or dotted in _TOP_LEVEL_SIDE_EFFECT_BUILTINS:
                return True
            if root in ctx.os_aliases or root in ctx.subprocess_aliases:
                return True
            if _unsafe_call_reason(child, ctx) or _is_skip_or_exit_call(child, ctx):
                return True
    return False


def _is_skip_or_exit_call(node: ast.Call, ctx: _ImportContext) -> bool:
    dotted = _dotted_name(node.func)
    if not dotted:
        return False
    if dotted in _EXIT_NAMES or dotted in ctx.sys_exit_aliases:
        return True
    if dotted in ctx.skip_aliases or dotted in ctx.xfail_aliases or dotted in ctx.importorskip_aliases:
        return True
    if any(dotted in {f"{p}.skip", f"{p}.xfail", f"{p}.importorskip", f"{p}.exit"} for p in ctx.pytest_aliases):
        return True
    if any(dotted == f"{s}.exit" for s in ctx.sys_aliases):
        return True
    if any(dotted == f"{o}._exit" for o in ctx.os_aliases) or ctx.os_unsafe_aliases.get(dotted) == "os._exit":
        return True
    return False


def _is_forbidden_skip_decorator(dec: ast.AST, ctx: _ImportContext) -> bool:
    target = dec.func if isinstance(dec, ast.Call) else dec
    dotted = _dotted_name(target)
    if not dotted:
        return False
    if dotted in ctx.skip_aliases or dotted in ctx.xfail_aliases:
        return True
    for p in ctx.pytest_aliases:
        if dotted in {f"{p}.mark.skip", f"{p}.mark.skipif", f"{p}.mark.xfail"}:
            return True
    for m in ctx.mark_aliases:
        if dotted in {f"{m}.skip", f"{m}.skipif", f"{m}.xfail"}:
            return True
    for u in ctx.unittest_aliases:
        if dotted in {f"{u}.skip", f"{u}.skipIf", f"{u}.skipUnless", f"{u}.expectedFailure"}:
            return True
    if dotted in {"unittest.skip", "unittest.skipIf", "unittest.skipUnless", "unittest.expectedFailure"}:
        return True
    return False


def _unsafe_call_reason(node: ast.Call, ctx: _ImportContext) -> str | None:
    dotted = _dotted_name(node.func)
    if not dotted:
        return None
    root = dotted.split(".", 1)[0]
    if dotted in _UNSAFE_BUILTINS or dotted.startswith("builtins.") and dotted.split(".", 1)[1] in _UNSAFE_BUILTINS:
        return f"Unsafe builtin call '{dotted}' is prohibited."
    if root in _UNSAFE_IMPORT_MODULES or root in ctx.subprocess_aliases:
        return f"Unsafe call '{dotted}' is prohibited in generated tests."
    if dotted in ctx.os_unsafe_aliases:
        return f"Unsafe OS call '{ctx.os_unsafe_aliases[dotted]}' is prohibited."
    if any(dotted == f"{o}.{attr}" for o in ctx.os_aliases for attr in _UNSAFE_OS_ATTRS):
        return f"Unsafe OS call '{dotted}' is prohibited."
    if dotted in ctx.import_module_aliases or any(dotted == f"{imp}.import_module" for imp in ctx.importlib_aliases):
        return f"Dynamic import call '{dotted}' is prohibited."
    return None


def _is_pytest_raises_call(node: ast.AST, ctx: _ImportContext) -> ast.Call | None:
    if not isinstance(node, ast.Call):
        return None
    dotted = _dotted_name(node.func)
    if not dotted:
        return None
    if dotted in ctx.raises_aliases or any(dotted == f"{p}.raises" for p in ctx.pytest_aliases):
        return node
    return None


def _extract_raises_exception_info(call: ast.Call) -> tuple[str, bool, bool]:
    """Return `(exception_label, is_overly_broad, has_match)` for a `pytest.raises(...)` call."""
    has_match = any(kw.arg == "match" and kw.value is not None for kw in call.keywords)
    exc_node: ast.AST | None = call.args[0] if call.args else None
    if exc_node is None:
        for kw in call.keywords:
            if kw.arg == "expected_exception":
                exc_node = kw.value
                break
    if exc_node is None:
        return "Unspecified", True, has_match

    if isinstance(exc_node, ast.Tuple):
        labels = [_dotted_name(elt) or ast.unparse(elt) for elt in exc_node.elts]
        label = ", ".join(labels)
        broad = any(lbl in {"Exception", "BaseException", "builtins.Exception", "builtins.BaseException"} for lbl in labels)
        return label or "Tuple", broad, has_match

    label = _dotted_name(exc_node) or ast.unparse(exc_node)
    broad = label in {"Exception", "BaseException", "builtins.Exception", "builtins.BaseException"}
    return label, broad, has_match


def _is_mock_creation(node: ast.AST, ctx: _ImportContext) -> bool:
    if not isinstance(node, ast.Call):
        return False
    dotted = _dotted_name(node.func) or ""
    if dotted in ctx.mock_factory_aliases or dotted in _MOCK_FACTORY_NAMES:
        return True
    if any(dotted == f"{m}.{factory}" for m in ctx.mock_module_aliases for factory in _MOCK_FACTORY_NAMES):
        return True
    if dotted.endswith(".create_autospec") or dotted == "create_autospec":
        return True
    return False


def _match_target_call(
    call: ast.Call,
    ctx: _ImportContext,
    target_instances: dict[str, str],
) -> tuple[list[str], str | None]:
    """Return `(matched_target_symbols, returned_instance_class_if_constructor)`.

    Recognizes direct symbol calls, module-qualified calls, method calls on tracked
    target class instances, and chained constructor-method calls like `Cls(...).method()`.
    """
    func = call.func
    matched: list[str] = []
    instance_cls: str | None = None

    if isinstance(func, ast.Name):
        sym = ctx.target_symbol_aliases.get(func.id)
        if sym and sym not in ctx.shadowed_symbols:
            matched.append(sym)
            if sym in ctx.target_public_classes:
                instance_cls = sym
        return matched, instance_cls

    if isinstance(func, ast.Attribute):
        # Case 1: module.symbol(...)
        if _resolves_to_target_module(func.value, ctx):
            attr = func.attr
            if attr in ctx.all_target_symbols:
                matched.append(attr)
                if attr in ctx.target_public_classes:
                    instance_cls = attr
            return matched, instance_cls

        # Case 2: instance.method(...)
        if isinstance(func.value, ast.Name) and func.value.id in target_instances:
            cls_name = target_instances[func.value.id]
            matched.append(f"{cls_name}.{func.attr}")
            return matched, None

        # Case 3: Cls.classmethod(...) or mod.Cls.classmethod(...)
        if isinstance(func.value, ast.Name):
            cls_sym = ctx.target_symbol_aliases.get(func.value.id)
            if cls_sym in ctx.target_public_classes:
                matched.append(f"{cls_sym}.{func.attr}")
                return matched, None
        elif isinstance(func.value, ast.Attribute) and _resolves_to_target_module(func.value.value, ctx):
            if func.value.attr in ctx.target_public_classes:
                matched.append(f"{func.value.attr}.{func.attr}")
                return matched, None

        # Case 4: Cls(...).method(...) or mod.Cls(...).method(...)
        if isinstance(func.value, ast.Call):
            inner_syms, inner_cls = _match_target_call(func.value, ctx, target_instances)
            if inner_cls:
                matched.extend(inner_syms)
                matched.append(f"{inner_cls}.{func.attr}")
                return matched, None

    return matched, instance_cls


def _collect_fixture_target_returns(tree: ast.Module, ctx: _ImportContext) -> dict[str, str]:
    """Identify @pytest.fixture functions that construct and return a target class instance."""
    fixture_classes: dict[str, str] = {}
    for stmt in tree.body:
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        is_fixture = any(
            (_dotted_name(dec.func if isinstance(dec, ast.Call) else dec) or "").endswith("fixture")
            for dec in stmt.decorator_list
        )
        if not is_fixture:
            continue
        local_instances: dict[str, str] = {}
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Assign) and isinstance(sub.value, ast.Call):
                _, cls = _match_target_call(sub.value, ctx, local_instances)
                if cls:
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Name):
                            local_instances[tgt.id] = cls
            elif isinstance(sub, ast.Return) and sub.value is not None:
                if isinstance(sub.value, ast.Call):
                    _, cls = _match_target_call(sub.value, ctx, local_instances)
                    if cls:
                        fixture_classes[stmt.name] = cls
                elif isinstance(sub.value, ast.Name) and sub.value.id in local_instances:
                    fixture_classes[stmt.name] = local_instances[sub.value.id]
    return fixture_classes


def _assigned_target_names(target: ast.AST) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for elt in target.elts:
            names.extend(_assigned_target_names(elt))
        return names
    return []


def _is_empty_test_body(body: list[ast.stmt]) -> bool:
    for stmt in body:
        if isinstance(stmt, ast.Pass):
            continue
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
            if isinstance(stmt.value.value, str) or stmt.value.value is Ellipsis:
                continue
        return False
    return True


def _is_broad_exception_type(exc_type: ast.AST | None) -> bool:
    if exc_type is None:
        return True
    if isinstance(exc_type, ast.Tuple):
        return any(_is_broad_exception_type(elt) for elt in exc_type.elts)
    dotted = _dotted_name(exc_type)
    return dotted in {
        "Exception",
        "BaseException",
        "AssertionError",
        "builtins.Exception",
        "builtins.BaseException",
        "builtins.AssertionError",
    }


def _static_const_truthiness(node: ast.AST) -> bool | None:
    """Return True/False if `node` is a constant literal/unary expression, else None."""
    try:
        val = ast.literal_eval(node)
        return bool(val)
    except (ValueError, SyntaxError):
        pass
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        inner = _static_const_truthiness(node.operand)
        return (not inner) if inner is not None else None
    return None


def _handler_reraises_or_asserts_exc(handler: ast.ExceptHandler, ctx: _ImportContext) -> bool:
    for node in ast.walk(handler):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            dotted = _dotted_name(node.func) or ""
            if dotted == "pytest.fail" or any(dotted == f"{p}.fail" for p in ctx.pytest_aliases):
                return True
        if isinstance(node, ast.Assert) and handler.name:
            if handler.name in _expr_names(node.test):
                return True
    return False


def _symbol_matches_filter(called_sym: str, allowed_filter: set[str] | None) -> bool:
    if allowed_filter is None:
        return True
    if called_sym in allowed_filter:
        return True
    if "." in called_sym:
        cls_name = called_sym.split(".", 1)[0]
        if cls_name in allowed_filter:
            return True
    return False


@dataclass
class _FlowState:
    target_derived: set[str] = field(default_factory=set)
    target_instances: dict[str, str] = field(default_factory=dict)
    mock_vars: set[str] = field(default_factory=set)
    patched_or_passed_mocks: set[str] = field(default_factory=set)
    alias_origin: dict[str, str] = field(default_factory=dict)
    target_calls: list[str] = field(default_factory=list)
    assert_count: int = 0
    valid_asserts: int = 0
    raises_checked: list[str] = field(default_factory=list)
    findings: list[AssertionFinding] = field(default_factory=list)


def _check_test_function(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    *,
    test_display_name: str,
    ctx: _ImportContext,
    fixture_classes: dict[str, str],
    allowed_filter: set[str] | None,
) -> FunctionAssertionReport:
    state = _FlowState()

    # Seed fixture parameters that construct target class instances.
    all_params = [*fn_node.args.posonlyargs, *fn_node.args.args, *fn_node.args.kwonlyargs]
    for param in all_params:
        if param.arg in fixture_classes:
            cls_name = fixture_classes[param.arg]
            state.target_instances[param.arg] = cls_name
            state.target_derived.add(param.arg)

    positional = [*fn_node.args.posonlyargs, *fn_node.args.args]
    mock_index = int(bool(positional and positional[0].arg in {"self", "cls"}))
    for decorator in reversed(fn_node.decorator_list):
        if not isinstance(decorator, ast.Call) or not _is_patch_call(decorator, ctx):
            continue
        if finding := _check_patch_or_monkeypatch_call(decorator, ctx, state.target_instances):
            finding.test_name = test_display_name
            state.findings.append(finding)
        name = _dotted_name(decorator.func) or ""
        argument_count = 2 if name.endswith(".object") else 1
        if len(decorator.args) > argument_count or any(kw.arg == "new" for kw in decorator.keywords):
            continue
        if mock_index < len(positional):
            name = positional[mock_index].arg
            mock_index += 1
            state.target_instances.pop(name, None)
            state.target_derived.discard(name)
            state.mock_vars.add(name)
            if _patch_targets_collaborator(decorator, ctx):
                state.patched_or_passed_mocks.add(name)

    if _is_empty_test_body(fn_node.body):
        state.findings.append(
            AssertionFinding(
                code="empty_test",
                severity="error",
                test_name=test_display_name,
                lineno=fn_node.lineno,
                message=f"Test '{test_display_name}' has an empty/pass/ellipsis/docstring-only body.",
            )
        )
        return FunctionAssertionReport(
            test_name=test_display_name,
            lineno=fn_node.lineno,
            target_calls=[],
            assert_count=0,
            raises_checked=[],
            passed=False,
            findings=state.findings,
        )

    def add_target_call(sym: str) -> None:
        if sym not in state.target_calls:
            state.target_calls.append(sym)

    def expr_has_target_call(expr: ast.AST) -> bool:
        found = False
        for sub in ast.walk(expr):
            if isinstance(sub, ast.Call):
                syms, _ = _match_target_call(sub, ctx, state.target_instances)
                if syms:
                    found = True
        return found

    def expr_is_target_derived(expr: ast.AST) -> bool:
        if expr_has_target_call(expr):
            return True
        names = _expr_names(expr)
        return any(n in state.target_derived and n not in state.mock_vars for n in names)

    def expr_is_mock_only(expr: ast.AST) -> bool:
        if expr_has_target_call(expr):
            return False
        names = _expr_names(expr)
        if not names:
            return False
        has_mock = any(n in state.mock_vars for n in names)
        has_target = any(n in state.target_derived and n not in state.mock_vars for n in names)
        return has_mock and not has_target

    def inspect_expr_calls(expr: ast.AST) -> None:
        """Scan an expression for dynamic target calls, target mocking, target calls, and mutated args."""
        for sub in ast.walk(expr):
            if not isinstance(sub, ast.Call):
                continue

            # Dynamic getattr(target_mod, var) / globals()[...] / locals()[...]
            if isinstance(sub.func, ast.Name) and sub.func.id == "getattr":
                if sub.args and _resolves_to_target_module(sub.args[0], ctx):
                    if len(sub.args) < 2 or not (
                        isinstance(sub.args[1], ast.Constant) and isinstance(sub.args[1].value, str)
                    ):
                        state.findings.append(
                            AssertionFinding(
                                code="unsupported_dynamic_call",
                                severity="error",
                                test_name=test_display_name,
                                lineno=sub.lineno,
                                message="Dynamic getattr() lookup on target module cannot be statically verified.",
                            )
                        )
            elif isinstance(sub.func, ast.Subscript) and isinstance(sub.func.value, ast.Call):
                inner_name = _dotted_name(sub.func.value.func)
                if inner_name in {"globals", "locals"}:
                    state.findings.append(
                        AssertionFinding(
                            code="unsupported_dynamic_call",
                            severity="error",
                            test_name=test_display_name,
                            lineno=sub.lineno,
                            message=f"Dynamic {inner_name}()[...] call cannot be statically verified.",
                        )
                    )

            # Mocking / monkeypatching check
            if patch_finding := _check_patch_or_monkeypatch_call(sub, ctx, state.target_instances):
                patch_finding.test_name = test_display_name
                state.findings.append(patch_finding)

            # Target calls & mutated argument propagation
            syms, _ = _match_target_call(sub, ctx, state.target_instances)
            if syms:
                for sym in syms:
                    add_target_call(sym)
                # Arguments passed into a target call may be mutated in place (e.g. list/dict/Path).
                for arg in sub.args:
                    if isinstance(arg, ast.Name):
                        if arg.id in state.mock_vars:
                            state.patched_or_passed_mocks.add(arg.id)
                        else:
                            state.target_derived.add(arg.id)
                for kw in sub.keywords:
                    if isinstance(kw.value, ast.Name):
                        if kw.value.id in state.mock_vars:
                            state.patched_or_passed_mocks.add(kw.value.id)
                        else:
                            state.target_derived.add(kw.value.id)

            # Collaborator mock.assert_called* verification after a real target call
            if isinstance(sub.func, ast.Attribute) and sub.func.attr in _MOCK_ASSERT_METHODS:
                if isinstance(sub.func.value, ast.Name):
                    mock_name = sub.func.value.id
                    if state.target_calls and mock_name in state.patched_or_passed_mocks:
                        state.valid_asserts += 1
                    elif not state.target_calls or mock_name not in state.patched_or_passed_mocks:
                        state.findings.append(
                            AssertionFinding(
                                code="mock_only_assertion",
                                severity="error",
                                test_name=test_display_name,
                                lineno=sub.lineno,
                                message=f"Mock assertion '{mock_name}.{sub.func.attr}(...)' is not tied to a target call.",
                            )
                        )

    def clear_var(name: str) -> None:
        state.target_derived.discard(name)
        state.target_instances.pop(name, None)
        state.mock_vars.discard(name)
        state.patched_or_passed_mocks.discard(name)
        state.alias_origin.pop(name, None)

    def check_assert_stmt(stmt: ast.Assert) -> None:
        state.assert_count += 1
        inspect_expr_calls(stmt.test)
        if stmt.msg is not None:
            inspect_expr_calls(stmt.msg)

        test_expr = stmt.test
        if error := constant_assertion_error(test_expr):
            state.findings.append(
                AssertionFinding(
                    code="constant_assertion",
                    severity="error",
                    test_name=test_display_name,
                    lineno=stmt.lineno,
                    message=error,
                )
            )
            return

        # 2. Comparisons: reflexive / identical call tautology / self-assigned expected
        if isinstance(test_expr, ast.Compare) and len(test_expr.comparators) >= 1:
            sides = [test_expr.left, *test_expr.comparators]
            for left_expr, right_expr in zip(sides, sides[1:]):
                if ast.dump(left_expr) == ast.dump(right_expr):
                    if _expr_contains_call(left_expr):
                        state.findings.append(
                            AssertionFinding(
                                code="identical_call_tautology",
                                severity="error",
                                test_name=test_display_name,
                                lineno=stmt.lineno,
                                message=f"Identical-call tautology '{ast.unparse(test_expr)}' always compares a call to itself.",
                            )
                        )
                    else:
                        state.findings.append(
                            AssertionFinding(
                                code="reflexive_assertion",
                                severity="error",
                                test_name=test_display_name,
                                lineno=stmt.lineno,
                                message=f"Reflexive assertion '{ast.unparse(test_expr)}' compares an expression to itself.",
                            )
                        )
                    return

                if isinstance(left_expr, ast.Name) and isinstance(right_expr, ast.Name):
                    l_origin = state.alias_origin.get(left_expr.id, left_expr.id)
                    r_origin = state.alias_origin.get(right_expr.id, right_expr.id)
                    if left_expr.id != right_expr.id and l_origin == r_origin:
                        state.findings.append(
                            AssertionFinding(
                                code="self_assigned_expected",
                                severity="error",
                                test_name=test_display_name,
                                lineno=stmt.lineno,
                                message=(
                                    f"Tautological assertion '{ast.unparse(test_expr)}': "
                                    f"'{left_expr.id}' and '{right_expr.id}' share the same unverified value."
                                ),
                            )
                        )
                        return

        # 3. Mock-only assertion
        if expr_is_mock_only(test_expr):
            # Allow asserting on a patched/passed collaborator mock ONLY if target was already called
            # and we already have a target check; otherwise flag mock_only_assertion.
            names = _expr_names(test_expr)
            if not (state.target_calls and any(n in state.patched_or_passed_mocks for n in names)):
                state.findings.append(
                    AssertionFinding(
                        code="mock_only_assertion",
                        severity="error",
                        test_name=test_display_name,
                        lineno=stmt.lineno,
                        message=f"Assertion '{ast.unparse(test_expr)}' checks only a mock rather than target behavior.",
                    )
                )
                return

        # 4. Target-derived validity check
        if expr_is_target_derived(test_expr):
            state.valid_asserts += 1

    def walk_statements(stmts: list[ast.stmt], *, in_inner_fn: bool = False) -> None:
        for stmt in stmts:
            # Skip analyzing inner helper def's return as an early return of the test itself,
            # though still check for shadowing.
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                protected_names = (
                    ctx.all_target_symbols
                    | set(ctx.target_symbol_aliases.keys())
                    | ctx.target_module_aliases
                )
                if stmt.name in protected_names:
                    state.findings.append(
                        AssertionFinding(
                            code="target_mocked_or_shadowed",
                            severity="error",
                            test_name=test_display_name,
                            lineno=stmt.lineno,
                            message=f"Local definition '{stmt.name}' inside test shadows target symbol.",
                        )
                    )
                walk_statements(stmt.body, in_inner_fn=True)
                continue

            if isinstance(stmt, ast.Return):
                if not in_inner_fn and state.valid_asserts == 0 and not state.raises_checked:
                    state.findings.append(
                        AssertionFinding(
                            code="early_return_bypass",
                            severity="error",
                            test_name=test_display_name,
                            lineno=stmt.lineno,
                            message="Early 'return' before any valid assertion or pytest.raises check bypasses testing.",
                        )
                    )
                if stmt.value is not None:
                    inspect_expr_calls(stmt.value)
                continue

            if isinstance(stmt, ast.Assert):
                check_assert_stmt(stmt)
                continue

            if isinstance(stmt, ast.Assign):
                # Check direct attribute overwrite on target module or class (target_mod.fn = ...)
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Attribute):
                        if _resolves_to_target_module(tgt.value, ctx) and tgt.attr in ctx.all_target_symbols:
                            state.findings.append(
                                AssertionFinding(
                                    code="target_mocked_or_shadowed",
                                    severity="error",
                                    lineno=stmt.lineno,
                                    test_name=test_display_name,
                                    message=f"Overwriting target symbol '{tgt.attr}' on target module is prohibited.",
                                )
                            )
                        elif isinstance(tgt.value, ast.Name) and (
                            ctx.target_symbol_aliases.get(tgt.value.id) in ctx.target_public_classes
                            or tgt.value.id in state.target_instances
                        ):
                            state.findings.append(
                                AssertionFinding(
                                    code="target_mocked_or_shadowed",
                                    severity="error",
                                    lineno=stmt.lineno,
                                    test_name=test_display_name,
                                    message=f"Overwriting target class/instance attribute '{tgt.attr}' is prohibited.",
                                )
                            )
                    elif isinstance(tgt, ast.Name) and tgt.id in ctx.target_symbol_aliases:
                        state.findings.append(
                            AssertionFinding(
                                code="target_mocked_or_shadowed",
                                severity="error",
                                lineno=stmt.lineno,
                                test_name=test_display_name,
                                message=f"Reassigning imported target symbol '{tgt.id}' is prohibited.",
                            )
                        )

                inspect_expr_calls(stmt.value)
                is_derived = expr_is_target_derived(stmt.value)
                is_mock = _is_mock_creation(stmt.value, ctx) or expr_is_mock_only(stmt.value)
                rhs_ctor_cls: str | None = None
                if isinstance(stmt.value, ast.Call):
                    _, rhs_ctor_cls = _match_target_call(stmt.value, ctx, state.target_instances)

                for tgt in stmt.targets:
                    for name in _assigned_target_names(tgt):
                        if is_mock and not is_derived:
                            clear_var(name)
                            state.mock_vars.add(name)
                        elif is_derived:
                            old_alias = (
                                state.alias_origin.get(stmt.value.id, stmt.value.id)
                                if isinstance(stmt.value, ast.Name)
                                else None
                            )
                            clear_var(name)
                            state.target_derived.add(name)
                            if rhs_ctor_cls:
                                state.target_instances[name] = rhs_ctor_cls
                            elif isinstance(stmt.value, ast.Name) and stmt.value.id in state.target_instances:
                                state.target_instances[name] = state.target_instances[stmt.value.id]
                            if old_alias is not None:
                                state.alias_origin[name] = old_alias
                        else:
                            clear_var(name)
                continue

            if isinstance(stmt, ast.AnnAssign):
                if stmt.value is not None:
                    inspect_expr_calls(stmt.value)
                    is_derived = expr_is_target_derived(stmt.value)
                    is_mock = _is_mock_creation(stmt.value, ctx) or expr_is_mock_only(stmt.value)
                    rhs_ctor_cls = None
                    if isinstance(stmt.value, ast.Call):
                        _, rhs_ctor_cls = _match_target_call(stmt.value, ctx, state.target_instances)
                    for name in _assigned_target_names(stmt.target):
                        if is_mock and not is_derived:
                            clear_var(name)
                            state.mock_vars.add(name)
                        elif is_derived:
                            old_alias = (
                                state.alias_origin.get(stmt.value.id, stmt.value.id)
                                if isinstance(stmt.value, ast.Name)
                                else None
                            )
                            clear_var(name)
                            state.target_derived.add(name)
                            if rhs_ctor_cls:
                                state.target_instances[name] = rhs_ctor_cls
                            if old_alias is not None:
                                state.alias_origin[name] = old_alias
                        else:
                            clear_var(name)
                continue

            if isinstance(stmt, ast.AugAssign):
                inspect_expr_calls(stmt.value)
                if isinstance(stmt.target, ast.Name):
                    if expr_is_target_derived(stmt.value):
                        state.target_derived.add(stmt.target.id)
                continue

            if isinstance(stmt, (ast.With, ast.AsyncWith)):
                raises_items: list[tuple[str, bool, bool, str | None, int]] = []
                for item in stmt.items:
                    inspect_expr_calls(item.context_expr)
                    if raises_call := _is_pytest_raises_call(item.context_expr, ctx):
                        exc_label, is_broad, has_match = _extract_raises_exception_info(raises_call)
                        var_name = item.optional_vars.id if isinstance(item.optional_vars, ast.Name) else None
                        raises_items.append((exc_label, is_broad, has_match, var_name, raises_call.lineno))
                    elif isinstance(item.context_expr, ast.Call) and _patch_targets_collaborator(item.context_expr, ctx):
                        if item.optional_vars is not None:
                            for name in _assigned_target_names(item.optional_vars):
                                clear_var(name)
                                state.mock_vars.add(name)
                                state.patched_or_passed_mocks.add(name)
                    elif item.optional_vars is not None:
                        is_derived = expr_is_target_derived(item.context_expr)
                        ctx_cls: str | None = None
                        if isinstance(item.context_expr, ast.Call):
                            _, ctx_cls = _match_target_call(item.context_expr, ctx, state.target_instances)
                        for name in _assigned_target_names(item.optional_vars):
                            clear_var(name)
                            if is_derived:
                                state.target_derived.add(name)
                            if ctx_cls:
                                state.target_instances[name] = ctx_cls

                calls_before = len(state.target_calls)
                calls_inside: list[str] = []
                # Track calls inside the with-body accurately (even if already called earlier).
                for body_node in stmt.body:
                    for sub in ast.walk(body_node):
                        if isinstance(sub, ast.Call):
                            syms, _ = _match_target_call(sub, ctx, state.target_instances)
                            calls_inside.extend(syms)

                walk_statements(stmt.body, in_inner_fn=in_inner_fn)

                for exc_label, is_broad, has_match, var_name, r_lineno in raises_items:
                    if not calls_inside and len(state.target_calls) == calls_before:
                        state.findings.append(
                            AssertionFinding(
                                code="no_target_call",
                                severity="error",
                                test_name=test_display_name,
                                lineno=r_lineno,
                                message="pytest.raises(...) block does not invoke any target symbol.",
                            )
                        )
                    if exc_label in {"BaseException", "builtins.BaseException"} or (
                        is_broad and not has_match and var_name is None
                    ):
                        state.findings.append(
                            AssertionFinding(
                                code="overly_broad_raises",
                                severity="error",
                                test_name=test_display_name,
                                lineno=r_lineno,
                                message=f"pytest.raises({exc_label}) is too broad without a specific exception or match/exc_info check.",
                            )
                        )
                    elif calls_inside:
                        if var_name is not None:
                            state.target_derived.add(var_name)
                            # Verify exc_info is actually checked in a subsequent assert unless match= is set.
                            exc_asserted = _var_referenced_in_following_asserts(fn_node.body, stmt, var_name)
                            if not exc_asserted and not has_match:
                                state.findings.append(
                                    AssertionFinding(
                                        code="unused_exc_info",
                                        severity="error",
                                        test_name=test_display_name,
                                        lineno=r_lineno,
                                        message=f"Bound exception info '{var_name}' is never asserted on after pytest.raises.",
                                    )
                                )
                            else:
                                state.raises_checked.append(exc_label)
                        else:
                            state.raises_checked.append(exc_label)
                continue

            if isinstance(stmt, (ast.For, ast.AsyncFor)):
                inspect_expr_calls(stmt.iter)
                iter_derived = expr_is_target_derived(stmt.iter)
                for name in _assigned_target_names(stmt.target):
                    clear_var(name)
                    if iter_derived:
                        state.target_derived.add(name)
                walk_statements(stmt.body, in_inner_fn=in_inner_fn)
                walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                continue

            if isinstance(stmt, ast.If):
                inspect_expr_calls(stmt.test)
                cond_truth = _static_const_truthiness(stmt.test)
                if cond_truth is False:
                    walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                elif cond_truth is True:
                    walk_statements(stmt.body, in_inner_fn=in_inner_fn)
                else:
                    walk_statements(stmt.body, in_inner_fn=in_inner_fn)
                    walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                continue

            if isinstance(stmt, ast.While):
                inspect_expr_calls(stmt.test)
                if _static_const_truthiness(stmt.test) is False:
                    walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                else:
                    walk_statements(stmt.body, in_inner_fn=in_inner_fn)
                    walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                continue

            if isinstance(stmt, ast.Try) or (hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar)):
                walk_statements(stmt.body, in_inner_fn=in_inner_fn)
                for handler in stmt.handlers:
                    if _is_broad_exception_type(handler.type) and not _handler_reraises_or_asserts_exc(handler, ctx):
                        state.findings.append(
                            AssertionFinding(
                                code="swallowed_exception",
                                severity="error",
                                test_name=test_display_name,
                                lineno=handler.lineno,
                                message="Catch-all except block swallows exceptions without re-raising or asserting on the exception.",
                            )
                        )
                    if handler.name:
                        clear_var(handler.name)
                        state.target_derived.add(handler.name)
                    walk_statements(handler.body, in_inner_fn=in_inner_fn)
                walk_statements(stmt.orelse, in_inner_fn=in_inner_fn)
                walk_statements(stmt.finalbody, in_inner_fn=in_inner_fn)
                continue

            if isinstance(stmt, ast.Match):
                inspect_expr_calls(stmt.subject)
                for case in stmt.cases:
                    if case.guard:
                        inspect_expr_calls(case.guard)
                    walk_statements(case.body, in_inner_fn=in_inner_fn)
                continue

            # Generic statement (Expr, Raise, Delete, etc.)
            inspect_expr_calls(stmt)

    walk_statements(fn_node.body)

    # Check target call presence & target_symbols filter
    matching_calls = [c for c in state.target_calls if _symbol_matches_filter(c, allowed_filter)]
    if not state.target_calls:
        state.findings.append(
            AssertionFinding(
                code="no_target_call",
                severity="error",
                test_name=test_display_name,
                lineno=fn_node.lineno,
                message=f"Test '{test_display_name}' never invokes any target symbol from '{ctx.target_module}'.",
            )
        )
    elif not matching_calls:
        state.findings.append(
            AssertionFinding(
                code="target_symbol_not_exercised",
                severity="error",
                test_name=test_display_name,
                lineno=fn_node.lineno,
                message=(
                    f"Test '{test_display_name}' invokes {state.target_calls}, "
                    f"which does not cover requested target_symbols {sorted(allowed_filter or ())}."
                ),
            )
        )
    elif state.valid_asserts == 0 and not state.raises_checked:
        state.findings.append(
            AssertionFinding(
                code="missing_target_assertion",
                severity="error",
                test_name=test_display_name,
                lineno=fn_node.lineno,
                message=(
                    f"Test '{test_display_name}' invokes target symbol(s) {state.target_calls} "
                    "but has no valid assertion or pytest.raises check tied to the target call."
                ),
            )
        )

    passed = (
        not any(f.severity == "error" for f in state.findings)
        and len(matching_calls) > 0
        and (state.valid_asserts > 0 or len(state.raises_checked) > 0)
    )
    return FunctionAssertionReport(
        test_name=test_display_name,
        lineno=fn_node.lineno,
        target_calls=state.target_calls,
        assert_count=state.assert_count,
        raises_checked=state.raises_checked,
        passed=passed,
        findings=state.findings,
    )


def _var_referenced_in_following_asserts(
    fn_body: list[ast.stmt],
    with_stmt: ast.stmt,
    var_name: str,
) -> bool:
    cutoff_line = getattr(with_stmt, "end_lineno", None) or with_stmt.lineno
    for stmt in fn_body:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Assert) and node.lineno > cutoff_line and var_name in _expr_names(node.test):
                return True
    return False


def constant_assertion_error(expression: ast.AST) -> str | None:
    """Share the constant-assertion guard across generated-test entry points."""
    rendered = ast.unparse(expression)
    if _is_constant_only_expr(expression):
        return f"Constant assertion '{rendered}' does not verify target behavior."
    if isinstance(expression, ast.BoolOp):
        if isinstance(expression.op, ast.Or) and any(
                _static_const_truthiness(value) is True for value in expression.values):
            return f"Disjunctive tautology '{rendered}' short-circuits to True."
        if isinstance(expression.op, ast.And) and any(
                _static_const_truthiness(value) is False for value in expression.values):
            return f"Conjunctive falsy constant '{rendered}' always evaluates to False."
    return None


def check_generated_test_source(
    source: str,
    analysis: ModuleASTAnalysis,
    *,
    target_symbols: list[str] | None = None,
) -> AssertionCheckResult:
    """Run static AST and sequential statement dataflow quality checks on generated pytest source."""
    try:
        tree = ast.parse(source, filename=analysis.generated_test_path)
    except SyntaxError as exc:
        return AssertionCheckResult(
            passed=False,
            test_count=0,
            valid_test_count=0,
            function_reports=[],
            findings=[
                AssertionFinding(
                    code="syntax_error",
                    severity="error",
                    lineno=exc.lineno,
                    message=f"Syntax error in generated test code at line {exc.lineno}: {exc.msg}",
                )
            ],
        )

    ctx = _build_import_context(tree, analysis)
    module_findings: list[AssertionFinding] = []
    _check_unsafe_and_skip_nodes(tree, ctx, module_findings)
    fixture_classes = _collect_fixture_target_returns(tree, ctx)

    test_entries: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]] = []
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name.startswith("test_"):
            test_entries.append((stmt, stmt.name))
        elif isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
            for member in stmt.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)) and member.name.startswith("test_"):
                    test_entries.append((member, f"{stmt.name}.{member.name}"))

    if not test_entries:
        module_findings.append(
            AssertionFinding(
                code="no_tests_found",
                severity="error",
                message="Generated test file contains zero 'test_*' functions.",
            )
        )
        return AssertionCheckResult(
            passed=False,
            test_count=0,
            valid_test_count=0,
            function_reports=[],
            findings=module_findings,
        )

    allowed_filter = set(target_symbols) if target_symbols else None
    reports: list[FunctionAssertionReport] = []
    all_findings: list[AssertionFinding] = list(module_findings)

    for fn_node, display_name in test_entries:
        report = _check_test_function(
            fn_node,
            test_display_name=display_name,
            ctx=ctx,
            fixture_classes=fixture_classes,
            allowed_filter=allowed_filter,
        )
        reports.append(report)
        all_findings.extend(report.findings)

    valid_count = sum(1 for r in reports if r.passed)
    overall_passed = (
        len(reports) > 0
        and valid_count == len(reports)
        and not any(f.severity == "error" for f in all_findings)
    )
    return AssertionCheckResult(
        passed=overall_passed,
        test_count=len(reports),
        valid_test_count=valid_count,
        function_reports=reports,
        findings=all_findings,
    )
