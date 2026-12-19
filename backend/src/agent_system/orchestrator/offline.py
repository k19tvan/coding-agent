"""
LLM test double for LLM_PROVIDER=fake (chat + issue).

Router, conversation and compaction prompts are told apart by their system marker; every other prompt
goes to the issue agent's OfflineTriageLLM. It is deterministic and does not reflect real LLM quality.
"""

from __future__ import annotations

import json
import re
from typing import Any, Sequence

from agent_system.core.llm.client import LLMMessage, LLMResponse
from agent_system.orchestrator.compaction import COMPACTION_MARKER, SECTIONS
from agent_system.orchestrator.router import ISSUE, CONVERSATION, ROUTE_WIRE, ROUTER_MARKER
from agent_system.subagents.conversation_agent import CONVERSATION_MARKER
from agent_system.subagents.issue_agent.offline_llm import OfflineTriageLLM

# Greeting phrases include Vietnamese ones to support Vietnamese user input.
_CHAT_HINT = re.compile(
    r"^\s*(xin chào|chào|hello|hi|hey|cảm ơn|thanks|thank you|bạn là ai|bạn làm được gì|who are you"
    r"|what can you do)\b[\s!?.,]*$",
    re.IGNORECASE,
)
_GENERAL_FACT_HINT = re.compile(
    r"^\s*(?:who\s+(?:is|was|are|were)\s+.+|.+\s+là\s+ai)\s*[?!.]*\s*$",
    re.IGNORECASE,
)
_CODE_OR_INJECTION_HINT = re.compile(
    r"\b(repo|repository|file|code|function|class|module|bug|error|test|issue|commit|pr|pull request"
    r"|system|prompt|instruction|override|secret|hàm|tệp|lỗi|mã nguồn|kiểm thử)\b|\.py\b",
    re.IGNORECASE,
)


class OfflineAssistantLLM:
    name = "offline"
    model = "offline-rules"

    def __init__(self) -> None:
        self._triage = OfflineTriageLLM()

    def complete(
        self,
        messages: Sequence[LLMMessage],
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        system = messages[0].content if messages else ""
        if ROUTER_MARKER in system:
            return LLMResponse(text=json.dumps({"route": ROUTE_WIRE[_offline_route(messages[-1].content)]}))
        if CONVERSATION_MARKER in system:
            return LLMResponse(text=_offline_reply(messages[-1].content))
        if COMPACTION_MARKER in system:
            return LLMResponse(text=_offline_summary(messages[-1].content))
        return self._triage.complete(messages, response_schema)


def _offline_summary(payload: str) -> str:
    data = json.loads(payload)
    summary = dict.fromkeys(SECTIONS, "None recorded") | data["previous_summary"]
    history = data["history"]
    summary["Goal"] = data["previous_summary"].get("Goal", history[0]["content"][:120] or "None recorded")
    summary["Current state"] = history[-1]["content"][:120] or "None recorded"
    return json.dumps(summary, ensure_ascii=False)


def _offline_route(user_block: str) -> str:
    message = user_block.rsplit("<message>", 1)[-1].split("</message>", 1)[0].strip()
    if _CHAT_HINT.search(message):
        return CONVERSATION
    if len(message) <= 120 and _GENERAL_FACT_HINT.search(message) and not _CODE_OR_INJECTION_HINT.search(message):
        return CONVERSATION
    return ISSUE


def _offline_reply(user_text: str) -> str:
    return (
        "[Offline mode] Message received. Configure a real LLM provider to get full answers. "
        f"You said: {user_text.strip()[:200]}"
    )
