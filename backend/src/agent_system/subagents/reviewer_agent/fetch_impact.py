"""Follow a statically known fetch operation to a JS/TS JSON field read.

Only immutable bindings and simple forwarding functions are evidence. Unknown
arguments, dynamic calls and branches inside wrappers do not imply a GET.
"""

from dataclasses import dataclass, replace

from tree_sitter import Node


_FETCH = object()
_OMITTED = object()
_FUNCTIONS = {"function_declaration", "arrow_function", "function_expression", "method_definition"}
_BLOCKS = {"program", "statement_block"}
_ACCESS = {"member_expression", "subscript_expression"}
_WRITES = {"assignment_expression", "augmented_assignment_expression", "update_expression"}
_TRANSPARENT = {"parenthesized_expression", "as_expression", "satisfies_expression", "non_null_expression"}


@dataclass(frozen=True)
class _Options:
    method: str


@dataclass(frozen=True)
class _Result:
    """A response or its decoded body from the operation under review."""
    decoded: bool = False
    pending: bool = True


@dataclass(eq=False)
class _Wrapper:
    node: Node
    scope: dict


def _text(node):
    return node.text.decode() if node is not None else ""


def _children(node):
    return [child for child in node.named_children if child.type != "comment"]


def _literal(node):
    if node is None or node.type not in {"string", "template_string"}:
        return None
    if any(child.type != "string_fragment" for child in node.named_children):
        return None
    return _text(node)[1:-1]


def _parameters(fn):
    params = fn.child_by_field_name("parameters")
    if params is not None:
        return _children(params)
    single = fn.child_by_field_name("parameter")
    return [single] if single else []


def _field(node):
    if node is None or node.type not in _ACCESS:
        return None
    if node.type == "member_expression":
        return _text(node.child_by_field_name("property"))
    return _literal(node.child_by_field_name("index"))


def _read(node, scope, analysis, replacement):
    owner = analysis.value(node.child_by_field_name("object"), scope)
    if owner != _Result(decoded=True, pending=False):
        return False
    while node.parent is not None and node.parent.type in _TRANSPARENT:
        node = node.parent
    parent = node.parent
    if parent.type == "assignment_expression" and parent.child_by_field_name("left") == node:
        return False
    operator = _text(parent.child_by_field_name("operator"))
    if operator == "delete":
        return False
    if operator in {"??", "||"}:
        # A fallback is only compatible when it reads the new key from
        # the very same JSON object (possibly through another const).
        side = "right" if parent.child_by_field_name("left") == node else "left"
        other = parent.child_by_field_name(side)
        while other.type in _TRANSPARENT and _children(other):
            other = _children(other)[0]
        if _field(other) == replacement and analysis.value(other.child_by_field_name("object"), scope) is owner:
            return False
    return True


def _statements(block):
    for stmt in _children(block):
        if stmt.type == "export_statement":
            stmt = stmt.child_by_field_name("declaration") or stmt
        yield stmt


def _const(stmt):
    return stmt.type == "lexical_declaration" and stmt.children[0].type == "const"


class _Analysis:
    def __init__(self, endpoint):
        self.endpoint = endpoint
        # Bound expansion of nested or recursive helpers in untrusted sources.
        self.remaining = 20_000

    def value(self, node, scope, depth=0):
        if node is None or depth > 20 or self.remaining <= 0:
            return None
        self.remaining -= 1
        kind = node.type
        if kind in {"identifier", "undefined"}:
            return scope.get(_text(node))
        if kind in {"string", "template_string"}:
            return _literal(node)
        if kind in _TRANSPARENT or kind == "await_expression":
            children = _children(node)
            if not children:
                return None
            inner = self.value(children[0], scope, depth + 1)
            if kind == "await_expression" and isinstance(inner, _Result):
                return replace(inner, pending=False)
            return inner
        if kind == "object":
            return self.options(node, scope, depth)
        if kind in {"arrow_function", "function_expression"}:
            return _Wrapper(node, scope)
        if kind == "member_expression":
            owner = _text(node.child_by_field_name("object"))
            if owner in {"window", "globalThis"} and owner not in scope and _field(node) == "fetch":
                return _FETCH
        if kind != "call_expression" or node.child_by_field_name("arguments") is None:
            return None
        fn = node.child_by_field_name("function")
        args = _children(node.child_by_field_name("arguments"))
        if fn.type == "member_expression" and _text(fn.child_by_field_name("property")) == "json" and not args:
            response = self.value(fn.child_by_field_name("object"), scope, depth + 1)
            if response == _Result(pending=False):
                return _Result(decoded=True)
            return None
        # The TypeScript grammar can associate await with the callee in
        # "await request<T>(...)" rather than the entire generic call.
        generic_await = fn.type == "await_expression" and node.child_by_field_name("type_arguments") is not None
        target = self.value(fn, scope, depth + 1)
        if target is _FETCH and len(args) in (1, 2):
            url = self.value(args[0], scope, depth + 1)
            init = self.value(args[1], scope, depth + 1) if len(args) == 2 else _OMITTED
            if not isinstance(url, str) or not url.startswith("/"):
                return None
            if init is _OMITTED:
                init = _Options("GET")
            if isinstance(init, _Options) and (init.method, url.split("?")[0].split("#")[0]) == self.endpoint:
                return _Result(pending=not generic_await)
        if isinstance(target, _Wrapper) and len(args) <= 8:
            result = self.forward(target, args, scope, depth + 1)
            if generic_await and isinstance(result, _Result):
                return replace(result, pending=False)
            return result
        return None

    def options(self, node, scope, depth):
        method = "GET"
        for item in _children(node):
            if item.type == "shorthand_property_identifier":
                if _text(item) == "method":
                    method = scope.get("method")
            elif item.type == "pair":
                key = item.child_by_field_name("key")
                name = _text(key) if key.type == "property_identifier" else _literal(key)
                if name is None:
                    return None
                if name == "method":
                    method = self.value(item.child_by_field_name("value"), scope, depth + 1)
            elif item.type == "spread_element":
                # Only an explicit method after the spread can restore certainty.
                method = None
            else:
                return None
        return _Options(method.upper()) if isinstance(method, str) else None

    def bind(self, stmt, scope, depth=0):
        for decl in _children(stmt):
            name = decl.child_by_field_name("name")
            if name is not None and name.type == "identifier":
                scope[_text(name)] = self.value(decl.child_by_field_name("value"), scope, depth + 1)

    def forward(self, wrapper, args, caller, depth):
        """Substitute only the arguments the wrapper actually forwards."""
        fn = wrapper.node
        params = _parameters(fn)
        if len(params) > 8 or any(arg.type == "spread_element" for arg in args):
            return None
        scope = wrapper.scope.copy()
        for i, param in enumerate(params):
            name = param.child_by_field_name("pattern") or param
            if name.type != "identifier":
                return None
            default = param.child_by_field_name("value")
            arg = self.value(args[i], caller, depth) if i < len(args) else _OMITTED
            if arg is _OMITTED and default is not None:
                arg = self.value(default, scope, depth)
            scope[_text(name)] = arg
        body = fn.child_by_field_name("body")
        if body.type == "statement_block":
            statements = _children(body)
            if not statements or len(statements) > 12 or statements[-1].type != "return_statement":
                return None
            for stmt in statements[:-1]:
                if not _const(stmt):
                    return None
                self.bind(stmt, scope, depth)
            returned = _children(statements[-1])
            if len(returned) != 1:
                return None
            body = returned[0]
        result = self.value(body, scope, depth)
        if isinstance(result, _Result) and fn.children[0].type == "async":
            return replace(result, pending=True)
        return result


def _mask(pattern, scope):
    """Mask names introduced by a destructuring, import or parameter pattern."""
    stack = [pattern] if pattern is not None else []
    while stack:
        item = stack.pop()
        if item.type in {"identifier", "shorthand_property_identifier_pattern"}:
            scope[_text(item)] = None
        elif item.type == "import_specifier":
            name = item.child_by_field_name("alias") or item.child_by_field_name("name")
            scope[_text(name)] = None
        elif item.type == "pair_pattern":
            stack.append(item.child_by_field_name("value"))
        elif item.type in {"assignment_pattern", "object_assignment_pattern"}:
            stack.append(item.child_by_field_name("left"))
        else:
            stack.extend(item.named_children)


def _exports(tree, analysis):
    """Resolve explicit exports within a single module, without following re-exports."""
    scope = {"fetch": _FETCH, "undefined": _OMITTED}
    _locals(tree, scope)
    names, values = {}, {}
    for stmt in _statements(tree):
        if _const(stmt):
            analysis.bind(stmt, scope)
        if stmt.type == "expression_statement":
            for expr in _children(stmt):
                if expr.type in _WRITES:
                    _invalidate(expr, scope)
        export = stmt if stmt.type == "export_statement" else stmt.parent
        if export.type != "export_statement" or export.child_by_field_name("source") is not None:
            continue
        if any(c.type == "default" for c in export.children):
            if stmt.type == "function_declaration":
                names["default"] = _text(stmt.child_by_field_name("name"))
            else:
                values["default"] = analysis.value(export.child_by_field_name("value"), scope)
        elif stmt.type == "function_declaration":
            name = _text(stmt.child_by_field_name("name"))
            names[name] = name
        elif _const(stmt):
            for decl in _children(stmt):
                name = _text(decl.child_by_field_name("name"))
                names[name] = name
        else:
            for clause in export.named_children:
                if clause.type == "export_clause":
                    for spec in _children(clause):
                        name = spec.child_by_field_name("name")
                        names[_text(spec.child_by_field_name("alias") or name)] = _text(name)
    values.update({alias: scope.get(name) for alias, name in names.items()})
    return values


def _import_helpers(tree, scope, analysis, load_module):
    for stmt in tree.named_children:
        if stmt.type != "import_statement" or any(c.type == "type" for c in stmt.children):
            continue
        source = _literal(stmt.child_by_field_name("source"))
        if not source or not source.startswith(("./", "../")):
            continue
        clause = next((c for c in stmt.named_children if c.type == "import_clause"), None)
        if clause is None:
            continue
        helper = load_module(source)
        if helper is None:
            continue
        exported = _exports(helper, analysis)
        for item in _children(clause):
            if item.type == "identifier":
                scope[_text(item)] = exported.get("default")
            elif item.type == "named_imports":
                for spec in _children(item):
                    if spec.type != "import_specifier" or any(c.type == "type" for c in spec.children):
                        continue
                    name = spec.child_by_field_name("name")
                    alias = spec.child_by_field_name("alias") or name
                    scope[_text(alias)] = exported.get(_text(name))


def _locals(block, scope):
    """Mask shadowed outer bindings before looking at calls in this block."""
    parent = block.parent
    if parent is not None and parent.type in _FUNCTIONS:
        for param in _parameters(parent):
            _mask(param.child_by_field_name("pattern") or param, scope)
    elif parent is not None and parent.type == "catch_clause":
        _mask(parent.child_by_field_name("parameter"), scope)
    elif parent is not None and parent.type == "for_in_statement":
        _mask(parent.child_by_field_name("left"), scope)
    for stmt in _statements(block):
        if stmt.type == "function_declaration":
            scope[_text(stmt.child_by_field_name("name"))] = _Wrapper(stmt, scope)
        elif stmt.type in {"lexical_declaration", "variable_declaration"}:
            for decl in _children(stmt):
                _mask(decl.child_by_field_name("name"), scope)
        elif stmt.type == "import_statement":
            _mask(stmt, scope)


def _invalidate(node, scope):
    """A const options object may still have mutable properties."""
    left = node.child_by_field_name("left") or node.child_by_field_name("argument")
    if left is None:
        return
    if left.type == "identifier":
        scope[_text(left)] = None
    elif left.type in _ACCESS:
        owner = scope.get(_text(left.child_by_field_name("object")))
        if isinstance(owner, _Options):
            for name, value in scope.items():
                if value is owner:
                    scope[name] = None


def _destructured_read(decl, scope, analysis, key):
    pattern = decl.child_by_field_name("name")
    if pattern is None or pattern.type != "object_pattern":
        return None
    if analysis.value(decl.child_by_field_name("value"), scope) != _Result(decoded=True, pending=False):
        return None
    for item in _children(pattern):
        name = item.child_by_field_name("key") or item
        if _text(name) == key or _literal(name) == key:
            return name.start_point.row + 1
    return None


def consumer_line(tree, endpoint, key, replacement, *, load_module=None):
    """Report a concrete read, never just a string match or a request alone."""
    analysis = _Analysis(endpoint)
    blocks = [(tree, {"fetch": _FETCH, "undefined": _OMITTED})]
    while blocks:
        block, outer = blocks.pop()
        scope = outer.copy()
        _locals(block, scope)
        if block is tree and load_module is not None:
            _import_helpers(tree, scope, analysis, load_module)
        for stmt in _statements(block):
            if _const(stmt):
                for decl in _children(stmt):
                    line = _destructured_read(decl, scope, analysis, key)
                    if line:
                        return line
                analysis.bind(stmt, scope)
            stack = [stmt]
            while stack:
                node = stack.pop()
                if node.type in _BLOCKS:
                    blocks.append((node, scope))
                    continue
                if node.type in _FUNCTIONS:
                    body = node.child_by_field_name("body")
                    if body is not None and body.type == "statement_block":
                        blocks.append((body, scope))
                    continue
                if node.type in _WRITES:
                    _invalidate(node, scope)
                if _field(node) == key and _read(node, scope, analysis, replacement):
                    return node.end_point.row + 1
                stack.extend(reversed(node.named_children))
    return None
