"""Structured per-run trace shared by the orchestrator and subagents.

Each step is a JSON-serializable dict with `step`, `seq`, `ts` and step-specific data. Steps are also
logged so a run can be followed by run_id. LLM calls are recorded as `llm_call` steps carrying
provider-reported token usage and an estimated cost; `finish_run` adds a final `run_summary` step
and `write` stores the run as `traces/<date>/<run_id>.jsonl` (secrets redacted).
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_system.core.config import config
from agent_system.core.security.audit_logger import redact_payload

logger = logging.getLogger(__name__)

_trace_listener: contextvars.ContextVar[Callable[[dict[str, Any]], None] | None] = contextvars.ContextVar(
    "_trace_listener", default=None
)


@contextlib.contextmanager
def subscribe_trace(callback: Callable[[dict[str, Any]], None]) -> Iterator[None]:
    """Temporarily subscribe a callback to receive every TraceRecorder.add() event in the current context."""
    token = _trace_listener.set(callback)
    try:
        yield
    finally:
        _trace_listener.reset(token)


_EPOCH = "1970-01-01T00:00:00+00:00"
RUN_SUMMARY = "run_summary"
LLM_CALL = "llm_call"


def estimate_cost_usd(
    model: str, prompt_tokens: int, completion_tokens: int,
    pricing: dict[str, tuple[float, float]] | None = None,
) -> float:
    """Estimated cost from the pricing table (USD per 1M tokens); 0.0 for unknown models."""
    table = config.LLM_PRICING if pricing is None else pricing
    key = model if model in table else next(
        (name for name in sorted(table, key=len, reverse=True) if model.startswith(name)), None
    )
    if key is None:
        return 0.0
    prompt_price, completion_price = table[key]
    return (prompt_tokens * prompt_price + completion_tokens * completion_price) / 1_000_000


def trace_dir() -> Path:
    """Trace root: TRACE_DIR if set, otherwise `<repo root>/traces`."""
    return Path(os.getenv("TRACE_DIR") or config.PROJECT_ROOT.parent / "traces")


def read_trace_file(run_id: str) -> list[dict[str, Any]] | None:
    """Load the saved JSONL trace of a run, or None when unknown or the id is unsafe."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id or ""):
        return None
    for path in sorted(trace_dir().glob(f"*/{run_id}.jsonl"), reverse=True):
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return None


class TraceRecorder:
    """
    Records a structured trace for one run and also logs each step.

    Only the `route` step carries route keys (`selected`, `proposed`), which evals read to check
    routing decisions.
    """

    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.steps: list[dict[str, Any]] = []

    def add(self, step: str, **data: Any) -> dict[str, Any]:
        # A parent may continue a trace already finalized by a subagent.
        # The interim summary is replaced, not a numbered step in the final trace.
        if self.steps and self.steps[-1].get("step") == RUN_SUMMARY:
            self.steps.pop()
        entry: dict[str, Any] = {
            "step": step,
            "seq": len(self.steps) + 1,
            "ts": datetime.now(tz=timezone.utc).isoformat(),
            **data,
        }
        if step == LLM_CALL:
            usage = data.get("usage") or data
            incoming = usage.get("prompt_tokens", usage.get("input_tokens"))
            outgoing = usage.get("completion_tokens", usage.get("output_tokens"))
            def valid(value: Any) -> bool:
                return type(value) is int and value >= 0

            prompt = incoming if valid(incoming) else 0
            completion = outgoing if valid(outgoing) else 0
            entry.update(prompt_tokens=prompt, completion_tokens=completion,
                         usage_complete=valid(incoming) and valid(outgoing))
            entry.setdefault("cost_usd", estimate_cost_usd(data.get("model") or "", prompt, completion))
        self.steps.append(entry)
        logger.info(
            "run=%s step=%s", self.run_id, step, extra={"run_id": self.run_id, "trace": entry}
        )
        listener = _trace_listener.get()
        if listener is not None:
            try:
                listener(entry)
            except Exception:
                logger.debug("Trace listener failed on step=%s", step, exc_info=True)
        return entry

    def add_llm_call(self, model: str, usage: dict[str, int], duration_ms: int) -> dict[str, Any]:
        """Record one LLM call with the provider's own token counts."""
        return self.add(
            LLM_CALL, model=model, duration_ms=duration_ms,
            prompt_tokens=usage.get("prompt_tokens", usage.get("input_tokens")),
            completion_tokens=usage.get("completion_tokens", usage.get("output_tokens")),
        )

    @contextlib.contextmanager
    def collect_child_usage(self) -> Iterator[None]:
        """Include calls by nested recorders in the parent without streaming them twice."""
        outer = _trace_listener.get()

        def collect(event: dict[str, Any]) -> None:
            if event["step"] in (LLM_CALL, "llm_call_failed") and (
                not self.steps or self.steps[-1] is not event
            ):
                # Keep metrics only. The child's messages/errors belong to its own trace.
                fields = ("step", "ts", "model", "duration_ms", "prompt_tokens", "completion_tokens",
                          "usage_complete", "cost_usd", "status", "error_type")
                self.steps.append({"seq": len(self.steps) + 1,
                                   **{k: event[k] for k in fields if k in event}})
            if outer:
                outer(event)

        with subscribe_trace(collect):
            yield

    def summary(self, status: str) -> dict[str, Any]:
        """Totals computed from the steps, so they stay correct after a checkpoint resume."""
        llm_calls = [s for s in self.steps if s["step"] == LLM_CALL]
        prompt = sum(s.get("prompt_tokens", 0) for s in llm_calls)
        completion = sum(s.get("completion_tokens", 0) for s in llm_calls)
        first = self._timestamp(self.steps[0]) if self.steps else None
        last = self._timestamp(self.steps[-1]) if self.steps else None
        duration_ms = int((last - first).total_seconds() * 1000) if first and last else 0
        return {
            "duration_ms": max(duration_ms, 0),
            "tokens": {"prompt": prompt, "completion": completion, "total": prompt + completion},
            "cost_usd": round(sum(s.get("cost_usd", 0.0) for s in llm_calls), 6),
            "tool_calls": sum(1 for s in self.steps if s["step"] == "tool_call"),
            "llm_calls": len(llm_calls),
            "llm_duration_ms": sum(s.get("duration_ms", 0) for s in self.steps
                                   if s["step"] in (LLM_CALL, "llm_call_failed")),
            "llm_failures": sum(s["step"] == "llm_call_failed" or
                                (s["step"] == LLM_CALL and s.get("status") == "failed")
                                for s in self.steps),
            "usage_complete": all(s.get("usage_complete", False) for s in llm_calls)
                              and not any(s["step"] == "llm_call_failed" for s in self.steps),
            "status": status,
        }

    def finish_run(self, status: str) -> dict[str, Any]:
        """Append (or replace, on resume) the `run_summary` step."""
        self.steps[:] = [s for s in self.steps if s["step"] != RUN_SUMMARY]
        summary = self.summary(status)
        entry = self.add(RUN_SUMMARY, **summary)
        # Reuse the last event's timestamp (epoch when there is none) so that recovering a finished or
        # paused run from its checkpoint yields a summary identical to the original one.
        entry["ts"] = self.steps[-2]["ts"] if len(self.steps) > 1 else _EPOCH
        return entry

    def write(self, directory: str | Path | None = None) -> Path | None:
        """Write the run to `<dir>/<date>/<run_id>.jsonl`, replacing any earlier snapshot."""
        try:
            first = self._timestamp(self.steps[0]) if self.steps else None
            day = (first or datetime.now(tz=timezone.utc)).strftime("%Y-%m-%d")
            folder = Path(directory) if directory is not None else trace_dir()
            path = folder / day / f"{_safe_name(self.run_id)}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
            lines = (
                json.dumps({"run_id": self.run_id, **redact_payload(_jsonable(step))}, ensure_ascii=False)
                for step in self.steps
            )
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return path
        except (OSError, TypeError, ValueError):
            logger.exception("Could not write trace for run %s", self.run_id)
            return None

    @staticmethod
    def _timestamp(step: dict[str, Any]) -> datetime | None:
        try:
            return datetime.fromisoformat(step["ts"])
        except (KeyError, ValueError, TypeError):
            return None


def _safe_name(run_id: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in run_id) or "run"


def _jsonable(value: Any) -> Any:
    """Round-trip through JSON so unusual objects become strings instead of failing the write."""
    return json.loads(json.dumps(value, default=str))


def ms_since(started: float) -> int:
    """Milliseconds elapsed since the `time.perf_counter()` value `started`."""
    return int((time.perf_counter() - started) * 1000)
