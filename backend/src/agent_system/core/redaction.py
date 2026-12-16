"""Mask secret-looking strings before they reach traces or search queries.

Issue text is untrusted input and may contain API keys or passwords. Traces are returned to the
client and written to logs, so such values must not be repeated there. This is a shape-based
heuristic, not a full secret detector.
"""

from __future__ import annotations

import ast
import json
import re
from textwrap import dedent

REDACTED = "[REDACTED]"

_SECRET_PATTERNS = (
    # NAME=value where NAME contains secret/token/password/api key. `==` is a comparison, not an assignment.
    re.compile(r"(?i)\b[\w-]*(?:secret|token|passw(?:or)?d|pwd|api[_-]?key|credential)[\w-]*\s*=(?!=)\s*\S+"),
    # Keys with well-known provider prefixes (OpenAI, GitHub, Slack, AWS)
    re.compile(r"\b(?:sk|pk|ghp|gho|ghs|xox[abprs])[-_][A-Za-z0-9_-]{8,}"),
    re.compile(r"\bAKIA[A-Z0-9]{12,}\b"),
    # Long strings mixing upper case, lower case and digits (keys, hashes). Requiring all three
    # classes avoids masking snake_case function names or long class names.
    re.compile(r"\b(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{20,}\b"),
)


def is_code_reference(value: str, bound_names: set[str] | None = None) -> bool:
    """Recognize literal-free code, including references bound in parsed Python."""
    try:
        expression = ast.parse(value.strip(), mode="eval").body
    except (SyntaxError, ValueError):
        return False
    root = expression
    while isinstance(root, ast.Attribute):
        root = root.value
    reference = (isinstance(expression, (ast.Call, ast.Subscript))
                 or isinstance(expression, (ast.Name, ast.Attribute))
                 and isinstance(root, ast.Name) and root.id in (bound_names or set()))
    if isinstance(expression, (ast.IfExp, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare)):
        names = {node.id for node in ast.walk(expression) if isinstance(node, ast.Name)}
        reference = (bool(names) and names <= (bound_names or set())) or any(
            isinstance(node, (ast.Call, ast.Subscript)) for node in ast.walk(expression))
    return reference and not any(
        isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes))
        for node in ast.walk(expression)
    )


def redact_secrets(text: str, placeholder: str = REDACTED) -> str:
    """Replace every secret-looking span in `text` with `placeholder`."""
    if text.lstrip().startswith(("{", "[")):
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("Duplicate JSON key")
                result[key] = value
            return result

        try:
            data = json.loads(text, object_pairs_hook=unique_object)
        except (ValueError, RecursionError):
            pass
        else:
            def sanitize(value):
                if isinstance(value, dict):
                    return {redact_secrets(key, placeholder): sanitize(item) for key, item in value.items()}
                if isinstance(value, list):
                    return [sanitize(item) for item in value]
                return redact_secrets(value, placeholder) if isinstance(value, str) else value

            try:
                cleaned = sanitize(data)
                return text if cleaned == data else json.dumps(cleaned)
            except RecursionError:
                pass

    bound_names = set()
    expression_values = {}
    if "def " in text:
        try:
            parsed_source = dedent(text)
            module = ast.parse(parsed_source)
        except (SyntaxError, ValueError, RecursionError):
            module = None
        if module is not None and any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                                      for node in ast.walk(module)):
            original_lines = text.splitlines(keepends=True)
            parsed_lines = parsed_source.splitlines(keepends=True)
            offsets = [0]
            for line in original_lines:
                offsets.append(offsets[-1] + len(line))

            def source_position(line, column):
                index = line - 1
                column = len(parsed_lines[index].encode()[:column].decode())
                return offsets[index] + len(original_lines[index]) - len(parsed_lines[index]) + column

            for node in ast.walk(module):
                if isinstance(node, ast.arg):
                    bound_names.add(node.arg)
                elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                    bound_names.add(node.id)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    bound_names.add(node.name)
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    bound_names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
                values = []
                if isinstance(node, (ast.Assign, ast.AnnAssign, ast.keyword)) and node.value is not None:
                    values = [node.value]
                elif isinstance(node, ast.arguments):
                    values = [*node.defaults, *(value for value in node.kw_defaults if value is not None)]
                for value in values:
                    position = source_position(value.lineno, value.col_offset)
                    expression_values[position] = (
                        ast.get_source_segment(parsed_source, value),
                        source_position(value.end_lineno, value.end_col_offset),
                    )

    def assignment(match: re.Match[str]) -> tuple[int, int] | None:
        value_start = text.index("=", match.start()) + 1
        while value_start < len(text) and text[value_start] in " \t":
            value_start += 1
        known_value = expression_values.get(value_start)
        value = known_value[0] if known_value else None
        if value in {"None", "True", "False"}:
            return None
        if value is None:
            value = text[value_start:].split("\n", 1)[0]
        if is_code_reference(value, bound_names):
            return None
        end = max(match.end(), known_value[1]) if known_value else match.end()
        if not known_value:
            try:
                expression = ast.parse(value.strip(), mode="eval")
            except (SyntaxError, ValueError, RecursionError):
                pass
            else:
                if any(isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes))
                       for node in ast.walk(expression)):
                    end = value_start + len(value)
        return match.start(), end

    spans = []
    for match in _SECRET_PATTERNS[0].finditer(text):
        span = assignment(match)
        if span:
            if spans and span[0] <= spans[-1][1]:
                spans[-1] = spans[-1][0], max(span[1], spans[-1][1])
            else:
                spans.append(span)
    for start, end in reversed(spans):
        text = text[:start] + placeholder + text[end:]
    for pattern in _SECRET_PATTERNS[1:]:
        text = pattern.sub(placeholder, text)
    return text
