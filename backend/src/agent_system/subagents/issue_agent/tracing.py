"""Tool-call tracing for the issue agent."""

from __future__ import annotations

import time
from typing import Any

from langgraph.errors import GraphBubbleUp

from agent_system.core.config import config
from agent_system.core.security.audit_logger import redact_payload
from agent_system.core.trace import TraceRecorder, ms_since


class TracingRegistry:
    """
    Proxy around ToolRegistry: records a trace entry for every tool call without changing tool behavior.

    Tool errors (exception or `success=False`) are collected so the agent can warn the user.
    """

    def __init__(self, inner: Any, trace: TraceRecorder) -> None:
        self._inner = inner
        self._trace = trace
        self.tools_called: list[str] = []
        self.errors: list[str] = []

    def call(self, name: str, tool_input: Any, **kwargs: Any) -> Any:
        if name not in self.tools_called:
            self.tools_called.append(name)
        self._trace.add("tool_call", tool=name, transport=config.TOOLS_TRANSPORT, input=_summarize_tool_input(tool_input))
        started = time.perf_counter()
        try:
            result = self._inner.call(name, tool_input, **kwargs)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            self._trace.add("tool_error", tool=name, error=error, duration_ms=ms_since(started))
            self.errors.append(f"{name}: {error}")
            raise

        success = bool(getattr(result, "success", True))
        error_msg = getattr(result, "error", None)
        self._trace.add(
            "tool_result",
            tool=name,
            transport=config.TOOLS_TRANSPORT,
            success=success,
            error=error_msg,
            output=_summarize_tool_output(result),
            duration_ms=ms_since(started),
        )
        if not success:
            self.errors.append(f"{name}: {error_msg}")
        return result

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)


def _summarize_tool_input(tool_input: Any) -> dict[str, Any]:
    if hasattr(tool_input, "model_dump"):
        return redact_payload(tool_input.model_dump(mode="json", exclude={"repo_path"}))
    if isinstance(tool_input, dict):
        return redact_payload({k: v for k, v in tool_input.items() if k != "repo_path"})
    return {"value": redact_payload(str(tool_input))[:200]}


def _format_match_preview(match: Any) -> str:
    if isinstance(match, dict):
        fp = match.get("file_path") or match.get("path") or ""
        ln = match.get("line_number") or match.get("line")
        return f"{fp}:L{ln}" if fp and ln is not None else str(fp or match)
    fp = getattr(match, "file_path", None) or getattr(match, "path", None)
    ln = getattr(match, "line_number", None) or getattr(match, "line", None)
    if fp and ln is not None:
        return f"{fp}:L{ln}"
    return str(fp or match)[:120]


def _summarize_tool_output(result: Any) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    if isinstance(getattr(result, "files", None), list):
        summary["file_count"] = len(result.files)
        summary["files"] = [str(f) for f in result.files[:25]]
    if isinstance(getattr(result, "matches", None), list):
        summary["match_count"] = len(result.matches)
        summary["matches"] = [_format_match_preview(m) for m in result.matches[:15]]
    if getattr(result, "file_path", None):
        summary["file_path"] = result.file_path
    if isinstance(getattr(result, "total_lines", None), int):
        summary["total_lines"] = result.total_lines
    if isinstance(getattr(result, "truncated", None), bool):
        summary["truncated"] = result.truncated
    return redact_payload(summary)
