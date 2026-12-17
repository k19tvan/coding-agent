"""UC-10 step_tx node builders; graph wiring lives in agent.py."""
from __future__ import annotations

from agent_system.core.llm.metered import complete_traced
from . import agent as _facade
from .module_edit import ModuleEdit, module_messages, render_module_diff, single_module


def build_step_tx_nodes(self):
    def prepare_step(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        thread_id = str(state["thread_id"])
        session = _facade._get_session(thread_id)
        workspace: _facade.OwnedRefactorWorkspace = session["workspace"]
        trace: _facade.TraceRecorder = session["trace"]
        req = _facade.RefactorRequest.model_validate(state["request"])
        plan = _facade.RefactorPlan.model_validate(state["plan"])
        idx = int(state.get("current_step_index") or 0)
        step = plan.steps[idx]

        elapsed = _facade.time.monotonic() - float(state.get("started_mono") or _facade.time.monotonic())
        if elapsed > req.total_timeout_seconds:
            return {
                "terminal_status": "failed",
                "terminal_reason": f"Total timeout ({req.total_timeout_seconds}s) exceeded before step '{step.step_id}'.",
            }

        pre_snap = workspace.create_checkpoint(
            step.step_id,
            f"UC-10 pre-step checkpoint {step.step_id}: {step.title}",
        )
        pre_api_paths = _facade.discover_api_surface_paths(workspace.root, req.scope_paths or None)
        pre_api_snap = _facade.snapshot_workspace_api(workspace.root, pre_api_paths, scope_paths=req.scope_paths or None)
        pre_reexports = _facade.extract_package_reexports(workspace.root, pre_api_paths)
        trace.add(
            "prepare_step",
            step_id=step.step_id,
            checkpoint_sha=pre_snap.checkpoint_sha,
            tree_sha256=pre_snap.tree_sha256,
        )
        return {
            "known_checkpoints": sorted(workspace.known_checkpoints),
            "current_pre_snapshot": {
                "checkpoint_sha": pre_snap.checkpoint_sha,
                "tree_sha256": pre_snap.tree_sha256,
                "inventory": dict(pre_snap.inventory),
                "dirs": sorted(pre_snap.dirs),
                "initial_untracked": sorted(pre_snap.initial_untracked),
            },
            "current_pre_api_paths": pre_api_paths,
            "current_pre_api_snapshot": pre_api_snap.model_dump(mode="json"),
            "current_pre_reexports": pre_reexports,
            "trace_steps": list(trace.steps),
            "approval_authorized": False,
            "authorized_diff": "",
            "authorized_diff_sha256": "",
            "authorized_request_id": "",
            "pending_approval": None,
            "needs_approval": False,
            "needs_reapproval": False,
            "apply_ok": False,
            "apply_error": None,
            "post_test_runs": [],
            "post_api_check": None,
            "post_reference_check": None,
        }


    def stage_candidate(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        t0 = _facade.time.perf_counter()
        thread_id = str(state["thread_id"])
        run_id = str(state["run_id"])
        session = _facade._get_session(thread_id)
        workspace: _facade.OwnedRefactorWorkspace = session["workspace"]
        trace: _facade.TraceRecorder = session["trace"]
        llm_client: _facade.LLMClient = session["llm_client"]
        step_proposer = session.get("step_proposer")

        req = _facade.RefactorRequest.model_validate(state["request"])
        plan = _facade.RefactorPlan.model_validate(state["plan"])
        idx = int(state.get("current_step_index") or 0)
        step = plan.steps[idx]
        pre_snap_dict = state["current_pre_snapshot"]
        pre_snap = _facade.StepSnapshot(
            checkpoint_sha=str(pre_snap_dict["checkpoint_sha"]),
            tree_sha256=str(pre_snap_dict["tree_sha256"]),
            inventory=dict(pre_snap_dict["inventory"]),
            dirs=set(pre_snap_dict["dirs"]),
            initial_untracked=set(pre_snap_dict.get("initial_untracked") or ()),
        )
        step_records = list(state.get("step_records") or [])
        llm_calls = int(state.get("llm_calls") or 0)

        staging_root = workspace.create_staging_clone()
        try:
            candidate: _facade.CandidateChange | None = None
            staging_already_mutated = False

            if step_proposer is not None:
                candidate = _facade._invoke_step_proposer(
                    step_proposer,
                    step=step,
                    workspace=workspace,
                    staging_root=staging_root,
                    request=req,
                )
            elif step.operation_kind == "semantic_rename":
                old_sym = step.target_symbol or req.target_symbol or ""
                new_sym = step.new_symbol_name or req.new_symbol_name or ""
                try:
                    candidate = _facade.compute_semantic_rename_diff(
                        staging_root,
                        old_symbol=old_sym,
                        new_symbol=new_sym,
                        scope_paths=step.target_files or req.scope_paths or None,
                        step_id=step.step_id,
                    )
                    staging_already_mutated = True
                except _facade.RenamePlanError as exc:
                    candidate = _facade.CandidateChange(
                        step_id=step.step_id,
                        operation_kind="semantic_rename",
                        rename_symbol=old_sym or None,
                        new_symbol_name=new_sym or None,
                        unsupported_reasons=[str(exc)],
                        rationale=f"Semantic rename failed validation: {exc}",
                    )
            else:
                target_files = list(step.target_files) or [
                    f for f in (state.get("all_files") or []) if f.endswith(".py")
                ][:5]
                file_contents = _facade._read_repo_files_for_prompt(staging_root, target_files)
                messages = _facade.build_patch_messages(
                    step=step,
                    goal=req.goal,
                    allow_api_change=req.allow_api_change,
                    file_contents=file_contents,
                    skill_prompt_block=str(state.get("skill_prompt_block") or ""),
                )
                schema = _facade.candidate_patch_json_schema()
                module = single_module(llm_client, target_files, file_contents)
                if module:
                    messages = module_messages(
                        step, req, module, file_contents[module], str(state.get("skill_prompt_block") or ""),
                    )
                    schema = ModuleEdit.model_json_schema()
                max_attempts = req.max_retries_per_step + 1
                last_errors: list[str] = []

                for attempt in range(1, max_attempts + 1):
                    try:
                        resp = complete_traced(llm_client, trace, messages, response_schema=schema)
                        llm_calls += 1
                    except _facade.GraphBubbleUp:
                        raise
                    except _facade.LLMError as exc:
                        msg = _facade._scrub_text(f"Patch proposal LLM error: {exc}")
                        step_records.append(
                            _facade.StepRecord(
                                step_id=step.step_id,
                                title=step.title,
                                operation_kind=step.operation_kind,
                                checkpoint_sha=pre_snap.checkpoint_sha,
                                pre_tree_sha256=pre_snap.tree_sha256,
                                status="failed",
                                error=msg,
                            ).model_dump(mode="json")
                        )
                        return {
                            "llm_calls": llm_calls,
                            "step_records": step_records,
                            "terminal_status": "failed",
                            "terminal_reason": msg,
                        }

                    try:
                        raw_obj = _facade._parse_strict_json(resp.text)
                        if module:
                            edit = ModuleEdit.model_validate(raw_obj)
                            patch_out = _facade.CandidatePatchOutput(
                                target_files=[module], rationale=edit.rationale,
                                unified_diff=render_module_diff(
                                    module, file_contents[module], edit.code,
                                    api_goal=req.goal if req.allow_api_change and step.expected_api_change else None,
                                ),
                            )
                        else:
                            patch_out = _facade.CandidatePatchOutput.model_validate(raw_obj)
                        # Test applying on a fresh check or staging_root
                        candidate = _facade.CandidateChange(
                            step_id=step.step_id,
                            operation_kind="patch",
                            target_files=list(patch_out.target_files or step.target_files),
                            unified_diff=patch_out.unified_diff,
                            diff_sha256=_facade.compute_diff_sha256(patch_out.unified_diff),
                            rationale=patch_out.rationale,
                            allow_rename_test_updates=patch_out.allow_rename_test_updates,
                        )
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
                                    expected_kind="ModuleEdit" if module else "CandidatePatchOutput",
                                ),
                            ]

                if candidate is None:
                    msg = _facade._scrub_text(f"Candidate patch synthesis failed: {'; '.join(last_errors)}")
                    step_records.append(
                        _facade.StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            status="failed",
                            error=msg,
                        ).model_dump(mode="json")
                    )
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "failed",
                        "terminal_reason": msg,
                    }

            assert candidate is not None
            if candidate.unsupported_reasons or not candidate.unified_diff.strip():
                reason = "; ".join(candidate.unsupported_reasons) or "Empty candidate diff."
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        status="blocked",
                        error=reason,
                    ).model_dump(mode="json")
                )
                trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=reason)
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "terminal_status": "blocked",
                    "terminal_reason": reason,
                }

            # Ensure candidate.target_files populated from diff if missing
            from unidiff import PatchSet
            from unidiff.errors import UnidiffParseError

            try:
                patch_set = PatchSet(candidate.unified_diff)
            except UnidiffParseError as exc:
                reason = f"Invalid unified diff in candidate: {exc}"
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        status="failed",
                        error=reason,
                    ).model_dump(mode="json")
                )
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "terminal_status": "failed",
                    "terminal_reason": reason,
                }

            diff_paths = sorted(
                {
                    (pf.path[2:] if pf.path.startswith(("a/", "b/")) else pf.path).replace("\\", "/")
                    for pf in patch_set
                }
            )
            if diff_paths:
                candidate.target_files = diff_paths
            if not candidate.diff_sha256:
                candidate.diff_sha256 = _facade.compute_diff_sha256(candidate.unified_diff)

            # Enforce RefactorRequest.scope_paths on patch operations
            if step.operation_kind == "patch" and req.scope_paths:
                out_of_scope = [
                    p
                    for p in candidate.target_files
                    if not any(p == s or p.startswith(s.rstrip("/") + "/") for s in req.scope_paths)
                ]
                if out_of_scope:
                    scope_reason = (
                        f"Candidate patch modifies file(s) outside RefactorRequest.scope_paths: {out_of_scope}"
                    )
                    step_records.append(
                        _facade.StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            status="blocked",
                            error=scope_reason,
                        ).model_dump(mode="json")
                    )
                    trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=scope_reason)
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "trace_steps": list(trace.steps),
                        "terminal_status": "blocked",
                        "terminal_reason": scope_reason,
                    }

            # SecurityPolicy check on candidate diff
            policy = _facade.SecurityPolicy(workspace.root)
            pol_dec = policy.classify(
                _facade.Action(
                    action_type="apply_patch",
                    tool_name="apply_patch",
                    payload={"diff": candidate.unified_diff, "paths": candidate.target_files},
                )
            )
            if pol_dec.risk == _facade.RiskLevel.PROHIBITED:
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        diff_sha256=candidate.diff_sha256,
                        unified_diff=candidate.unified_diff,
                        status="blocked",
                        error=pol_dec.reason,
                    ).model_dump(mode="json")
                )
                trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=pol_dec.reason)
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "terminal_status": "blocked",
                    "terminal_reason": pol_dec.reason,
                }

            # Test-integrity check
            allow_rename_pair = (
                (candidate.rename_symbol, candidate.new_symbol_name)
                if (
                    candidate.operation_kind == "semantic_rename"
                    and candidate.allow_rename_test_updates
                    and candidate.rename_symbol
                    and candidate.new_symbol_name
                )
                else None
            )
            if test_err := _facade.check_refactor_test_integrity(
                candidate.unified_diff,
                allow_rename=allow_rename_pair,
            ):
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        diff_sha256=candidate.diff_sha256,
                        unified_diff=candidate.unified_diff,
                        status="blocked",
                        error=test_err,
                    ).model_dump(mode="json")
                )
                trace.add("stage_candidate", step_id=step.step_id, status="blocked", reason=test_err)
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "terminal_status": "blocked",
                    "terminal_reason": test_err,
                }

            # Apply candidate inside staging clone (if not already mutated by compute_semantic_rename_diff)
            if not staging_already_mutated:
                stage_apply = _facade.apply_patch_fn(
                    _facade.ApplyPatchInput(
                        repo_path=str(staging_root),
                        diff=candidate.unified_diff,
                        issue_says_test_is_wrong=bool(allow_rename_pair is not None),
                    )
                )
                if not stage_apply.success:
                    err_msg = stage_apply.error or "Candidate diff failed to apply in staging."
                    step_records.append(
                        _facade.StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=pre_snap.checkpoint_sha,
                            pre_tree_sha256=pre_snap.tree_sha256,
                            diff_sha256=candidate.diff_sha256,
                            unified_diff=candidate.unified_diff,
                            status="failed",
                            error=err_msg,
                        ).model_dump(mode="json")
                    )
                    return {
                        "llm_calls": llm_calls,
                        "step_records": step_records,
                        "terminal_status": "failed",
                        "terminal_reason": err_msg,
                    }

            # Evaluate AST public API invariant between pre-step active workspace and staging clone
            pre_api_snap = _facade.PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
            post_stage_api_paths = _facade.discover_api_surface_paths(staging_root, req.scope_paths or None)
            snap_after = _facade.snapshot_workspace_api(staging_root, post_stage_api_paths, scope_paths=req.scope_paths or None)
            api_check = _facade.evaluate_api_invariant(
                pre_api_snap,
                snap_after,
                reexports_before=state.get("current_pre_reexports") or {},
                workspace_after=staging_root,
                strict_no_new_public_symbols=req.strict_api_invariance,
            )

            truncation_notes = list(dict.fromkeys([*candidate.truncation_notes, *api_check.truncation_notes]))
            analysis_truncated = candidate.analysis_truncated or api_check.analysis_truncated
            if api_check.invariant_status == "unknown" and not api_check.analysis_truncated:
                reason = (
                    f"Public API invariant status is unknown for step '{step.step_id}'; "
                    "failing closed without mutating workspace."
                )
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        diff_sha256=candidate.diff_sha256,
                        unified_diff=candidate.unified_diff,
                        api_check=api_check,
                        status="inconclusive",
                        error=reason,
                    ).model_dump(mode="json")
                )
                trace.add(
                    "stage_candidate",
                    step_id=step.step_id,
                    status="inconclusive",
                    api_invariant="unknown",
                    duration_ms=_facade.ms_since(t0),
                )
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "candidate": candidate.model_dump(mode="json"),
                    "candidate_api_check": api_check.model_dump(mode="json"),
                    "terminal_status": "inconclusive",
                    "terminal_reason": reason,
                }

            if api_check.requires_approval and not req.allow_api_change and not analysis_truncated:
                api_block_reason = (
                    f"Public API change detected while allow_api_change=False: {api_check.summary} "
                    "Failing closed without mutating workspace."
                )
                step_records.append(
                    _facade.StepRecord(
                        step_id=step.step_id,
                        title=step.title,
                        operation_kind=step.operation_kind,
                        checkpoint_sha=pre_snap.checkpoint_sha,
                        pre_tree_sha256=pre_snap.tree_sha256,
                        diff_sha256=candidate.diff_sha256,
                        unified_diff=candidate.unified_diff,
                        api_check=api_check,
                        status="blocked",
                        error=api_block_reason,
                    ).model_dump(mode="json")
                )
                trace.add(
                    "stage_candidate",
                    step_id=step.step_id,
                    status="blocked",
                    api_invariant=api_check.invariant_status,
                    reason=api_block_reason,
                    duration_ms=_facade.ms_since(t0),
                )
                return {
                    "llm_calls": llm_calls,
                    "step_records": step_records,
                    "candidate": candidate.model_dump(mode="json"),
                    "candidate_api_check": api_check.model_dump(mode="json"),
                    "needs_approval": False,
                    "pending_approval": None,
                    "approval_authorized": False,
                    "authorized_diff": "",
                    "authorized_diff_sha256": "",
                    "trace_steps": list(trace.steps),
                    "terminal_status": "blocked",
                    "terminal_reason": api_block_reason,
                }

            touches_many = len(candidate.target_files) > 5
            touches_test = any(
                _facade.is_refactor_test_file(p) or _facade.is_test_config_file(p)
                for p in candidate.target_files
            )
            policy_requires_approval = pol_dec.risk == _facade.RiskLevel.REQUIRES_APPROVAL
            needs_approval = bool(
                api_check.requires_approval
                or touches_many
                or touches_test
                or policy_requires_approval
                or analysis_truncated
                or state.get("baseline_no_tests")
            )

            pending_dict: dict[str, _facade.Any] | None = None
            if needs_approval:
                all_changes = [*api_check.breaking_changes, *api_check.non_breaking_changes]
                gate_reasons: list[str] = list(truncation_notes)
                if state.get("baseline_no_tests"):
                    gate_reasons.append("Baseline pytest collected 0 tests (exit code 5); explicit approval is required without automated test verification.")
                if api_check.requires_approval:
                    gate_reasons.append(api_check.summary)
                if policy_requires_approval:
                    gate_reasons.append(pol_dec.reason)
                if touches_many:
                    gate_reasons.append(f"edits {len(candidate.target_files)} files (>5)")
                if touches_test:
                    gate_reasons.append("touches test file(s)")
                binding = _facade.build_approval_binding(
                    run_id=run_id,
                    thread_id=thread_id,
                    step_id=step.step_id,
                    paths=candidate.target_files,
                    unified_diff=candidate.unified_diff,
                    pre_snapshot=pre_snap,
                    workspace_root=workspace.root,
                    api_check=api_check,
                    api_before_summary=f"{len(pre_api_snap.modules)} module(s) before step",
                    api_after_summary=_facade.format_api_changes_summary(all_changes),
                    reason="; ".join(dict.fromkeys(gate_reasons)) or "Public API change requires approval.",
                )
                pending_dict = binding.model_dump(mode="json")

            trace.add(
                "stage_candidate",
                step_id=step.step_id,
                status="staged",
                needs_approval=needs_approval,
                api_invariant=api_check.invariant_status,
                target_files=list(candidate.target_files),
                duration_ms=_facade.ms_since(t0),
            )
            return {
                "llm_calls": llm_calls,
                "candidate": candidate.model_dump(mode="json"),
                "candidate_api_check": api_check.model_dump(mode="json"),
                "limitations": list(dict.fromkeys([*(state.get("limitations") or []), *truncation_notes])),
                "needs_approval": needs_approval,
                "pending_approval": pending_dict,
                "approval_authorized": not needs_approval,
                "authorized_diff": "" if needs_approval else candidate.unified_diff,
                "authorized_diff_sha256": "" if needs_approval else candidate.diff_sha256,
                "trace_steps": list(trace.steps),
            }
        finally:
            _facade.safe_rmtree(staging_root.parent)


    def apply_and_verify(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        t0 = _facade.time.perf_counter()
        thread_id = str(state["thread_id"])
        run_id = str(state["run_id"])
        session = _facade._get_session(thread_id)
        workspace: _facade.OwnedRefactorWorkspace = session["workspace"]
        scoped_reg: _facade.SkillScopedRegistry = session["scoped_registry"]
        trace: _facade.TraceRecorder = session["trace"]
        audit: _facade.AuditLogger = session["audit_logger"]

        req = _facade.RefactorRequest.model_validate(state["request"])
        plan = _facade.RefactorPlan.model_validate(state["plan"])
        idx = int(state.get("current_step_index") or 0)
        step = plan.steps[idx]
        candidate = _facade.CandidateChange.model_validate(state["candidate"])

        diff_to_apply = str(state.get("authorized_diff") or "")
        expected_sha = str(state.get("authorized_diff_sha256") or "")
        if not diff_to_apply or _facade.compute_diff_sha256(diff_to_apply) != expected_sha:
            return {
                "apply_ok": False,
                "apply_error": "Authorized diff missing or hash mismatch; execution blocked.",
            }

        # Re-verify audit latch before active mutation
        if state.get("needs_approval") and not state.get("approval_authorized"):
            return {
                "apply_ok": False,
                "apply_error": "Step requires approval but was not authorized.",
            }
        if audit.has_rejection(run_id):
            return {
                "apply_ok": False,
                "apply_error": "Run is latched read-only after rejection.",
            }

        approver = None
        if state.get("pending_approval"):
            approver = state["pending_approval"].get("approver")
        allow_test_rename = bool(
            candidate.operation_kind == "semantic_rename"
            and candidate.allow_rename_test_updates
            and state.get("approval_authorized")
        )

        try:
            patch_out = _facade._execute_approved_patch_via_tool(
                scoped_reg,
                workspace_root=workspace.root,
                diff_text=diff_to_apply,
                run_id=run_id,
                step_id=step.step_id,
                approver=approver,
                issue_says_test_is_wrong=allow_test_rename,
                explicitly_approved=bool(state.get("needs_approval") and state.get("approval_authorized")),
            )
        except _facade.GraphBubbleUp:
            raise
        except Exception as exc:
            return {
                "apply_ok": False,
                "apply_error": f"apply_patch raised {type(exc).__name__}: {exc}",
            }

        if not patch_out.success:
            return {
                "apply_ok": False,
                "apply_error": patch_out.error or "apply_patch returned success=False.",
            }

        _, _, post_tree_sha = workspace.snapshot_inventory()

        # Run step tests (selector then full suite)
        test_recs = _facade.run_step_verification(
            scoped_reg,
            workspace.root,
            selector=step.test_selector,
            timeout=req.test_timeout_seconds,
        )

        # Re-evaluate AST public API invariant after real mutation
        post_api_paths = _facade.discover_api_surface_paths(workspace.root, req.scope_paths or None)
        pre_api_snap = _facade.PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
        post_api_snap = _facade.snapshot_workspace_api(workspace.root, post_api_paths, scope_paths=req.scope_paths or None)
        post_api_check = _facade.evaluate_api_invariant(
            pre_api_snap,
            post_api_snap,
            reexports_before=state.get("current_pre_reexports") or {},
            workspace_after=workspace.root,
            strict_no_new_public_symbols=req.strict_api_invariance,
        )

        # If semantic rename, verify zero remaining old references via search_code + AST
        ref_check: _facade.ReferenceCheckReport | None = None
        if step.operation_kind == "semantic_rename":
            old_sym = candidate.rename_symbol or step.target_symbol or req.target_symbol
            new_sym = candidate.new_symbol_name or step.new_symbol_name or req.new_symbol_name
            if old_sym and new_sym:
                ref_check = _facade.verify_old_references(
                    scoped_reg,
                    workspace.root,
                    old_symbol=old_sym,
                    new_symbol=new_sym,
                    scope_paths=step.target_files or req.scope_paths or None,
                )

        trace.add(
            "apply_and_verify",
            step_id=step.step_id,
            apply_ok=True,
            test_results=[{"phase": r.phase, "status": r.status, "passed": r.passed, "failed": r.failed} for r in test_recs],
            api_invariant=post_api_check.invariant_status,
            zero_old_refs=(ref_check.zero_old_symbol_references if ref_check else None),
            duration_ms=_facade.ms_since(t0),
        )
        return {
            "apply_ok": True,
            "apply_error": None,
            "post_tree_sha256": post_tree_sha,
            "post_test_runs": [r.model_dump(mode="json") for r in test_recs],
            "post_api_check": post_api_check.model_dump(mode="json"),
            "post_reference_check": ref_check.model_dump(mode="json") if ref_check else None,
            "trace_steps": list(trace.steps),
        }


    def decide_or_rollback(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        thread_id = str(state["thread_id"])
        session = _facade._get_session(thread_id)
        workspace: _facade.OwnedRefactorWorkspace = session["workspace"]
        scoped_reg: _facade.SkillScopedRegistry = session["scoped_registry"]
        trace: _facade.TraceRecorder = session["trace"]

        req = _facade.RefactorRequest.model_validate(state["request"])
        plan = _facade.RefactorPlan.model_validate(state["plan"])
        idx = int(state.get("current_step_index") or 0)
        step = plan.steps[idx]
        candidate = _facade.CandidateChange.model_validate(state["candidate"])
        pre_snap_dict = state["current_pre_snapshot"]
        pre_snap = _facade.StepSnapshot(
            checkpoint_sha=str(pre_snap_dict["checkpoint_sha"]),
            tree_sha256=str(pre_snap_dict["tree_sha256"]),
            inventory=dict(pre_snap_dict["inventory"]),
            dirs=set(pre_snap_dict["dirs"]),
            initial_untracked=set(pre_snap_dict.get("initial_untracked") or ()),
        )
        pre_api_paths = list(state.get("current_pre_api_paths") or [])
        pre_api_snap = _facade.PublicAPISnapshot.model_validate(state["current_pre_api_snapshot"])
        step_records = list(state.get("step_records") or [])

        apply_ok = bool(state.get("apply_ok"))
        test_runs = [_facade.TestRunRecord.model_validate(r) for r in (state.get("post_test_runs") or [])]
        post_api_check = (
            _facade.APICheckResult.model_validate(state["post_api_check"])
            if state.get("post_api_check")
            else None
        )
        ref_check = (
            _facade.ReferenceCheckReport.model_validate(state["post_reference_check"])
            if state.get("post_reference_check")
            else None
        )
        staged_api_check = (
            _facade.APICheckResult.model_validate(state["candidate_api_check"])
            if state.get("candidate_api_check")
            else None
        )
        approval_binding = (
            _facade.ApprovalBinding.model_validate(state["pending_approval"])
            if state.get("pending_approval")
            else None
        )

        failure_reasons: list[str] = []
        if not apply_ok:
            failure_reasons.append(str(state.get("apply_error") or "apply_patch failed"))
        approved_no_tests = bool(state.get("baseline_no_tests") and state.get("needs_approval") and state.get("approval_authorized"))
        failed_tests = [tr for tr in test_runs if not tr.success and not (approved_no_tests and tr.status == "no_tests")]
        if failed_tests:
            failure_reasons.append(
                f"Verification tests {failed_tests[0].status} in phase '{failed_tests[0].phase}'"
                + (f": {failed_tests[0].error}" if failed_tests[0].error else "")
            )
        if post_api_check is not None:
            approved_truncation = bool(state.get("approval_authorized") and state.get("needs_approval") and
                                       (candidate.analysis_truncated or (staged_api_check and staged_api_check.analysis_truncated)))
            if post_api_check.invariant_status == "unknown" and not (approved_truncation and post_api_check.analysis_truncated):
                failure_reasons.append("Post-apply public API invariant is unknown.")
            elif post_api_check.requires_approval and (
                (not req.allow_api_change and not approved_truncation) or not state.get("needs_approval")
            ):
                failure_reasons.append("Unexpected public API change introduced during apply.")
            elif (
                staged_api_check is not None
                and post_api_check.invariant_status != staged_api_check.invariant_status
            ):
                failure_reasons.append("Post-apply public API diff diverged from staged approval.")
        approved_bounded_search = bool(
            ref_check is not None and ref_check.truncated and state.get("needs_approval")
            and state.get("approval_authorized") and candidate.analysis_truncated
            and not ref_check.remaining_symbol_references
            and ref_check.unsupported_reasons
            and all("truncated at max_results=200" in reason for reason in ref_check.unsupported_reasons)
        )
        if ref_check is not None and not ref_check.zero_old_symbol_references and not approved_bounded_search:
            failure_reasons.append(
                f"Remaining references to '{ref_check.old_symbol}': "
                f"{len(ref_check.remaining_symbol_references)} reference(s)."
            )

        if failure_reasons:
            reason = "; ".join(failure_reasons)

            def _verify_api_restored() -> bool:
                cur_paths = _facade.discover_api_surface_paths(workspace.root, req.scope_paths or None)
                cur_snap = _facade.snapshot_workspace_api(workspace.root, cur_paths, scope_paths=req.scope_paths or None)
                res = _facade.evaluate_api_invariant(
                    pre_api_snap,
                    cur_snap,
                    reexports_before=state.get("current_pre_reexports") or {},
                    workspace_after=workspace.root,
                    strict_no_new_public_symbols=req.strict_api_invariance,
                )
                return res.invariant_status == "preserved"

            def _verify_tests_restored() -> bool:
                rb_tests = _facade.run_step_verification(
                    scoped_reg,
                    workspace.root,
                    selector=step.test_selector,
                    timeout=req.test_timeout_seconds,
                )
                return bool(rb_tests) and all(tr.success or (state.get("baseline_no_tests") and tr.status == "no_tests") for tr in rb_tests)

            rollback_rec: _facade.RollbackRecord = workspace.rollback_to_checkpoint(
                pre_snap.checkpoint_sha,
                pre_snap,
                reason,
                step_id=step.step_id,
                verify_api_fn=_verify_api_restored,
                verify_tests_fn=_verify_tests_restored,
            )

            trace.add(
                "step_reverted",
                step_id=rollback_rec.step_id,
                checkpoint_sha=rollback_rec.checkpoint_sha,
                before_tree_sha256=rollback_rec.before_tree_sha256,
                after_tree_sha256=rollback_rec.after_tree_sha256,
                reason=rollback_rec.reason,
                inventory_verified=rollback_rec.inventory_verified,
                api_verified=rollback_rec.api_verified,
                tests_verified=rollback_rec.tests_verified,
                recovery_status=rollback_rec.recovery_status,
            )
            step_records.append(
                _facade.StepRecord(
                    step_id=step.step_id,
                    title=step.title,
                    operation_kind=step.operation_kind,
                    checkpoint_sha=pre_snap.checkpoint_sha,
                    pre_tree_sha256=pre_snap.tree_sha256,
                    post_tree_sha256=rollback_rec.after_tree_sha256,
                    diff_sha256=candidate.diff_sha256,
                    unified_diff=str(state.get("authorized_diff") or candidate.unified_diff),
                    api_check=post_api_check or staged_api_check,
                    reference_check=ref_check,
                    test_runs=test_runs,
                    approval=approval_binding,
                    rollback=rollback_rec,
                    status=rollback_rec.recovery_status,
                    error=reason,
                ).model_dump(mode="json")
            )
            return {
                "step_records": step_records,
                "trace_steps": list(trace.steps),
                "terminal_status": rollback_rec.recovery_status,
                "terminal_reason": reason,
            }

        # Step succeeded and verified!
        step_records.append(
            _facade.StepRecord(
                step_id=step.step_id,
                title=step.title,
                operation_kind=step.operation_kind,
                checkpoint_sha=pre_snap.checkpoint_sha,
                pre_tree_sha256=pre_snap.tree_sha256,
                post_tree_sha256=str(state.get("post_tree_sha256") or ""),
                diff_sha256=_facade.compute_diff_sha256(str(state.get("authorized_diff") or candidate.unified_diff)),
                unified_diff=str(state.get("authorized_diff") or candidate.unified_diff),
                api_check=post_api_check or staged_api_check,
                reference_check=ref_check,
                test_runs=test_runs,
                approval=approval_binding,
                status="applied" if approved_no_tests and any(tr.status == "no_tests" for tr in test_runs) else "verified",
            ).model_dump(mode="json")
        )
        return {
            "step_records": step_records,
            "current_step_index": idx + 1,
            "trace_steps": list(trace.steps),
        }


    def finalize(state: _facade.SafeRefactorState) -> dict[str, _facade.Any]:
        thread_id = str(state["thread_id"])
        run_id = str(state["run_id"])
        session = _facade._get_session(thread_id)
        trace: _facade.TraceRecorder = session["trace"]
        workspace: _facade.OwnedRefactorWorkspace | None = session.get("workspace")
        scoped_reg: _facade.SkillScopedRegistry | None = session.get("scoped_registry")
        audit: _facade.AuditLogger | None = session.get("audit_logger")
        req = _facade.RefactorRequest.model_validate(state["request"])

        step_records = [_facade.StepRecord.model_validate(s) for s in (state.get("step_records") or [])]
        terminal_status = state.get("terminal_status")
        terminal_reason = state.get("terminal_reason")

        # If stopped from approval gate without a StepRecord yet, record rejected/blocked StepRecord
        if (
            terminal_status in {"rejected", "blocked", "inconclusive"}
            and state.get("pending_approval")
            and state.get("plan")
        ):
            plan = _facade.RefactorPlan.model_validate(state["plan"])
            idx = int(state.get("current_step_index") or 0)
            if idx < len(plan.steps):
                step = plan.steps[idx]
                if not any(sr.step_id == step.step_id for sr in step_records):
                    binding = _facade.ApprovalBinding.model_validate(state["pending_approval"])
                    pre_snap_dict = state.get("current_pre_snapshot") or {}
                    step_status = "rejected" if terminal_status == "rejected" else terminal_status
                    step_records.append(
                        _facade.StepRecord(
                            step_id=step.step_id,
                            title=step.title,
                            operation_kind=step.operation_kind,
                            checkpoint_sha=str(pre_snap_dict.get("checkpoint_sha") or ""),
                            pre_tree_sha256=str(pre_snap_dict.get("tree_sha256") or ""),
                            diff_sha256=binding.diff_sha256,
                            unified_diff=binding.unified_diff,
                            api_check=(
                                _facade.APICheckResult.model_validate(state["candidate_api_check"])
                                if state.get("candidate_api_check")
                                else None
                            ),
                            approval=binding,
                            status=step_status,  # type: ignore[arg-type]
                            error=terminal_reason,
                        )
                    )

        final_diff = ""
        final_tests: _facade.TestRunRecord | None = None
        final_checkpoint_sha: str | None = None
        api_invariants: _facade.APICheckResult | None = None

        status: _facade.RefactorStatus
        reason: str
        if terminal_status:
            status = terminal_status  # type: ignore[assignment]
            reason = str(terminal_reason or f"Refactor terminated with status '{status}'.")
        else:
            if workspace is not None and scoped_reg is not None:
                final_tests = _facade.run_final_verification(
                    scoped_reg,
                    workspace.root,
                    timeout=req.test_timeout_seconds,
                )
                approved_no_tests = bool(state.get("baseline_no_tests") and final_tests.status == "no_tests"
                                         and any(a.get("decision") == "approve" for a in (state.get("approvals") or [])))
                if final_tests.success or approved_no_tests:
                    final_snap = workspace.create_checkpoint("final", "UC-10 final reviewer-approved checkpoint" if approved_no_tests else "UC-10 final verified checkpoint")
                    final_checkpoint_sha = final_snap.checkpoint_sha
                    status = "completed"
                    reason = (
                        f"Applied {len(step_records)} refactor step(s) with reviewer approval without automated test verification (no tests collected: pytest exit code 5)."
                        if approved_no_tests else
                        f"Completed {len(step_records)} verified refactor step(s); final test suite passed ({final_tests.passed} passed)."
                    )
                else:
                    status = "failed"
                    reason = f"Final verification failed: {final_tests.error or final_tests.status}."
            else:
                status = "failed"
                reason = "Workspace not initialized."

        if workspace is not None:
            try:
                final_diff = workspace.diff_from_baseline()
            except Exception as exc:
                _facade.logger.warning("diff_from_baseline failed: %s", exc)

            if state.get("baseline_api_snapshot"):
                cur_api_paths = _facade.discover_api_surface_paths(workspace.root, req.scope_paths or None)
                base_snap = _facade.PublicAPISnapshot.model_validate(state["baseline_api_snapshot"])
                cur_snap = _facade.snapshot_workspace_api(workspace.root, cur_api_paths, scope_paths=req.scope_paths or None)
                api_invariants = _facade.evaluate_api_invariant(
                    base_snap,
                    cur_snap,
                    reexports_before=state.get("baseline_reexports") or {},
                    workspace_after=workspace.root,
                    strict_no_new_public_symbols=req.strict_api_invariance,
                )

        skill_name = str(state.get("skill_name") or _facade.SKILL_NAME)
        skill_version = str(state.get("skill_version") or "unverified")
        if state.get("skill_name"):
            _facade.emit_skill_end(
                trace,
                skill_name=skill_name,
                skill_version=skill_version,
                status="completed" if status == "completed" else status,
                success=(status == "completed"),
            )

        ref_reports = [sr.reference_check for sr in step_records if sr.reference_check is not None]
        approvals = [_facade.ApprovalBinding.model_validate(a) for a in (state.get("approvals") or [])]
        audit_event_ids = list(dict.fromkeys(state.get("audit_event_ids") or []))
        if audit is not None:
            try:
                audit_event_ids = [str(r["event_id"]) for r in audit.records()]
            except _facade.AuditLogError:
                pass

        owned_ws_path = str(workspace.root) if workspace is not None else None
        baseline_sha = workspace.baseline_sha if workspace is not None else state.get("baseline_sha")
        started_mono = float(state.get("started_mono") or _facade.time.monotonic())
        duration_ms = int((_facade.time.monotonic() - started_mono) * 1000)

        report = _facade.RefactorReport(
            run_id=run_id,
            thread_id=thread_id,
            status=status,
            reason=reason,
            source_repo_path=req.repo_path,
            owned_workspace_path=owned_ws_path if req.keep_workspace else None,
            baseline_checkpoint_sha=baseline_sha,
            final_checkpoint_sha=final_checkpoint_sha,
            baseline_tests=(
                _facade.TestRunRecord.model_validate(state["baseline_tests"])
                if state.get("baseline_tests")
                else None
            ),
            final_tests=final_tests,
            plan=_facade.RefactorPlan.model_validate(state["plan"]) if state.get("plan") else None,
            steps=step_records,
            api_invariants=api_invariants,
            remaining_references=ref_reports,
            pending_approval=None,
            approvals=approvals,
            audit_log_path=str(audit.path) if audit is not None else state.get("audit_log_path"),
            audit_event_ids=audit_event_ids,
            final_diff=final_diff,
            skill_name=skill_name if state.get("skill_name") else None,
            skill_version=skill_version if state.get("skill_version") else None,
            llm_calls=int(state.get("llm_calls") or 0),
            trace=list(trace.steps),
            limitations=list(state.get("limitations") or []),
            duration_ms=duration_ms,
        )

        if workspace is not None and not req.keep_workspace:
            workspace.cleanup()
        return {"report": report.model_dump(mode="json")}

    return {
        "prepare_step": prepare_step,
        "stage_candidate": stage_candidate,
        "apply_and_verify": apply_and_verify,
        "decide_or_rollback": decide_or_rollback,
        "finalize": finalize,
        "api_approval_gate": _facade.make_api_approval_node(_facade._get_session),
    }
