"""Find top-level imports broken by a renamed public Python function."""

import ast
from pathlib import PurePosixPath


def module_name(path):
    parts = list(PurePosixPath(path).with_suffix("").parts)
    if "src" in parts:
        parts = parts[len(parts) - parts[::-1].index("src"):]
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts) if parts and all(part.isidentifier() for part in parts) else None


def _parse(source):
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None


def renamed_function(before, after, added_lines):
    old, new = _parse(before), _parse(after)
    if old is None or new is None:
        return None
    function_types = (ast.FunctionDef, ast.AsyncFunctionDef)
    previous = {n.name for n in old.body if isinstance(n, function_types)}
    current = {n.name: n.lineno for n in new.body if isinstance(n, function_types)}
    removed, added = previous - current.keys(), current.keys() - previous
    if len(removed) != 1 or len(added) != 1 or "__getattr__" in current:
        return None
    original, replacement = removed.pop(), added.pop()
    if original.startswith("_") or current[replacement] not in added_lines:
        return None
    # Follow conditional shims, but don't mistake local bindings for module exports.
    definitions = (*function_types, ast.ClassDef)
    pending = list(new.body)
    while pending:
        node = pending.pop()
        if (isinstance(node, ast.Name) and node.id == original and isinstance(node.ctx, ast.Store)
                or isinstance(node, ast.alias) and (node.asname or node.name) in {original, "*"}
                or isinstance(node, definitions) and node.name == original):
            return None
        if isinstance(node, definitions) or isinstance(node, ast.Lambda):
            # A nested scope can still publish a compatibility alias via global.
            if any(isinstance(n, ast.Global) and original in n.names for n in ast.walk(node)):
                return None
        else:
            pending.extend(ast.iter_child_nodes(node))
    return original, replacement, current[replacement]


def import_line(source, consumer_module, producer_module, name, *, package=False):
    tree = _parse(source)
    if tree is None or not consumer_module:
        return None
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        module = node.module or ""
        if node.level:
            parts = consumer_module.split(".")
            if not package:
                parts.pop()
            if node.level > len(parts):
                continue
            module = ".".join(parts[:len(parts) - node.level + 1] + ([module] if module else []))
        if module == producer_module:
            for alias in node.names:
                if alias.name == name:
                    return alias.lineno
    return None
