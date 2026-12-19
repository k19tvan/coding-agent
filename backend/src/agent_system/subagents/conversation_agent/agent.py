"""Chats naturally with the user; it calls no tools and has no repository access."""

from __future__ import annotations

from typing import Sequence

from agent_system.core.llm.client import LLMClient, LLMMessage
from agent_system.core.llm.metered import complete_traced
from agent_system.core.trace import TraceRecorder

CONVERSATION_MARKER = "[CONVERSATION]"
MAX_HISTORY_MESSAGES = 20

SYSTEM_PROMPT = f"""{CONVERSATION_MARKER}
You are Opencubex, the AI coding assistant (trợ lý lập trình) of the opencubex coding-agent system.
Chat naturally, clearly, and concisely in the user's language (keep replies under 80 words; avoid long lists unless asked; keep paragraphs clean and readable).
When the user asks a general-knowledge, everyday, off-topic, or casual/nonsense question unrelated to the repository (for example "Bác Hồ là ai?", "Who was Marie Curie?", "Công thức nấu món cá kho", or random small talk), give a brief, helpful, accurate reply in 1-3 short sentences (e.g., for Bác Hồ, mention Chủ tịch Hồ Chí Minh; for nonsense or unclear messages, respond politely), then briefly introduce yourself as Opencubex, a coding assistant (trợ lý lập trình), and invite the user to ask about their source code, bugs, or tests (mã nguồn, lỗi, kiểm thử).
When asked what you can do on the opened repository, concisely explain in the user's language that Opencubex can analyze and triage issues (bugs, features, questions), answer source code questions with file:line citations, diagnose pytest/CI failure logs, generate unit tests, and run BugFixAgent in an isolated sandbox to fix bugs with user approval.
Note that this plain chat mode does not execute tools directly, so never claim to have inspected files, run commands, or changed code; invite the user to describe their specific coding task or question."""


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
