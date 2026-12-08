"""Extract measured LLM usage while preserving unknown prices as null."""

from agent_system.core.config import config


def trace_usage(trace: list[dict]) -> dict:
    calls = [event for event in trace if event.get("step") == "llm_call"]
    tokens = [call.get("prompt_tokens", 0) + call.get("completion_tokens", 0) for call in calls]
    priced = all(
        any(str(call.get("model", "")).startswith(model) for model in config.LLM_PRICING)
        for call in calls
    )
    measured = bool(tokens) and all(count > 0 for count in tokens)
    return {
        "tokens": sum(tokens) if measured else None,
        "cost_usd": sum(call["cost_usd"] for call in calls) if measured and priced else None,
    }
