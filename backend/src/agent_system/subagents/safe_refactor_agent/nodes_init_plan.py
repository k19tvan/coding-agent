"""UC-10 init_plan node builders; graph wiring lives in agent.py."""
from __future__ import annotations

import ast
import keyword
import re

from agent_system.core.llm.metered import complete_traced
from . import agent as _facade


def _requires_multiple_steps(goal: str) -> bool:
    """Only enforce explicit sequencing, never infer it from the number of files."""
    return bool(re.search(
        r"^(?:please\s+)?(?:multi[- ]?step|two[- ]step)\s+refactor(?:ing)?\b"
        r"|\bin\s+(?:multiple|two|2)\s+(?:separate\s+)?steps\b"
        r"|\b(?:thành|theo|qua)\s+(?:nhiều|hai|2)\s+bước\b",
        goal.strip(), re.IGNORECASE,
    ))


def _private_rename_plan(req, workspace, all_files):
    """Skip generative planning only for an explicit, unambiguous private rename."""
    old, new = req.target_symbol, req.new_symbol_name
    if not old or not new or old == new or len(req.scope_paths) != 1:
        return None
    if not all(name.isidentifier() and name.startswith("_") and not name.startswith("__")
               and not keyword.iskeyword(name) for name in (old, new)):
        return None
    path = req.scope_paths[0]
    if path not in all_files or not path.endswith(".py") or _facade.SecurityPolicy(workspace.root).check_path(path):
        return None
    source = _facade._read_repo_files_for_prompt(workspace.root, [path]).get(path)
    if not source or new in source:
        return None
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    definitions = [node for node in ast.walk(module)
                   if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == old]
    if len(definitions) != 1 or definitions[0] not in module.body:
        return None
    return _facade.RefactorPlan(summary=f"Rename {old} to {new}", steps=[
        _facade.RefactorStepPlan(step_id="step-1", title=f"Rename {old} to {new}",
            objective=req.goal, operation_kind="semantic_rename", target_files=[path],
            target_symbol=old, new_symbol_name=new)
    ])


def build_init_plan_nodes(self):
    def init_and_baseline(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        t0 = _facade.time.perf_counter()
        thread_id = str(state["thread_id"])
        run_id = str(state["run_id"])
        session = _facade._get_session(thread_id)
        trace: _facade.TraceRecorder = session["trace"]
        session["node_call_counts"]["init_and_baseline"] += 1
        self.node_call_counts["init_and_baseline"] += 1

        try:
            req = _facade.RefactorRequest.model_validate(state["request"])
        except _facade.ValidationError as exc:
            msg = _facade._scrub_text(f"Invalid RefactorRequest: {exc}")
            trace.add("init_and_baseline", status="failed", error=msg, duration_ms=_facade.ms_since(t0))
            return {"terminal_status": "failed", "terminal_reason": msg}

        # 1. Validate audit log path (no traversal / symlink / junction)
        try:
            if req.audit_log_path:
                audit_path = _facade.validate_audit_path(req.audit_log_path)
            else:
                audit_path = _facade.resolve_default_audit_path(audit_root=self._audit_root)
            audit_logger = _facade.AuditLogger(audit_path)
        except (_facade.AuditLogError, OSError) as exc:
            msg = _facade._scrub_text(f"Audit log validation failed: {exc}")
            trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=_facade.ms_since(t0))
            return {"terminal_status": "blocked", "terminal_reason": msg}

        # 2. Create isolated OwnedRefactorWorkspace
        try:
            workspace = _facade.OwnedRefactorWorkspace.create(req.repo_path)
        except (_facade.WorkspaceBoundaryError, _facade.CheckpointIdentityError, OSError) as exc:
            msg = _facade._scrub_text(f"Workspace isolation failed: {exc}")
            trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=_facade.ms_since(t0))
            return {
                "audit_log_path": str(audit_logger.path),
                "terminal_status": "blocked",
                "terminal_reason": msg,
            }

        session["workspace"] = workspace
        session["audit_logger"] = audit_logger
        session["hitl_gate"] = _facade.HITLGate(_facade.SecurityPolicy(workspace.root), audit_logger)

        # 3. Bind ToolRegistry.for_workspace + TracingRegistry
        base_reg = self._explicit_registry.for_workspace(workspace.root, run_id=run_id)
        if self._explicit_registry is _facade.default_registry and hasattr(base_reg, "audit_logger"):
            base_reg.audit_logger = audit_logger
        tracing_reg = _facade.TracingRegistry(base_reg, trace)
        session["base_registry"] = base_reg
        session["tracing_registry"] = tracing_reg

        # 4. Load & validate `safe-refactor` skill via SkillLoader + SkillScopedRegistry
        try:
            skill_out, scoped_reg, loaded_skill = _facade.run_safe_refactor_skill(
                _facade.SafeRefactorSkillInput(
                    repo_path=str(workspace.root),
                    goal=req.goal,
                    scope_paths=list(req.scope_paths),
                    target_symbol=req.target_symbol,
                ),
                tracing_reg,
                trace=trace,
                skills_root=self.skills_root,
                emit_end=False,
            )
        except _facade.GraphBubbleUp:
            raise
        except (_facade.SkillError, Exception) as exc:
            msg = _facade._scrub_text(f"Skill load/execution failed: {exc}")
            trace.add("init_and_baseline", status="blocked", error=msg, duration_ms=_facade.ms_since(t0))
            return {
                "audit_log_path": str(audit_logger.path),
                "workspace_root": str(workspace.root),
                "baseline_sha": workspace.baseline_sha,
                "terminal_status": "blocked",
                "terminal_reason": msg,
            }

        session["scoped_registry"] = scoped_reg
        session["loaded_skill"] = loaded_skill

        # 5. Run baseline verification before any mutation
        baseline_rec = _facade.run_baseline_verification(
            scoped_reg,
            workspace.root,
            timeout=req.test_timeout_seconds,
        )
        api_paths = _facade.discover_api_surface_paths(workspace.root, req.scope_paths or None)
        baseline_api_snap = _facade.snapshot_workspace_api(workspace.root, api_paths, scope_paths=req.scope_paths or None)
        baseline_reexports = _facade.extract_package_reexports(workspace.root, api_paths)

        if not baseline_rec.success and baseline_rec.status != "no_tests":
            term_status: _facade.RefactorStatus = "blocked" if baseline_rec.status == "blocked" else "failed"
            reason = (
                f"Baseline verification {baseline_rec.status}: "
                f"{baseline_rec.error or 'existing tests do not pass at baseline'}."
            )
            trace.add(
                "init_and_baseline",
                status=term_status,
                baseline_sha=workspace.baseline_sha,
                baseline_test_status=baseline_rec.status,
                duration_ms=_facade.ms_since(t0),
            )
            return {
                "audit_log_path": str(audit_logger.path),
                "workspace_root": str(workspace.root),
                "skill_name": skill_out.skill_name,
                "skill_version": skill_out.skill_version,
                "skill_prompt_block": skill_out.skill_prompt_block,
                "all_files": list(skill_out.all_files),
                "repo_docs": dict(skill_out.repo_docs),
                "baseline_sha": workspace.baseline_sha,
                "known_checkpoints": sorted(workspace.known_checkpoints),
                "initial_untracked": sorted(workspace.initial_untracked),
            "initial_links": sorted(workspace._initial_links),
                "baseline_tests": baseline_rec.model_dump(mode="json"),
                "baseline_api_paths": api_paths,
                "baseline_api_snapshot": baseline_api_snap.model_dump(mode="json"),
                "baseline_reexports": baseline_reexports,
                "trace_steps": list(trace.steps),
                "terminal_status": term_status,
                "terminal_reason": reason,
            }

        trace.add(
            "init_and_baseline",
            status="completed",
            baseline_sha=workspace.baseline_sha,
            baseline_passed=baseline_rec.passed,
            duration_ms=_facade.ms_since(t0),
        )
        return {
            "audit_log_path": str(audit_logger.path),
            "workspace_root": str(workspace.root),
            "skill_name": skill_out.skill_name,
            "skill_version": skill_out.skill_version,
            "skill_prompt_block": skill_out.skill_prompt_block,
            "all_files": list(skill_out.all_files),
            "repo_docs": dict(skill_out.repo_docs),
            "baseline_sha": workspace.baseline_sha,
            "known_checkpoints": sorted(workspace.known_checkpoints),
            "initial_untracked": sorted(workspace.initial_untracked),
            "initial_links": sorted(workspace._initial_links),
            "baseline_tests": baseline_rec.model_dump(mode="json"),
            "baseline_no_tests": baseline_rec.status == "no_tests",
            "limitations": [*(state.get("limitations") or []), *(
                ["Baseline pytest collected 0 tests (exit code 5); refactoring is not verified by automated tests."]
                if baseline_rec.status == "no_tests" else []
            )],
            "baseline_api_paths": api_paths,
            "baseline_api_snapshot": baseline_api_snap.model_dump(mode="json"),
            "baseline_reexports": baseline_reexports,
            "trace_steps": list(trace.steps),
        }


    def plan_steps(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        t0 = _facade.time.perf_counter()
        thread_id = str(state["thread_id"])
        session = _facade._get_session(thread_id)
        trace: _facade.TraceRecorder = session["trace"]
        workspace: _facade.OwnedRefactorWorkspace = session["workspace"]
        llm_client: _facade.LLMClient = session["llm_client"]
        session["node_call_counts"]["plan_steps"] += 1
        self.node_call_counts["plan_steps"] += 1

        req = _facade.RefactorRequest.model_validate(state["request"])
        all_files = list(state.get("all_files") or [])
        multi_step = _requires_multiple_steps(req.goal)
        if multi_step and req.max_steps < 2:
            reason = "Multi-step refactoring requires max_steps >= 2."
            trace.add("plan_steps", status="failed", error=reason, duration_ms=_facade.ms_since(t0))
            return {"terminal_status": "failed", "terminal_reason": reason}
        if not multi_step and session.get("step_proposer") is None:
            rename = _private_rename_plan(req, workspace, all_files)
            if rename is not None:
                trace.add("plan_steps", status="completed", source="ast_private_rename",
                          step_count=1, step_ids=["step-1"], duration_ms=_facade.ms_since(t0))
                return {"plan": rename.model_dump(mode="json"), "current_step_index": 0,
                        "step_records": [], "trace_steps": list(trace.steps),
                        "llm_calls": int(state.get("llm_calls") or 0)}
        py_files = [f for f in all_files if f.endswith(".py")]
        file_contents = _facade._read_repo_files_for_prompt(workspace.root, py_files[:20])

        messages = _facade.build_plan_messages(
            goal=req.goal,
            scope_paths=req.scope_paths,
            target_symbol=req.target_symbol,
            new_symbol_name=req.new_symbol_name,
            allow_api_change=req.allow_api_change,
            strict_api_invariance=req.strict_api_invariance,
            max_steps=req.max_steps,
            multi_step=multi_step,
            all_files=all_files,
            file_contents=file_contents,
            repo_docs=state.get("repo_docs") or {},
            skill_prompt_block=str(state.get("skill_prompt_block") or ""),
        )
        schema = _facade.refactor_plan_json_schema()
        if multi_step:
            schema["properties"]["steps"]["minItems"] = 2
        max_attempts = req.max_retries_per_step + 1
        llm_calls = int(state.get("llm_calls") or 0)

        plan: _facade.RefactorPlan | None = None
        last_errors: list[str] = []
        for attempt in range(1, max_attempts + 1):
            try:
                resp = complete_traced(llm_client, trace, messages, response_schema=schema)
                llm_calls += 1
            except _facade.GraphBubbleUp:
                raise
            except _facade.LLMError as exc:
                msg = _facade._scrub_text(f"Planner LLM error: {exc}")
                trace.add("plan_steps", status="failed", error=msg, duration_ms=_facade.ms_since(t0))
                return {"llm_calls": llm_calls, "terminal_status": "failed", "terminal_reason": msg}

            try:
                raw_obj = _facade._parse_strict_json(resp.text)
                candidate_plan = _facade.RefactorPlan.model_validate(raw_obj)
                if len(candidate_plan.steps) > req.max_steps:
                    candidate_plan = _facade.RefactorPlan(
                        summary=candidate_plan.summary,
                        steps=candidate_plan.steps[: req.max_steps],
                        risks=candidate_plan.risks,
                    )
                if multi_step and len(candidate_plan.steps) < 2:
                    raise ValueError("Expected at least two separate code changes for this multi-step request.")
                if len({step.step_id for step in candidate_plan.steps}) != len(candidate_plan.steps):
                    raise ValueError("Each refactor step must have a unique step_id.")
                # Validate every target path is safe within workspace
                policy = _facade.SecurityPolicy(workspace.root)
                for st in candidate_plan.steps:
                    for tp in st.target_files:
                        if reason := policy.check_path(tp):
                            raise ValueError(f"Unsafe target path '{tp}' in plan: {reason}")
                plan = candidate_plan
                break
            except (_facade.ValidationError, ValueError) as exc:
                last_errors = [str(exc)]
                if attempt < max_attempts:
                    messages = [
                        *messages,
                        *_facade.build_retry_messages(
                            previous_output=resp.text,
                            errors=last_errors,
                            attempt=attempt,
                            max_attempts=max_attempts,
                            expected_kind="RefactorPlan",
                        ),
                    ]

        if plan is None:
            msg = _facade._scrub_text(f"Planning failed validation: {'; '.join(last_errors)}")
            trace.add("plan_steps", status="failed", error=msg, duration_ms=_facade.ms_since(t0))
            return {"llm_calls": llm_calls, "terminal_status": "failed", "terminal_reason": msg}

        trace.add(
            "plan_steps",
            status="completed",
            step_count=len(plan.steps),
            step_ids=[s.step_id for s in plan.steps],
            duration_ms=_facade.ms_since(t0),
        )
        return {
            "plan": plan.model_dump(mode="json"),
            "current_step_index": 0,
            "step_records": [],
            "llm_calls": llm_calls,
            "trace_steps": list(trace.steps),
        }

    return {
        "init_and_baseline": init_and_baseline,
        "plan_steps": plan_steps,
    }
