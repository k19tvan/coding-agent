"""Opt-in lightweight pure-AST mutation check executed in an isolated copy workspace."""

from __future__ import annotations

import ast
import copy
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from agent_system.core.contracts import RunTestsInput, RunTestsOutput
from agent_system.subagents.issue_agent.tools.run_tests import run_tests_with_env
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.test_generation_agent.contracts import (
    MutantRecord,
    MutationSummary,
)

RunTestsCallable = Callable[[Path, str, int, Sequence[str]], RunTestsOutput]

_CMP_SWAPS: dict[type[ast.cmpop], tuple[type[ast.cmpop], str, str]] = {
    ast.Eq: (ast.NotEq, "cmp_swap", "== -> !="),
    ast.NotEq: (ast.Eq, "cmp_swap", "!= -> =="),
    ast.Lt: (ast.GtE, "cmp_swap", "< -> >="),
    ast.LtE: (ast.Gt, "cmp_swap", "<= -> >"),
    ast.Gt: (ast.LtE, "cmp_swap", "> -> <="),
    ast.GtE: (ast.Lt, "cmp_swap", ">= -> <"),
    ast.Is: (ast.IsNot, "cmp_swap", "is -> is not"),
    ast.IsNot: (ast.Is, "cmp_swap", "is not -> is"),
    ast.In: (ast.NotIn, "cmp_swap", "in -> not in"),
    ast.NotIn: (ast.In, "cmp_swap", "not in -> in"),
}

_BINOP_SWAPS: dict[type[ast.operator], tuple[type[ast.operator], str, str]] = {
    ast.Add: (ast.Sub, "binop_swap", "+ -> -"),
    ast.Sub: (ast.Add, "binop_swap", "- -> +"),
    ast.Mult: (ast.FloorDiv, "binop_swap", "* -> //"),
    ast.FloorDiv: (ast.Mult, "binop_swap", "// -> *"),
    ast.Div: (ast.Mult, "binop_swap", "/ -> *"),
}


@dataclass(frozen=True)
class GeneratedMutant:
    """Single-site AST mutant before execution."""

    mutant_id: str
    lineno: int
    operator: str
    description: str
    mutated_source: str
    compile_valid: bool
    compile_error: str | None = None


def _is_docstring_expr(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


def _is_type_checking_if(node: ast.If) -> bool:
    test = node.test
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _collect_excluded_nodes(tree: ast.Module) -> set[int]:
    """Return AST node object IDs excluded from mutation (docstrings, annotations, TYPE_CHECKING, __all__)."""
    excluded: set[int] = set()

    def _mark_subtree(node: ast.AST | None) -> None:
        if node is None:
            return
        for sub in ast.walk(node):
            excluded.add(id(sub))

    if tree.body and _is_docstring_expr(tree.body[0]):
        _mark_subtree(tree.body[0])

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.body and _is_docstring_expr(node.body[0]):
                _mark_subtree(node.body[0])
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _mark_subtree(node.returns)
                for dec in node.decorator_list:
                    _mark_subtree(dec)
                for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                    _mark_subtree(a.annotation)
                if node.args.vararg:
                    _mark_subtree(node.args.vararg.annotation)
                if node.args.kwarg:
                    _mark_subtree(node.args.kwarg.annotation)
        elif isinstance(node, ast.AnnAssign):
            _mark_subtree(node.annotation)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == "__all__":
                    _mark_subtree(node)
        elif isinstance(node, ast.If) and _is_type_checking_if(node):
            _mark_subtree(node)

    return excluded


@dataclass(frozen=True)
class _MutationSite:
    lineno: int
    operator: str
    description: str
    node_path: tuple[Any, ...]


def _walk_executable_sites(tree: ast.Module, excluded_ids: set[int]) -> list[_MutationSite]:
    """Collect deterministic single-site mutation candidates inside executable function bodies."""
    sites: list[_MutationSite] = []

    def _visit(node: ast.AST, path: tuple[Any, ...], in_callable: bool) -> None:
        if id(node) in excluded_ids:
            return
        now_callable = in_callable or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        lineno = int(getattr(node, "lineno", 1) or 1)

        if now_callable:
            if isinstance(node, ast.Compare) and len(node.ops) == 1:
                swap = _CMP_SWAPS.get(type(node.ops[0]))
                if swap is not None:
                    sites.append(_MutationSite(lineno, swap[1], swap[2], path))
            elif isinstance(node, ast.BinOp):
                swap = _BINOP_SWAPS.get(type(node.op))
                if swap is not None:
                    sites.append(_MutationSite(lineno, swap[1], swap[2], path))
            elif isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
                desc = "and -> or" if isinstance(node.op, ast.And) else "or -> and"
                sites.append(_MutationSite(lineno, "boolop_swap", desc, path))
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                sites.append(_MutationSite(lineno, "unary_not_drop", "not x -> x", path))
            elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
                desc = f"{node.value!r} -> {not node.value!r}"
                sites.append(_MutationSite(lineno, "bool_const_flip", desc, path))
            elif (
                isinstance(node, ast.Return)
                and isinstance(node.value, ast.Constant)
                and not isinstance(node.value.value, bool)
                and isinstance(node.value.value, (int, float, str))
            ):
                val = node.value.value
                if isinstance(val, str):
                    desc = "return str perturbation"
                else:
                    desc = f"return {val!r} -> {0 if val != 0 else 1!r}"
                sites.append(_MutationSite(lineno, "return_const", desc, path))

        for field_name, field_val in ast.iter_fields(node):
            if isinstance(field_val, ast.AST):
                _visit(field_val, (*path, field_name), now_callable)
            elif isinstance(field_val, list):
                for idx, item in enumerate(field_val):
                    if isinstance(item, ast.AST):
                        _visit(item, (*path, field_name, idx), now_callable)

    _visit(tree, (), False)
    return sites


def _apply_mutation_at_path(tree: ast.Module, site: _MutationSite) -> ast.Module:
    mutated = copy.deepcopy(tree)
    target: Any = mutated
    parent: Any = None
    last_step: Any = None
    for step in site.node_path:
        parent = target
        last_step = step
        target = target[step] if isinstance(step, int) else getattr(target, step)

    if site.operator == "cmp_swap" and isinstance(target, ast.Compare):
        new_op_cls = _CMP_SWAPS[type(target.ops[0])][0]
        target.ops[0] = new_op_cls()
    elif site.operator == "binop_swap" and isinstance(target, ast.BinOp):
        new_op_cls = _BINOP_SWAPS[type(target.op)][0]
        target.op = new_op_cls()
    elif site.operator == "boolop_swap" and isinstance(target, ast.BoolOp):
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()
    elif site.operator == "unary_not_drop" and isinstance(target, ast.UnaryOp) and parent is not None:
        if isinstance(last_step, int):
            parent[last_step] = target.operand
        else:
            setattr(parent, str(last_step), target.operand)
    elif site.operator == "bool_const_flip" and isinstance(target, ast.Constant) and isinstance(target.value, bool):
        target.value = not target.value
    elif site.operator == "return_const" and isinstance(target, ast.Return) and isinstance(target.value, ast.Constant):
        val = target.value.value
        if isinstance(val, str):
            target.value = ast.Constant(value="__mutated__" if not val else f"{val}__mutated")
        elif isinstance(val, float):
            target.value = ast.Constant(value=0.0 if val != 0.0 else 1.0)
        elif isinstance(val, int) and not isinstance(val, bool):
            target.value = ast.Constant(value=0 if val != 0 else 1)

    ast.fix_missing_locations(mutated)
    return mutated


def generate_ast_mutants(
    source_code: str,
    *,
    target_file: str,
    max_mutants: int = 10,
) -> list[GeneratedMutant]:
    """Generate up to `max_mutants` pure-AST single-site mutants for `source_code`."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return []

    canonical_original = ast.unparse(tree)
    excluded_ids = _collect_excluded_nodes(tree)
    sites = _walk_executable_sites(tree, excluded_ids)
    mutants: list[GeneratedMutant] = []

    for site in sites:
        if len(mutants) >= max_mutants:
            break
        mutated_tree = _apply_mutation_at_path(tree, site)
        mutated_source = ast.unparse(mutated_tree) + "\n"
        if mutated_source.strip() == canonical_original.strip():
            continue
        compile_valid = True
        compile_error: str | None = None
        try:
            compile(mutated_source, target_file, "exec")
        except SyntaxError as exc:
            compile_valid = False
            compile_error = f"{type(exc).__name__}: {exc.msg}"

        mutants.append(
            GeneratedMutant(
                mutant_id=f"M{len(mutants) + 1:02d}",
                lineno=site.lineno,
                operator=site.operator,
                description=site.description,
                mutated_source=mutated_source,
                compile_valid=compile_valid,
                compile_error=compile_error,
            )
        )

    return mutants


def _default_run_tests(
    workspace_root: Path,
    selector: str,
    timeout: int,
    extra_pythonpath: Sequence[str],
) -> RunTestsOutput:
    return run_tests_with_env(
        RunTestsInput(
            repo_path=str(workspace_root),
            selector=selector,
            timeout=timeout,
            cov_target=None,
        ),
        extra_pythonpath=list(extra_pythonpath) if extra_pythonpath else None,
    )


def _classify_mutant_output(output: RunTestsOutput) -> str:
    if output.status == "timeout":
        return "timeout"
    if (
        output.status == "passed"
        and output.exit_code == 0
        and output.failed == 0
        and output.errors == 0
    ):
        return "survived"
    if (
        output.status == "failed"
        and output.exit_code == 1
        and output.failed > 0
        and output.errors == 0
    ):
        return "killed"
    return "error"


def run_mutation_check(
    source_workspace_root: Path,
    *,
    target_file: str,
    test_rel_path: str,
    max_mutants: int = 10,
    mutant_timeout_seconds: int = 15,
    total_timeout_seconds: int = 90,
    extra_pythonpath: Sequence[str] = (),
    generated_test_source: str | None = None,
    run_tests_fn: RunTestsCallable | None = None,
) -> MutationSummary:
    """Run bounded AST mutation testing in an isolated copy workspace without modifying the source workspace."""
    started = time.monotonic()
    runner = run_tests_fn or _default_run_tests
    mut_ws: Workspace | None = None

    try:
        try:
            mut_ws = Workspace.create(source_workspace_root)
            abs_target = mut_ws.resolve(target_file)
            abs_test = mut_ws.resolve(test_rel_path)
            if generated_test_source is not None:
                abs_test.parent.mkdir(parents=True, exist_ok=True)
                abs_test.write_text(generated_test_source, encoding="utf-8")
            original_source = abs_target.read_text(encoding="utf-8")
        except (WorkspaceError, OSError) as exc:
            return MutationSummary(
                enabled=True,
                status="skipped_invalid_baseline",
                target_file=target_file,
                duration_seconds=round(time.monotonic() - started, 3),
                notes=[f"Could not materialize isolated mutation workspace: {exc}"],
            )

        try:
            baseline_out = runner(mut_ws.root, test_rel_path, mutant_timeout_seconds, extra_pythonpath)
        except Exception as exc:
            return MutationSummary(
                enabled=True,
                status="skipped_invalid_baseline",
                target_file=target_file,
                duration_seconds=round(time.monotonic() - started, 3),
                notes=[f"Mutation baseline run raised an error: {type(exc).__name__}: {exc}"],
            )

        if not (
            baseline_out.status == "passed"
            and baseline_out.exit_code == 0
            and baseline_out.passed > 0
            and baseline_out.failed == 0
            and baseline_out.errors == 0
        ):
            return MutationSummary(
                enabled=True,
                status="skipped_invalid_baseline",
                target_file=target_file,
                duration_seconds=round(time.monotonic() - started, 3),
                notes=[
                    "Baseline suite in isolated mutation workspace did not pass cleanly "
                    f"(status={baseline_out.status}, exit_code={baseline_out.exit_code}, "
                    f"passed={baseline_out.passed}, failed={baseline_out.failed}, errors={baseline_out.errors})."
                ],
            )

        mutants = generate_ast_mutants(original_source, target_file=target_file, max_mutants=max_mutants)
        if not mutants:
            return MutationSummary(
                enabled=True,
                status="skipped_no_mutants",
                target_file=target_file,
                duration_seconds=round(time.monotonic() - started, 3),
                notes=["No eligible AST mutation sites were found in executable function bodies."],
            )

        records: list[MutantRecord] = []
        counts = {"killed": 0, "survived": 0, "invalid": 0, "timeout": 0, "error": 0}
        budget_exhausted = False

        for mutant in mutants:
            if (time.monotonic() - started) >= total_timeout_seconds:
                budget_exhausted = True
                break

            if not mutant.compile_valid:
                counts["invalid"] += 1
                records.append(
                    MutantRecord(
                        mutant_id=mutant.mutant_id,
                        lineno=mutant.lineno,
                        operator=mutant.operator,
                        description=f"{mutant.description} ({mutant.compile_error or 'invalid AST'})",
                        outcome="invalid",
                        exit_code=None,
                        duration_seconds=0.0,
                    )
                )
                continue

            m_start = time.monotonic()
            exit_code: int | None = None
            try:
                abs_target.write_text(mutant.mutated_source, encoding="utf-8")
                out = runner(mut_ws.root, test_rel_path, mutant_timeout_seconds, extra_pythonpath)
                exit_code = out.exit_code
                outcome = _classify_mutant_output(out)
            except Exception:
                outcome = "error"
            finally:
                abs_target.write_text(original_source, encoding="utf-8")

            m_dur = round(time.monotonic() - m_start, 3)
            counts[outcome] += 1
            records.append(
                MutantRecord(
                    mutant_id=mutant.mutant_id,
                    lineno=mutant.lineno,
                    operator=mutant.operator,
                    description=mutant.description,
                    outcome=outcome,  # type: ignore[arg-type]
                    exit_code=exit_code,
                    duration_seconds=m_dur,
                )
            )

        denom = counts["killed"] + counts["survived"]
        score = round(counts["killed"] / denom, 4) if denom > 0 else None
        status = "budget_exhausted" if budget_exhausted else "completed"
        notes = [
            "Mutation score uses denominator = killed + survived; invalid, timeout, and error runs are excluded and never counted as killed."
        ]
        if budget_exhausted:
            notes.append(
                f"Stopped after evaluating {len(records)}/{len(mutants)} generated mutant(s) due to total timeout budget ({total_timeout_seconds}s)."
            )

        return MutationSummary(
            enabled=True,
            status=status,
            target_file=target_file,
            total_generated=len(mutants),
            killed=counts["killed"],
            survived=counts["survived"],
            invalid=counts["invalid"],
            timeout=counts["timeout"],
            error=counts["error"],
            evaluated_denominator=denom,
            mutation_score=score,
            duration_seconds=round(time.monotonic() - started, 3),
            notes=notes,
            mutants=records,
        )
    finally:
        if mut_ws is not None:
            mut_ws.cleanup()
