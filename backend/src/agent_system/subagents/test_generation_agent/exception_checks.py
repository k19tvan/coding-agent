"""Strengthen generated exception-only tests before the regular validation gates."""
from __future__ import annotations

import ast
import re


def explicit_exception_checks(source: str, exception_types: set[str]) -> str:
    """Assert the exact declared type instead of accepting arbitrary subclasses.

    Only transform simple, unambiguous pytest.raises statements. Keep the call,
    exception match, body, and any existing assertions intact. Do not try to
    repair invalid syntax or replace the assertion quality checker here.
    """
    try:
        tree = ast.parse(source)
    except (ValueError, SyntaxError):
        return source
    declared = exception_types - {"BaseException", "Exception", "Warning", "AssertionError"}
    if not declared:
        return source
    lines = source.splitlines(keepends=True)
    edits = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.name.startswith("test_"):
            continue
        if any(isinstance(n, ast.Assert) for n in ast.walk(fn)):
            continue
        for node in fn.body:
            if not isinstance(node, ast.With) or len(node.items) != 1:
                continue
            ctx = node.items[0]
            call = ctx.context_expr
            if not (isinstance(call, ast.Call) and ast.unparse(call.func) == "pytest.raises"
                    and len(call.args) == 1 and isinstance(call.args[0], ast.Name)
                    and call.args[0].id in declared and call.end_lineno == node.lineno
                    and node.body[0].lineno > node.lineno):
                continue
            line = lines[node.lineno - 1]
            pad = line[:len(line) - len(line.lstrip())]
            if ctx.optional_vars is None:
                if not line.encode()[call.end_col_offset:].lstrip().startswith(b":"):
                    continue
                name = f"_caught_{node.lineno}"
                if re.search(rf"\b{name}\b", source):
                    continue
                raw = line.encode("utf-8")
                offset = call.end_col_offset
                line = (raw[:offset] + f" as {name}".encode() + raw[offset:]).decode("utf-8")
            elif isinstance(ctx.optional_vars, ast.Name):
                name = ctx.optional_vars.id
            else:
                continue
            assertion = f"{pad}assert {name}.type is {call.args[0].id}\n"
            edits.append((node.lineno - 1, line, node.end_lineno, assertion))
    for start, header, end, assertion in reversed(sorted(edits)):
        lines[start] = header
        if not lines[end - 1].endswith("\n"):
            lines[end - 1] += "\n"
        lines.insert(end, assertion)
    result = "".join(lines)
    if edits:
        try:
            ast.parse(result)
        except (ValueError, SyntaxError):
            return source
    return result
