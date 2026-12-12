"""LangGraph UC-09 subagent for grounded PR description and Keep-a-Changelog generation (T14).

Pipeline (`StateGraph`):
    validate_request -> collect_evidence -> run_skill -> generate -> validate_output
                                                              ▲            ├─(valid)──────────────► render -> END
                                                              │            ├─(invalid, retries)───► retry ─┘
                                                              └────────────┴─(exhausted / error)──► give_up -> END

Key invariants:
- `FakeLLM`, `OfflineReleaseNotesLLM`, and live `LLMClient` execute through the exact same graph,
  `SkillLoader`, `SkillScopedRegistry`, prompt boundary, `GroundingValidator`, and Markdown renderers.
- Strict JSON parsing: accepts one raw JSON object (or a single clean ```json ... ``` fence) and
  never uses regex to salvage broken JSON embedded inside prose.
- Skill lifecycle traces (`skill_start`, `skill_error`, `skill_end`) accurately reflect success or
  failure and never emit unconditional success in `finally`.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, TypedDict
from uuid import uuid4

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from agent_system.core.config import config
from agent_system.core.llm.client import (
    FakeLLM,
    LLMClient,
    LLMError,
    LLMMessage,
    create_llm_client,
)
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.trace import TraceRecorder, ms_since
from agent_system.skills import (
    LoadedSkill,
    SkillError,
    SkillLoader,
    SkillScopedRegistry,
    neutralize_skill_delimiters,
    render_skill_prompt_block,
)
from agent_system.subagents.issue_agent.tracing import TracingRegistry
from agent_system.subagents.release_notes_agent.collector import (
    build_release_notes_registry,
    collect_release_evidence,
)
from agent_system.subagents.release_notes_agent.contracts import (
    ChangelogEntry,
    ChangelogItem,
    ReleaseErrorCode,
    ReleaseEvidenceBundle,
    ReleaseNotesDraft,
    ReleaseNotesError,
    ReleaseNotesReport,
    ReleaseNotesRequest,
    ReleaseNotesValidationReport,
    validate_request_id,
)
from agent_system.subagents.release_notes_agent.offline_llm import OfflineReleaseNotesLLM
from agent_system.subagents.release_notes_agent.prompts import (
    RELEASE_NOTES_DATA_TAGS,
    build_release_notes_messages,
    build_release_notes_retry_messages,
    release_notes_json_schema,
)
from agent_system.subagents.release_notes_agent.renderer import render_release_notes_markdown
from agent_system.subagents.release_notes_agent.skill_executor import (
    ReleaseNoteSkillInput,
    ReleaseNoteSkillOutput,
    run_release_note_skill,
)
from agent_system.subagents.release_notes_agent.validator import validate_release_notes

logger = logging.getLogger(__name__)

__all__ = ["ReleaseNotesAgent", "generate_release_notes"]

SKILL_NAME = "release-note-generation"
AGENT_ROLE = "release_notes_agent"
_CLEAN_FENCE_RE = re.compile(r"^```(?:json)?\s*(\{.*\})\s*```$", re.DOTALL | re.IGNORECASE)
_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)
_OFFLINE_PROVIDER_NAMES = frozenset({
    "fake",
    "offline",
    "none",
    "mock",
    "offline_rules",
    "offline_release_notes",
})


def _scrub_error_text(raw: str) -> str:
    """Scrub secrets, canary tokens, and XML boundary delimiters from trace/report error strings."""
    if not raw:
        return ""
    cleaned = _CANARY_RE.sub(REDACTED, redact_secrets(raw))
    return neutralize_skill_delimiters(cleaned, extra_tags=RELEASE_NOTES_DATA_TAGS)


def _parse_strict_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a strict top-level JSON object without regex-salvaging JSON out of surrounding prose."""
    stripped = (raw_text or "").strip()
    if not stripped:
        raise ValueError("LLM returned empty output; expected a ReleaseNotesDraft JSON object.")
    fenced = _CLEAN_FENCE_RE.fullmatch(stripped)
    if fenced:
        stripped = fenced.group(1).strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        raise ValueError(
            "LLM output must be a single JSON object with no surrounding prose or commentary."
        )
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON syntax ({exc.msg} at line {exc.lineno}, column {exc.colno})."
        ) from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected top-level JSON object, got {type(parsed).__name__}.")
    return parsed


def _format_pydantic_errors(exc: ValidationError) -> list[str]:
    formatted: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "<root>"
        msg = str(err.get("msg", "validation error"))
        formatted.append(f"Schema error at '{loc}': {msg}")
    return formatted or [str(exc)]


def _resolve_llm_client(llm: LLMClient | None) -> tuple[LLMClient, bool, str, str]:
    """Return `(client, is_offline, provider_name, model_name)`."""
    if llm is not None:
        provider_name = str(getattr(llm, "name", None) or type(llm).__name__).strip()
        model_name = str(getattr(llm, "model", None) or "custom").strip()
        is_offline = isinstance(llm, (FakeLLM, OfflineReleaseNotesLLM)) or (
            provider_name.lower() in _OFFLINE_PROVIDER_NAMES
        )
        return llm, is_offline, provider_name, model_name

    configured_provider = (config.LLM_PROVIDER or "fake").strip().lower()
    if configured_provider in ("fake", "offline", "none", "mock"):
        offline_client = OfflineReleaseNotesLLM()
        return offline_client, True, configured_provider, offline_client.model

    live_client = create_llm_client(provider=configured_provider)
    return live_client, False, configured_provider, live_client.model


class ReleaseNotesState(TypedDict, total=False):
    request: Any
    validated_request: ReleaseNotesRequest | None
    bundle: ReleaseEvidenceBundle | None
    loaded_skill: LoadedSkill | None
    skill_version: str
    skill_output: ReleaseNoteSkillOutput | None
    skill_prompt_block: str
    messages: list[LLMMessage]
    attempt: int
    response_text: str
    draft: ReleaseNotesDraft | None
    validation: ReleaseNotesValidationReport | None
    errors: list[str]
    warnings: list[str]
    error_code: ReleaseErrorCode | None
    error_message: str
    report: ReleaseNotesReport | None


def _cite_added_modules(changelog: ChangelogEntry, bundle: ReleaseEvidenceBundle) -> int:
    """Keep new production modules traceable even when the model groups a feature.

    A separate file-level statement needs no inference about module behaviour.
    Never attach another path to an unrelated model claim or invent its commit.
    The full augmented draft must still pass the normal grounding checks.
    """
    if not changelog.added or bundle.truncated:
        return 0
    cited = {path for item in changelog.added for path in item.files}
    count = 0
    for record in bundle.changed_files:
        if (record.status != "added" or not record.is_python or record.is_test
                or record.is_binary or record.truncated or record.path in cited
                or not record.lines_added):
            continue
        refs = [commit.sha for commit in bundle.commits if record.path in commit.files_touched]
        if not refs or not re.fullmatch(r"[\w./-]+", record.path):
            continue
        changelog.added.append(ChangelogItem(
            text=f"Added Python module `{record.path}`.", refs=refs, files=[record.path],
        ))
        cited.add(record.path)
        count += 1
    return count


class ReleaseNotesAgent:
    """Dedicated LangGraph subagent for UC-09 grounded PR descriptions and Keep-a-Changelog entries."""

    def __init__(
        self,
        llm: LLMClient | None = None,
        *,
        registry: Any | None = None,
        skills_root: str | Path | None = None,
        skill_executor: Callable[[ReleaseNoteSkillInput, Any], ReleaseNoteSkillOutput] | None = None,
        max_retries: int = config.MAX_RETRY_ATTEMPTS,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        self._explicit_llm = llm
        self._explicit_registry = registry
        self.skills_root = Path(skills_root) if skills_root is not None else None
        self.skill_executor = skill_executor or run_release_note_skill
        self.max_retries = max_retries
        self.max_attempts = max_retries + 1

    def run(
        self,
        request: ReleaseNotesRequest | dict[str, Any],
        trace: TraceRecorder | None = None,
    ) -> ReleaseNotesReport:
        fallback_run_id = f"uc09-{uuid4().hex[:12]}"
        raw_req_id = (
            request.request_id
            if isinstance(request, ReleaseNotesRequest) and request.request_id
            else (
                request.get("request_id")
                if isinstance(request, dict) and request.get("request_id") is not None
                else None
            )
        )
        safe_req_id: str | None = None
        if raw_req_id is not None:
            try:
                safe_req_id = validate_request_id(raw_req_id, field_name="request_id")
            except ValueError:
                safe_req_id = None
        recorder = trace if trace is not None else TraceRecorder(run_id=safe_req_id or fallback_run_id)

        try:
            llm_client, is_offline, provider_name, model_name = _resolve_llm_client(self._explicit_llm)
        except LLMError as exc:
            safe_err = _scrub_error_text(str(exc))
            recorder.add("llm_config_error", error=safe_err)
            return ReleaseNotesReport(
                status="failed",
                run_id=recorder.run_id,
                is_offline=True,
                llm_provider=(config.LLM_PROVIDER or "unknown"),
                llm_model=(config.LLM_MODEL or "unknown"),
                skill_name=SKILL_NAME,
                error_code="llm_error",
                message=safe_err,
                trace=list(recorder.steps),
            )

        compiled = self._build_graph(
            llm_client=llm_client,
            is_offline=is_offline,
            provider_name=provider_name,
            model_name=model_name,
            trace=recorder,
        )
        initial_state: ReleaseNotesState = {
            "request": request,
            "attempt": 0,
            "errors": [],
            "warnings": [],
            "skill_version": "",
        }
        recursion_limit = max(25, self.max_attempts * 4 + 12)
        final_state = compiled.invoke(initial_state, {"recursion_limit": recursion_limit})
        report = final_state.get("report")
        if isinstance(report, ReleaseNotesReport):
            return report

        return ReleaseNotesReport(
            status="failed",
            run_id=recorder.run_id,
            is_offline=is_offline,
            llm_provider=provider_name,
            llm_model=model_name,
            skill_name=SKILL_NAME,
            error_code="internal_error",
            message="UC-09 graph terminated without producing a ReleaseNotesReport.",
            trace=list(recorder.steps),
        )

    def _build_graph(
        self,
        *,
        llm_client: LLMClient,
        is_offline: bool,
        provider_name: str,
        model_name: str,
        trace: TraceRecorder,
    ):
        active_registry_holder: dict[str, Any] = {"registry": self._explicit_registry}

        def validate_request_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            raw_req = state.get("request")
            try:
                if isinstance(raw_req, ReleaseNotesRequest):
                    validated = raw_req
                elif isinstance(raw_req, dict):
                    validated = ReleaseNotesRequest.model_validate(raw_req)
                else:
                    raise ValueError(
                        f"Expected ReleaseNotesRequest or dict, got {type(raw_req).__name__}."
                    )
                repo_dir = Path(validated.repo_path).expanduser()
                if not repo_dir.exists() or not repo_dir.is_dir():
                    raise ReleaseNotesError(
                        f"Repository path does not exist or is not a directory: '{validated.repo_path}'.",
                        code="invalid_request",
                    )
                validate_request_id(trace.run_id, field_name="run_id")
            except ReleaseNotesError as exc:
                msg = _scrub_error_text(str(exc))
                trace.add(
                    "validate_request",
                    status="failed",
                    error_code=exc.code,
                    error=msg,
                    duration_ms=ms_since(t0),
                )
                return {"error_code": exc.code, "error_message": msg}
            except (ValidationError, ValueError, TypeError) as exc:
                msg = _scrub_error_text(str(exc))
                trace.add(
                    "validate_request",
                    status="failed",
                    error_code="invalid_request",
                    error=msg,
                    duration_ms=ms_since(t0),
                )
                return {"error_code": "invalid_request", "error_message": msg}

            trace.add(
                "validate_request",
                status="completed",
                base_ref=validated.base_ref,
                head_ref=validated.head_ref,
                comparison_mode=validated.comparison_mode,
                include_uncommitted=validated.include_uncommitted,
                issues_count=len(validated.issues),
                has_test_evidence=validated.test_evidence is not None,
                duration_ms=ms_since(t0),
            )
            return {"validated_request": validated}

        def collect_evidence_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            req = state["validated_request"]
            assert req is not None

            base_registry = active_registry_holder["registry"]
            if base_registry is None:
                try:
                    from .collector import resolve_git_worktree_root

                    repo_root = resolve_git_worktree_root(req.repo_path)
                    base_registry = build_release_notes_registry(
                        workspace_root=repo_root,
                        run_id=trace.run_id,
                    )
                except ReleaseNotesError as exc:
                    msg = _scrub_error_text(str(exc))
                    trace.add(
                        "collect_evidence",
                        status="failed",
                        error_code=exc.code,
                        error=msg,
                        duration_ms=ms_since(t0),
                    )
                    return {"error_code": exc.code, "error_message": msg}
                active_registry_holder["registry"] = base_registry

            tracing_reg = TracingRegistry(base_registry, trace)
            try:
                bundle = collect_release_evidence(req, registry=tracing_reg)
            except GraphBubbleUp:
                raise
            except ReleaseNotesError as exc:
                msg = _scrub_error_text(str(exc))
                trace.add(
                    "collect_evidence",
                    status="failed",
                    error_code=exc.code,
                    truncated=bool(exc.bundle.truncated) if exc.bundle is not None else False,
                    truncation_notes=list(exc.bundle.truncation_notes[:10]) if exc.bundle is not None else [],
                    error=msg,
                    duration_ms=ms_since(t0),
                )
                if exc.bundle is not None:
                    return {
                        "bundle": exc.bundle,
                        "warnings": list(dict.fromkeys([*exc.bundle.warnings, *exc.bundle.truncation_notes])),
                        "error_code": exc.code,
                        "error_message": msg,
                    }
                return {"error_code": exc.code, "error_message": msg}
            except Exception as exc:
                msg = _scrub_error_text(f"{type(exc).__name__}: {exc}")
                trace.add(
                    "collect_evidence",
                    status="failed",
                    error_code="internal_error",
                    error=msg,
                    duration_ms=ms_since(t0),
                )
                return {"error_code": "internal_error", "error_message": msg}

            trace.add(
                "collect_evidence",
                status="completed",
                effective_base_sha=bundle.effective_base_sha[:12],
                resolved_head_sha=bundle.resolved_head_sha[:12],
                commits_count=len(bundle.commits),
                changed_files_count=len(bundle.changed_files),
                breaking_api_count=len(bundle.api_diff.breaking_changes),
                unknown_api_count=len(bundle.api_diff.unknown_changes),
                truncated=bundle.truncated,
                preview_truncated=bundle.preview_truncated,
                duration_ms=ms_since(t0),
            )
            return {
                "bundle": bundle,
                "warnings": list(dict.fromkeys([*bundle.warnings, *bundle.preview_truncation_notes])),
            }

        def run_skill_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            req = state["validated_request"]
            bundle = state["bundle"]
            assert req is not None and bundle is not None

            base_registry = active_registry_holder["registry"]
            tracing_reg = TracingRegistry(base_registry, trace)

            loaded_version = ""
            skill_started = False
            try:
                loader = SkillLoader(
                    skills_root=self.skills_root,
                    registry=tracing_reg,
                    agent_role=AGENT_ROLE,
                )
                loaded = loader.load(
                    SKILL_NAME,
                    registry=tracing_reg,
                    agent_role=AGENT_ROLE,
                )
                loaded_version = loaded.version
                scoped_registry = SkillScopedRegistry(
                    tracing_reg,
                    loaded,
                    agent_role=AGENT_ROLE,
                )

                trace.add(
                    "skill_start",
                    skill=loaded.name,
                    skill_version=loaded.version,
                    run_id=trace.run_id,
                    allowed_tools=list(loaded.allowed_tools),
                )
                skill_started = True

                skill_inp = ReleaseNoteSkillInput(
                    repo_path=bundle.repo_path,
                    effective_base_sha=bundle.effective_base_sha,
                    resolved_head_sha=bundle.resolved_head_sha,
                    changed_files=[f.path for f in bundle.changed_files],
                    version_tag=req.version_tag,
                )
                skill_out = self.skill_executor(skill_inp, scoped_registry)
                prompt_block = render_skill_prompt_block(
                    loaded,
                    extra_tags=RELEASE_NOTES_DATA_TAGS,
                )
            except GraphBubbleUp:
                raise
            except SkillError as exc:
                safe_err = _scrub_error_text(f"{type(exc).__name__}: {exc}")
                if not skill_started:
                    trace.add(
                        "skill_start",
                        skill=SKILL_NAME,
                        skill_version=loaded_version or "unverified",
                        run_id=trace.run_id,
                    )
                trace.add(
                    "skill_error",
                    skill=SKILL_NAME,
                    skill_version=loaded_version or "unverified",
                    run_id=trace.run_id,
                    error_type=type(exc).__name__,
                    error=safe_err,
                )
                trace.add(
                    "skill_end",
                    skill=SKILL_NAME,
                    skill_version=loaded_version or "unverified",
                    run_id=trace.run_id,
                    status="failed",
                    success=False,
                    duration_ms=ms_since(t0),
                )
                return {
                    "skill_version": loaded_version,
                    "error_code": "skill_error",
                    "error_message": safe_err,
                }
            except Exception as exc:
                safe_err = _scrub_error_text(f"{type(exc).__name__}: {exc}")
                if not skill_started:
                    trace.add(
                        "skill_start",
                        skill=SKILL_NAME,
                        skill_version=loaded_version or "unverified",
                        run_id=trace.run_id,
                    )
                trace.add(
                    "skill_error",
                    skill=SKILL_NAME,
                    skill_version=loaded_version or "unverified",
                    run_id=trace.run_id,
                    error_type=type(exc).__name__,
                    error=safe_err,
                )
                trace.add(
                    "skill_end",
                    skill=SKILL_NAME,
                    skill_version=loaded_version or "unverified",
                    run_id=trace.run_id,
                    status="failed",
                    success=False,
                    duration_ms=ms_since(t0),
                )
                return {
                    "skill_version": loaded_version,
                    "error_code": "skill_error",
                    "error_message": safe_err,
                }

            trace.add(
                "skill_end",
                skill=loaded.name,
                skill_version=loaded.version,
                run_id=trace.run_id,
                status="completed",
                success=True,
                tools_called=list(skill_out.tools_called),
                repo_docs_found=list(skill_out.repo_docs_found),
                duration_ms=ms_since(t0),
            )
            messages = build_release_notes_messages(
                req,
                bundle,
                skill_output=skill_out,
                loaded_skill=loaded,
                skill_prompt_block=prompt_block,
            )
            return {
                "loaded_skill": loaded,
                "skill_version": loaded.version,
                "skill_output": skill_out,
                "skill_prompt_block": prompt_block,
                "messages": messages,
            }

        def generate_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            attempt = int(state.get("attempt") or 0) + 1
            messages = list(state.get("messages") or [])
            schema = release_notes_json_schema()

            try:
                resp = llm_client.complete(messages, response_schema=schema)
            except GraphBubbleUp:
                raise
            except LLMError as exc:
                safe_err = _scrub_error_text(f"{type(exc).__name__}: {exc}")
                trace.add(
                    "llm_call",
                    attempt=attempt,
                    max_attempts=self.max_attempts,
                    provider=provider_name,
                    model=model_name,
                    is_offline=is_offline,
                    status="failed",
                    error_kind=getattr(exc, "kind", "llm_error"),
                    error=safe_err,
                    duration_ms=ms_since(t0),
                )
                return {
                    "attempt": attempt,
                    "error_code": "llm_error",
                    "error_message": safe_err,
                }
            except Exception as exc:
                safe_err = _scrub_error_text(f"{type(exc).__name__}: {exc}")
                trace.add(
                    "llm_call",
                    attempt=attempt,
                    max_attempts=self.max_attempts,
                    provider=provider_name,
                    model=model_name,
                    is_offline=is_offline,
                    status="failed",
                    error=safe_err,
                    duration_ms=ms_since(t0),
                )
                return {
                    "attempt": attempt,
                    "error_code": "llm_error",
                    "error_message": safe_err,
                }

            trace.add(
                "llm_call",
                attempt=attempt,
                max_attempts=self.max_attempts,
                provider=provider_name,
                model=resp.model or model_name,
                is_offline=is_offline,
                status="completed",
                response_chars=len(resp.text or ""),
                usage=dict(resp.usage or {}),
                duration_ms=ms_since(t0),
            )
            return {
                "attempt": attempt,
                "response_text": resp.text or "",
            }

        def validate_output_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            attempt = int(state.get("attempt") or 1)
            raw_text = str(state.get("response_text") or "")
            bundle = state["bundle"]
            assert bundle is not None

            try:
                raw_obj = _parse_strict_json_object(raw_text)
                parsed_draft = ReleaseNotesDraft.model_validate(raw_obj)
                supplemented = _cite_added_modules(parsed_draft.changelog_entry, bundle)
                if supplemented:
                    trace.add("changelog_module_references", count=supplemented)
            except ValidationError as exc:
                errs = _format_pydantic_errors(exc)
                val_report = ReleaseNotesValidationReport(is_valid=False, errors=errs)
                trace.add(
                    "validate_output",
                    attempt=attempt,
                    is_valid=False,
                    stage="schema",
                    errors_count=len(errs),
                    errors=[_scrub_error_text(e) for e in errs[:8]],
                    duration_ms=ms_since(t0),
                )
                return {
                    "draft": None,
                    "validation": val_report,
                    "errors": errs,
                }
            except ValueError as exc:
                errs = [str(exc)]
                val_report = ReleaseNotesValidationReport(is_valid=False, errors=errs)
                trace.add(
                    "validate_output",
                    attempt=attempt,
                    is_valid=False,
                    stage="json_parse",
                    errors_count=1,
                    errors=[_scrub_error_text(errs[0])],
                    duration_ms=ms_since(t0),
                )
                return {
                    "draft": None,
                    "validation": val_report,
                    "errors": errs,
                }

            normalized_draft, val_report = validate_release_notes(parsed_draft, bundle)
            trace.add(
                "validate_output",
                attempt=attempt,
                is_valid=val_report.is_valid,
                stage="grounding",
                checked_claims_count=val_report.checked_claims_count,
                verified_refs_count=len(val_report.verified_refs),
                verified_files_count=len(val_report.verified_files),
                errors_count=len(val_report.errors),
                errors=[_scrub_error_text(e) for e in val_report.errors[:8]],
                duration_ms=ms_since(t0),
            )
            if not val_report.is_valid:
                return {
                    "draft": None,
                    "validation": val_report,
                    "errors": list(val_report.errors),
                    "warnings": list(val_report.warnings),
                }

            return {
                "draft": normalized_draft,
                "validation": val_report,
                "errors": [],
                "warnings": list(val_report.warnings),
            }

        def retry_node(state: ReleaseNotesState) -> ReleaseNotesState:
            attempt = int(state.get("attempt") or 1)
            errs = list(state.get("errors") or [])
            prev_text = str(state.get("response_text") or "")
            messages = list(state.get("messages") or [])
            retry_msgs = build_release_notes_retry_messages(
                previous_output=prev_text,
                errors=errs,
                attempt=attempt,
                max_attempts=self.max_attempts,
            )
            trace.add(
                "retry",
                attempt=attempt,
                next_attempt=attempt + 1,
                max_attempts=self.max_attempts,
                errors_count=len(errs),
            )
            return {"messages": [*messages, *retry_msgs]}

        def render_node(state: ReleaseNotesState) -> ReleaseNotesState:
            t0 = time.perf_counter()
            req = state["validated_request"]
            bundle = state["bundle"]
            draft = state["draft"]
            validation = state["validation"]
            assert req is not None and bundle is not None and draft is not None and validation is not None

            pr_md, changelog_md = render_release_notes_markdown(
                draft,
                api_diff=bundle.api_diff,
                base_sha=bundle.effective_base_sha,
                head_sha=bundle.resolved_head_sha,
                is_offline=is_offline, llm_provider=provider_name, llm_model=model_name,
            )
            trace.add(
                "render_markdown",
                status="completed",
                pr_markdown_chars=len(pr_md),
                changelog_markdown_chars=len(changelog_md),
                duration_ms=ms_since(t0),
            )
            mode_note = (
                "Generated using offline deterministic double (not live model quality)."
                if is_offline
                else "Generated using live LLM provider."
            )
            report = ReleaseNotesReport(
                status="completed",
                run_id=trace.run_id,
                is_offline=is_offline,
                llm_provider=provider_name,
                llm_model=model_name,
                skill_name=SKILL_NAME,
                skill_version=str(state.get("skill_version") or ""),
                requested_base_ref=bundle.requested_base_ref,
                requested_head_ref=bundle.requested_head_ref,
                base_sha=bundle.resolved_base_sha,
                effective_base_sha=bundle.effective_base_sha,
                head_sha=bundle.resolved_head_sha,
                pr_description=draft.pr_description,
                changelog_entry=draft.changelog_entry,
                pr_markdown=pr_md,
                changelog_markdown=changelog_md,
                api_diff=bundle.api_diff,
                validation=validation,
                error_code=None,
                message=f"Grounded PR description and changelog generated successfully. {mode_note}",
                warnings=list(dict.fromkeys(state.get("warnings") or [])),
                trace=list(trace.steps),
            )
            return {"report": report}

        def give_up_node(state: ReleaseNotesState) -> ReleaseNotesState:
            req = state.get("validated_request")
            bundle = state.get("bundle")
            validation = state.get("validation")
            err_code: ReleaseErrorCode = state.get("error_code") or "validation_exhausted"
            errs = list(state.get("errors") or [])

            if state.get("error_message"):
                msg = str(state["error_message"])
            elif errs:
                preview = "; ".join(errs[:3])
                msg = (
                    f"Release notes validation failed after {state.get('attempt', 0)} attempt(s): "
                    f"{_scrub_error_text(preview)}"
                )
            else:
                msg = "UC-09 release notes generation failed."

            trace.add(
                "give_up",
                error_code=err_code,
                attempts=int(state.get("attempt") or 0),
                message=_scrub_error_text(msg),
            )
            report = ReleaseNotesReport(
                status="failed",
                run_id=trace.run_id,
                is_offline=is_offline,
                llm_provider=provider_name,
                llm_model=model_name,
                skill_name=SKILL_NAME,
                skill_version=str(state.get("skill_version") or ""),
                requested_base_ref=(
                    bundle.requested_base_ref
                    if bundle is not None
                    else (req.base_ref if req is not None else "")
                ),
                requested_head_ref=(
                    bundle.requested_head_ref
                    if bundle is not None
                    else (req.head_ref if req is not None else "")
                ),
                base_sha=bundle.resolved_base_sha if bundle is not None else "",
                effective_base_sha=bundle.effective_base_sha if bundle is not None else "",
                head_sha=bundle.resolved_head_sha if bundle is not None else "",
                pr_description=None,
                changelog_entry=None,
                pr_markdown="",
                changelog_markdown="",
                api_diff=bundle.api_diff if bundle is not None else None,
                validation=validation,
                error_code=err_code,
                message=_scrub_error_text(msg),
                warnings=list(dict.fromkeys(state.get("warnings") or [])),
                trace=list(trace.steps),
            )
            return {"report": report}

        def _after_validate_request(state: ReleaseNotesState) -> str:
            return "give_up" if state.get("error_code") else "collect_evidence"

        def _after_collect_evidence(state: ReleaseNotesState) -> str:
            return "give_up" if state.get("error_code") else "run_skill"

        def _after_run_skill(state: ReleaseNotesState) -> str:
            return "give_up" if state.get("error_code") else "generate"

        def _after_generate(state: ReleaseNotesState) -> str:
            return "give_up" if state.get("error_code") else "validate_output"

        def _after_validate_output(state: ReleaseNotesState) -> str:
            val = state.get("validation")
            if val is not None and val.is_valid:
                return "render"
            attempt = int(state.get("attempt") or 1)
            if attempt < self.max_attempts:
                return "retry"
            return "give_up"

        graph = StateGraph(ReleaseNotesState)
        graph.add_node("validate_request", validate_request_node)
        graph.add_node("collect_evidence", collect_evidence_node)
        graph.add_node("run_skill", run_skill_node)
        graph.add_node("generate", generate_node)
        graph.add_node("validate_output", validate_output_node)
        graph.add_node("retry", retry_node)
        graph.add_node("render", render_node)
        graph.add_node("give_up", give_up_node)

        graph.add_edge(START, "validate_request")
        graph.add_conditional_edges(
            "validate_request",
            _after_validate_request,
            {"collect_evidence": "collect_evidence", "give_up": "give_up"},
        )
        graph.add_conditional_edges(
            "collect_evidence",
            _after_collect_evidence,
            {"run_skill": "run_skill", "give_up": "give_up"},
        )
        graph.add_conditional_edges(
            "run_skill",
            _after_run_skill,
            {"generate": "generate", "give_up": "give_up"},
        )
        graph.add_conditional_edges(
            "generate",
            _after_generate,
            {"validate_output": "validate_output", "give_up": "give_up"},
        )
        graph.add_conditional_edges(
            "validate_output",
            _after_validate_output,
            {"render": "render", "retry": "retry", "give_up": "give_up"},
        )
        graph.add_edge("retry", "generate")
        graph.add_edge("render", END)
        graph.add_edge("give_up", END)
        return graph.compile()


def generate_release_notes(
    request: ReleaseNotesRequest | dict[str, Any],
    *,
    llm: LLMClient | None = None,
    registry: Any | None = None,
    skills_root: str | Path | None = None,
    max_retries: int = config.MAX_RETRY_ATTEMPTS,
    trace: TraceRecorder | None = None,
) -> ReleaseNotesReport:
    """Public convenience entry point for UC-09 PR description and Keep-a-Changelog generation."""
    agent = ReleaseNotesAgent(
        llm=llm,
        registry=registry,
        skills_root=skills_root,
        max_retries=max_retries,
    )
    return agent.run(request, trace=trace)
