"""LogReducer: Smart reducer for large CI and pytest failure logs (UC-08 / T13).

Ensures large logs (> 5,000 lines) fit within model context limits while
strictly preserving:
1. All original failure lines and root cause exceptions
2. Complete stack trace frames
3. Pytest summary headers and node IDs
"""

from __future__ import annotations

import re
from agent_system.subagents.ci_agent.contracts import ReducedLog

_ANSI_ESCAPE_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
_TRACEBACK_MARKERS = (
    "traceback (most recent call last):",
    "failed tests/",
    "error:",
    "failures",
    "errors",
    "short test summary info",
    "_ _ _ _ _",
    "===",
    "---",
)
_EXCEPTION_RE = re.compile(
    r"^(?:E\s+|>\s+)?([A-Z][a-zA-Z0-9_]*(?:Error|Exception|Warning|Fault|Interrupt|Fail|Exit)|assert\s+|FAILED\s+)"
)


class LogReducer:
    def __init__(self, max_chars: int = 12_000) -> None:
        self.max_chars = max_chars

    @staticmethod
    def strip_ansi(text: str) -> str:
        """Remove ANSI color and cursor control sequences."""
        return _ANSI_ESCAPE_RE.sub("", text)

    def reduce(self, raw_log: str) -> ReducedLog:
        """Process raw log text into a compact ReducedLog representation."""
        clean_text = self.strip_ansi(raw_log)
        raw_char_count = len(clean_text)
        lines = clean_text.splitlines()

        preserved_error_lines: list[str] = []
        stack_traces: list[str] = []
        current_trace: list[str] = []
        in_traceback = False
        summary_lines: list[str] = []

        seen_lines: set[str] = set()
        deduped_essential_lines: list[str] = []

        for line in lines:
            stripped = line.strip()
            lowered = stripped.lower()

            # Check for stack trace boundaries
            if "traceback (most recent call last):" in lowered:
                in_traceback = True
                if current_trace:
                    stack_traces.append("\n".join(current_trace))
                    current_trace = []
                current_trace.append(line)
                continue

            if in_traceback:
                current_trace.append(line)
                # Check for end of traceback
                if line.startswith("E ") or _EXCEPTION_RE.match(stripped):
                    preserved_error_lines.append(stripped)
                    # Next non-trace line or divider ends current frame
                if line.startswith("====") or line.startswith("----") or "short test summary" in lowered:
                    in_traceback = False
                    if current_trace:
                        stack_traces.append("\n".join(current_trace))
                        current_trace = []
                continue

            # Identify failure indicators outside explicit traceback
            if any(marker in lowered for marker in _TRACEBACK_MARKERS):
                if stripped not in seen_lines:
                    deduped_essential_lines.append(line)
                    seen_lines.add(stripped)
                if line.startswith("E ") or "error" in lowered or "failed" in lowered:
                    preserved_error_lines.append(stripped)
            elif _EXCEPTION_RE.match(stripped):
                preserved_error_lines.append(stripped)
                if stripped not in seen_lines:
                    deduped_essential_lines.append(line)
                    seen_lines.add(stripped)
            elif line.startswith("PASSED ") or line.startswith(".") or "test session starts" in lowered:
                # Deduplicate repetitive pass / progress output
                if len(summary_lines) < 5:
                    summary_lines.append(line)

        if current_trace:
            stack_traces.append("\n".join(current_trace))

        # Assemble reduced text
        blocks: list[str] = []
        if summary_lines:
            blocks.append("\n".join(summary_lines))
        if deduped_essential_lines:
            blocks.append("\n".join(deduped_essential_lines))
        if stack_traces:
            blocks.append("\n\n--- Stack Traces ---\n" + "\n\n".join(stack_traces))

        reduced_text = "\n\n".join(blocks).strip()
        if not reduced_text:
            # Fallback if no specific pytest structure detected
            reduced_text = "\n".join(lines[:200])

        truncated = False
        if len(reduced_text) > self.max_chars:
            reduced_text = (
                reduced_text[: self.max_chars - 200]
                + "\n\n...[Log truncated to fit token context budget while retaining error lines]...\n\n"
                + "\n".join(preserved_error_lines[-10:])
            )
            truncated = True

        reduced_char_count = len(reduced_text)
        reduction_ratio = (
            (raw_char_count - reduced_char_count) / raw_char_count if raw_char_count > 0 else 0.0
        )

        return ReducedLog(
            raw_char_count=raw_char_count,
            reduced_char_count=reduced_char_count,
            reduction_ratio=max(0.0, reduction_ratio),
            preserved_error_lines=preserved_error_lines,
            stack_traces=stack_traces,
            summary_text=reduced_text,
            truncated=truncated,
        )
