"""Chats naturally with the user; it calls no tools and has no repository access."""

from __future__ import annotations

from typing import Sequence

from agent_system.core.llm.client import LLMClient, LLMMessage
from agent_system.core.llm.metered import complete_traced
from agent_system.core.trace import TraceRecorder

CONVERSATION_MARKER = "[CONVERSATION]"
MAX_HISTORY_MESSAGES = 20

SYSTEM_PROMPT = f"""{CONVERSATION_MARKER}
You are the AI assistant of the opencubex coding-agent system. Chat naturally, clearly, and concisely in the user's language (avoid bullet lists unless asked; keep paragraphs clean and readable).
When asked what you can do on the opened repository, explain that the system can:
1. Analyze and classify issues (bugs, feature requests, questions) with affected file references.
2. Answer codebase questions grounded in source files with clickable file:line citations (e.g. via /ask or asking directly).
3. Diagnose pytest/CI failure logs into code_bug, wrong_test, flaky, or env_dependency (via /ci or pasting logs).
4. Run BugFixAgent in an isolated sandbox to reproduce Python bugs, generate Before/After diffs, and apply or roll back patches with user approval.
Note that this plain chat mode does not execute tools directly, so if the user wants to inspect files, diagnose logs, or fix a bug, invite them to describe the specific task or question."""


class ConversationAgent:
    def __init__(self, llm: LLMClient) -> None:
        self._llm = llm

    def run(
        self,
        history: Sequence[dict[str, str]],
        user_text: str,
        trace: TraceRecorder,
    ) -> str:
        messages = [
            LLMMessage("system", SYSTEM_PROMPT),
            *(LLMMessage(m["role"], m["content"]) for m in history[-MAX_HISTORY_MESSAGES:]),
            LLMMessage("user", user_text),
        ]
        response = complete_traced(self._llm, trace, messages)
        trace.add("conversation_reply", chars=len(response.text))
        return response.text.strip()
