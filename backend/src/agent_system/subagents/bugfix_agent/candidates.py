"""Small repair candidates derived from guarded source and actual pytest failures."""

import ast

from .contracts import LocatedContext, RangeReplacement, TestRun


def _receiver(node: ast.Call) -> tuple[str, list[int]] | None:
    """Find the local list and literal subscripts in a write to its last element."""
    if not isinstance(node.func, ast.Attribute) or node.func.attr != "append":
        return None
    target = node.func.value
    slots = []
    while isinstance(target, ast.Subscript):
        try:
            index = ast.literal_eval(target.slice)
        except (ValueError, TypeError):
            return None
        if type(index) is not int:
            return None
        slots.append(index)
        target = target.value
    if not isinstance(target, ast.Name) or not slots or slots.pop() != -1:
        return None
    return target.id, slots[::-1]


def _initializers(scope, name: str, slots: list[int], before: int) -> set[str]:
    """Reuse an observed literal that provides a list at the required position."""
    candidates = set()
    for call in ast.walk(scope):
        if not (isinstance(call, ast.Call) and call.lineno < before and len(call.args) == 1
                and isinstance(call.func, ast.Attribute) and call.func.attr == "append"
                and isinstance(call.func.value, ast.Name) and call.func.value.id == name):
            continue
        if call.keywords or len(list(ast.walk(call.args[0]))) > 30:
            continue
        try:
            value = ast.literal_eval(call.args[0])
            for i in slots:
                if not isinstance(value, (list, tuple)):
                    break
                value = value[i]
            else:
                if isinstance(value, list) and not value:
                    candidates.add(ast.unparse(call))
        except (ValueError, TypeError, IndexError, KeyError):
            continue
    return candidates


def missing_group(context: LocatedContext, run: TestRun, suspects: list[str]) -> RangeReplacement | None:
    """Materialize a lazy initialization only at the observed failing write.

    The collection must start empty in this function and another branch must
    show one unambiguous, side-effect-free initializer for the same shape.
    """
    for ref in run.source_locations:
        if not any("IndexError" in failure and failure.endswith(f" at {ref}") for failure in run.failures):
            continue
        path, _, number = ref.rpartition(":L")
        if path not in suspects or path not in context.indexed_files or not number.isdecimal():
            continue
        source = context.indexed_files[path]
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        line = int(number)
        funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and n.lineno <= line <= n.end_lineno]
        if not funcs:
            continue
        scope = min(funcs, key=lambda n: n.end_lineno - n.lineno)
        nodes = list(ast.walk(scope))
        if any(n is not scope and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in nodes):
            continue
        for stmt in nodes:
            if not (isinstance(stmt, ast.Expr) and stmt.lineno == stmt.end_lineno == line
                    and isinstance(stmt.value, ast.Call)):
                continue
            receiver = _receiver(stmt.value)
            if receiver is None:
                continue
            name, slots = receiver
            if not any(isinstance(n, ast.Assign) and n.lineno < line and isinstance(n.value, ast.List)
                       and not n.value.elts and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)
                       for n in nodes):
                continue
            initializers = _initializers(scope, name, slots, line)
            if len(initializers) != 1:
                continue
            original = source.splitlines()[line - 1]
            indent = original[:len(original) - len(original.lstrip())]
            if not indent or "\t" in indent:
                continue
            return RangeReplacement(path=path, start_line=line, after=[
                f"{indent}if not {name}:", f"{indent}    {initializers.pop()}", original,
            ])
    return None
