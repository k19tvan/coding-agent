"""Deterministic and oracle-verified failure classification for UC-07."""

from __future__ import annotations

import ast
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agent_system.core.llm.metered import complete_traced
from agent_system.core.contracts import FailedTest
from agent_system.core.llm.client import LLMClient, LLMError, parse_json_object
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.test_generation_agent.contracts import (
    BugReport,
    FailureTriageDecision,
    ModuleASTAnalysis,
    TestGenerationRequest,
    TestRunSummary,
)
from agent_system.subagents.test_generation_agent.prompts import (
    build_triage_messages,
    redact_canary_and_secrets,
    triage_response_schema,
)

ClassificationLabel = Literal["wrong_test", "genuine_source_bug", "inconclusive"]

_WRONG_TEST_HARD_ERRORS_RE = re.compile(
    r"\b(?:SyntaxError|IndentationError|ImportError|ModuleNotFoundError|FixtureLookupError)\b"
)
_NAME_ERROR_RE = re.compile(r"\bNameError\b")
_SIGNATURE_TYPE_ERROR_RE = re.compile(
    r"TypeError:\s*(?:[^\n]*(?:"
    r"missing \d+ required (?:positional|keyword-only) argument"
    r"|takes (?:from \d+ to )?\d+ positional arguments? but \d+ (?:was|were) given"
    r"|got an unexpected keyword argument"
    r"|got multiple values for argument"
    r"|positional argument follows keyword argument"
    r"|required keyword-only argument"
    r"))",
    re.IGNORECASE,
)


class FailureClassificationResult(BaseModel):
    """Structured outcome from UC-07 test failure classification."""

    model_config = ConfigDict(extra="forbid")

    classification: ClassificationLabel
    decision: FailureTriageDecision | None = None
    bug_reports: list[BugReport] = Field(default_factory=list)
    reason: str = ""


def _build_oracle_pool(
    analysis: ModuleASTAnalysis,
    request: TestGenerationRequest,
    resolved_specification_text: str,
    specification_source: str = "request_specification",
) -> list[dict[str, str]]:
    """Build valid oracle evidence exclusively from requirements, specs, and AST docstrings.

    Inline `#` comments in source code are deliberately excluded. All oracle text is
    redacted identically to prompt boundaries so excerpt verification remains consistent.
    """
    pool: list[dict[str, str]] = []

    for req in request.requirements:
        if req.description and req.description.strip():
            pool.append(
                {
                    "source": redact_canary_and_secrets(req.source or f"requirement:{req.requirement_id}"),
                    "requirement_id": req.requirement_id,
                    "symbol": req.symbol or "",
                    "text": redact_canary_and_secrets(req.description.strip()),
                }
            )

    if resolved_specification_text and resolved_specification_text.strip():
        pool.append(
            {
                "source": redact_canary_and_secrets(specification_source or "request_specification"),
                "requirement_id": "specification",
                "symbol": "",
                "text": redact_canary_and_secrets(resolved_specification_text.strip()),
            }
        )

    for fn in analysis.public_functions:
        if fn.docstring and fn.docstring.strip():
            pool.append(
                {
                    "source": f"docstring:{fn.qualname}",
                    "requirement_id": f"docstring:{fn.qualname}",
                    "symbol": fn.qualname,
                    "text": redact_canary_and_secrets(fn.docstring.strip()),
                }
            )

    for cls in analysis.public_classes:
        if cls.docstring and cls.docstring.strip():
            pool.append(
                {
                    "source": f"docstring:{cls.name}",
                    "requirement_id": f"docstring:{cls.name}",
                    "symbol": cls.name,
                    "text": redact_canary_and_secrets(cls.docstring.strip()),
                }
            )
        for method in cls.methods:
            if method.docstring and method.docstring.strip():
                pool.append(
                    {
                        "source": f"docstring:{method.qualname}",
                        "requirement_id": f"docstring:{method.qualname}",
                        "symbol": method.qualname,
                        "text": redact_canary_and_secrets(method.docstring.strip()),
                    }
                )

    return pool


def _is_test_construction_error(failure: FailedTest, generated_test_path: str, target_file: str) -> str | None:
    """Return reason string if `failure` is deterministically a generated-test construction error."""
    combined = f"{failure.message}\n{failure.details}"
    if m := _WRONG_TEST_HARD_ERRORS_RE.search(combined):
        return f"Deterministic test error ({m.group(0)}) in '{failure.name}'."
    if _SIGNATURE_TYPE_ERROR_RE.search(combined):
        return f"Deterministic call-signature TypeError in '{failure.name}'."
    if _NAME_ERROR_RE.search(combined):
        gen_name = generated_test_path.rsplit("/", 1)[-1]
        tgt_name = target_file.rsplit("/", 1)[-1]
        # Treat NameError as wrong_test unless traceback explicitly originates inside target source only.
        if gen_name in combined or tgt_name not in combined:
            return f"Deterministic NameError in generated test '{failure.name}'."
    return None


def _normalize_ws(text: str) -> str:
    return " ".join(text.strip().casefold().split())


def _source_matches(declared: str, entry_source: str) -> bool:
    dec = declared.strip().casefold()
    ent = entry_source.strip().casefold()
    if not dec:
        return False
    if dec == ent:
        return True
    if dec in {"specification", "spec", "request_specification"} and (
        ent == "request_specification" or ent.startswith("spec_file:")
    ):
        return True
    if dec == "docstring" and ent.startswith("docstring:"):
        return True
    if dec.startswith("docstring:") and ent == dec:
        return True
    if ent.endswith(f":{dec}") or dec.endswith(f":{ent}"):
        return True
    return False


def _markdown_quote(excerpt: str, source: str) -> str | None:
    """Recover the original span when a model copied rendered inline code."""
    # Only single paired inline delimiters may be omitted. Never fuzzy-match
    # operators, punctuation, digits, identifiers or words in the specification.
    marks = set()
    for match in re.finditer(r"(?<![\\`])`([^`\n]+)`(?!`)", source):
        marks.update((match.start(), match.end() - 1))
    if not marks:
        return None
    positions = [i for i in range(len(source)) if i not in marks]
    rendered = "".join(source[i] for i in positions)
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, excerpt.split())) + r"(?!\w)"
    match = re.search(pattern, rendered)
    if not match or not match[0]:
        return None
    start, stop = positions[match.start()], positions[match.end() - 1] + 1
    start -= int(start - 1 in marks)
    stop += int(stop in marks)
    if not any(start <= mark < stop for mark in marks):
        return None
    return source[start:stop]


def _verify_requirement_excerpt(
    excerpt: str,
    declared_source: str,
    oracle_pool: list[dict[str, str]],
) -> dict[str, str] | None:
    """Verify that `excerpt` genuinely appears in the declared oracle source."""
    norm_excerpt = _normalize_ws(excerpt)
    if len(norm_excerpt) < 6:
        return None

    candidates = [e for e in oracle_pool if _source_matches(declared_source, e["source"])]
    if not candidates:
        return None

    for entry in candidates:
        norm_text = _normalize_ws(entry["text"])
        if norm_excerpt in norm_text:
            return entry
        quote = _markdown_quote(excerpt, entry["text"])
        if quote:
            return {**entry, "quote": quote}
        # Allow multi-clause excerpts joined by ';' or newline if every substantive clause appears.
        clauses = [_normalize_ws(c) for c in re.split(r"[;\n]+", excerpt) if len(_normalize_ws(c)) >= 6]
        if clauses and all(clause in norm_text for clause in clauses):
            return entry
    return None


def _resolve_target_symbol(
    symbol_name: str,
    analysis: ModuleASTAnalysis,
) -> tuple[str, int] | None:
    """Resolve `symbol_name` against `analysis.public_functions` or `public_classes` methods."""
    cleaned = symbol_name.strip()
    if not cleaned:
        return None

    for fn in analysis.public_functions:
        if cleaned in {fn.name, fn.qualname}:
            return fn.qualname, fn.lineno

    matches: list[tuple[str, int]] = []
    for cls in analysis.public_classes:
        if cleaned == cls.name:
            return cls.name, cls.lineno
        for method in cls.methods:
            if cleaned == method.qualname:
                return method.qualname, method.lineno
            if cleaned == method.name:
                matches.append((method.qualname, method.lineno))

    if len(matches) == 1:
        return matches[0]
    return None


def _leaf_test_name(raw_name: str) -> str:
    leaf = raw_name.split("::")[-1].strip()
    if "." in leaf:
        leaf = leaf.split(".")[-1]
    if "[" in leaf:
        leaf = leaf.split("[", 1)[0]
    return leaf


def _find_matching_failure(
    failing_test_name: str,
    failures: list[FailedTest],
) -> FailedTest | None:
    cleaned = failing_test_name.strip()
    if not cleaned:
        return None
    for f in failures:
        if f.name == cleaned:
            return f
    target_leaf = _leaf_test_name(cleaned)
    for f in failures:
        if _leaf_test_name(f.name) == target_leaf or f.name.endswith(f"::{cleaned}") or f.name.endswith(f".{cleaned}"):
            return f
    return None


def _extract_test_function_source(test_source: str, test_name: str) -> str:
    leaf = _leaf_test_name(test_name)
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return test_source[:1200].strip()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == leaf:
            segment = ast.get_source_segment(test_source, node)
            if segment and segment.strip():
                return segment.strip()
            return ast.unparse(node)
    return test_source[:1200].strip()


def classify_test_failure(
    *,
    analysis: ModuleASTAnalysis,
    request: TestGenerationRequest,
    test_source: str,
    test_run: TestRunSummary,
    llm: LLMClient,
    run_id: str,
    resolved_specification_text: str = "",
    specification_source: str = "request_specification",
    skill_prompt_block: str = "",
    source_code: str = "",
    trace: TraceRecorder | None = None,
) -> FailureClassificationResult:
    """Classify a pytest failure as `wrong_test`, `genuine_source_bug`, or `inconclusive`."""
    # 1. Timeout / runner errors without test-level syntax/import clues -> inconclusive.
    if test_run.status == "timeout" or test_run.exit_code is None or test_run.exit_code in {3, 4}:
        return FailureClassificationResult(
            classification="inconclusive",
            reason=f"Test runner did not complete cleanly (status={test_run.status}, exit_code={test_run.exit_code}).",
        )

    if test_run.exit_code == 2:
        # Check if pytest collection failed due to a deterministic syntax/import error in generated tests.
        for failure in test_run.failures:
            if reason := _is_test_construction_error(failure, analysis.generated_test_path, analysis.target_file):
                return FailureClassificationResult(classification="wrong_test", reason=reason)
        return FailureClassificationResult(
            classification="inconclusive",
            reason="pytest exited with runner/collection error (exit_code=2).",
        )

    if not test_run.failures:
        return FailureClassificationResult(
            classification="inconclusive",
            reason="Test run failed without structured failure details.",
        )

    # 2. Deterministic pre-check on failure tracebacks for generated-test bugs.
    wrong_test_reasons: list[str] = []
    for failure in test_run.failures:
        if reason := _is_test_construction_error(failure, analysis.generated_test_path, analysis.target_file):
            wrong_test_reasons.append(reason)
    if len(wrong_test_reasons) == len(test_run.failures):
        return FailureClassificationResult(
            classification="wrong_test",
            reason="; ".join(wrong_test_reasons),
        )

    # 3. Build oracle pool (requirements + specification + AST docstrings; NO inline # comments).
    oracle_pool = _build_oracle_pool(
        analysis,
        request,
        resolved_specification_text,
        specification_source=specification_source,
    )

    # 4. Call LLM-assisted triage.
    # Keep the failed tests in view even when a long module exceeds the prompt budget.
    failed_sources = dict.fromkeys(
        _extract_test_function_source(test_source, failure.name) for failure in test_run.failures[:10]
    )
    triage_messages = build_triage_messages(
        analysis,
        source_code=source_code,
        test_source="\n\n".join(failed_sources),
        test_run=test_run,
        oracle_entries=oracle_pool,
        specification_text=resolved_specification_text,
        skill_prompt_block=skill_prompt_block,
    )
    try:
        response = complete_traced(llm, trace, triage_messages, response_schema=triage_response_schema())
    except LLMError:
        raise

    try:
        parsed = parse_json_object(response.text)
        decision = FailureTriageDecision.model_validate(parsed)
    except (ValueError, ValidationError) as exc:
        if trace is not None:
            trace.add("triage_schema_error", error=redact_canary_and_secrets(str(exc)))
        return FailureClassificationResult(
            classification="inconclusive",
            reason=f"Failure triage output was not valid FailureTriageDecision JSON: {exc}",
        )

    if decision.classification == "wrong_test":
        return FailureClassificationResult(
            classification="wrong_test",
            decision=decision,
            reason=redact_canary_and_secrets(decision.reasoning or "Classified as wrong_test."),
        )

    if decision.classification != "genuine_source_bug":
        return FailureClassificationResult(
            classification="inconclusive",
            decision=decision,
            reason=redact_canary_and_secrets(decision.reasoning or "Failure classification inconclusive."),
        )

    # 5. Strict verification gate before accepting genuine_source_bug.
    if not oracle_pool:
        return FailureClassificationResult(
            classification="inconclusive",
            decision=decision,
            reason="Cannot confirm genuine_source_bug because oracle pool is empty.",
        )

    verified_oracle = _verify_requirement_excerpt(
        decision.requirement_excerpt,
        decision.requirement_source,
        oracle_pool,
    )
    if verified_oracle is None:
        return FailureClassificationResult(
            classification="inconclusive",
            decision=decision,
            reason=(
                "Cannot confirm genuine_source_bug: requirement_excerpt could not be verified "
                "in the declared oracle source."
            ),
        )

    resolved_sym = _resolve_target_symbol(decision.target_symbol, analysis)
    if resolved_sym is None:
        return FailureClassificationResult(
            classification="inconclusive",
            decision=decision,
            reason=f"Cannot confirm genuine_source_bug: unknown target_symbol '{decision.target_symbol}'.",
        )
    canonical_symbol, symbol_lineno = resolved_sym

    matched_failure = _find_matching_failure(decision.failing_test_name, test_run.failures)
    if matched_failure is None:
        return FailureClassificationResult(
            classification="inconclusive",
            decision=decision,
            reason=f"Cannot confirm genuine_source_bug: failing_test_name '{decision.failing_test_name}' not found in test failures.",
        )

    source_line = decision.source_line if (decision.source_line and decision.source_line <= analysis.total_lines) else symbol_lineno
    repro_code = redact_canary_and_secrets(_extract_test_function_source(test_source, matched_failure.name))
    tb_excerpt = redact_canary_and_secrets(
        (matched_failure.details or matched_failure.message or "Test assertion failed")[:1500]
    )
    req_source_clean = redact_canary_and_secrets(verified_oracle["source"]) or "oracle"
    req_excerpt_clean = redact_canary_and_secrets(verified_oracle.get("quote", decision.requirement_excerpt)) or redact_canary_and_secrets(verified_oracle["text"][:300])
    expected_clean = redact_canary_and_secrets(decision.expected_behavior or verified_oracle["text"]) or "Matches documented requirement"
    actual_clean = redact_canary_and_secrets(decision.actual_behavior or matched_failure.message or "Observed runtime failure") or "Observed runtime failure"

    leaf_name = _leaf_test_name(matched_failure.name)
    bug_report = BugReport(
        bug_id=f"bug-{uuid4().hex[:10]}",
        run_id=run_id,
        source_file=analysis.target_file,
        source_line=max(1, source_line),
        target_symbol=canonical_symbol,
        requirement_source=req_source_clean,
        requirement_excerpt=req_excerpt_clean,
        expected_behavior=expected_clean,
        actual_behavior=actual_clean,
        reproduction_test_file=analysis.generated_test_path,
        reproduction_test_name=matched_failure.name,
        reproduction_test_code=repro_code or f"def {leaf_name}(): ...",
        traceback_excerpt=tb_excerpt or "AssertionError",
        evidence_refs=[
            f"{analysis.target_file}:{max(1, source_line)}",
            f"{analysis.generated_test_path}::{leaf_name}",
            f"oracle:{req_source_clean}",
        ],
    )

    return FailureClassificationResult(
        classification="genuine_source_bug",
        decision=decision,
        bug_reports=[bug_report],
        reason=redact_canary_and_secrets(decision.reasoning or "Verified specification/docstring violation."),
    )
