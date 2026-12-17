"""Small repair candidates derived from guarded source and actual pytest failures."""

import ast
import re
from textwrap import dedent, indent

from .contracts import CollectionEdits, FunctionEdit, LocatedContext, RangeEditSet, RangeReplacement, TestRun


def function_site(context: LocatedContext, suspects: list[str], evidence):
    """Resolve a single bounded function from observed diagnosis anchors."""
    found = {}
    for reference in evidence:
        match = re.fullmatch(r"(.+?):L?(\d+)", reference.strip("` "))
        if not match or match[1] not in suspects or match[1] in context.truncated_files:
            continue
        path, line = match[1], int(match[2])
        text = context.indexed_files.get(path, "")
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            continue
        functions = [node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and node.lineno <= line <= node.end_lineno]
        if not functions:
            continue
        node = min(functions, key=lambda item: item.end_lineno - item.lineno)
        lines = text.splitlines()
        original = "\n".join(lines[node.lineno - 1:node.end_lineno])
        if node.end_lineno - node.lineno >= 100 or len(original) > 6000 or "[REDACTED]" in original:
            continue
        found[path, node.lineno, node.end_lineno] = original
    if len(found) != 1:
        return None
    (path, start, end), original = next(iter(found.items()))
    return path, start, end, original


def materialize_function(edit: FunctionEdit, site) -> RangeReplacement:
    path, start, end, original = site
    before, after = ast.parse(dedent(original)), ast.parse(dedent(edit.code))
    for module in (before, after):
        if len(module.body) != 1 or not isinstance(module.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)):
            raise ValueError("Return exactly one complete Python function")
        if module.body[0].decorator_list:
            raise ValueError("Keep decorators outside the function replacement")
        module.body[0].body = []
    if ast.dump(before) != ast.dump(after):
        raise ValueError("Function repair must preserve its original name and signature")
    padding = original[:len(original) - len(original.lstrip())]
    return RangeReplacement(
        path=path, start_line=start, end_line=end,
        after=indent(dedent(edit.code).strip("\n"), padding).splitlines(),
        size_justification=edit.size_justification,
    )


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


def collection_sites(context: LocatedContext, suspects: list[str], diagnosis: str, evidence=()):
    """Rank small, complete expressions contained in the displayed source."""
    terms = set(re.findall(r"[a-z_]\w+", diagnosis.lower()))
    found = []
    for path in dict.fromkeys(suspects):
        code = context.indexed_files.get(path, "")
        lines = code.splitlines()
        visible = set()
        for source in context.sources:
            if source.file_path == path and source.line_number:
                visible.update(range(source.line_number, source.line_number + len(source.content.splitlines())))
        try:
            tree = ast.parse(code)
        except SyntaxError:
            continue
        anchors = []
        for ref in evidence:
            match = re.match(r"(.+?):L?(\d+)", ref.strip("` "))
            if match and match[1] == path:
                anchors.append(int(match[2]))
        class_checks = {id(n.args[1]) for n in ast.walk(tree) if isinstance(n, ast.Call)
                        and isinstance(n.func, ast.Name) and n.func.id in {"isinstance", "issubclass"}
                        and len(n.args) == 2}
        for node in ast.walk(tree):
            collection = isinstance(node, (ast.Tuple, ast.Set, ast.List)) and bool(node.elts)
            if collection:
                if not isinstance(getattr(node, "ctx", ast.Load()), ast.Load):
                    continue
                if not all(isinstance(n, (ast.Name, ast.Attribute, ast.Constant, ast.Load))
                           for item in node.elts for n in ast.walk(item)):
                    continue
            elif id(node) not in class_checks or not isinstance(node, (ast.Name, ast.Attribute)):
                continue
            if node.lineno not in visible or node.lineno != node.end_lineno:
                continue
            line = lines[node.lineno - 1]
            fragment = line.encode()[node.col_offset:node.end_col_offset].decode()
            if not 3 <= len(fragment) <= 180:
                continue
            words = set(re.findall(r"[a-z_]\w+", line.lower()))
            score = len(terms & words) + int(isinstance(node, (ast.Tuple, ast.Compare)))
            distance = min((abs(node.lineno - anchor) for anchor in anchors), default=999)
            found.append((distance, -score, path, node.lineno,
                          node.col_offset, node.end_col_offset, line, fragment))
    # Keep space for each suspected file even when one is substantially larger.
    sites, counts = [], {}
    for _, _, path, line, start, end, original, fragment in sorted(found):
        if counts.get(path, 0) < 10:
            sites.append((path, line, start, end, original, fragment))
            counts[path] = counts.get(path, 0) + 1
        if len(sites) == 24:
            break
    return sites


def extended_expression(fragment: str, members: list[str]) -> str:
    """Extend a literal collection or class choice without dropping existing members."""
    original = ast.parse(fragment, mode="eval").body
    if isinstance(original, (ast.Tuple, ast.List, ast.Set)):
        container = original
    elif isinstance(original, (ast.Name, ast.Attribute)):
        container = ast.Tuple(elts=[original], ctx=ast.Load())
    else:
        raise ValueError("Choose a collection or class name when adding members")
    known = {ast.dump(elt) for elt in container.elts}
    for member in members:
        if len(member) > 200 or "\n" in member:
            raise ValueError("Choose a short literal or qualified name")
        if all(isinstance(elt, ast.Constant) and isinstance(elt.value, str) for elt in container.elts):
            value = ast.Constant(value=member)
        else:
            value = ast.parse(member.strip(), mode="eval").body
        if not all(isinstance(n, (ast.Name, ast.Attribute, ast.Constant, ast.Load)) for n in ast.walk(value)):
            raise ValueError("New members must be literals or qualified names")
        key = ast.dump(value)
        if key not in known:
            container.elts.append(value)
            known.add(key)
    return ast.unparse(container)


def materialize_extensions(changes: CollectionEdits, sites) -> RangeEditSet:
    """Replace only selected AST spans, preserving layout, delimiters and other edits."""
    edits = {}
    for change in changes.extensions:
        if change.id > len(sites):
            raise ValueError("Choose a displayed expression id and a single Python expression")
        path, line, start, end, original, fragment = sites[change.id - 1]
        try:
            replacement = extended_expression(fragment, change.members)
            if "\n" in replacement or "\r" in replacement:
                raise ValueError("Choose a single-line expression")
            ast.parse(replacement.strip(), mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"Invalid replacement expression: {exc.msg}") from exc
        edits.setdefault((path, line, original), []).append((start, end, replacement.strip()))
    ranges = []
    for (path, line, original), parts in edits.items():
        raw = original.encode()
        boundary = len(raw)
        for start, end, replacement in sorted(parts, reverse=True):
            if end > boundary:
                raise ValueError("Selected expression spans overlap")
            raw = raw[:start] + replacement.encode() + raw[end:]
            boundary = start
        ranges.append(RangeReplacement(path=path, start_line=line, after=[raw.decode()]))
    return RangeEditSet(edits=ranges)
