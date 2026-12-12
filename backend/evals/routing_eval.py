"""Groundwork evaluation contract and harness for multi-route chat routing (An dependency)."""

from __future__ import annotations

from collections.abc import Iterable
import json
from pathlib import Path
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from agent_system.core.llm.client import LLMClient
from agent_system.core.trace import TraceRecorder
from .usage import trace_usage
from agent_system.orchestrator.router import ROUTE_WIRE, WIRE_TO_ROUTE, route_message

ROOT = Path(__file__).resolve().parent
DEFAULT_ROUTING_CASES_PATH = ROOT / "cases_routing.jsonl"


class RoutingDatasetError(ValueError):
    """Raised when a routing evaluation JSONL dataset is malformed or invalid."""


class RoutingHistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant", "system"]
    content: str = Field(..., min_length=1)


class RoutingEvalCase(BaseModel):
    """Input/output contract for evaluating orchestrator chat routing across all 10 routes."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=2)
    message: str = Field(..., min_length=1)
    history: list[RoutingHistoryItem] = Field(default_factory=list)
    expected_route: str
    language: Literal["en", "vi", "mixed"] = "en"
    synthetic: bool = False
    notes: str = ""

    @field_validator("expected_route", mode="before")
    @classmethod
    def _normalize_route(cls, value: Any) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("expected_route must be a non-empty route name")
        cleaned = value.strip()
        if cleaned in WIRE_TO_ROUTE:
            return WIRE_TO_ROUTE[cleaned]
        if cleaned in ROUTE_WIRE:
            return cleaned
        allowed = ", ".join(sorted(WIRE_TO_ROUTE))
        raise ValueError(f"Unknown expected_route {cleaned!r}; valid wire routes: {allowed}")


def parse_routing_cases(lines: Iterable[str], *, source: str = "dataset") -> list[RoutingEvalCase]:
    """Parse and validate a routing JSONL dataset without silently dropping malformed rows."""
    cases: list[RoutingEvalCase] = []
    seen_ids: dict[str, int] = {}

    for line_num, raw_line in enumerate(lines, start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise RoutingDatasetError(f"{source} (line {line_num}): invalid JSON ({exc.msg})") from exc
        if not isinstance(payload, dict):
            raise RoutingDatasetError(f"{source} (line {line_num}): expected JSON object")
        try:
            case = RoutingEvalCase.model_validate(payload)
        except ValidationError as exc:
            raise RoutingDatasetError(f"{source} (line {line_num}): invalid schema: {exc}") from exc
        if case.id in seen_ids:
            raise RoutingDatasetError(
                f"{source} (line {line_num}): duplicate case id '{case.id}' (first at line {seen_ids[case.id]})"
            )
        seen_ids[case.id] = line_num
        cases.append(case)

    if not cases:
        raise RoutingDatasetError(f"{source}: routing dataset is empty")
    return cases


def load_routing_cases(path: Path = DEFAULT_ROUTING_CASES_PATH) -> list[RoutingEvalCase]:
    if not path.is_file():
        raise RoutingDatasetError(f"Routing dataset not found: {path}")
    return parse_routing_cases(path.read_text(encoding="utf-8").splitlines(), source=str(path))


def evaluate_routing_cases(
    cases: list[RoutingEvalCase],
    *,
    llm: LLMClient,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    """Score `route_message` against labeled `RoutingEvalCase` entries."""
    if not cases:
        raise RoutingDatasetError("Cannot evaluate an empty routing case list")
    if not allow_synthetic and any(case.synthetic for case in cases):
        raise RoutingDatasetError(
            "Synthetic routing fixture cases cannot be scored as official routing quality."
        )

    rows: list[dict[str, Any]] = []
    per_route_counts: dict[str, dict[str, int]] = {}
    for case in cases:
        started = time.perf_counter()
        trace = TraceRecorder(run_id=f"routing-{case.id}")
        history_dicts = [{"role": item.role, "content": item.content} for item in case.history]
        actual_route = route_message(llm, history_dicts, case.message, trace)
        matched = actual_route == case.expected_route
        latency_ms = (time.perf_counter() - started) * 1000.0

        exp_bucket = per_route_counts.setdefault(case.expected_route, {"tp": 0, "fp": 0, "fn": 0})
        act_bucket = per_route_counts.setdefault(actual_route, {"tp": 0, "fp": 0, "fn": 0})
        if matched:
            exp_bucket["tp"] += 1
        else:
            exp_bucket["fn"] += 1
            act_bucket["fp"] += 1

        rows.append(
            {
                "id": case.id,
                **trace_usage(trace.steps),
                "status": "passed" if matched else "failed",
                "expected_route": ROUTE_WIRE.get(case.expected_route, case.expected_route),
                "actual_route": ROUTE_WIRE.get(actual_route, actual_route),
                "language": case.language,
                "synthetic": case.synthetic,
                "latency_ms": round(latency_ms, 2),
            }
        )

    per_route_metrics: dict[str, dict[str, float | None]] = {}
    for route_name, counts in sorted(per_route_counts.items()):
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        wire = ROUTE_WIRE.get(route_name, route_name)
        per_route_metrics[wire] = {
            "precision": tp / (tp + fp) if (tp + fp) else None,
            "recall": tp / (tp + fn) if (tp + fn) else None,
        }

    passed_count = sum(1 for r in rows if r["status"] == "passed")
    return {
        "suite": "routing",
        "cases": rows,
        "route_accuracy": passed_count / len(rows),
        "per_route": per_route_metrics,
        "synthetic_only": all(c.synthetic for c in cases),
    }


def run_routing_suite(
    cases_path: Path | None = None,
    *,
    llm: LLMClient | None = None,
) -> dict[str, Any]:
    """Run the routing suite if the official dataset exists, otherwise report honest not_implemented."""
    from .run import blocked_cases, measured_usage, suite_result

    target_path = Path(cases_path) if cases_path is not None else DEFAULT_ROUTING_CASES_PATH
    if not target_path.is_file():
        reason = (
            f"Official 10-route labeled dataset '{target_path.name}' and offline specialist "
            "router support are pending from An."
        )
        return suite_result(
            "routing",
            blocked_cases(["routing-dataset"], reason),
            status="blocked",
            readiness="not_implemented",
            blocker_reason=reason,
        )

    cases = load_routing_cases(target_path)
    if llm is None:
        from agent_system.orchestrator.process import get_llm_client

        llm = get_llm_client()
    scored = evaluate_routing_cases(cases, llm=llm, allow_synthetic=False)
    return suite_result(
        "routing",
        scored["cases"],
        readiness="ready",
        route_accuracy=scored["route_accuracy"],
        **measured_usage(scored["cases"]),
    )
