"""Review the consumers of changed Python imports and GET responses using read-only tools."""

import ast
from functools import lru_cache
from pathlib import PurePosixPath
from itertools import islice
import re

from tree_sitter import Language, Parser
import tree_sitter_typescript
from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ReadFileInput, SearchCodeInput

from .contracts import Finding
from .import_impact import import_line, module_name, renamed_function

CLIENT_EXTENSIONS = (".js", ".jsx", ".ts", ".tsx")
MAX_PRODUCERS = 12
MAX_CLIENTS = 24
MAX_ENDPOINTS = 8


def _images(content, patch):
    """Recover exact old/new lines whether the selected checkout contains either side."""
    lines = content.splitlines()
    for source in (True, False):
        result = []
        end = 0
        for hunk in patch:
            start = hunk.source_start if source else hunk.target_start
            before = [line.value.rstrip("\r\n") for line in hunk if line.line_type in (" ", "-" if source else "+")]
            after = [line.value.rstrip("\r\n") for line in hunk if line.line_type in (" ", "+" if source else "-")]
            index = start - 1 if before else start
            if index < end or index > len(lines) or lines[index:index + len(before)] != before:
                break
            result.extend(lines[end:index])
            result.extend(after)
            end = index + len(before)
        else:
            result.extend(lines[end:])
            other = "\n".join(result)
            return (content, other) if source else (other, content)
    return None


def _get_route(decorator):
    if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr in {"get", "route"} and len(decorator.args) == 1):
        return None
    if decorator.keywords:
        if decorator.func.attr != "route" or len(decorator.keywords) != 1:
            return None
        methods = decorator.keywords[0]
        if not (methods.arg == "methods" and isinstance(methods.value, (ast.List, ast.Tuple))
                and len(methods.value.elts) == 1 and isinstance(methods.value.elts[0], ast.Constant)
                and methods.value.elts[0].value == "GET"):
            return None
    arg = decorator.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and re.fullmatch(r"/[\w/-]+", arg.value):
        return arg.value
    return None


def _response_fields(value, jsonify_names):
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in jsonify_names:
        if not value.args and all(k.arg is not None for k in value.keywords):
            return {k.arg: k.lineno for k in value.keywords}
        if len(value.args) == 1 and not value.keywords:
            value = value.args[0]
    if isinstance(value, ast.Dict) and all(
        isinstance(k, ast.Constant) and isinstance(k.value, str) for k in value.keys
    ):
        return {k.value: k.lineno for k in value.keys}
    return {}


def _responses(source):
    """Only unconditional, explicit JSON objects from statically named GET routes."""
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return {}
    jsonify_names = {alias.asname or alias.name for node in module.body
                    if isinstance(node, ast.ImportFrom) and node.module == "flask"
                    for alias in node.names if alias.name == "jsonify"}
    routes = {}
    for fn in module.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        returns = [node for node in ast.walk(fn) if isinstance(node, ast.Return)]
        if len(returns) != 1 or returns[0] not in fn.body:
            continue
        for dec in fn.decorator_list:
            route = _get_route(dec)
            if route:
                # Ambiguous duplicate declarations cannot establish one response shape.
                routes[route] = {} if route in routes else _response_fields(returns[0].value, jsonify_names)
    return routes


def _nodes(root, stop_at=()):
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        if node.type not in stop_at:
            stack.extend(reversed(node.named_children))


def _text(node):
    return node.text.decode() if node is not None else ""


def _awaited_call(node):
    while node is not None and node.type in {"parenthesized_expression", "as_expression"}:
        node = node.named_children[0]
    if node is not None and node.type == "await_expression":
        call = node.named_children[0]
        if call.type == "call_expression":
            return call
    return None


def _is_fetch(call, route):
    if call is None or _text(call.child_by_field_name("function")) != "fetch":
        return False
    args = call.child_by_field_name("arguments").named_children
    return len(args) == 1 and args[0].type == "string" and _text(args[0])[1:-1] == route


def _field(node, receiver):
    if node is None or _text(node.child_by_field_name("object")) != receiver:
        return None
    if node.type == "member_expression":
        return _text(node.child_by_field_name("property"))
    if node.type == "subscript_expression":
        index = node.child_by_field_name("index")
        if index is not None and index.type == "string":
            return _text(index)[1:-1]
    return None


def _uses_replacement(expr, receiver, replacement):
    parent = expr.parent
    if parent is None or parent.type != "binary_expression":
        return False
    if _text(parent.child_by_field_name("operator")) not in {"??", "||"}:
        return False
    return any(_field(parent.child_by_field_name(side), receiver) == replacement for side in ("left", "right"))


def _consumer_line(tree, route, key, replacement):
    # Bind immutable variables within a single lexical block. Never pair names from
    # sibling functions or infer data flow through callbacks, assignments or wrappers.
    scopes = {"statement_block", "function_expression", "arrow_function", "class_body",
              "function_declaration", "for_statement", "for_in_statement", "catch_clause"}
    for block in _nodes(tree):
        if block.type not in {"statement_block", "program"}:
            continue
        responses, payloads = set(), set()
        for statement in block.named_children:
            for expr in _nodes(statement, scopes):
                if expr.type in {"member_expression", "subscript_expression"}:
                    receiver = _text(expr.child_by_field_name("object"))
                    if (receiver in payloads and _field(expr, receiver) == key
                            and not _uses_replacement(expr, receiver, replacement)):
                        return expr.end_point.row + 1
            if statement.type != "lexical_declaration" or statement.children[0].type != "const":
                continue
            for decl in statement.named_children:
                name = decl.child_by_field_name("name")
                call = _awaited_call(decl.child_by_field_name("value"))
                if name is None or name.type != "identifier" or call is None:
                    continue
                if _is_fetch(call, route):
                    responses.add(_text(name))
                    continue
                method = call.child_by_field_name("function")
                if method.type != "member_expression" or _text(method.child_by_field_name("property")) != "json":
                    continue
                owner = method.child_by_field_name("object")
                if _text(owner) in responses or _is_fetch(_awaited_call(owner), route):
                    payloads.add(_text(name))
    return None


def consumer_findings(registry, root, diff, changes):
    producers = [path for path, change in changes.items() if path.endswith(".py") and change.added
                 and any(kind == "-" for kind, _, _ in change.evidence)]
    if not producers:
        return []
    try:
        patches = {f.path: f for f in PatchSet(diff)}
    except (ValueError, UnidiffParseError):
        return []
    repo = str(root)

    @lru_cache(maxsize=None)
    def images(path):
        patch = patches.get(path)
        if patch is not None and (patch.is_removed_file or patch.is_rename):
            return None
        if patch is not None and patch.is_added_file:
            return _images("", patch)
        read = registry.call("read_file", ReadFileInput(repo_path=repo, file_path=path, max_chars=100_000))
        if not read.success or read.truncated:
            return None
        return _images(read.content, patch) if patch is not None else (read.content, read.content)

    @lru_cache(maxsize=None)
    def client_tree(path):
        pair = images(path)
        if pair is None:
            return None
        grammar = tree_sitter_typescript.language_typescript if path.endswith(".ts") else tree_sitter_typescript.language_tsx
        tree = Parser(Language(grammar())).parse(pair[1].encode()).root_node
        return None if tree.has_error else tree

    def candidate_paths(query, extensions):
        hits = registry.call("search_code", SearchCodeInput(repo_path=repo, query=query,
            file_extensions=list(extensions), case_sensitive=True, max_results=80, context_lines=0))
        paths = dict.fromkeys(p for p in changes if p.endswith(extensions))
        if hits.success:
            paths.update((m.file_path, None) for m in hits.matches)
        return islice(paths, MAX_CLIENTS)

    findings = []
    candidates = []
    for path in producers[:MAX_PRODUCERS]:
        pair = images(path)
        if pair is None:
            continue
        module = module_name(path)
        rename = renamed_function(*pair, changes[path].added)
        if module and rename:
            original, replacement, anchor = rename
            for client in candidate_paths(original, (".py",)):
                if client == path:
                    continue
                projected = images(client)
                if projected is None:
                    continue
                at = import_line(projected[1], module_name(client), module, original,
                                 package=PurePosixPath(client).name == "__init__.py")
                if at is not None:
                    findings.append(Finding(file=path, line=anchor, severity="high", rule="broken-python-import",
                        message=f"{client}:L{at} imports '{original}' from '{module}'. "
                                f"Renaming the function to '{replacement}' breaks that import.",
                        suggestion=f"Update the import and its references or keep '{original}' as an alias."))
                    break
        old = _responses(pair[0])
        for route, fields in _responses(pair[1]).items():
            if route not in old:
                continue
            removed, added = old[route].keys() - fields.keys(), fields.keys() - old[route].keys()
            if len(removed) == len(added) == 1:
                previous, current = removed.pop(), added.pop()
                if (previous.isidentifier() and current.isidentifier()
                        and fields[current] in changes[path].added):
                    candidates.append((path, route, previous, current, fields[current]))

    for path, route, previous, current, line in candidates[:MAX_ENDPOINTS]:
        for client in candidate_paths(route, CLIENT_EXTENSIONS):
            tree = client_tree(client)
            at = _consumer_line(tree, route, previous, current) if tree is not None else None
            if at is not None:
                findings.append(Finding(file=path, line=line, severity="high", rule="response-field-rename",
                    message=f"GET {route} returns '{current}' in place of '{previous}'. "
                            f"{client}:L{at} reads '{previous}' from this response; the value will be undefined.",
                    suggestion=f"Update the consumer to read '{current}', or keep '{previous}' as an alias."))
                break
    return findings
