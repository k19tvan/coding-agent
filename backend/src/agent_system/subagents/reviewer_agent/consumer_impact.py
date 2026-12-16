"""Review the consumers of changed Python imports and HTTP responses using read-only tools."""

import ast
import posixpath
from functools import lru_cache
from pathlib import PurePosixPath
from itertools import islice
import re

from tree_sitter import Language, Parser
import tree_sitter_typescript
from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import ListFilesInput, ReadFileInput, SearchCodeInput

from .contracts import Finding
from .fetch_impact import consumer_line
from .import_impact import import_line, module_name, renamed_function

CLIENT_EXTENSIONS = (".js", ".jsx", ".ts", ".tsx")
MAX_PRODUCERS = 12
MAX_CLIENTS = 24
MAX_ENDPOINTS = 8
MAX_HELPERS = 12
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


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


def _routes(decorator):
    """Return explicit (method, path) pairs. A Flask route defaults to GET."""
    if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
        return ()
    rules = [*decorator.args, *(kw.value for kw in decorator.keywords if kw.arg == "rule")]
    if len(rules) != 1:
        return ()
    arg = rules[0]
    if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)
            and re.fullmatch(r"/[\w./~-]{0,510}", arg.value)):
        return ()
    attr = decorator.func.attr
    if attr != "route" and attr not in {verb.lower() for verb in HTTP_METHODS}:
        return ()
    methods = ["GET" if attr == "route" else attr.upper()]
    for kw in decorator.keywords:
        if kw.arg is None:  # **kwargs could select different methods
            return ()
        if kw.arg != "methods":
            continue
        if attr != "route" or not isinstance(kw.value, (ast.List, ast.Tuple, ast.Set)):
            return ()
        if not all(isinstance(m, ast.Constant) and isinstance(m.value, str) for m in kw.value.elts):
            return ()
        methods = [m.value.upper() for m in kw.value.elts]
    return tuple((method, arg.value) for method in dict.fromkeys(methods) if method in HTTP_METHODS)


def _response_fields(value, jsonify_names):
    # Flask permits (body, status) and (body, status, headers).
    if isinstance(value, ast.Tuple) and len(value.elts) in (2, 3):
        value = value.elts[0]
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
    """Only unconditional, explicit JSON objects from statically named routes."""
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
        fields = (_response_fields(returns[0].value, jsonify_names)
                  if len(returns) == 1 and returns[0] in fn.body else {})
        for dec in fn.decorator_list:
            for endpoint in _routes(dec):
                # Ambiguous duplicates only invalidate the matching HTTP method.
                routes[endpoint] = {} if endpoint in routes else fields
    return routes


def repository_images(registry, root, diff):
    """Share verified before/after source between review and consumer analysis."""
    try:
        patches = {f.path: f for f in PatchSet(diff)}
    except (ValueError, UnidiffParseError):
        return None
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

    return images


def consumer_findings(registry, root, diff, changes, *, images=None):
    producers = [path for path, change in changes.items() if path.endswith(".py") and change.added
                 and any(kind == "-" for kind, _, _ in change.evidence)]
    if not producers:
        return []
    images = images or repository_images(registry, root, diff)
    if images is None:
        return []
    repo = str(root)

    @lru_cache(maxsize=None)
    def client_tree(path):
        pair = images(path)
        if pair is None:
            return None
        grammar = tree_sitter_typescript.language_typescript if path.endswith(".ts") else tree_sitter_typescript.language_tsx
        tree = Parser(Language(grammar())).parse(pair[1].encode()).root_node
        return None if tree.has_error else tree

    @lru_cache(maxsize=1)
    def module_paths():
        listing = registry.call("list_files", ListFilesInput(
            repo_path=repo, extensions=list(CLIENT_EXTENSIONS), max_results=500))
        if not listing.success or listing.truncated:
            return set()
        return set(listing.files) | {p for p in changes if p.endswith(CLIENT_EXTENSIONS)}

    helpers = set()

    @lru_cache(maxsize=None)
    def load_module(client, specifier):
        # Resolve one relative import against the read-only registry's file list.
        # Never use a string from a JS import as a filesystem read path.
        if not specifier.startswith(("./", "../")) or "\\" in specifier:
            return None
        path = posixpath.normpath(posixpath.join(posixpath.dirname(client), specifier))
        if path.startswith(("../", "/")):
            return None
        paths = [path] if path.endswith(CLIENT_EXTENSIONS) else [path + ext for ext in CLIENT_EXTENSIONS]
        matches = [p for p in paths if p in module_paths()]
        if len(matches) != 1 or matches[0] == client:
            return None
        helper = matches[0]
        if helper not in helpers and len(helpers) >= MAX_HELPERS:
            return None
        helpers.add(helper)
        return client_tree(helper)

    @lru_cache(maxsize=None)
    def candidate_paths(query, extensions):
        hits = registry.call("search_code", SearchCodeInput(repo_path=repo, query=query,
            file_extensions=list(extensions), case_sensitive=True, max_results=80, context_lines=0))
        paths = dict.fromkeys(p for p in changes if p.endswith(extensions))
        if hits.success:
            paths.update((m.file_path, None) for m in hits.matches)
        return tuple(islice(paths, MAX_CLIENTS))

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
        for endpoint, fields in _responses(pair[1]).items():
            if endpoint not in old:
                continue
            removed = old[endpoint].keys() - fields.keys()
            added = fields.keys() - old[endpoint].keys()
            if len(removed) == len(added) == 1:
                previous, current = removed.pop(), added.pop()
                if (previous.isidentifier() and current.isidentifier()
                        and fields[current] in changes[path].added):
                    candidates.append((path, endpoint, previous, current, fields[current]))

    for path, endpoint, previous, current, line in candidates[:MAX_ENDPOINTS]:
        method, route = endpoint
        for client in candidate_paths(route, CLIENT_EXTENSIONS):
            tree = client_tree(client)
            if tree is None:
                continue
            at = consumer_line(tree, endpoint, previous, current,
                               load_module=lambda spec: load_module(client, spec))
            if at is not None:
                findings.append(Finding(file=path, line=line, severity="high", rule="response-field-rename",
                    message=f"{method} {route} đã đổi trường '{previous}' thành '{current}'. "
                            f"{client}:L{at} vẫn đọc '{previous}' nên nhận giá trị undefined.",
                    suggestion=f"Cập nhật nơi sử dụng sang '{current}' hoặc giữ thêm trường '{previous}'."))
                break
    return findings
