"""Prepare text evidence for a model without forwarding credential assignments."""

import re

from agent_system.skills import neutralize_skill_delimiters

_CREDENTIAL = re.compile(
    r"""(?ix)["']?[\w.-]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|\btoken)
        [\w.-]*["']?\s*(?::[^:=]{1,80}=|[:=])(?!=)"""
)


def _clean(text: str) -> str:
    match = _CREDENTIAL.search(text)
    if match:
        text = text[:match.start()] + "[REDACTED]"
    return neutralize_skill_delimiters(text)


def sanitize_evidence(payload: dict) -> dict:
    return {
        "conventions": "\n".join(_clean(line) for line in payload["conventions"].splitlines()),
        "diff": {
            path: [(kind, line, _clean(content)) for kind, line, content in evidence]
            for path, evidence in payload["diff"].items()
        },
    }
