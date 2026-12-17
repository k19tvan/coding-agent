"""Record every LLM call (model, provider-reported tokens, cost, latency) in the run trace.

Subagents keep their own trace copy between checkpointed nodes, so the call is recorded in the
trace the caller passes in rather than through a wrapper bound to one recorder.
"""

from __future__ import annotations

import time
from typing import Any, Sequence

from agent_system.core.llm.client import LLMClient, LLMError, LLMMessage, LLMResponse
from agent_system.core.trace import TraceRecorder, ms_since


def complete_traced(
    llm: LLMClient,
    trace: TraceRecorder | None,
    messages: Sequence[LLMMessage],
    response_schema: dict[str, Any] | None = None,
) -> LLMResponse:
    """`llm.complete(...)` plus an `llm_call` step (token usage, cost) in `trace`."""
    started = time.perf_counter()
    try:
        response = llm.complete(messages, response_schema=response_schema)
    except LLMError as exc:
        if trace is not None:
            trace.add("llm_call_failed", model=getattr(llm, "model", ""), error_type=exc.kind,
                      duration_ms=ms_since(started))
        raise
    if trace is not None:
        trace.add_llm_call(response.model or getattr(llm, "model", ""), response.usage, ms_since(started))
    return response
