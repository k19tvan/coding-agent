"""LangGraph orchestrator for the UC-07 Unit Test Generation Subagent."""

from __future__ import annotations

import ast
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, TypedDict

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from agent_system.core.llm.metered import complete_traced
from agent_system.core.config import config
from agent_system.core.contracts import ApplyPatchInput
from agent_system.core.llm.client import (
    LLMClient,
    LLMError,
    create_llm_client,
    parse_json_object,
)
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.core.trace import TraceRecorder
from agent_system.skills import LoadedSkill, SkillError, SkillScopedRegistry
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.test_generation_agent.assertion_checker import (
    check_generated_test_source,
)
from agent_system.subagents.test_generation_agent.exception_checks import explicit_exception_checks
from agent_system.subagents.test_generation_agent.ast_analyzer import analyze_python_module
from agent_system.subagents.test_generation_agent.bug_classifier import (
    classify_test_failure,
)
from agent_system.subagents.test_generation_agent.contracts import (
    AssertionCheckResult,
    BugReport,
    CoverageComparison,
    CoverageSnapshot,
    GeneratedTestFileDraft,
    ModuleASTAnalysis,
    MutationSummary,
    RepairAttempt,
    TestGenerationError,
    TestGenerationReport,
    TestGenerationRequest,
    TestGenerationStatus,
    TestRunSummary,
    WorkspaceInvarianceProof,
    validate_request_id,
)
from agent_system.subagents.test_generation_agent.mutation import run_mutation_check
from agent_system.subagents.test_generation_agent.offline_llm import (
    OfflineTestGenerationLLM,
)
from agent_system.subagents.test_generation_agent.prompts import (
    build_generation_messages,
    build_repair_messages,
    generation_response_schema,
    redact_canary_and_secrets,
)
from agent_system.subagents.test_generation_agent.renderer import (
    render_test_generation_markdown,
)
from agent_system.subagents.test_generation_agent.runtime import (
    compare_coverage,
    run_coverage_measurement,
)
from agent_system.subagents.test_generation_agent.skill_executor import (
    execute_unit_test_generation_skill,
)
from agent_system.subagents.test_generation_agent.write_guard import (
    WorkspaceSnapshot,
    build_test_generation_registry,
    build_unified_add_diff,
    create_confined_audit_logger,
)

logger = logging.getLogger(__name__)

MAX_SYMBOL_GROUPS_PER_RUN = 20


def resolve_llm_client(llm: LLMClient | None = None) -> LLMClient:
    """Resolve explicit LLM client, offline AST/spec generator (`fake`), or OpenAI-compatible client."""
    if llm is not None:
        return llm
    if config.LLM_PROVIDER.strip().lower() == "fake":
        return OfflineTestGenerationLLM()
    return create_llm_client()


def _merge_generated_test_modules(
    sources: list[str],
    *,
    draft_ids: Sequence[str] | None = None,
    warnings_out: list[str] | None = None,
) -> str:
    """Merge multiple generated pytest module strings cleanly via AST, recording dropped invalid drafts."""
    if not sources:
        raise ValueError("No generated test drafts provided to merge.")

    future_imports: list[str] = []
    seen_future: set[str] = set()
    imports: list[str] = []
    seen_imports: set[str] = set()
    helpers: list[str] = []
    seen_helpers: set[str] = set()
    tests: list[str] = []
    seen_test_names: set[str] = set()
    parsed_entries: list[tuple[int, str, ast.Module]] = []

    for group_idx, src in enumerate(sources, start=1):
        draft_id = (
            str(draft_ids[group_idx - 1])
            if draft_ids is not None and group_idx - 1 < len(draft_ids)
            else f"group_{group_idx}"
        )
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError) as exc:
            raw_msg = getattr(exc, "msg", None) or str(exc) or "syntax error"
            safe_reason = redact_canary_and_secrets(" ".join(str(raw_msg).splitlines()).strip())[:120]
            lineno = getattr(exc, "lineno", None)
            line_part = f" at line {lineno}" if lineno else ""
            if warnings_out is not None:
                warnings_out.append(
                    f"Dropped unparseable generated test draft '{draft_id}': "
                    f"{type(exc).__name__}{line_part} ({safe_reason})."
                )
            continue
        parsed_entries.append((group_idx, src, tree))

    if not parsed_entries:
        raise ValueError(f"All {len(sources)} generated test draft(s) failed Python AST parsing.")

    if len(sources) == 1 and len(parsed_entries) == 1:
        return sources[0]

    for group_idx, _src, tree in parsed_entries:
        for stmt in tree.body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                continue
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
                code = ast.unparse(stmt)
                if code not in seen_future:
                    seen_future.add(code)
                    future_imports.append(code)
                continue
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                code = ast.unparse(stmt)
                if code not in seen_imports:
                    seen_imports.add(code)
                    imports.append(code)
                continue
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name.startswith("test_"):
                if stmt.name in seen_test_names:
                    stmt.name = f"{stmt.name}__g{group_idx}"
                seen_test_names.add(stmt.name)
                tests.append(ast.unparse(stmt))
                continue
            if isinstance(stmt, ast.ClassDef) and stmt.name.startswith("Test"):
                if stmt.name in seen_test_names:
                    stmt.name = f"{stmt.name}G{group_idx}"
                seen_test_names.add(stmt.name)
                tests.append(ast.unparse(stmt))
                continue
            code = ast.unparse(stmt)
            if code not in seen_helpers:
                seen_helpers.add(code)
                helpers.append(code)

    sections: list[str] = []
    if future_imports:
        sections.append("\n".join(future_imports))
    if imports:
        sections.append("\n".join(imports))
    if helpers:
        sections.append("\n\n".join(helpers))
    if tests:
        sections.append("\n\n".join(tests))
    if not sections:
        return parsed_entries[0][1]
    return "\n\n\n".join(sections) + "\n"


@dataclass
class _RunRuntime:
    """Mutable non-serialized per-run handles cleaned up deterministically in `finally`."""

    run_id: str
    request: TestGenerationRequest
    llm: LLMClient
    trace: TraceRecorder
    audit_logger: AuditLogger
    skills_root: Path | None
    workspace: Workspace | None = None
    snapshot: WorkspaceSnapshot | None = None
    bound_registry: Any = None
    loaded_skill: LoadedSkill | None = None
    scoped_registry: SkillScopedRegistry | None = None
    warnings: list[str] = field(default_factory=list)


class _GraphState(TypedDict, total=False):
    runtime: _RunRuntime
    analysis: ModuleASTAnalysis | None
    baseline_tests: TestRunSummary | None
    baseline_cov: CoverageSnapshot | None
    rendered_skill_block: str
    collected_context: dict[str, Any]
    generated_test_source: str
    generated_test_diff: str
    assertion_check: AssertionCheckResult | None
    generated_tests_run: TestRunSummary | None
    generated_cov: CoverageSnapshot | None
    full_suite_run: TestRunSummary | None
    coverage: CoverageComparison | None
    bug_reports: list[BugReport]
    repair_history: list[RepairAttempt]
    retries_used: int
    repair_trigger: Literal["assertion_quality", "test_failure", "insufficient_coverage", "schema_error"] | None
    repair_errors: list[str]
    invariance: WorkspaceInvarianceProof | None
    mutation: MutationSummary | None
    terminal_status: TestGenerationStatus | None
    terminal_error_code: str | None
    terminal_message: str | None
    next_action: str
    report: TestGenerationReport


class TestGenerationAgent:
    """UC-07 LangGraph Unit Test Generation Subagent."""

    __test__ = False

    def __init__(
        self,
        *,
        llm: LLMClient | None = None,
        skills_root: str | Path | None = None,
        audit_root: Path | None = None,
    ) -> None:
        self._explicit_llm = llm
        self.skills_root = Path(skills_root) if skills_root is not None else None
        self.audit_root = audit_root
        self._graph = self._build_graph()

    def _build_graph(self) -> Any:
        builder = StateGraph(_GraphState)
        builder.add_node("validate_request", self._node_validate_request)
        builder.add_node("create_workspace", self._node_create_workspace)
        builder.add_node("analyze_ast", self._node_analyze_ast)
        builder.add_node("baseline_coverage", self._node_baseline_coverage)
        builder.add_node("load_skill_and_context", self._node_load_skill_and_context)
        builder.add_node("generate_tests", self._node_generate_tests)
        builder.add_node("check_assertions", self._node_check_assertions)
        builder.add_node("write_tests_scoped", self._node_write_tests_scoped)
        builder.add_node("run_generated_tests", self._node_run_generated_tests)
        builder.add_node("triage_or_repair", self._node_triage_or_repair)
        builder.add_node("verify_coverage_and_invariance", self._node_verify_coverage_and_invariance)
        builder.add_node("finalize", self._node_finalize)

        builder.add_edge(START, "validate_request")
        builder.add_conditional_edges(
            "validate_request",
            lambda s: "finalize" if s.get("terminal_status") else "create_workspace",
            {"finalize": "finalize", "create_workspace": "create_workspace"},
        )
        builder.add_conditional_edges(
            "create_workspace",
            lambda s: "finalize" if s.get("terminal_status") else "analyze_ast",
            {"finalize": "finalize", "analyze_ast": "analyze_ast"},
        )
        builder.add_conditional_edges(
            "analyze_ast",
            lambda s: "finalize" if s.get("terminal_status") else "baseline_coverage",
            {"finalize": "finalize", "baseline_coverage": "baseline_coverage"},
        )
        builder.add_conditional_edges(
            "baseline_coverage",
            lambda s: (
                "verify_coverage_and_invariance"
                if s.get("terminal_status")
                else "load_skill_and_context"
            ),
            {
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
                "load_skill_and_context": "load_skill_and_context",
            },
        )
        builder.add_conditional_edges(
            "load_skill_and_context",
            lambda s: "verify_coverage_and_invariance" if s.get("terminal_status") else "generate_tests",
            {
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
                "generate_tests": "generate_tests",
            },
        )
        builder.add_conditional_edges(
            "generate_tests",
            lambda s: s.get("next_action", "check_assertions"),
            {
                "check_assertions": "check_assertions",
                "generate_tests": "generate_tests",
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
            },
        )
        builder.add_conditional_edges(
            "check_assertions",
            lambda s: s.get("next_action", "write_tests_scoped"),
            {
                "write_tests_scoped": "write_tests_scoped",
                "generate_tests": "generate_tests",
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
            },
        )
        builder.add_conditional_edges(
            "write_tests_scoped",
            lambda s: "verify_coverage_and_invariance" if s.get("terminal_status") else "run_generated_tests",
            {
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
                "run_generated_tests": "run_generated_tests",
            },
        )
        builder.add_conditional_edges(
            "run_generated_tests",
            lambda s: s.get("next_action", "triage_or_repair"),
            {
                "triage_or_repair": "triage_or_repair",
                "generate_tests": "generate_tests",
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
            },
        )
        builder.add_conditional_edges(
            "triage_or_repair",
            lambda s: s.get("next_action", "verify_coverage_and_invariance"),
            {
                "generate_tests": "generate_tests",
                "verify_coverage_and_invariance": "verify_coverage_and_invariance",
            },
        )
        builder.add_edge("verify_coverage_and_invariance", "finalize")
        builder.add_edge("finalize", END)
        # Runtime owns live handles and a disposable workspace, never checkpoint state.
        return builder.compile(checkpointer=False)

    def _node_validate_request(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        req = rt.request
        repo_path = Path(req.repo_path).expanduser()
        if not repo_path.exists() or not repo_path.is_dir():
            return {
                "terminal_status": "failed",
                "terminal_error_code": "invalid_repo_path",
                "terminal_message": f"Repository path does not exist or is not a directory: '{req.repo_path}'.",
            }
        rt.trace.add(
            "request_validated",
            target_file=req.target_file,
            dotted_module=req.dotted_module,
            min_coverage_delta=req.min_coverage_delta,
            max_retries=req.max_retries,
        )
        return {}

    def _node_create_workspace(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        try:
            ws = Workspace.create(rt.request.repo_path)
        except (WorkspaceError, OSError) as exc:
            return {
                "terminal_status": "failed",
                "terminal_error_code": "workspace_creation_failed",
                "terminal_message": redact_canary_and_secrets(f"Failed to create workspace copy: {exc}"),
            }
        rt.workspace = ws
        rt.snapshot = WorkspaceSnapshot.capture(ws.root)
        rt.trace.add(
            "workspace_created",
            preexisting_files=len(rt.snapshot.file_hashes),
        )
        return {}

    def _node_analyze_ast(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        assert rt.workspace is not None
        req = rt.request
        try:
            analysis = analyze_python_module(
                rt.workspace,
                target_file=req.target_file,
                dotted_module=req.dotted_module,
                target_symbols=req.target_symbols,
                max_symbols_per_group=req.max_symbols_per_group,
            )
        except TestGenerationError as exc:
            return {
                "terminal_status": exc.status,
                "terminal_error_code": exc.code,
                "terminal_message": redact_canary_and_secrets(str(exc)),
            }

        rt.warnings.extend(analysis.warnings)
        rt.bound_registry = build_test_generation_registry(
            rt.workspace,
            analysis,
            audit_logger=rt.audit_logger,
            run_id=rt.run_id,
            target_symbols=req.target_symbols,
        )
        rt.trace.add(
            "ast_analyzed",
            target_file=analysis.target_file,
            import_module=analysis.import_module,
            public_functions=len(analysis.public_functions),
            public_classes=len(analysis.public_classes),
            symbol_groups=len(analysis.symbol_groups),
        )
        return {"analysis": analysis}

    def _node_baseline_coverage(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        assert rt.workspace is not None and analysis is not None
        try:
            baseline_summary, baseline_cov = run_coverage_measurement(
                rt.workspace,
                analysis,
                registry=rt.bound_registry,
                selector=None,
                timeout=rt.request.timeout,
                is_baseline=True,
            )
        except TestGenerationError as exc:
            return {
                "terminal_status": exc.status,
                "terminal_error_code": exc.code,
                "terminal_message": redact_canary_and_secrets(str(exc)),
            }

        cov_cmp = compare_coverage(
            baseline_cov,
            baseline_cov,
            min_required_delta=rt.request.min_coverage_delta,
        )
        rt.trace.add(
            "baseline_coverage",
            percent_covered=baseline_cov.percent_covered,
            collected=baseline_summary.collected,
            measurement_mode=baseline_cov.measurement_mode,
            threshold_attainable=cov_cmp.threshold_attainable,
        )
        if not cov_cmp.threshold_attainable:
            return {
                "baseline_tests": baseline_summary,
                "baseline_cov": baseline_cov,
                "coverage": cov_cmp,
                "terminal_status": "inconclusive",
                "terminal_error_code": "coverage_threshold_unattainable",
                "terminal_message": (
                    f"Requested coverage delta ({rt.request.min_coverage_delta:.2f} pp) is unattainable "
                    f"from baseline {baseline_cov.percent_covered:.2f}%."
                ),
            }
        return {
            "baseline_tests": baseline_summary,
            "baseline_cov": baseline_cov,
        }

    def _node_load_skill_and_context(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        assert rt.workspace is not None and analysis is not None
        try:
            loaded_skill, scoped_registry, rendered_skill_block, collected_context = (
                execute_unit_test_generation_skill(
                    ws=rt.workspace,
                    analysis=analysis,
                    request=rt.request,
                    bound_registry=rt.bound_registry,
                    trace=rt.trace,
                    skills_root=rt.skills_root,
                )
            )
        except GraphBubbleUp:
            raise
        except TestGenerationError as exc:
            return {
                "terminal_status": exc.status,
                "terminal_error_code": exc.code,
                "terminal_message": redact_canary_and_secrets(str(exc)),
            }
        except SkillError as exc:
            return {
                "terminal_status": "failed",
                "terminal_error_code": "skill_error",
                "terminal_message": redact_canary_and_secrets(f"{type(exc).__name__}: {exc}"),
            }

        rt.loaded_skill = loaded_skill
        rt.scoped_registry = scoped_registry
        return {
            "rendered_skill_block": rendered_skill_block,
            "collected_context": collected_context,
        }

    def _node_generate_tests(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        assert analysis is not None
        req = rt.request
        ctx = state.get("collected_context") or {}
        source_code = str(ctx.get("target_source") or "")
        spec_text = str(ctx.get("resolved_specification") or "")
        skill_block = str(state.get("rendered_skill_block") or "")
        retries_used = int(state.get("retries_used") or 0)
        repair_history = list(state.get("repair_history") or [])
        repair_trigger = state.get("repair_trigger")

        merge_warnings: list[str] = []
        try:
            if repair_trigger is None:
                groups = list(analysis.symbol_groups or [])[:MAX_SYMBOL_GROUPS_PER_RUN]
                if len(groups) > 1:
                    draft_sources: list[str] = []
                    for group in groups:
                        msgs = build_generation_messages(
                            analysis,
                            source_code=source_code,
                            specification_text=spec_text,
                            requirements=req.requirements,
                            existing_tests_context=ctx,
                            symbol_group=group,
                            skill_prompt_block=skill_block,
                            coverage_before=state.get("baseline_cov"),
                        )
                        resp = complete_traced(rt.llm, rt.trace, msgs, response_schema=generation_response_schema())
                        draft = GeneratedTestFileDraft.model_validate(parse_json_object(resp.text))
                        draft_sources.append(draft.test_file_content)
                    merged_source = _merge_generated_test_modules(
                        draft_sources,
                        draft_ids=[g.group_id for g in groups],
                        warnings_out=merge_warnings,
                    )
                else:
                    single_group = groups[0] if groups else None
                    msgs = build_generation_messages(
                        analysis,
                        source_code=source_code,
                        specification_text=spec_text,
                        requirements=req.requirements,
                        existing_tests_context=ctx,
                        symbol_group=single_group,
                        skill_prompt_block=skill_block,
                        coverage_before=state.get("baseline_cov"),
                    )
                    resp = complete_traced(rt.llm, rt.trace, msgs, response_schema=generation_response_schema())
                    draft = GeneratedTestFileDraft.model_validate(parse_json_object(resp.text))
                    merged_source = draft.test_file_content
            else:
                msgs = build_repair_messages(
                    analysis,
                    source_code=source_code,
                    previous_test_source=str(state.get("generated_test_source") or ""),
                    trigger=repair_trigger,
                    errors=list(state.get("repair_errors") or []),
                    failure_summary=state.get("generated_tests_run"),
                    assertion_check=state.get("assertion_check"),
                    coverage_comparison=state.get("coverage"),
                    specification_text=spec_text,
                    requirements=req.requirements,
                    existing_tests_context=ctx,
                    skill_prompt_block=skill_block,
                    attempt=retries_used,
                    max_attempts=req.max_retries,
                )
                resp = complete_traced(rt.llm, rt.trace, msgs, response_schema=generation_response_schema())
                draft = GeneratedTestFileDraft.model_validate(parse_json_object(resp.text))
                merged_source = draft.test_file_content
        except LLMError as exc:
            for warn in merge_warnings:
                if warn not in rt.warnings:
                    rt.warnings.append(warn)
            return {
                "terminal_status": "failed",
                "terminal_error_code": f"llm_{exc.kind}",
                "terminal_message": redact_canary_and_secrets(f"LLM failure: {exc}"),
                "next_action": "verify_coverage_and_invariance",
            }
        except (ValueError, ValidationError) as exc:
            for warn in merge_warnings:
                if warn not in rt.warnings:
                    rt.warnings.append(warn)
                rt.trace.add("draft_parse_warning", warning=warn)
            err_text = redact_canary_and_secrets(str(exc))
            if retries_used < req.max_retries:
                next_retry = retries_used + 1
                repair_history.append(
                    RepairAttempt(
                        attempt=next_retry,
                        trigger="schema_error",
                        reason=err_text[:300],
                        action_taken="Regenerate test draft matching GeneratedTestFileDraft JSON schema.",
                    )
                )
                rt.trace.add("repair_scheduled", attempt=next_retry, trigger="schema_error")
                return {
                    "retries_used": next_retry,
                    "repair_history": repair_history,
                    "repair_trigger": "schema_error",
                    "repair_errors": [err_text],
                    "next_action": "generate_tests",
                }
            return {
                "terminal_status": "invalid_tests",
                "terminal_error_code": "schema_error",
                "terminal_message": f"LLM failed to produce valid GeneratedTestFileDraft JSON: {err_text}",
                "next_action": "verify_coverage_and_invariance",
            }

        for warn in merge_warnings:
            if warn not in rt.warnings:
                rt.warnings.append(warn)
            rt.trace.add("draft_parse_warning", warning=warn)

        checked = explicit_exception_checks(
            merged_source, {exc.exception_type for exc in analysis.raised_exceptions}
        )
        if checked != merged_source:
            rt.trace.add("exception_type_asserted")
            merged_source = checked

        rt.trace.add(
            "tests_generated",
            attempt=retries_used + 1,
            char_count=len(merged_source),
            chunked_groups=len(analysis.symbol_groups),
            dropped_drafts=len(merge_warnings),
        )
        return {
            "generated_test_source": merged_source,
            "repair_trigger": None,
            "repair_errors": [],
            "next_action": "check_assertions",
        }

    def _node_check_assertions(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        assert analysis is not None
        req = rt.request
        test_source = str(state.get("generated_test_source") or "")
        check_res = check_generated_test_source(
            test_source,
            analysis,
            target_symbols=req.target_symbols,
        )
        rt.trace.add(
            "assertion_checked",
            passed=check_res.passed,
            test_count=check_res.test_count,
            valid_test_count=check_res.valid_test_count,
        )
        if check_res.passed:
            return {
                "assertion_check": check_res,
                "next_action": "write_tests_scoped",
            }

        error_msgs = [
            f"{f.code} ({f.test_name or 'module'}): {f.message}"
            for f in check_res.findings
            if f.severity == "error"
        ] or ["Assertion quality check failed"]
        retries_used = int(state.get("retries_used") or 0)
        repair_history = list(state.get("repair_history") or [])
        if retries_used < req.max_retries:
            next_retry = retries_used + 1
            repair_history.append(
                RepairAttempt(
                    attempt=next_retry,
                    trigger="assertion_quality",
                    reason="; ".join(error_msgs)[:400],
                    failing_tests=[f.test_name for f in check_res.findings if f.test_name],
                    action_taken="Regenerate tests satisfying static AST assertion quality rules.",
                )
            )
            rt.trace.add("repair_scheduled", attempt=next_retry, trigger="assertion_quality")
            return {
                "assertion_check": check_res,
                "retries_used": next_retry,
                "repair_history": repair_history,
                "repair_trigger": "assertion_quality",
                "repair_errors": error_msgs,
                "next_action": "generate_tests",
            }

        return {
            "assertion_check": check_res,
            "terminal_status": "invalid_tests",
            "terminal_error_code": "assertion_quality_failed",
            "terminal_message": "Generated tests failed static assertion quality gate: " + "; ".join(error_msgs[:5]),
            "next_action": "verify_coverage_and_invariance",
        }

    def _node_write_tests_scoped(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        assert rt.workspace is not None and rt.scoped_registry is not None and analysis is not None
        test_source = str(state.get("generated_test_source") or "")
        diff = build_unified_add_diff(analysis.generated_test_path, test_source)
        try:
            patch_out = rt.scoped_registry.call(
                "apply_patch",
                ApplyPatchInput(
                    repo_path=str(rt.workspace.root),
                    diff=diff,
                    issue_says_test_is_wrong=False,
                ),
            )
        except GraphBubbleUp:
            raise
        except SkillError as exc:
            return {
                "generated_test_diff": diff,
                "terminal_status": "blocked",
                "terminal_error_code": "skill_permission_error",
                "terminal_message": redact_canary_and_secrets(str(exc)),
            }

        if not patch_out.success:
            return {
                "generated_test_diff": diff,
                "terminal_status": "blocked",
                "terminal_error_code": "write_guard_blocked",
                "terminal_message": redact_canary_and_secrets(patch_out.error or "Scoped apply_patch failed."),
            }

        rt.trace.add(
            "tests_written_scoped",
            file_path=analysis.generated_test_path,
            lines_added=patch_out.lines_added,
        )
        return {"generated_test_diff": diff}

    def _node_run_generated_tests(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        baseline_cov = state.get("baseline_cov")
        assert rt.workspace is not None and rt.scoped_registry is not None and analysis is not None and baseline_cov is not None
        req = rt.request

        try:
            gen_summary, gen_cov = run_coverage_measurement(
                rt.workspace,
                analysis,
                registry=rt.scoped_registry,
                selector=analysis.generated_test_path,
                timeout=req.timeout,
                is_baseline=False,
            )
        except TestGenerationError as exc:
            exit_code = exc.details.get("exit_code")
            if (exc.code == "pytest_execution_error" and exit_code == 2) or exc.code == "no_generated_tests_collected":
                retries_used = int(state.get("retries_used") or 0)
                repair_history = list(state.get("repair_history") or [])
                err_msg = redact_canary_and_secrets(str(exc))
                if retries_used < req.max_retries:
                    next_retry = retries_used + 1
                    repair_history.append(
                        RepairAttempt(
                            attempt=next_retry,
                            trigger="test_failure",
                            reason=err_msg[:400],
                            action_taken="Repair generated test import/collection error.",
                        )
                    )
                    rt.trace.add("repair_scheduled", attempt=next_retry, trigger="test_failure")
                    return {
                        "retries_used": next_retry,
                        "repair_history": repair_history,
                        "repair_trigger": "test_failure",
                        "repair_errors": [err_msg],
                        "next_action": "generate_tests",
                    }
            return {
                "terminal_status": exc.status,
                "terminal_error_code": exc.code,
                "terminal_message": redact_canary_and_secrets(str(exc)),
                "next_action": "verify_coverage_and_invariance",
            }

        full_summary: TestRunSummary | None = None
        measured_after = gen_cov
        if gen_summary.failed == 0 and gen_summary.errors == 0:
            try:
                full_summary, full_cov = run_coverage_measurement(
                    rt.workspace,
                    analysis,
                    registry=rt.scoped_registry,
                    selector=None,
                    timeout=req.timeout,
                    is_baseline=False,
                )
                measured_after = full_cov
            except TestGenerationError as exc:
                rt.warnings.append(
                    redact_canary_and_secrets(f"Full-suite coverage fallback to generated-only run: {exc}")
                )

        cov_cmp = compare_coverage(
            baseline_cov,
            measured_after,
            min_required_delta=req.min_coverage_delta,
        )
        rt.trace.add(
            "generated_tests_ran",
            status=gen_summary.status,
            passed=gen_summary.passed,
            failed=gen_summary.failed,
            errors=gen_summary.errors,
            percent_covered=measured_after.percent_covered,
            delta_percentage_points=cov_cmp.delta_percentage_points,
        )
        return {
            "generated_tests_run": gen_summary,
            "generated_cov": gen_cov,
            "full_suite_run": full_summary,
            "coverage": cov_cmp,
            "next_action": "triage_or_repair",
        }

    def _node_triage_or_repair(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state["analysis"]
        gen_summary = state.get("generated_tests_run")
        cov_cmp = state.get("coverage")
        assert analysis is not None and gen_summary is not None and cov_cmp is not None

        req = rt.request
        retries_used = int(state.get("retries_used") or 0)
        repair_history = list(state.get("repair_history") or [])
        ctx = state.get("collected_context") or {}
        source_code = str(ctx.get("target_source") or "")
        spec_text = str(ctx.get("resolved_specification") or "")
        spec_source = str(ctx.get("specification_source") or "request_specification")
        skill_block = str(state.get("rendered_skill_block") or "")
        test_source = str(state.get("generated_test_source") or "")

        if (
            gen_summary.failed > 0
            or gen_summary.errors > 0
            or gen_summary.status in {"failed", "error"}
            or gen_summary.collected == 0
        ):
            if gen_summary.collected == 0 or gen_summary.status == "error":
                reason_msg = (
                    f"pytest collected 0 tests (status={gen_summary.status}, exit_code={gen_summary.exit_code})."
                )
                if retries_used < req.max_retries:
                    next_retry = retries_used + 1
                    repair_history.append(
                        RepairAttempt(
                            attempt=next_retry,
                            trigger="test_failure",
                            reason=reason_msg[:400],
                            failing_tests=[],
                            action_taken="Regenerate/repair generated tests so pytest collects and runs them.",
                        )
                    )
                    rt.trace.add("repair_scheduled", attempt=next_retry, trigger="test_failure")
                    return {
                        "retries_used": next_retry,
                        "repair_history": repair_history,
                        "repair_trigger": "test_failure",
                        "repair_errors": [reason_msg],
                        "next_action": "generate_tests",
                    }
                return {
                    "terminal_status": "invalid_tests",
                    "terminal_error_code": "no_generated_tests_collected",
                    "terminal_message": "Generated tests did not collect or execute cleanly after retries.",
                    "next_action": "verify_coverage_and_invariance",
                }
            try:
                clf = classify_test_failure(
                    analysis=analysis,
                    request=req,
                    test_source=test_source,
                    test_run=gen_summary,
                    llm=rt.llm,
                    run_id=rt.run_id,
                    resolved_specification_text=spec_text,
                    specification_source=spec_source,
                    skill_prompt_block=skill_block,
                    source_code=source_code,
                    trace=rt.trace,
                )
            except LLMError as exc:
                return {
                    "terminal_status": "failed",
                    "terminal_error_code": f"llm_{exc.kind}",
                    "terminal_message": redact_canary_and_secrets(f"LLM triage failure: {exc}"),
                    "next_action": "verify_coverage_and_invariance",
                }

            rt.trace.add(
                "failure_classified",
                classification=clf.classification,
                bug_count=len(clf.bug_reports),
            )

            if clf.classification == "genuine_source_bug" and clf.bug_reports:
                bug_summary = ", ".join(b.target_symbol for b in clf.bug_reports)
                return {
                    "bug_reports": clf.bug_reports,
                    "terminal_status": "bug_detected",
                    "terminal_error_code": None,
                    "terminal_message": (
                        f"Genuine source defect detected in {bug_summary}; "
                        f"reproduction test preserved in '{analysis.generated_test_path}'."
                    ),
                    "next_action": "verify_coverage_and_invariance",
                }

            if clf.classification == "wrong_test":
                failing_names = [f.name for f in gen_summary.failures]
                if retries_used < req.max_retries:
                    next_retry = retries_used + 1
                    repair_history.append(
                        RepairAttempt(
                            attempt=next_retry,
                            trigger="test_failure",
                            reason=clf.reason[:400] or "Generated tests failed execution.",
                            failing_tests=failing_names,
                            action_taken="Repair failing test setup or assertions.",
                        )
                    )
                    rt.trace.add("repair_scheduled", attempt=next_retry, trigger="test_failure")
                    return {
                        "retries_used": next_retry,
                        "repair_history": repair_history,
                        "repair_trigger": "test_failure",
                        "repair_errors": [clf.reason or "Generated tests failed."],
                        "next_action": "generate_tests",
                    }
                return {
                    "terminal_status": "invalid_tests",
                    "terminal_error_code": "tests_failed_after_retries",
                    "terminal_message": (
                        f"Generated tests still failing after {req.max_retries} retry attempt(s): "
                        + (clf.reason or "wrong_test")
                    ),
                    "next_action": "verify_coverage_and_invariance",
                }

            return {
                "terminal_status": "inconclusive",
                "terminal_error_code": "failure_classification_inconclusive",
                "terminal_message": clf.reason or "Test failure could not be classified with available oracle evidence.",
                "next_action": "verify_coverage_and_invariance",
            }

        # Generated tests passed: verify coverage threshold
        if not cov_cmp.threshold_attainable:
            return {
                "terminal_status": "inconclusive",
                "terminal_error_code": "coverage_threshold_unattainable",
                "terminal_message": (
                    f"Requested coverage delta ({req.min_coverage_delta:.2f} pp) is unattainable "
                    f"from baseline {cov_cmp.before.percent_covered:.2f}%."
                ),
                "next_action": "verify_coverage_and_invariance",
            }

        if not cov_cmp.threshold_met:
            if retries_used < req.max_retries:
                next_retry = retries_used + 1
                msg = (
                    f"Coverage delta {cov_cmp.delta_percentage_points:+.2f} pp is below "
                    f"required {cov_cmp.min_required_delta:.2f} pp."
                )
                repair_history.append(
                    RepairAttempt(
                        attempt=next_retry,
                        trigger="insufficient_coverage",
                        reason=msg,
                        action_taken="Generate additional branch-targeted tests for uncovered lines.",
                    )
                )
                rt.trace.add("repair_scheduled", attempt=next_retry, trigger="insufficient_coverage")
                return {
                    "retries_used": next_retry,
                    "repair_history": repair_history,
                    "repair_trigger": "insufficient_coverage",
                    "repair_errors": [msg],
                    "next_action": "generate_tests",
                }
            return {
                "terminal_status": "inconclusive",
                "terminal_error_code": "coverage_threshold_not_met",
                "terminal_message": (
                    f"Coverage delta {cov_cmp.delta_percentage_points:+.2f} pp did not reach "
                    f"minimum {cov_cmp.min_required_delta:.2f} pp after {req.max_retries} retry attempt(s)."
                ),
                "next_action": "verify_coverage_and_invariance",
            }

        return {
            "terminal_status": "completed",
            "terminal_error_code": None,
            "terminal_message": (
                f"Generated {gen_summary.passed} passing test(s) in '{analysis.generated_test_path}' "
                f"(coverage {cov_cmp.before.percent_covered:.2f}% -> {cov_cmp.after.percent_covered:.2f}%, "
                f"delta {cov_cmp.delta_percentage_points:+.2f} pp)."
            ),
            "next_action": "verify_coverage_and_invariance",
        }

    def _node_verify_coverage_and_invariance(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state.get("analysis")
        baseline_cov = state.get("baseline_cov")
        cov_cmp = state.get("coverage")
        full_summary = state.get("full_suite_run")
        updates: dict[str, Any] = {}

        if (
            full_summary is None
            and rt.workspace is not None
            and rt.scoped_registry is not None
            and analysis is not None
            and baseline_cov is not None
            and (rt.workspace.root / analysis.generated_test_path).is_file()
        ):
            try:
                full_summary, full_cov = run_coverage_measurement(
                    rt.workspace,
                    analysis,
                    registry=rt.scoped_registry,
                    selector=None,
                    timeout=rt.request.timeout,
                    is_baseline=False,
                )
                updates["full_suite_run"] = full_summary
                cov_cmp = compare_coverage(
                    baseline_cov,
                    full_cov,
                    min_required_delta=rt.request.min_coverage_delta,
                )
                updates["coverage"] = cov_cmp
            except TestGenerationError as exc:
                rt.warnings.append(
                    redact_canary_and_secrets(f"Full-suite coverage verification skipped: {exc}")
                )

        if cov_cmp is None and baseline_cov is not None:
            updates["coverage"] = compare_coverage(
                baseline_cov,
                baseline_cov,
                min_required_delta=rt.request.min_coverage_delta,
            )

        invariance_ok = True
        if rt.snapshot is not None and analysis is not None:
            invariance = rt.snapshot.verify_invariance(
                analysis.target_file,
                run_created_test_file=analysis.generated_test_path,
            )
            updates["invariance"] = invariance
            rt.trace.add(
                "invariance_verified",
                verified=invariance.verified,
                modified=invariance.modified_preexisting_files,
                deleted=invariance.deleted_preexisting_files,
                unexpected=invariance.unexpected_new_files,
            )
            if not invariance.verified:
                invariance_ok = False
                updates["terminal_status"] = "blocked"
                updates["terminal_error_code"] = "workspace_invariance_violated"
                updates["terminal_message"] = "Workspace invariance check detected unauthorized workspace mutations."

        final_status = updates.get("terminal_status") or state.get("terminal_status")
        if (
            rt.request.enable_mutation_check
            and final_status == "completed"
            and invariance_ok
            and rt.workspace is not None
            and analysis is not None
            and (rt.workspace.root / analysis.generated_test_path).is_file()
        ):
            try:
                mutation_summary = run_mutation_check(
                    rt.workspace.root,
                    target_file=analysis.target_file,
                    test_rel_path=analysis.generated_test_path,
                    max_mutants=rt.request.max_mutants,
                    mutant_timeout_seconds=rt.request.mutant_timeout_seconds,
                    total_timeout_seconds=rt.request.mutation_total_timeout_seconds,
                    extra_pythonpath=analysis.pythonpath_entries,
                )
            except Exception as exc:
                rt.warnings.append(
                    redact_canary_and_secrets(f"Optional mutation check failed: {type(exc).__name__}: {exc}")
                )
            else:
                updates["mutation"] = mutation_summary
                rt.trace.add(
                    "mutation_check_finished",
                    status=mutation_summary.status,
                    killed=mutation_summary.killed,
                    survived=mutation_summary.survived,
                    invalid=mutation_summary.invalid,
                    timeout=mutation_summary.timeout,
                    error=mutation_summary.error,
                    evaluated_denominator=mutation_summary.evaluated_denominator,
                    mutation_score=mutation_summary.mutation_score,
                )

        return updates

    def _node_finalize(self, state: _GraphState) -> dict[str, Any]:
        rt = state["runtime"]
        analysis = state.get("analysis")
        status: TestGenerationStatus = state.get("terminal_status") or "failed"
        error_code = state.get("terminal_error_code")
        message = redact_canary_and_secrets(
            state.get("terminal_message") or "Unit test generation finished."
        )
        warnings = [redact_canary_and_secrets(w) for w in rt.warnings]

        report = TestGenerationReport(
            status=status,
            error_code=error_code,
            message=message,
            run_id=rt.run_id,
            target_file=analysis.target_file if analysis else (rt.request.target_file or rt.request.dotted_module or ""),
            import_module=analysis.import_module if analysis else "",
            generated_test_path=analysis.generated_test_path if analysis else None,
            generated_test_source=str(state.get("generated_test_source") or ""),
            generated_test_diff=str(state.get("generated_test_diff") or ""),
            ast_analysis=analysis,
            assertion_check=state.get("assertion_check"),
            baseline_tests=state.get("baseline_tests"),
            generated_tests_run=state.get("generated_tests_run"),
            full_suite_run=state.get("full_suite_run"),
            coverage=state.get("coverage"),
            bug_reports=list(state.get("bug_reports") or []),
            repair_history=list(state.get("repair_history") or []),
            invariance=state.get("invariance"),
            mutation=state.get("mutation"),
            warnings=warnings,
            trace=list(rt.trace.steps),
        )
        report.summary_markdown = render_test_generation_markdown(report)
        return {"report": report}

    def run(self, request: TestGenerationRequest | dict[str, Any]) -> TestGenerationReport:
        """Execute the UC-07 unit test generation workflow and return a `TestGenerationReport`."""
        if isinstance(request, dict):
            try:
                req = TestGenerationRequest.model_validate(request)
            except ValidationError as exc:
                run_id = validate_request_id(None)
                target = str(request.get("target_file") or request.get("dotted_module") or "")
                report = TestGenerationReport(
                    status="failed",
                    error_code="invalid_request",
                    message=redact_canary_and_secrets(f"Invalid request: {exc}"),
                    run_id=run_id,
                    target_file=target,
                )
                report.summary_markdown = render_test_generation_markdown(report)
                return report
        else:
            req = request

        run_id = validate_request_id(req.request_id)
        trace = TraceRecorder(run_id)
        audit_logger = create_confined_audit_logger(self.audit_root)

        try:
            llm = resolve_llm_client(self._explicit_llm)
        except LLMError as exc:
            report = TestGenerationReport(
                status="failed",
                error_code=f"llm_{exc.kind}",
                message=redact_canary_and_secrets(str(exc)),
                run_id=run_id,
                target_file=req.target_file or req.dotted_module or "",
                trace=list(trace.steps),
            )
            report.summary_markdown = render_test_generation_markdown(report)
            return report

        runtime = _RunRuntime(
            run_id=run_id,
            request=req,
            llm=llm,
            trace=trace,
            audit_logger=audit_logger,
            skills_root=self.skills_root,
        )

        initial_state: _GraphState = {
            "runtime": runtime,
            "retries_used": 0,
            "repair_history": [],
            "bug_reports": [],
        }
        recursion_limit = max(30, 15 + (req.max_retries + 1) * 8)
        try:
            final_state = self._graph.invoke(
                initial_state,
                config={"recursion_limit": recursion_limit},
                durability="async",
            )
            report = final_state["report"]
            return report
        except GraphBubbleUp:
            raise
        except TestGenerationError as exc:
            report = TestGenerationReport(
                status=exc.status,
                error_code=exc.code,
                message=redact_canary_and_secrets(str(exc)),
                run_id=run_id,
                target_file=req.target_file or req.dotted_module or "",
                trace=list(trace.steps),
                warnings=[redact_canary_and_secrets(w) for w in runtime.warnings],
            )
            report.summary_markdown = render_test_generation_markdown(report)
            return report
        except Exception as exc:
            logger.exception("TestGenerationAgent unexpected error (run=%s)", run_id)
            report = TestGenerationReport(
                status="failed",
                error_code="unexpected_error",
                message=redact_canary_and_secrets(f"{type(exc).__name__}: {exc}"),
                run_id=run_id,
                target_file=req.target_file or req.dotted_module or "",
                trace=list(trace.steps),
                warnings=[redact_canary_and_secrets(w) for w in runtime.warnings],
            )
            report.summary_markdown = render_test_generation_markdown(report)
            return report
        finally:
            if runtime.workspace is not None:
                runtime.workspace.cleanup()


def generate_unit_tests(
    request: TestGenerationRequest | dict[str, Any],
    *,
    llm: LLMClient | None = None,
    skills_root: str | Path | None = None,
    audit_root: Path | None = None,
) -> TestGenerationReport:
    """Convenience entry point to run UC-07 unit test generation end to end."""
    agent = TestGenerationAgent(
        llm=llm,
        skills_root=skills_root,
        audit_root=audit_root,
    )
    return agent.run(request)
