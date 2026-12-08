"""AST-driven deterministic offline LLM double for UC-10 Safe Refactor (`LLM_PROVIDER=fake`).

Design invariants:
- Implements `LLMClient` (`complete(messages, response_schema=...) -> LLMResponse`).
- Inspects ONLY the actual Python source code, file list, and goal/symbol context embedded
  inside `<untrusted_repo_data>` of the prompt messages.
- NEVER branches on evaluation case IDs and NEVER reads hidden fixture/oracle files on disk.
- Produces valid `RefactorPlan` and `CandidatePatchOutput` JSON objects verified with `ast.parse`
  and `difflib.unified_diff`.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import textwrap
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any

from agent_system.core.llm.client import LLMMessage, LLMResponse
from agent_system.subagents.safe_refactor_agent.prompts import extract_untrusted_payload

__all__ = ["OfflineRefactorLLM"]

_DEDUP_KEYWORDS_RE = re.compile(
    r"\b(?:deduplicat\w*|duplicat\w*|consolidat\w*|shared\s+helper|common\s+helper|reuse)\b",
    re.IGNORECASE,
)
_EXTRACT_KEYWORDS_RE = re.compile(
    r"\b(?:extract|split|decompose|helper|modulariz\w*|break\s+up|long\s+function)\b",
    re.IGNORECASE,
)
_API_CHANGE_KEYWORDS_RE = re.compile(
    r"\b(?:public\s+api|signature|breaking|add\s+(?:a\s+|an\s+|optional\s+|required\s+)?"
    r"(?:parameter|param|argument|arg)|remove\s+(?:parameter|param|argument|arg)|rename\s+public)\b",
    re.IGNORECASE,
)
_MULTISTEP_KEYWORDS_RE = re.compile(
    r"\b(?:multi[- ]?step|both|all\s+modules|each\s+module|step[- ]?by[- ]?step|two\s+steps)\b",
    re.IGNORECASE,
)
_PARAM_NAME_RE = re.compile(
    r"(?:parameter|param|argument|arg)\s+[`'\"]?([a-zA-Z_][a-zA-Z0-9_]*)[`'\"]?",
    re.IGNORECASE,
)
_TEST_FILE_RE = re.compile(r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$|conftest\.py$)")


def _is_test_path(path: str) -> bool:
    return bool(_TEST_FILE_RE.search(path.replace("\\", "/")))


def _detect_mode(response_schema: dict[str, Any] | None, payload: dict[str, Any]) -> str:
    if isinstance(response_schema, dict):
        title = str(response_schema.get("title") or "")
        props = set((response_schema.get("properties") or {}).keys())
        if title == "CandidatePatchOutput" or "unified_diff" in props:
            return "patch"
        if title == "RefactorPlan" or "steps" in props:
            return "plan"
    mode = str(payload.get("mode") or "").lower()
    if mode in {"plan", "patch"}:
        return mode
    return "plan"


def _count_ast_statements(node: ast.AST) -> int:
    return sum(1 for item in ast.walk(node) if isinstance(item, ast.stmt))


def _is_forbidden_in_extracted_slice(stmts: Sequence[ast.stmt]) -> bool:
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(
                node,
                (ast.Return, ast.Yield, ast.YieldFrom, ast.Break, ast.Continue, ast.Global, ast.Nonlocal),
            ):
                return True
    return False


def _collect_loads_and_stores(stmts: Sequence[ast.stmt]) -> tuple[set[str], set[str]]:
    loads: set[str] = set()
    stores: set[str] = set()
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name):
                if isinstance(node.ctx, ast.Load):
                    loads.add(node.id)
                elif isinstance(node.ctx, (ast.Store, ast.Del)):
                    stores.add(node.id)
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                loads.add(node.target.id)
                stores.add(node.target.id)
    return loads, stores


def _function_param_names(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    names: list[str] = []
    for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs):
        names.append(arg.arg)
    if fn.args.vararg is not None:
        names.append(fn.args.vararg.arg)
    if fn.args.kwarg is not None:
        names.append(fn.args.kwarg.arg)
    return names


def _collect_defined_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return names


def _unique_helper_name(base: str, existing_names: set[str]) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_]", "_", base).strip("_") or "helper"
    if not clean.startswith("_"):
        clean = f"_{clean}"
    candidate = clean
    idx = 2
    while candidate in existing_names:
        candidate = f"{clean}_{idx}"
        idx += 1
    return candidate


def _find_matching_test_selector(target_files: Sequence[str], all_files: Sequence[str]) -> str | None:
    test_files = [f for f in all_files if f.endswith(".py") and _is_test_path(f) and not f.endswith("conftest.py")]
    if not test_files:
        return None
    for tf in target_files:
        stem = PurePosixPath(tf).stem
        for candidate in test_files:
            if stem in PurePosixPath(candidate).stem:
                return candidate
    return test_files[0] if len(test_files) == 1 else None


def _normalize_stmt_ast(stmt: ast.AST, var_map: dict[str, str]) -> str:
    """Return a canonical AST string abstracting local variable names for duplicate detection."""
    if isinstance(stmt, ast.Name):
        if stmt.id in var_map:
            return f"Name({var_map[stmt.id]})"
        return f"Name({stmt.id})"
    fields: list[str] = []
    for field_name, value in ast.iter_fields(stmt):
        if field_name in {"lineno", "col_offset", "end_lineno", "end_col_offset", "ctx"}:
            continue
        if isinstance(value, list):
            rendered = "[" + ",".join(
                _normalize_stmt_ast(v, var_map) if isinstance(v, ast.AST) else repr(v)
                for v in value
            ) + "]"
        elif isinstance(value, ast.AST):
            rendered = _normalize_stmt_ast(value, var_map)
        else:
            rendered = repr(value)
        fields.append(f"{field_name}={rendered}")
    return f"{type(stmt).__name__}({','.join(fields)})"


def _find_duplicate_block_pair(
    tree: ast.Module,
) -> tuple[ast.FunctionDef, int, int, ast.FunctionDef, int, int] | None:
    """Find two top-level functions sharing a duplicated statement sequence."""
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(funcs) < 2:
        return None

    for i in range(len(funcs)):
        fn1 = funcs[i]
        params1 = _function_param_names(fn1)
        map1 = {p: f"__p{idx}" for idx, p in enumerate(params1)}
        for j in range(i + 1, len(funcs)):
            fn2 = funcs[j]
            params2 = _function_param_names(fn2)
            map2 = {p: f"__p{idx}" for idx, p in enumerate(params2)}
            max_span = min(len(fn1.body), len(fn2.body))
            for span in range(max_span, 0, -1):
                for s1 in range(len(fn1.body) - span + 1):
                    slice1 = fn1.body[s1 : s1 + span]
                    if span == 1 and _count_ast_statements(slice1[0]) < 2:
                        continue
                    if _is_forbidden_in_extracted_slice(slice1):
                        continue
                    sig1 = tuple(_normalize_stmt_ast(st, map1) for st in slice1)
                    sig1_raw = tuple(_normalize_stmt_ast(st, {}) for st in slice1)
                    for s2 in range(len(fn2.body) - span + 1):
                        slice2 = fn2.body[s2 : s2 + span]
                        if _is_forbidden_in_extracted_slice(slice2):
                            continue
                        sig2 = tuple(_normalize_stmt_ast(st, map2) for st in slice2)
                        sig2_raw = tuple(_normalize_stmt_ast(st, {}) for st in slice2)
                        if sig1_raw == sig2_raw or (len(params1) == len(params2) and sig1 == sig2):
                            return fn1, s1, s1 + span, fn2, s2, s2 + span
    return None


def _select_extraction_slice(
    fn: ast.FunctionDef,
) -> tuple[int, int, list[str], list[str]] | None:
    """Find a behavior-preserving contiguous statement slice inside `fn.body` to extract."""
    body = fn.body
    # Skip leading docstring if present
    start_floor = 1 if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ) else 0

    if len(body) - start_floor < 2:
        return None

    params = set(_function_param_names(fn))
    best: tuple[int, int, int, list[str], list[str]] | None = None

    for lo in range(start_floor, len(body)):
        for hi in range(len(body), lo + 1, -1):
            # Leave at least 1 statement in the caller unless extracting a compound block
            if lo == start_floor and hi == len(body):
                continue
            slice_stmts = body[lo:hi]
            if _is_forbidden_in_extracted_slice(slice_stmts):
                continue
            stmt_weight = sum(_count_ast_statements(s) for s in slice_stmts)
            if stmt_weight < 2:
                continue

            _, before_stores = _collect_loads_and_stores(body[:lo])
            defined_before = params | before_stores
            slice_loads, slice_stores = _collect_loads_and_stores(slice_stmts)
            after_loads, _ = _collect_loads_and_stores(body[hi:])

            # Only consider variables defined in the function scope as helper parameters
            helper_params = sorted(slice_loads & defined_before)
            return_vars = sorted(slice_stores & after_loads)
            # Prefer mid-sized slices with clean I/O
            score = stmt_weight - len(return_vars)
            if best is None or score > best[0]:
                best = (score, lo, hi, helper_params, return_vars)

    if best is not None:
        _, lo, hi, helper_params, return_vars = best
        return lo, hi, helper_params, return_vars

    # Fallback: single compound statement (if/for/with/try) inside body with >= 2 statements
    for idx in range(start_floor, len(body)):
        stmt = body[idx]
        if _count_ast_statements(stmt) >= 2 and not _is_forbidden_in_extracted_slice([stmt]):
            _, before_stores = _collect_loads_and_stores(body[:idx])
            defined_before = params | before_stores
            slice_loads, slice_stores = _collect_loads_and_stores([stmt])
            after_loads, _ = _collect_loads_and_stores(body[idx + 1 :])
            return (
                idx,
                idx + 1,
                sorted(slice_loads & defined_before),
                sorted(slice_stores & after_loads),
            )

    return None


def _synthesize_unified_diff(rel_path: str, old_text: str, new_text: str) -> str:
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    diff_lines = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            lineterm="",
        )
    )
    if not diff_lines:
        return ""
    return "\n".join(diff_lines) + "\n"


def _apply_extract_helper(rel_path: str, source: str, target_symbol: str | None) -> tuple[str, str] | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    lines = source.splitlines(keepends=True)
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if not funcs:
        return None

    # Choose target function: explicit target_symbol, else longest >20 stmt func, else longest non-private func
    candidates = [f for f in funcs if not f.name.startswith("_")] or funcs
    if target_symbol:
        named = [f for f in funcs if f.name == target_symbol]
        if named:
            candidates = named

    candidates_sorted = sorted(candidates, key=lambda f: _count_ast_statements(f), reverse=True)
    existing_names = _collect_defined_names(tree)

    for fn in candidates_sorted:
        extracted = _select_extraction_slice(fn)
        if extracted is None:
            continue
        lo, hi, helper_params, return_vars = extracted
        first_stmt = fn.body[lo]
        last_stmt = fn.body[hi - 1]
        if first_stmt.lineno is None or last_stmt.end_lineno is None or fn.lineno is None:
            continue

        start_line = first_stmt.lineno - 1
        end_line = last_stmt.end_lineno
        insert_line = fn.lineno - 1
        if fn.decorator_list and fn.decorator_list[0].lineno:
            insert_line = fn.decorator_list[0].lineno - 1

        raw_slice = "".join(lines[start_line:end_line])
        dedented_slice = textwrap.dedent(raw_slice).rstrip("\r\n")
        if not dedented_slice:
            continue

        helper_name = _unique_helper_name(f"_{fn.name}_helper", existing_names)
        param_str = ", ".join(helper_params)
        helper_lines = [f"def {helper_name}({param_str}):\n"]
        for sl in dedented_slice.splitlines():
            helper_lines.append(f"    {sl}\n" if sl.strip() else "\n")
        if return_vars:
            helper_lines.append(f"    return {', '.join(return_vars)}\n")
        helper_lines.append("\n\n")

        # Determine indentation inside fn at start_line
        first_raw_line = lines[start_line]
        indent = first_raw_line[: len(first_raw_line) - len(first_raw_line.lstrip(" \t"))]
        call_expr = f"{helper_name}({param_str})"
        if return_vars:
            call_stmt = f"{indent}{', '.join(return_vars)} = {call_expr}\n"
        else:
            call_stmt = f"{indent}{call_expr}\n"

        # Rebuild source: replace slice first (lower in file), then insert helper before fn
        new_lines = list(lines)
        new_lines[start_line:end_line] = [call_stmt]
        new_lines[insert_line:insert_line] = helper_lines
        new_source = "".join(new_lines)
        try:
            ast.parse(new_source)
        except SyntaxError:
            continue
        diff = _synthesize_unified_diff(rel_path, source, new_source)
        if diff:
            return diff, f"Extracted private helper `{helper_name}` from `{fn.name}` in `{rel_path}`."

    # Last-resort whole-body delegation for compact functions when extract explicitly requested
    fn = candidates_sorted[0]
    if fn.body and fn.lineno and fn.body[0].lineno and fn.end_lineno:
        start_idx = 1 if (
            isinstance(fn.body[0], ast.Expr)
            and isinstance(fn.body[0].value, ast.Constant)
            and isinstance(fn.body[0].value.value, str)
            and len(fn.body) > 1
        ) else 0
        body_start = fn.body[start_idx].lineno - 1
        body_end = fn.end_lineno
        helper_name = _unique_helper_name(f"_{fn.name}_impl", existing_names)
        params = _function_param_names(fn)
        param_str = ", ".join(params)
        raw_body = textwrap.dedent("".join(lines[body_start:body_end])).rstrip("\r\n")
        helper_lines = [f"def {helper_name}({param_str}):\n"]
        for sl in raw_body.splitlines():
            helper_lines.append(f"    {sl}\n" if sl.strip() else "\n")
        helper_lines.append("\n\n")
        insert_line = (fn.decorator_list[0].lineno - 1) if fn.decorator_list else (fn.lineno - 1)
        first_raw_line = lines[body_start]
        indent = first_raw_line[: len(first_raw_line) - len(first_raw_line.lstrip(" \t"))]
        new_lines = list(lines)
        new_lines[body_start:body_end] = [f"{indent}return {helper_name}({param_str})\n"]
        new_lines[insert_line:insert_line] = helper_lines
        new_source = "".join(new_lines)
        try:
            ast.parse(new_source)
        except SyntaxError:
            return None
        diff = _synthesize_unified_diff(rel_path, source, new_source)
        if diff:
            return diff, f"Extracted private implementation helper `{helper_name}` from `{fn.name}` in `{rel_path}`."
    return None


def _apply_deduplicate_helper(rel_path: str, source: str) -> tuple[str, str] | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    pair = _find_duplicate_block_pair(tree)
    if pair is None:
        return None
    fn1, lo1, hi1, fn2, lo2, hi2 = pair

    lines = source.splitlines(keepends=True)
    existing_names = _collect_defined_names(tree)
    helper_name = _unique_helper_name("_shared_helper", existing_names)

    params1 = _function_param_names(fn1)
    params2 = _function_param_names(fn2)
    slice1 = fn1.body[lo1:hi1]
    slice2 = fn2.body[lo2:hi2]

    _, before1 = _collect_loads_and_stores(fn1.body[:lo1])
    defined1 = set(params1) | before1
    loads1, stores1 = _collect_loads_and_stores(slice1)
    after1, _ = _collect_loads_and_stores(fn1.body[hi1:])

    _, before2 = _collect_loads_and_stores(fn2.body[:lo2])
    defined2 = set(params2) | before2
    loads2, stores2 = _collect_loads_and_stores(slice2)
    after2, _ = _collect_loads_and_stores(fn2.body[hi2:])

    helper_params = sorted(loads1 & defined1)
    # Map param positions if fn2 uses different param names
    p1_to_p2 = dict(zip(params1, params2))
    args_for_fn1 = list(helper_params)
    args_for_fn2: list[str] = []
    for hp in helper_params:
        if hp in defined2 and hp not in params1:
            args_for_fn2.append(hp)
        elif hp in p1_to_p2 and p1_to_p2[hp] in defined2:
            args_for_fn2.append(p1_to_p2[hp])
        elif hp in defined2:
            args_for_fn2.append(hp)
        else:
            return None

    return_vars1 = sorted(stores1 & after1)
    return_vars2 = sorted(stores2 & after2)
    if len(return_vars1) != len(return_vars2):
        return None

    start1, end1 = slice1[0].lineno - 1, slice1[-1].end_lineno
        # type: ignore[operator]
    start2, end2 = slice2[0].lineno - 1, slice2[-1].end_lineno
    if start1 is None or end1 is None or start2 is None or end2 is None:
        return None

    raw_slice = textwrap.dedent("".join(lines[start1:end1])).rstrip("\r\n")
    helper_lines = [f"def {helper_name}({', '.join(helper_params)}):\n"]
    for sl in raw_slice.splitlines():
        helper_lines.append(f"    {sl}\n" if sl.strip() else "\n")
    if return_vars1:
        helper_lines.append(f"    return {', '.join(return_vars1)}\n")
    helper_lines.append("\n\n")

    indent1 = lines[start1][: len(lines[start1]) - len(lines[start1].lstrip(" \t"))]
    indent2 = lines[start2][: len(lines[start2]) - len(lines[start2].lstrip(" \t"))]
    call1 = f"{helper_name}({', '.join(args_for_fn1)})"
    call2 = f"{helper_name}({', '.join(args_for_fn2)})"
    repl1 = f"{indent1}{', '.join(return_vars1)} = {call1}\n" if return_vars1 else f"{indent1}{call1}\n"
    repl2 = f"{indent2}{', '.join(return_vars2)} = {call2}\n" if return_vars2 else f"{indent2}{call2}\n"

    insert_line = (fn1.decorator_list[0].lineno - 1) if fn1.decorator_list else (fn1.lineno - 1)
    new_lines = list(lines)
    # Apply from bottom to top so line indices remain valid
    if start2 > start1:
        new_lines[start2:end2] = [repl2]
        new_lines[start1:end1] = [repl1]
    else:
        new_lines[start1:end1] = [repl1]
        new_lines[start2:end2] = [repl2]
    new_lines[insert_line:insert_line] = helper_lines
    new_source = "".join(new_lines)
    try:
        ast.parse(new_source)
    except SyntaxError:
        return None
    diff = _synthesize_unified_diff(rel_path, source, new_source)
    if diff:
        return (
            diff,
            f"Deduplicated shared logic between `{fn1.name}` and `{fn2.name}` into `{helper_name}` in `{rel_path}`.",
        )
    return None


def _apply_public_api_change(
    rel_path: str,
    source: str,
    goal: str,
    target_symbol: str | None,
) -> tuple[str, str] | None:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None

    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
    if not funcs:
        return None

    fn = funcs[0]
    if target_symbol:
        for cand in funcs:
            if cand.name == target_symbol:
                fn = cand
                break
    else:
        for cand in funcs:
            if re.search(rf"\b{re.escape(cand.name)}\b", goal):
                fn = cand
                break

    match = _PARAM_NAME_RE.search(goal)
    param_name = match.group(1) if match else "mode"
    existing_params = set(_function_param_names(fn))
    if param_name in existing_params:
        param_name = f"{param_name}_option"

    is_required = bool(re.search(r"\brequired\b", goal, re.IGNORECASE))
    param_spec = param_name if is_required else f'{param_name}=None'

    lines = source.splitlines(keepends=True)
    # Locate the balanced closing ')' of the function signature header (supports '-> Ret:' annotations)
    def_idx = fn.lineno - 1
    body_floor = (fn.body[0].lineno - 1) if fn.body and fn.body[0].lineno else min(len(lines), def_idx + 12)
    paren_depth = 0
    seen_open = False
    target_line_idx: int | None = None
    target_col: int | None = None
    in_str: str | None = None
    escaped = False

    for idx in range(def_idx, min(len(lines), body_floor + 1)):
        line = lines[idx]
        for col, ch in enumerate(line):
            if in_str is not None:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == in_str:
                    in_str = None
                continue
            if ch == "#":
                break
            if ch in ("'", '"'):
                in_str = ch
                continue
            if ch == "(":
                paren_depth += 1
                seen_open = True
            elif ch == ")" and seen_open:
                paren_depth -= 1
                if paren_depth == 0:
                    target_line_idx = idx
                    target_col = col
                    break
        if target_line_idx is not None:
            break

    if target_line_idx is None or target_col is None:
        return None

    sig_line = lines[target_line_idx]
    before = sig_line[:target_col]
    after = sig_line[target_col:]
    if before.rstrip().endswith("("):
        lines[target_line_idx] = f"{before}{param_spec}{after}"
    elif before.rstrip().endswith(","):
        lines[target_line_idx] = f"{before} {param_spec}{after}"
    else:
        lines[target_line_idx] = f"{before}, {param_spec}{after}"

    new_source = "".join(lines)
    try:
        ast.parse(new_source)
    except SyntaxError:
        return None
    diff = _synthesize_unified_diff(rel_path, source, new_source)
    if diff:
        return diff, f"Updated public API signature of `{fn.name}` in `{rel_path}` with `{param_spec}`."
    return None


def _synthesize_plan(payload: dict[str, Any]) -> dict[str, Any]:
    goal = str(payload.get("goal") or "Refactor code safely")
    scope_paths = [str(p) for p in (payload.get("scope_paths") or [])]
    target_symbol = payload.get("target_symbol")
    new_symbol_name = payload.get("new_symbol_name")
    allow_api_change = bool(payload.get("allow_api_change", False))
    max_steps = max(1, int(payload.get("max_steps") or 6))
    all_files = [str(p) for p in (payload.get("all_files") or [])]
    files: dict[str, str] = {
        str(k): str(v) for k, v in (payload.get("files") or {}).items() if isinstance(v, str)
    }

    py_files = [p for p in files if p.endswith(".py") and (not _is_test_path(p) or p in scope_paths)]
    if scope_paths:
        scoped = [
            p
            for p in py_files
            if any(p == s or p.startswith(s.rstrip("/") + "/") for s in scope_paths)
        ]
        if scoped:
            py_files = scoped
    if not py_files:
        py_files = [p for p in all_files if p.endswith(".py") and not _is_test_path(p)]

    # 1. Semantic rename when both target_symbol and new_symbol_name are supplied
    if target_symbol and new_symbol_name:
        matching_files = [
            p for p, content in files.items() if p.endswith(".py") and re.search(rf"\b{re.escape(target_symbol)}\b", content)
        ] or py_files[:3]
        expected_api = False
        if not str(target_symbol).startswith("_"):
            for p in matching_files:
                if _is_test_path(p):
                    continue
                src = files.get(p, "")
                try:
                    tree = ast.parse(src)
                except SyntaxError:
                    continue
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == target_symbol:
                        expected_api = True
                        break
        selector = _find_matching_test_selector(matching_files, all_files)
        return {
            "summary": f"Semantically rename `{target_symbol}` to `{new_symbol_name}` across {len(matching_files)} file(s).",
            "steps": [
                {
                    "step_id": "step-1",
                    "title": f"Rename `{target_symbol}` to `{new_symbol_name}`",
                    "objective": f"Safely rename symbol `{target_symbol}` to `{new_symbol_name}` while preserving references and tests.",
                    "operation_kind": "semantic_rename",
                    "target_files": matching_files,
                    "target_symbol": target_symbol,
                    "new_symbol_name": new_symbol_name,
                    "preconditions": [
                        "Baseline test suite passes",
                        "Pre-step Git checkpoint and API snapshot recorded",
                    ],
                    "postconditions": [
                        f"Zero old references to `{target_symbol}` remain",
                        "All tests pass",
                    ],
                    "test_selector": selector,
                    "expected_api_change": expected_api,
                    "rationale": "AST/token-aware semantic rename avoids partial string corruption.",
                }
            ],
            "risks": ["Check for dynamic getattr/string references or public API impact."],
        }

    # Analyze each candidate Python file's AST
    analyzed_targets: list[tuple[str, str, str | None, bool]] = []
    # (rel_path, kind, target_fn_name, expected_api)
    wants_api_change = bool(allow_api_change and _API_CHANGE_KEYWORDS_RE.search(goal))
    wants_dedup = bool(_DEDUP_KEYWORDS_RE.search(goal))
    wants_extract = bool(_EXTRACT_KEYWORDS_RE.search(goal))

    for path in sorted(py_files):
        src = files.get(path, "")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue

        if wants_api_change:
            pub_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
            if pub_funcs:
                analyzed_targets.append((path, "api_change", pub_funcs[0].name, True))
                continue

        if wants_dedup and _find_duplicate_block_pair(tree) is not None:
            analyzed_targets.append((path, "dedup", None, False))
            continue

        funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]
        long_funcs = [f for f in funcs if _count_ast_statements(f) > 20]
        if long_funcs:
            for lf in long_funcs:
                analyzed_targets.append((path, "extract", lf.name, False))
            continue

        if _find_duplicate_block_pair(tree) is not None:
            analyzed_targets.append((path, "dedup", None, False))
            continue

        if funcs and (wants_extract or len(py_files) >= 1):
            ranked = sorted(funcs, key=lambda f: _count_ast_statements(f), reverse=True)
            analyzed_targets.append((path, "extract", ranked[0].name, False))

    if not analyzed_targets and py_files:
        analyzed_targets.append((py_files[0], "extract", None, wants_api_change))

    want_multi = bool(_MULTISTEP_KEYWORDS_RE.search(goal)) or len({t[0] for t in analyzed_targets}) > 1
    max_planned = min(max_steps, 2) if (want_multi and max_steps >= 2 and len(analyzed_targets) >= 2) else 1

    steps: list[dict[str, Any]] = []
    for idx, (path, kind, fn_name, expected_api) in enumerate(analyzed_targets[:max_planned], start=1):
        selector = _find_matching_test_selector([path], all_files)
        if kind == "dedup":
            title = f"Deduplicate shared logic in {PurePosixPath(path).name}"
            obj = f"Extract duplicated logic in `{path}` into a private shared helper while preserving behavior."
        elif kind == "api_change":
            title = f"Update public API in {PurePosixPath(path).name}"
            obj = f"Apply requested public API signature update in `{path}` (requires HITL api_change approval)."
        else:
            fn_label = f"`{fn_name}`" if fn_name else "target function"
            title = f"Extract private helper in {PurePosixPath(path).name}"
            obj = f"Extract a cohesive private `_helper` from {fn_label} in `{path}` while preserving behavior."
        steps.append(
            {
                "step_id": f"step-{idx}",
                "title": title,
                "objective": obj,
                "operation_kind": "patch",
                "target_files": [path],
                "target_symbol": fn_name,
                "new_symbol_name": None,
                "preconditions": [
                    "Baseline tests pass",
                    "Pre-step Git checkpoint created",
                ],
                "postconditions": [
                    "Step and full tests pass",
                    "Public API preserved" if not expected_api else "HITL api_change approval recorded",
                ],
                "test_selector": selector,
                "expected_api_change": expected_api,
                "rationale": f"Small isolated AST-grounded refactor step targeting `{path}`.",
            }
        )

    return {
        "summary": f"Small-step behavior-preserving refactor plan ({len(steps)} step(s)) for: {goal[:120]}",
        "steps": steps,
        "risks": [
            "Ensure behavior, exceptions, and side effects remain unchanged across extracted helpers."
        ],
    }


def _synthesize_patch(payload: dict[str, Any]) -> dict[str, Any]:
    goal = str(payload.get("goal") or "")
    allow_api_change = bool(payload.get("allow_api_change", False))
    step = dict(payload.get("step") or {})
    target_files = [str(p) for p in (step.get("target_files") or [])]
    target_symbol = step.get("target_symbol")
    expected_api = bool(step.get("expected_api_change", False))
    files: dict[str, str] = {
        str(k): str(v) for k, v in (payload.get("files") or {}).items() if isinstance(v, str)
    }

    candidates = [p for p in target_files if p in files] or list(files.keys())
    for rel_path in candidates:
        source = files[rel_path]
        result: tuple[str, str] | None = None

        if expected_api or (allow_api_change and _API_CHANGE_KEYWORDS_RE.search(goal)):
            result = _apply_public_api_change(rel_path, source, goal, target_symbol)

        if result is None and _DEDUP_KEYWORDS_RE.search(goal + " " + str(step.get("objective", ""))):
            result = _apply_deduplicate_helper(rel_path, source)

        if result is None:
            result = _apply_extract_helper(rel_path, source, target_symbol)

        if result is None:
            result = _apply_deduplicate_helper(rel_path, source)

        if result is not None:
            diff_text, rationale = result
            return {
                "target_files": [rel_path],
                "unified_diff": diff_text,
                "rationale": rationale,
                "allow_rename_test_updates": False,
            }

    # Minimal safe no-op or comment? Never return empty diff since CandidatePatchOutput requires min_length=1;
    # return clear diagnostic diff failure if no Python file was parseable.
    fallback_path = candidates[0] if candidates else "unknown.py"
    return {
        "target_files": [fallback_path],
        "unified_diff": "",
        "rationale": "Could not synthesize a valid behavior-preserving AST diff for the target file.",
        "allow_rename_test_updates": False,
    }


class OfflineRefactorLLM:
    """Deterministic AST-driven offline LLM double implementing `LLMClient` for UC-10."""

    name = "offline_safe_refactor"

    def __init__(self, model: str = "offline-safe-refactor-v1") -> None:
        self.model = model
        self.calls: list[list[LLMMessage]] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def complete(
        self,
        messages: Sequence[LLMMessage],
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.calls.append(list(messages))
        user_msg = next((m.content for m in messages if m.role == "user"), "")
        payload = extract_untrusted_payload(user_msg)
        mode = _detect_mode(response_schema, payload)

        if mode == "patch":
            result = _synthesize_patch(payload)
        else:
            result = _synthesize_plan(payload)

        return LLMResponse(
            text=json.dumps(result, ensure_ascii=False, indent=2),
            model=self.model,
        )
