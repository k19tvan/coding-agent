"""Bounded LangGraph repair loop; execution is injected through the T03 port."""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable, TypedDict
from uuid import uuid4

from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, RootModel, model_validator

from agent_system.core.llm.metered import complete_traced
from agent_system.core.contracts import ContextSource
from agent_system.core.llm.client import (
    LLMAPIError, LLMClient, LLMMessage, LLMTimeoutError, OpenAICompatibleClient, parse_json_object,
)
from agent_system.core.security.hitl_gate import ApprovalRequired
from agent_system.core.trace import TraceRecorder

from .candidates import collection_sites, function_site, materialize_extensions, materialize_function, missing_group
from .context import (
    RepositoryContext, focused_test_files, import_evidence, import_example, lookup_sources, numbered_excerpts,
    repeated_validation_writes,
)
from .contracts import (
    BugFixConfig, BugFixReport, BugFixRequest, CandidateDecision, CollectionEdits, FunctionEdit,
    Hypothesis, Iteration, LineReplacement, LocatedContext,
    NewTestFile, PatchCommand, PatchProposal, PatchResult, ReproductionPlan, TestCommand, TestRun,
    RangeEditSet, RangeReplacement, SourceLookup, TestExpectations, regression_ids, verified_reproduction,
)
from .patches import (
    inspect_diff, is_test_path, multi_replacement_diff, new_test_plan, replacement_diff, safe_path,
    validate_python_edits, validate_selector, validated_repair_diff,
)
from .ports import ContextProvider, MissingDependency, RepairBackend
from .prompts import has_python_example, messages_for, sanitize_data


class RepairEdit(RootModel[RangeReplacement | RangeEditSet | LineReplacement | PatchProposal]):
    @model_validator(mode="before")
    @classmethod
    def unwrap_named_edit(cls, value):
        if isinstance(value, dict) and len(value) == 1:
            key, body = next(iter(value.items()))
            forms = {"rangereplacement": RangeReplacement, "linereplacement": LineReplacement,
                     "patchproposal": PatchProposal, "rangeeditset": RangeEditSet}
            form = forms.get(key.replace("_", "").lower())
            if form:
                return form.model_validate(body)
        return value


class Diagnosis(RootModel[Hypothesis | SourceLookup]):
    @model_validator(mode="before")
    @classmethod
    def unwrap_named_diagnosis(cls, value):
        if isinstance(value, dict) and len(value) == 1:
            key, body = next(iter(value.items()))
            form = {"hypothesis": Hypothesis, "sourcelookup": SourceLookup}.get(
                key.replace("_", "").lower()
            )
            if form:
                return form.model_validate(body)
        return value


class StopRun(Exception):
    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        super().__init__(detail or reason)


class RepairState(TypedDict, total=False):
    status: str
    stop_reason: str
    detail: str
    iterations: list[Iteration]
    baseline: dict
    reproduction: TestRun
    reproduction_tests: list[str]
    selector: list[str]
    context: LocatedContext
    hypothesis: Hypothesis | None
    proposal: PatchProposal | None
    target: TestRun | None
    suite: TestRun | None
    regressions: list[str]
    rejected: list[str]
    patch_errors: int
    size_justifications: list[str]
    approvals: list[dict]


def current_failure(state: RepairState) -> TestRun | None:
    """When focused tests pass, a full-suite regression is the next failure to fix."""
    if state.get("regressions") and state.get("suite"):
        return state["suite"]
    return state.get("target") or state.get("reproduction")


class BugFixAgent:
    """Reusable configuration; each run builds independent graph/state/counters."""

    def __init__(self, llm: LLMClient, backend: RepairBackend | None = None, *,
                 context: ContextProvider | None = None, config: BugFixConfig | None = None):
        self.llm = llm
        self.backend = backend
        self.context = context or RepositoryContext()
        self.config = config or BugFixConfig()

    def run(self, request: BugFixRequest, trace: TraceRecorder | None = None) -> BugFixReport:
        return _Run(self, request, trace or TraceRecorder(
            getattr(self.backend, "run_id", None) or uuid4().hex[:12],
        )).execute()


class _Run:
    def __init__(self, agent: BugFixAgent, request: BugFixRequest, trace: TraceRecorder):
        self.agent, self.request, self.trace = agent, request, trace
        self.config = agent.config
        self.started = time.monotonic()
        self.trace_offset = len(trace.steps)
        self.prompt_tokens = self.completion_tokens = self.estimated_tokens = 0
        self.usage_complete = True
        self.tool_calls = self.llm_calls = 0
        self.workspace = Path(request.issue.repo_path).resolve()
        self.frozen_files: set[str] = set()
        self.bounded_reproducer = False

    def remaining(self) -> float:
        return self.config.time_limit_seconds - (time.monotonic() - self.started)

    def check_budget(self):
        if self.remaining() <= 0:
            raise StopRun("time_budget", "Run time budget exhausted")
        if self.prompt_tokens + self.completion_tokens + self.estimated_tokens >= self.config.max_tokens:
            raise StopRun("token_budget", "Run token budget exhausted")

    def event(self, step: str, **data):
        # This trace is an outward-facing artifact, not raw tool/model storage.
        self.trace.add(step, **sanitize_data(data))

    def node(self, name: str, fn: Callable):
        def invoke(state: RepairState):
            started = time.monotonic()
            self.event("bugfix_step", node=name, iteration=len(state.get("iterations", [])))
            try:
                self.check_budget()
                return fn(state)
            except GraphBubbleUp:
                # A checkpointed host must handle LangGraph's own interrupt protocol.
                raise
            except ApprovalRequired as exc:
                return {
                    **state,
                    "status": "needs_user", "stop_reason": "approval_required",
                    "detail": "T03 action needs approval; no automatic approval or retry was performed",
                    "approvals": [exc.request],
                }
            except LLMTimeoutError:
                return {**state, "status": "blocked", "stop_reason": "provider_timeout",
                        "detail": "LLM provider did not return a response before the request deadline."}
            except LLMAPIError as exc:
                if exc.status_code != 429:
                    return {**state, "status": "failed", "stop_reason": "provider_error", "detail": str(exc)}
                return {**state, "status": "blocked", "stop_reason": "provider_rate_limited",
                        "detail": "LLM provider returned HTTP 429; retry when capacity is available."}
            except MissingDependency as exc:
                return {**state, "status": "blocked", "stop_reason": "missing_t03", "detail": str(exc)}
            except StopRun as exc:
                return {**state, "status": "failed", "stop_reason": exc.reason, "detail": str(exc)}
            except Exception as exc:
                detail = f"{type(exc).__name__}: {exc}"
                self.event("bugfix_error", node=name, error=detail)
                return {**state, "status": "failed", "stop_reason": "execution_error", "detail": detail}
            finally:
                self.event("bugfix_step_end", node=name,
                           duration_ms=int((time.monotonic() - started) * 1000))
        return invoke

    def tool(self, name: str, fn: Callable, *args, **kwargs):
        self.check_budget()
        self.tool_calls += 1
        started = time.monotonic()
        self.event("tool_call", tool=name)
        try:
            result = fn(*args, **kwargs)
        except BaseException:
            self.event("tool_result", tool=name, success=False,
                       duration_ms=int((time.monotonic() - started) * 1000))
            raise
        success = getattr(result, "applied", getattr(result, "success", True))
        if isinstance(result, TestRun):
            success = result.status == "completed"
        self.event("tool_result", tool=name, success=success,
                   duration_ms=int((time.monotonic() - started) * 1000))
        self.check_budget()
        return result

    def test(self, selector: list[str], *, capture_timeout: bool = False) -> TestRun:
        validate_selector(selector, self.workspace)
        timeout = self.config.test_timeout_seconds
        if selector and self.bounded_reproducer:
            # T03 kills the process group. Use the same ceiling before and after
            # a change, never a shorter timeout on the failing side alone.
            timeout = min(timeout, 8.0)
        command = TestCommand(selector=selector, timeout=min(timeout, max(0.001, self.remaining())))
        result = self.tool("run_tests", self.agent.backend.run_tests, command)
        result = TestRun.model_validate(result)
        if result.status == "timeout":
            if capture_timeout:
                return result
            raise StopRun("test_timeout", "run_tests timed out; stop instead of repeating a hanging test")
        if result.status == "error" or not result.outcomes:
            raise StopRun("test_execution_error", result.error or "No test outcomes were collected")
        return result

    def model(self, task: str, schema: type[BaseModel], state: RepairState):
        self.check_budget()
        context = state.get("context", LocatedContext())
        # The active iteration has no test result yet. Its diagnosis is already
        # sent in hypothesis, and should not displace evidence from past attempts.
        previous = state.get("iterations", [])[:-1]
        # Keep current observations before source material so retries see the latest failure.
        payload = {
            "issue": self.request.issue.model_dump(exclude={"repo_path", "request_id"}, exclude_none=True),
            "recent_iterations": [
                {
                    "number": item.number, "reasoning": item.reasoning[:1000],
                    "action": item.action, "error": item.error[:1000],
                    "target_test": self.test_observation(item.target_test),
                    "regressions": item.regressions[:20],
                }
                for item in previous[-3:]
            ],
            "hypothesis": state["hypothesis"].model_dump() if state.get("hypothesis") else None,
            "reproduction": self.test_observation(state.get("reproduction")),
            "reproduction_selectors": state.get("selector", []),
            "available_citations": [],
            "context": context.summary,
            "skill": context.skill_prompt if schema is ReproductionPlan else "",
        }
        failure = current_failure(state)
        if schema is not ReproductionPlan and failure:
            if state.get("regressions"):
                payload = {
                    "issue": payload.pop("issue"),
                    "regressions_to_fix": state["regressions"][:8],
                    "current_suite": self.test_observation(failure),
                    "original_failures_now_passing": sorted(
                        state["reproduction"].failed_ids.intersection(
                            k for k, v in failure.outcomes.items() if v == "passed"
                        )
                    )[:8],
                    **payload,
                }
            if failure.undefined_names:
                payload["undefined_names_in_pytest_output"] = failure.undefined_names
        # Only Diagnosis can request a follow-up file lookup. Patches use
        # the diagnosed paths and the actual excerpts, never a path inventory.
        if schema is Diagnosis:
            payload["known_files"] = list(context.indexed_files) or context.files[:100]
        if schema is not ReproductionPlan:
            candidates = [f"{s.file_path}:L{s.line_number} | {s.content}\n{s.relevance_note}"
                          for s in context.option_sources if s.relevance_note.startswith("Check option wiring.")]
            if candidates:
                payload = {"issue": payload.pop("issue"), "option_wiring_candidates": "\n".join(candidates)[:1600], **payload}
                task += (" Check the option_wiring_candidates against the public API and the failing "
                         "test. Account for both forwarding and behavior inside the receiving component.")
        if schema is ReproductionPlan and state.get("detail"):
            payload = {"previous_error": state["detail"], **payload}
        if context.public_tests:
            payload["failing_public_tests"] = numbered_excerpts(context.public_tests, 2800)[0]
        if state.get("proposal") and schema is not RepairEdit:
            payload["previous_patch"] = state["proposal"].diff[:2200]
        sources = context.sources
        if schema is RepairEdit and state.get("hypothesis"):
            suspects = state["hypothesis"].files
            sources = [s for s in sources if s.file_path in suspects] or sources
            # Keep the complete cited function for a localized first repair.
            # Ambiguous, multi-file and retry cases retain wider context.
            if len(suspects) == 1 and not previous and len(sources) > 1:
                site = function_site(context, suspects, state["hypothesis"].evidence)
                if site:
                    path, start, end, original = site
                    matches = [s for s in sources if s.file_path == path and s.line_number == start
                               and s.content.splitlines() == original.splitlines()]
                    if matches:
                        try:
                            self.validate_evidence(state["hypothesis"], context.model_copy(update={"sources": matches}))
                        except ValueError:
                            pass  # Other citations need surrounding code.
                        else:
                            sources = matches[:1]
        limit = 10500
        if schema is ReproductionPlan:
            # A self-contained snippet already supplies imports and calls.
            # Restore the full allowance if the draft fails validation.
            example = has_python_example(self.request.issue.description)
            limit = 1800 if example and not state.get("detail") else 4500
        source_text, visible = numbered_excerpts(sources, min(limit, self.config.max_context_chars))
        if schema is not ReproductionPlan:
            extra_sources = list(context.option_sources)
            if failure and failure.undefined_names:
                extra_sources.extend(import_evidence(context, failure.undefined_names))
            for ref in failure.source_locations if failure else ():
                path, _, line = ref.rpartition(":L")
                if not line.isdecimal() or path not in context.indexed_files or is_test_path(path):
                    continue
                lines = context.indexed_files[path].splitlines()
                if 1 <= int(line) <= len(lines):
                    extra_sources.append(ContextSource(
                        tool_name="read_file", file_path=path, line_number=int(line),
                        content=lines[int(line) - 1], relevance_note="pytest traceback",
                    ))
            if extra_sources:
                highlights, extra_visible = numbered_excerpts(extra_sources, 2400)
                payload["traceback_and_option_evidence"] = highlights
                visible = [*visible, *extra_visible]
        self.visible_context = context.model_copy(update={"sources": visible})
        if sources:
            payload["context"] = source_text
            if schema in (Diagnosis, Hypothesis):
                payload["available_citations"] = self.citations(self.visible_context)
        if self.frozen_files:
            payload["forbidden_edit_files"] = sorted(self.frozen_files)
        # Give the model one unambiguous wire format per repair. The parser still
        # accepts older clients' line-anchored and unified-diff responses.
        wire_schema = schema
        if schema is RepairEdit:
            wire_schema = RangeEditSet
            task = ("Return an edits array. Use one short range per change, even in the same file. "
                    "Specify the file path on the first edit and whenever switching files. Omitted paths continue the preceding file. "
                    "Use start_line and after. Omit end_line to replace just the one line. "
                    "Set end_line only when additional original lines must actually be removed.")
            task += (" Make the smallest edit that fixes the reproduced behavior. Preserve unrelated "
                     "branches and existing return values. To insert a statement, replace one nearby "
                     "line with itself and the new lines. Copy indentation, omit number prefixes. "
                     "Omit size_justification for small patches. Return code only in after.")
            suspects = state["hypothesis"].files
            timed_out = failure is not None and (
                failure.status == "timeout" or any(
                    "TimeoutExpired" in message or re.search(r"\b(?:timed?\s*out|timeouts?|hangs?|hung|infinite loop)\b",
                                                            message, re.I)
                    for message in failure.failures
                )
            )
            exception_files = {ref.rpartition(":L")[0] for ref in failure.source_locations} if failure else set()
            anchor_failed = any(
                "before must identify exactly one observed block" in item.error
                for item in state["iterations"][:-1]
            )
            if (not anchor_failed and len(suspects) == 1 and not state.get("regressions")
                    and not (failure and failure.undefined_names)
                    and (len(state["iterations"]) > 1 or suspects[0] in exception_files)):
                wire_schema = LineReplacement
                payload["context"] = "\n\n".join(
                    f"{s.file_path}:L{s.line_number}\n{s.content}" for s in visible
                )
                task = ("Correct the diagnosed failure using one small, contiguous replacement. "
                        "Copy the exact before lines, including indentation, from the current source. "
                        "Return their replacements in after. Check expected results in the public "
                        "tests and leave behavior outside the failing branch unchanged.")
        sites = []
        definition_site = None
        if schema is RepairEdit and not any(s.relevance_note.startswith("Check option wiring.") for s in context.option_sources):
            prior = state["iterations"][:-1]
            multi_file = len(suspects) > 1
            alternatives = set(re.findall(r"\b[A-Z][A-Z_]{2,}\b", state["hypothesis"].root_cause))
            if (multi_file or len(alternatives) >= 3) and not prior and not timed_out:
                sites = collection_sites(self.visible_context, suspects, state["hypothesis"].root_cause,
                                         state["hypothesis"].evidence)
            if sites:
                wire_schema = CollectionEdits
                payload["expression_choices"] = "\n".join(
                    f"{i}. {path}:L{line} | {fragment}    [line: {original.strip()[:160]}]"
                    for i, (path, line, _, _, original, fragment) in enumerate(sites, 1)
                )
                task = ("Choose the existing collections or class checks that are missing alternatives. "
                        "For each selected id, list only the missing members. In a collection of strings "
                        "return their text, without extra Python quote characters. For classes or token "
                        "types use the qualified names from the issue and code. Cover each affected file "
                        "when the diagnosis identifies multiple independent checks.")
        if (schema is RepairEdit and not (failure and failure.undefined_names)
                and (state.get("regressions") or any(item.error for item in previous))):
            definition_site = function_site(context, suspects, state["hypothesis"].evidence)
            if definition_site:
                wire_schema = FunctionEdit
                path, start, end, original = definition_site
                payload = {"issue": payload.pop("issue"), "function_target": {
                    "path": path, "start_line": start, "end_line": end, "original": original,
                }, **payload}
                # Keep anchored excerpts on retries so the model can check
                # the function against the earlier diagnosis and its neighbors.
                self.visible_context = self.visible_context.model_copy(update={"sources": [
                    *self.visible_context.sources,
                    ContextSource(tool_name="read_file", file_path=path, line_number=start, content=original),
                ]})
                self.event("bugfix_function_target", path=path, start_line=start, end_line=end)
                task = ("Return the complete corrected function in function_target, not a line edit. "
                        "Keep its original name, signature and unrelated behavior. Return only its def, "
                        "without a class wrapper, decorators or line-number prefixes. The host resolves "
                        "the exact function range and indentation. Do not duplicate neighboring statements.")
        if schema is ReproductionPlan:
            wire_schema = NewTestFile
        if schema is not ReproductionPlan:
            task += (" Trace the reported input from its caller to the failing statement. "
                     "For option-driven behavior, verify the mapping key, forwarded argument and "
                     "receiving implementation against all acceptance criteria.")
            if schema is RepairEdit:
                task += (" Keep replacement blocks syntactically complete. When removing a compound-statement "
                         "header, include its affected body in the replacement range or before lines and "
                         "dedent the retained statements. Do not leave an orphaned body or empty suite.")
                if timed_out:
                    task += (" The reproducer timed out. Repair termination or forward progress, not just "
                             "the set of accepted values. Check that every loop path advances or terminates "
                             "while preserving the required processing.")
            if failure and any("IndexError" in message for message in failure.failures):
                task += (" For an out-of-range access, trace the first input through the producer and "
                         "its caller. Preserve the data required by the expected result. A guard that "
                         "just skips that input may stop the exception but still return incorrect data.")
            if failure and failure.undefined_names:
                task += (" A missing name was reported at runtime, possibly inside a caught exception. "
                         "Check that the implementation imports each required dependency once in its "
                         "own module. Imports in tests do not bind names in the implementation.")
            if state.get("regressions"):
                task += (" The workspace already contains earlier changes. Fix the newly broken behavior "
                         "in current_suite and retain the corrections that now pass. The original "
                         "reproduction is historical. Trace failing assertions with the current values.")
            repeated = repeated_validation_writes(visible)
            if repeated:
                payload["duplicate_writes"] = repeated
                task += (" Check duplicate_writes in the current function. For all-or-nothing updates, "
                         "remove the earlier write inside validation and keep the later commit loop. "
                         "Address this in the same patch as any missing imports. Use an empty after "
                         "array for a single-line deletion in a range edit.")
        # Put higher-priority observations before repository excerpts in the bounded prompt.
        source_text = payload.pop("context")
        payload["context"] = source_text
        diagnosis_shape = '{"root_cause":"explanation","files":["module.py"],"evidence":["module.py:L12"]}'
        forms = {
            CollectionEdits: '{"extensions":[{"id":1,"members":["missing member"]}]}',
            Hypothesis: diagnosis_shape,
            Diagnosis: diagnosis_shape + '\nor {"inspect_files":["module.py"],"search_terms":["identifier"]}',
            NewTestFile: '{"path":"tests/test_repro.py","content":"complete Python module"}',
            LineReplacement: '{"path":"module.py","before":["    original line"],"after":["    corrected line"]}',
            RangeEditSet: '{"edits":[{"path":"module.py","start_line":12,"end_line":12,"after":["    corrected line"]}]}',
            FunctionEdit: '{"code":"def original_name(value):\\n    return value"}',
        }
        if wire_schema is CollectionEdits:
            payload = {key: payload[key] for key in (
                "issue", "recent_iterations", "reproduction", "hypothesis",
                "expression_choices", "forbidden_edit_files", "context",
            ) if key in payload}
        if schema is ReproductionPlan and state.get("detail"):
            forms[NewTestFile] = json.dumps({"path": "tests/test_repro.py", "content": [
                "from module import function", "", "def test_behavior():", "    assert function(1) == 2",
            ]})
        messages = messages_for(task, forms[wire_schema], payload, self.config.max_context_chars)
        response_schema = wire_schema.model_json_schema()
        if schema is ReproductionPlan and state.get("detail"):
            response_schema["properties"]["content"] = {
                "type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 150,
            }
        data = self.complete_json(task, messages, response_schema)
        if schema is ReproductionPlan:
            # Allow an array of source lines so providers can avoid double-escaping
            # embedded JSON, quotes and newlines. Still validate the whole module.
            if set(data) == {"NewTestFile"} and isinstance(data["NewTestFile"], dict):
                data = data["NewTestFile"]
            content = data.get("content")
            if isinstance(content, list) and all(isinstance(line, str) for line in content):
                data["content"] = "\n".join(content)
        if definition_site and "code" in data:
            return RepairEdit(root=materialize_function(FunctionEdit.model_validate(data), definition_site))
        if sites and "extensions" in data:
            edit = materialize_extensions(CollectionEdits.model_validate(data), sites)
            return RepairEdit(root=edit)
        if schema is ReproductionPlan and "diff" not in data:
            return new_test_plan(NewTestFile.model_validate(data), self.workspace)
        return schema.model_validate(data)

    def complete_json(self, task: str, messages: list[LLMMessage], response_schema: dict) -> dict:
        """All drafts and independent checks share the same run budget and trace."""
        for attempt in range(3):
            self.check_budget()
            client = self.agent.llm
            if isinstance(client, OpenAICompatibleClient):
                used = self.prompt_tokens + self.completion_tokens + self.estimated_tokens
                client = client.with_timeout(
                    self.remaining(), max_output_tokens=min(2400, self.config.max_tokens - used),
                )
            self.llm_calls += 1
            self.event("llm_request", purpose=task, attempt=attempt + 1)
            try:
                response = complete_traced(client, self.trace, messages, response_schema=response_schema)
                break
            except LLMTimeoutError:
                if attempt > 0 or self.remaining() <= 1:
                    raise
                self.event("llm_retry", reason="provider_timeout", attempt=attempt + 1)
            except LLMAPIError as exc:
                if exc.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise
                delay = max((10 if exc.status_code == 429 else 1) * 2**attempt,
                            exc.retry_after or 0)
                if delay >= self.remaining():
                    raise
                self.event("llm_retry", status_code=exc.status_code, attempt=attempt + 1,
                           wait_seconds=delay)
                time.sleep(delay)
        usage = response.usage
        incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
        outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
        if (
            isinstance(incoming, int) and not isinstance(incoming, bool) and incoming >= 0
            and isinstance(outgoing, int) and not isinstance(outgoing, bool) and outgoing >= 0
        ):
            self.prompt_tokens += incoming
            self.completion_tokens += outgoing
        else:
            self.usage_complete = False
            # Explicit estimate for a bounded fake/provider lacking usage; never call it billed usage.
            self.estimated_tokens += math.ceil(
                (sum(len(m.content) for m in messages) + len(response.text)) / 4
            )
        self.event("llm_response", purpose=task, usage_complete=self.usage_complete,
                   prompt_tokens=self.prompt_tokens, completion_tokens=self.completion_tokens,
                   estimated_tokens=self.estimated_tokens)
        self.check_budget()  # Never apply a response obtained after exhausting the budget.
        return parse_json_object(response.text)

    def check_expectations(self, plan: ReproductionPlan, repeated: list[dict]) -> None:
        """Check multi-case or parameterized drafts before any test is written."""
        if (not repeated and "parametrize" not in plan.diff
                and len(re.findall(r"(?m)^\+\s*assert\b", plan.diff)) < 2):
            return
        task = (
            "Audit test expectations against the reported behavior. Reject a concrete contradiction "
            "or an assertion invented without support. "
            "Do not infer correct behavior from the buggy code. If consistent, explain briefly. "
            "Otherwise name the incorrect assertion and required outcome, in one sentence."
        )
        if repeated:
            task += (" For a requirement to return defaults on invalid input, require a mixed case "
                     "in insertion order: FIRST a valid change and SECOND an invalid item. Reject "
                     "invalid-first cases alone because they cannot exercise rollback. Expect full fallback including "
                     "the first item. Do not assume partial acceptance unless explicitly requested.")
        payload = {
            "issue": self.request.issue.model_dump(exclude={"repo_path", "request_id"}, exclude_none=True),
            "test_diff": plan.diff,
        }
        messages = messages_for(task, '{"consistent":true,"reason":"one sentence"}',
                                payload, self.config.max_context_chars)
        check = TestExpectations.model_validate(self.complete_json(
            task, messages, TestExpectations.model_json_schema(),
        ))
        self.event("bugfix_expectations", consistent=check.consistent)
        if not check.consistent:
            raise ValueError("Test contradicts issue: " + check.reason)

    @staticmethod
    def test_observation(result: TestRun | None) -> dict | None:
        if result is None:
            return None
        return {
            "status": result.status,
            "counts": dict(Counter(result.outcomes.values())),
            "failed_ids": sorted(result.failed_ids)[:20],
            "traceback_locations": result.source_locations,
            "failures": [failure[-700:] for failure in result.failures[:3]],
            "error": result.error[:1000],
        }

    @staticmethod
    def citations(context: LocatedContext) -> list[str]:
        return sorted({
            f"{s.file_path}:L{s.line_number}" for s in context.sources
            if s.file_path and s.line_number
        })

    @staticmethod
    def validate_evidence(hypothesis: Hypothesis, context: LocatedContext) -> None:
        for reference in hypothesis.evidence:
            match = re.fullmatch(
                r"(.+?):L?(\d+)(?:-L?(\d+))?(?::[ \t]+[^\r\n]+)?",
                reference.strip("` "),
            )
            if match is None:
                raise ValueError(f"Invalid source citation: {reference}")
            path, start, end = match[1], int(match[2]), int(match[3] or match[2])
            if not any(
                source.file_path == path and source.line_number is not None
                and source.line_number <= start <= end
                < source.line_number + len(source.content.splitlines())
                for source in context.sources
            ):
                raise ValueError(f"Hypothesis evidence must use observed file:line citations: {reference}")

    def load_file_restrictions(self):
        # Issue declarations can only further restrict writes. Do not consult grader metadata.
        issue = self.request.issue
        for field in (issue.title, issue.description, issue.clarified_text or ""):
            for marker in re.finditer(r"\bforbidden_edit_files\s*:\s*", field, re.IGNORECASE):
                try:
                    paths, _ = json.JSONDecoder().raw_decode(field[marker.end():])
                    if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
                        raise ValueError("expected an array of paths")
                    for path in paths:
                        safe_path(self.workspace, path)
                        self.frozen_files.add(path.casefold())
                except (ValueError, RecursionError) as exc:
                    raise StopRun("invalid_file_restriction", "Invalid forbidden_edit_files declaration") from exc

    def check_frozen(self, paths: list[str], diagnosis: str = ""):
        frozen = [path for path in paths if path.casefold() in self.frozen_files]
        if frozen:
            detail = f"File freeze prevents edits to {', '.join(frozen)}."
            if diagnosis:
                detail += f" After the freeze is lifted, address this diagnosed cause: {diagnosis}"
            raise StopRun("file_frozen", detail)

    def reproduce(self, state: RepairState):
        if self.agent.backend is None:
            raise MissingDependency("T03 RepairBackend is not configured; no write/test tools were executed")
        if Path(self.agent.backend.workspace_root).resolve() != self.workspace:
            raise StopRun("workspace_mismatch", "Backend workspace must match the host-selected issue workspace")
        if not self.workspace.is_dir():
            raise StopRun("invalid_workspace")
        self.load_file_restrictions()
        initial_diff = self.tool("git_diff", self.agent.backend.get_diff, timeout=self.remaining())
        if initial_diff.strip():
            raise StopRun("dirty_workspace", "Start from a clean isolated workspace, not existing user changes")
        try:
            suite = self.test([])
        except StopRun as exc:
            if exc.reason == "test_execution_error" and "exit code 5" in str(exc):
                # Repo has no existing pytest tests yet; let BugFixAgent draft a reproduction test.
                suite = TestRun(status="completed", outcomes={})
            else:
                raise
        baseline = self.request.baseline or suite.outcomes
        target = self.test(self.request.selector) if self.request.selector else suite
        state.update(baseline=baseline, reproduction=target, selector=self.request.selector)
        if target.failed_ids:
            return state
        state["context"] = self.agent.context.locate(self.request, self.trace)
        task = ("Return the path and complete source of ONE new pytest module for the issue, "
                "with one focused assertion using the issue's explicit input and expected result. "
                "Avoid assumptions outside the report. Keep existing tests and source intact.")
        repeated = repeated_validation_writes(state["context"].sources)
        if repeated:
            task += (" The implementation repeats a write during validation and after it. "
                     "If invalid input requires fallback to defaults, include a second test: "
                     "build the input IN ORDER with a changed VALID first entry, THEN an INVALID "
                     "second entry in the SAME input. An invalid first entry cannot detect partial writes. "
                     "Assert the ENTIRE result equals the defaults, including the earlier item. "
                     "Use tmp_path for files, minimal fixtures and no explanatory comments. "
                     "Aim for 10-25 lines total.")
        issue_text = self.request.issue.title + " " + self.request.issue.description
        self.bounded_reproducer = bool(re.search(
            r"\b(hangs?|timeouts?|infinite loop|treo|vòng lặp vô hạn)\b", issue_text, re.I,
        ))
        if self.bounded_reproducer:
            task += (" The host already runs pytest in an isolated process with a deadline. "
                     "Call the reported function directly in a single pytest test. Do not create a "
                     "subprocess, shell, timer, thread or nested Python script. Use the exact input "
                     "and assert only the required return properties, such as a non-empty result. "
                     "Do not compare illustrative whitespace or measure elapsed time.")
        for attempt in range(self.config.max_patch_retries + 1):
            try:
                plan = self.model(task, ReproductionPlan, state)
                # Check a new module in memory before making the first workspace change.
                summary = inspect_diff(plan.diff, self.workspace, reproduction=True)
                self.check_frozen(summary.files)
                validate_python_edits(plan.diff, state["context"], reproduction=True)
                if any(selector.split("::", 1)[0] not in summary.files for selector in plan.selector):
                    raise ValueError("Reproduction selectors must name the newly added tests")
                if self.bounded_reproducer and re.search(r"(?m)^\+.*\bsubprocess\b", plan.diff):
                    raise ValueError("Call the function directly. The host enforces the timeout.")
                self.check_expectations(plan, repeated)
                break
            except ValueError as exc:
                error = str(exc)[:240]
                if attempt == self.config.max_patch_retries:
                    raise StopRun("invalid_reproduction",
                                  f"Không tạo được test tái hiện sau {attempt + 1} lần. {error}") from exc
                self.event("bugfix_reproduction_retry", attempt=attempt + 1, error=error)
                state["detail"] = error
                if attempt == 0:
                    task += " Correct the draft. Return content as an array of individual Python lines with indentation."
        self.check_size(summary, plan.size_justification)
        result = PatchResult.model_validate(self.tool(
            "apply_patch", self.agent.backend.apply_patch,
            PatchCommand(diff=plan.diff, timeout=self.remaining()),
        ))
        if not result.applied:
            raise StopRun("reproduction_patch_failed", result.error)
        state.update(
            detail="", reproduction_tests=summary.files, selector=plan.selector,
            size_justifications=[plan.size_justification] if plan.size_justification else [],
        )
        target = self.test(plan.selector, capture_timeout=True)
        state["reproduction"] = target
        if target.status == "timeout":
            self.event("bugfix_reproduction_timeout", selector=plan.selector)
            return state
        if not target.failed_ids:
            raise StopRun("not_reproduced", "New reproduction tests did not expose the reported failure")
        if all("::" not in node and target.outcomes[node] == "error" for node in target.failed_ids):
            detail = next(iter(target.failure_details.values()), "pytest collection error")
            raise StopRun("invalid_reproduction", f"pytest không thu thập được test mới. {detail[:240]}")
        return state

    def locate(self, state: RepairState):
        provider = self.agent.context
        if isinstance(provider, RepositoryContext):
            observed = current_failure(state)
            # Include regressions outside the original selector, and the original
            # failure for verification even after the first targeted pass.
            failed = dict.fromkeys([*state.get("regressions", []), *sorted(observed.failed_ids),
                                    *sorted(state["reproduction"].failed_ids)])
            context = provider.locate(
                self.request, self.trace,
                failed_tests=list(failed),
                frames=observed.source_locations,
            )
        else:
            context = provider.locate(self.request, self.trace)
        self.check_budget()
        return {"context": context}

    def hypothesize(self, state: RepairState):
        number = len(state["iterations"]) + 1
        if number > self.config.max_iterations:
            raise StopRun("iteration_limit")
        iteration = Iteration(number=number, observation=(
            "Reproduction test timed out: " + ", ".join(state["selector"])
            if state["reproduction"].status == "timeout" else
            "Reproduced failing tests: " + ", ".join(sorted(state["reproduction"].failed_ids))
        ))
        state["iterations"] = [*state["iterations"], iteration]
        try:
            ctx = state["context"]
            task = ("Identify the implementation causing the failure and the specific correction. "
                    "Cite only source shown in context, using exact entries from available_citations. ")
            if current_failure(state).undefined_names:
                task += ("Use at most two sentences. Do not cite test output or metadata as files. ")
            if ctx.indexed_files:
                task += ("When a helper or implementation is missing, request inspect_files and search_terms "
                         "from known_files first. ")
            task += "A failing test name alone is not source evidence."
            if ctx.indexed_files:
                diagnosis = self.model(task, Diagnosis, state).root
                if isinstance(diagnosis, SourceLookup):
                    excerpts = lookup_sources(ctx, diagnosis)
                    state["context"] = ctx.model_copy(update={"sources": excerpts + ctx.sources})
                    self.event("bugfix_source_lookup", files=diagnosis.inspect_files,
                               citations=[s.relevance_note for s in excerpts])
                    hypothesis = self.model("Diagnose the cause using the displayed evidence. "
                                            "Copy an exact available citation.", Hypothesis, state)
                else:
                    hypothesis = diagnosis
            else:
                hypothesis = self.model(task, Hypothesis, state)
            for file in hypothesis.files:
                if file not in state["context"].files or not safe_path(self.workspace, file).is_file():
                    raise ValueError("Hypothesis refers to a file not present in repository evidence")
            repro_files = set(state.get("reproduction_tests", []))
            remaining_evidence: list[str] = []
            for reference in hypothesis.evidence:
                match = re.fullmatch(
                    r"(.+?):L?(\d+)(?:-L?(\d+))?(?::[ \t]+[^\r\n]+)?",
                    reference.strip("` "),
                )
                if match and match[1] in repro_files:
                    repro_file = safe_path(self.workspace, match[1])
                    if repro_file.is_file():
                        line_count = len(repro_file.read_text(encoding="utf-8", errors="replace").splitlines())
                        start_ln, end_ln = int(match[2]), int(match[3] or match[2])
                        if 1 <= start_ln <= end_ln <= line_count:
                            continue
                remaining_evidence.append(reference)
            if remaining_evidence:
                self.validate_evidence(
                    hypothesis.model_copy(update={"evidence": remaining_evidence}),
                    self.visible_context,
                )
            iteration.hypothesis = hypothesis
            iteration.reasoning = hypothesis.root_cause
            self.event("bugfix_hypothesis", iteration=number,
                       root_cause=hypothesis.root_cause, evidence=hypothesis.evidence)
            return {**state, "hypothesis": hypothesis, "proposal": None}
        except (ValueError, TypeError) as exc:
            iteration.error = str(exc)
            return {**state, "hypothesis": None, "proposal": None}

    @staticmethod
    def check_size(summary, justification: str):
        if (len(summary.files) > 3 or summary.lines > 100) and not justification.strip():
            raise ValueError("Diff >3 files or >100 lines requires size_justification")

    def deferred_write_edit(self, hypothesis: Hypothesis, observation: TestRun) -> RangeEditSet | None:
        """Materialize a confirmed choice only at one unambiguous, observed write."""
        if len(hypothesis.files) != 1:
            return None
        path = hypothesis.files[0]
        sources = [s for s in self.visible_context.sources if s.file_path == path]
        matches = repeated_validation_writes(sources)
        if len(matches) != 1 or path in self.visible_context.truncated_files:
            return None
        edits = [matches[0]["remove_if_atomic"]]
        if observation.undefined_names:
            if len(observation.undefined_names) != 1:
                return None
            name = observation.undefined_names[0]
            if not re.search(r"\b" + re.escape(name) + r"\b", hypothesis.root_cause):
                return None
            anchor = import_example(sources, path, name)
            if not anchor:
                return None
            edits.insert(0, anchor)
        candidate = RangeEditSet.model_validate({"edits": edits})
        # The host supplies exact ranges. Require a separate model decision
        # instead of inferring permission to remove a write from free text.
        task = ("Check the proposed edit against the defect and observed implementation. "
                "Choose true if validation must finish before committing updates, the same write "
                "is already performed after the validation loop, and any import is required. "
                "Choose false for intentional partial updates or unrelated code.")
        payload = {
            "issue": self.request.issue.model_dump(exclude={"repo_path", "request_id"}, exclude_none=True),
            "diagnosis": hypothesis.root_cause,
            "candidate": candidate.model_dump(exclude_defaults=True),
            "context": numbered_excerpts(sources, 6000)[0],
        }
        messages = messages_for(task, '{"use_candidate":true}', payload, self.config.max_context_chars)
        decision = CandidateDecision.model_validate(self.complete_json(
            task, messages, CandidateDecision.model_json_schema(),
        ))
        return candidate if decision.use_candidate else None

    def patch(self, state: RepairState):
        if state.get("hypothesis") is None:
            return {}
        iteration = state["iterations"][-1]
        proposal = None
        try:
            hypothesis = state["hypothesis"]
            if all(p.casefold() in self.frozen_files for p in hypothesis.files):
                self.check_frozen(hypothesis.files, hypothesis.root_cause)
            observation = current_failure(state)
            edit = (missing_group(self.visible_context, observation, hypothesis.files)
                    if iteration.number == 1 else None)
            if edit is not None:
                self.event("bugfix_candidate", kind="initialize_group", file=edit.path, line=edit.start_line)
            elif iteration.number == 1:
                edit = self.deferred_write_edit(hypothesis, observation)
                if edit is not None:
                    self.event("bugfix_candidate", kind="defer_duplicate_write", file=hypothesis.files[0],
                               edits=len(edit.edits))
            if edit is None:
                edit = self.model("Fix the diagnosed root cause.", RepairEdit, state).root
            if isinstance(edit, (RangeReplacement, LineReplacement)):
                safe_path(self.workspace, edit.path)
                proposal = PatchProposal(diff=replacement_diff(edit, self.visible_context.sources),
                                         size_justification=edit.size_justification)
            elif isinstance(edit, RangeEditSet):
                proposal = PatchProposal(diff=multi_replacement_diff(edit, self.visible_context.sources),
                                         size_justification=edit.size_justification)
            else:
                proposal = edit
            summary = inspect_diff(proposal.diff, self.workspace)
            self.check_frozen(summary.files, hypothesis.root_cause)
            proposal = proposal.model_copy(update={"diff": validated_repair_diff(proposal.diff, state["context"])})
            self.check_size(summary, proposal.size_justification)
            iteration.action = "apply_patch: " + ", ".join(summary.files)
            result = PatchResult.model_validate(self.tool(
                "apply_patch", self.agent.backend.apply_patch,
                PatchCommand(diff=proposal.diff, timeout=self.remaining()),
            ))
            if not result.applied:
                raise ValueError(result.error or "Patch was not applied")
            return {
                "proposal": proposal, "patch_errors": 0, "target": None, "suite": None,
                "size_justifications": [
                    *state["size_justifications"],
                    *([proposal.size_justification] if proposal.size_justification else []),
                ],
            }
        except (ValueError, TypeError) as exc:
            iteration.error = str(exc)
            if proposal is not None:
                iteration.error += "\nRejected diff excerpt:\n" + proposal.diff[:700]
            count = state["patch_errors"] + 1
            if count > self.config.max_patch_retries:
                raise StopRun("patch_retry_limit", str(exc)) from exc
            return {"proposal": None, "patch_errors": count}

    def test_patch(self, state: RepairState):
        if state.get("proposal") is None:
            return {}
        iteration = state["iterations"][-1]
        # Pytest without a selector runs the whole suite. Prefer the observed
        # failing modules for the first pass, then independently run all tests.
        selector = state["selector"] or focused_test_files(
            state["reproduction"].failed_ids, state["context"],
        )
        target = self.test(selector)
        iteration.target_test = target
        try:
            suite = self.test([])
        except StopRun as exc:
            if exc.reason == "test_execution_error" and "exit code 5" in str(exc):
                # Repo has no existing pytest tests yet; let BugFixAgent draft a reproduction test.
                suite = TestRun(status="completed", outcomes={})
            else:
                raise
        regressions = regression_ids(state["baseline"], suite)
        iteration.test_result = suite
        iteration.regressions = regressions
        self.event("bugfix_test", iteration=iteration.number, target_passed=target.passed,
                   regressions=regressions, failures=suite.failures)
        return {"target": target, "suite": suite, "regressions": regressions}

    def decide(self, state: RepairState):
        current = state["iterations"][-1]
        target, suite = state.get("target"), state.get("suite")
        if (
            state.get("proposal") is not None and target is not None
            and suite is not None and not state["regressions"]
            and verified_reproduction(state["reproduction"], target, suite, state["reproduction_tests"])
        ):
            return {"status": "success", "stop_reason": "verified"}
        rejected = list(state["rejected"])
        if current.hypothesis is not None:
            rejected.append(
                f"Round {current.number}: {current.hypothesis.root_cause}; "
                f"not verified: {current.error or 'target/full-suite checks failed'}"
            )
        self.event("bugfix_decision", iteration=current.number, success=False,
                   error=current.error, regressions=current.regressions)
        if len(state["iterations"]) >= self.config.max_iterations:
            details = [f"Đã thử {current.number} vòng sửa trong sandbox."]
            if current.error:
                details.append("Vòng cuối gặp lỗi " + current.error.splitlines()[0][:200] + ".")
            failed = state["regressions"]
            if failed:
                details.append("Test mới lỗi hoặc mất kết quả đạt: " + ", ".join(failed[:4])[:500])
            elif target and target.failed_ids:
                details.append("Test vẫn lỗi: " + ", ".join(sorted(target.failed_ids)[:4])[:500])
            elif not current.error:
                details.append("Chưa xác minh được các test tái hiện trong cả hai lần kiểm thử.")
            return {"status": "failed", "stop_reason": "iteration_limit", "rejected": rejected,
                    "detail": " ".join(details)}
        return {"rejected": rejected}

    def execute(self) -> BugFixReport:
        graph = StateGraph(RepairState)
        for name, fn in (
            ("reproduce", self.reproduce), ("locate", self.locate),
            ("hypothesize", self.hypothesize), ("patch", self.patch),
            ("test", self.test_patch), ("decide", self.decide),
        ):
            graph.add_node(name, self.node(name, fn))
        graph.add_edge(START, "reproduce")
        for source, destination in (
            ("reproduce", "locate"), ("locate", "hypothesize"), ("hypothesize", "patch"),
            ("patch", "test"), ("test", "decide"), ("decide", "locate"),
        ):
            graph.add_conditional_edges(
                source, lambda state, dest=destination: END if state.get("status") else dest,
                {END: END, destination: destination},
            )
        initial = RepairState(
            status="", stop_reason="", detail="", iterations=[], rejected=[], patch_errors=0,
            size_justifications=[], regressions=[], approvals=[], reproduction_tests=[],
        )
        self.event("bugfix_start", max_iterations=self.config.max_iterations)
        final = graph.compile().invoke(initial, {"recursion_limit": 6 * self.config.max_iterations + 10})
        return self.report(final)

    def report(self, state: RepairState) -> BugFixReport:
        diff, summary, available = "", None, False
        # Read-only final evidence may be collected after a budget stop. Never run another
        # model, test or patch while finalizing; the adapter must bound get_diff itself.
        if self.agent.backend is not None and state.get("stop_reason") not in {
            "workspace_mismatch", "dirty_workspace", "invalid_workspace",
        }:
            try:
                diff_started = time.monotonic()
                self.event("tool_call", tool="git_diff", phase="finalize")
                diff = self.agent.backend.get_diff(timeout=5)
                if not isinstance(diff, str):
                    raise ValueError("get_diff must return text")
                summary = inspect_diff(diff, self.workspace, validate_edits=False) if diff else None
                available = True
            except Exception:
                diff, summary, available = "", None, False
                if state["status"] == "success":
                    state.update(status="failed", stop_reason="diff_unavailable")
            finally:
                self.event("tool_result", tool="git_diff", phase="finalize", success=available,
                           duration_ms=int((time.monotonic() - diff_started) * 1000))
        if summary and state["status"] == "success" and self.frozen_files.intersection(
            p.casefold() for p in summary.files
        ):
            state.update(status="failed", stop_reason="file_frozen", detail="Final diff includes a frozen file")
        if state["status"] == "success" and not diff.strip():
            state.update(status="failed", stop_reason="empty_diff")
        if state["status"] == "success" and not set(state["reproduction_tests"]) <= set(summary.files):
            state.update(status="failed", stop_reason="incomplete_diff")
        if state["status"] == "success" and not any(not is_test_path(path) for path in summary.files):
            state.update(status="failed", stop_reason="missing_source_change")
        justification = "\n".join(filter(None, state["size_justifications"]))
        if summary and (len(summary.files) > 3 or summary.lines > 100) and not justification:
            state.update(status="failed", stop_reason="unjustified_large_diff")
            justification = (
                "Combined changes exceeded the size limit without a model justification; "
                "the run is failed and requires human review before use."
            )
        cost = None
        if (
            self.usage_complete and self.config.input_usd_per_million is not None
            and self.config.output_usd_per_million is not None
        ):
            cost = (
                self.prompt_tokens * self.config.input_usd_per_million
                + self.completion_tokens * self.config.output_usd_per_million
            ) / 1_000_000
        duration_ms = int((time.monotonic() - self.started) * 1000)
        self.tool_calls = sum(
            step.get("step") == "tool_call" for step in self.trace.steps[self.trace_offset:]
        )
        next_steps = [] if state["status"] == "success" else [
            state.get("detail") or state["stop_reason"],
            ("Provide the verified T03 adapter and rerun in a fresh workspace."
             if state["stop_reason"] == "missing_t03"
             else "Xem các bước Bugfix Iteration trong Session Log. Mã nguồn gốc chưa thay đổi."),
        ]
        if state["status"] == "failed":
            for item in state["iterations"]:
                prefix = f"Round {item.number}:"
                if item.hypothesis and not any(r.startswith(prefix) for r in state["rejected"]):
                    state["rejected"].append(
                        f"{prefix} {item.hypothesis.root_cause}; not verified: "
                        f"{item.error or state['stop_reason']}"
                    )
        for iteration in state["iterations"]:
            self.event("bugfix_iteration", **iteration.model_dump(mode="json"))
        self.event("bugfix_finish", status=state["status"], stop_reason=state["stop_reason"],
                   iterations=len(state["iterations"]), duration_ms=duration_ms,
                   prompt_tokens=self.prompt_tokens, completion_tokens=self.completion_tokens,
                   estimated_tokens=self.estimated_tokens, cost_usd=cost)
        report = BugFixReport(
            status=state["status"], run_id=self.trace.run_id, stop_reason=state["stop_reason"],
            root_cause=(state["hypothesis"].root_cause if state.get("hypothesis") else ""),
            diff=diff, diff_available=available,
            files_changed=summary.files if summary else [], lines_changed=summary.lines if summary else 0,
            iterations=state["iterations"], rejected_hypotheses=state["rejected"],
            next_steps=next_steps, size_justification=justification,
            baseline=state.get("baseline", {}), reproduction=state.get("reproduction"),
            reproduction_tests=state["reproduction_tests"],
            target_test=state.get("target"), full_suite=state.get("suite"),
            regressions=state["regressions"], prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens, estimated_tokens=self.estimated_tokens,
            usage_complete=self.usage_complete, cost_usd=cost, duration_ms=duration_ms,
            tool_calls=self.tool_calls, llm_calls=self.llm_calls,
            approval_requests=state["approvals"], trace=self.trace.steps,
        )
        return BugFixReport.model_validate(sanitize_data(report))
