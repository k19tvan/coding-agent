"""Deterministic Python checks. Source is parsed as data and never imported."""

import ast
from pathlib import PurePosixPath
import re
from textwrap import dedent

from .contracts import Finding
from .diff import FileChange


_SECRET_NAME = re.compile(r"(?:password|passwd|secret|api_?key|access_?token|auth_?token|^token$)", re.I)
_RULES = {
    "hardcoded-secret": ("high", "A credential is assigned a nonempty string literal.", "Load the credential from configuration or a secret store."),
    "dynamic-evaluation": ("high", "Dynamic evaluation executes a string as Python.", "Use a parser or an explicit dispatch table."),
    "shell-execution": ("high", "The subprocess enables shell interpretation.", "Pass an argument list and disable the shell."),
    "sql-construction": ("high", "The query passed to the database is assembled from values.", "Bind values through the database driver's parameters."),
    "zero-division": ("high", "This operation uses a literal zero divisor.", "Handle the zero case or correct the divisor."),
    "index-bound": ("high", "The loop can index the sequence at its length.", "Iterate over the sequence or stop before its length."),
    "function-naming": ("low", "The function name conflicts with the repository's snake_case convention.", "Rename the function and update its callers."),
    "class-naming": ("low", "The class name conflicts with the repository's PascalCase convention.", "Use a PascalCase class name."),
    "missing-test": ("medium", "New behavior has no corresponding test change in this diff.", "Add a test covering the new function and its boundary behavior."),
}


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    return ""


def _literal(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)) and bool(node.value)


def _built_query(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.FormattedValue) for part in node.values)
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Attribute) and node.func.attr == "format"
    return isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod))


def _index_overrun(node: ast.For) -> bool:
    call = node.iter
    if not (isinstance(call, ast.Call) and _name(call.func) == "range" and len(call.args) == 1):
        return False
    bound = call.args[0]
    if not (isinstance(bound, ast.BinOp) and isinstance(bound.op, ast.Add)
            and isinstance(bound.right, ast.Constant) and bound.right.value == 1
            and isinstance(bound.left, ast.Call) and _name(bound.left.func) == "len"
            and len(bound.left.args) == 1 and isinstance(node.target, ast.Name)):
        return False
    seq = ast.dump(bound.left.args[0])
    return any(isinstance(sub, ast.Subscript) and isinstance(sub.slice, ast.Name)
               and sub.slice.id == node.target.id and ast.dump(sub.value) == seq for sub in ast.walk(node))


def _trees(hunk: dict[int, str]):
    if not hunk:
        return
    try:
        tree = ast.parse(dedent("\n".join(hunk.values())))
    except (ValueError, SyntaxError):
        # Partial context at a hunk boundary can be syntactically incomplete.
        for line, content in hunk.items():
            statement = content.strip()
            try:
                node = ast.parse(statement + (" pass" if statement.endswith(":") else ""))
            except (ValueError, SyntaxError):
                continue
            yield line, node
    else:
        yield min(hunk), tree


def _is_test(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.startswith("test_") or name.endswith("_test.py") or "tests" in path.split("/")[:-1]


def unreachable_findings(change: FileChange, source: str) -> list[Finding]:
    """Only flag new statements after a direct exit in the same Python block."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return []
    findings = []
    for node in ast.walk(tree):
        for _, body in ast.iter_fields(node):
            if not isinstance(body, list) or len(body) < 2 or not isinstance(body[0], ast.stmt):
                continue
            for previous, stmt in zip(body, body[1:]):
                if not isinstance(previous, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                    continue
                if stmt.lineno not in change.added or isinstance(stmt, ast.Pass):
                    continue
                # An unreachable yield can deliberately mark a generator function.
                if any(isinstance(child, (ast.Yield, ast.YieldFrom)) for child in ast.walk(stmt)):
                    continue
                exit_kind = type(previous).__name__.lower()
                findings.append(Finding(
                    file=change.path, line=stmt.lineno, rule="unreachable-code", severity="medium",
                    message=f"The {exit_kind} on line {previous.lineno} exits this block before the added statement.",
                    suggestion="Move the statement before the exit if required, or remove it.",
                ))
    return findings


def static_findings(changes: dict[str, FileChange], conventions: str) -> list[Finding]:
    findings = []
    tested_functions = set()
    for test in changes.values():
        if not _is_test(test.path):
            continue
        for hunk in test.hunks:
            if test.added.keys().isdisjoint(hunk):
                continue
            for _, tree in _trees(hunk):
                tested_functions.update(_name(node.func).rsplit(".", 1)[-1] for node in ast.walk(tree)
                                        if isinstance(node, ast.Call))

    for file in changes.values():
        if not file.path.endswith(".py"):
            continue

        def emit(rule: str, line: int):
            if line in file.added:
                severity, message, suggestion = _RULES[rule]
                findings.append(Finding(file=file.path, line=line, severity=severity, rule=rule,
                                        message=message, suggestion=suggestion))

        for hunk in file.hunks:
            for start, tree in _trees(hunk):
                assignments = {}
                for node in ast.walk(tree):
                    if not hasattr(node, "lineno"):
                        continue
                    line = start + node.lineno - 1
                    if isinstance(node, (ast.Assign, ast.AnnAssign)):
                        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                        for target in targets:
                            if _SECRET_NAME.search(_name(target)) and _literal(node.value):
                                emit("hardcoded-secret", line if line in file.added else start + node.value.lineno - 1)
                            if isinstance(target, ast.Name):
                                assignments[target.id] = node.value
                    elif isinstance(node, ast.Call):
                        name = _name(node.func)
                        if name in {"eval", "exec", "builtins.eval", "builtins.exec"}:
                            emit("dynamic-evaluation", line)
                        if name.startswith("subprocess.") or name in {"run", "Popen", "check_call", "check_output", "call"}:
                            for kw in node.keywords:
                                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                                    emit("shell-execution", start + kw.lineno - 1)
                        if name.rsplit(".", 1)[-1] in {"execute", "executemany"} and node.args:
                            query = node.args[0]
                            if isinstance(query, ast.Name):
                                query = assignments.get(query.id)
                            if query is not None and _built_query(query):
                                emit("sql-construction", line if line in file.added else start + query.lineno - 1)
                    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                        if isinstance(node.right, ast.Constant) and node.right.value == 0:
                            emit("zero-division", line)
                    elif isinstance(node, ast.For) and _index_overrun(node):
                        emit("index-bound", line)
                    elif isinstance(node, ast.ClassDef):
                        if "pascalcase" in conventions.lower() and not re.fullmatch(r"[A-Z][A-Za-z0-9]*", node.name):
                            emit("class-naming", line)
                    elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not _is_test(file.path):
                        if "snake_case" in conventions and not re.fullmatch(r"_*[a-z][a-z0-9_]*", node.name):
                            emit("function-naming", line)
                        had_definition = any(kind == "-" and re.search(r"\bdef\s+" + re.escape(node.name) + r"\s*\(", content)
                                             for kind, _, content in file.evidence)
                        public_function = not node.name.startswith("_") and not file.added.get(line, "").startswith((" ", "\t"))
                        if public_function and not had_definition and node.name not in tested_functions:
                            emit("missing-test", line)
    return findings
