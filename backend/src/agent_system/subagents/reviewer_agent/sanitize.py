"""Redaction for untrusted review evidence and returned feedback."""

import re

from agent_system.core.redaction import is_code_reference
from agent_system.skills import neutralize_skill_delimiters


_CREDENTIAL = re.compile(
    r"""(?ix)["']?[\w.-]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token|\btoken)
        [\w.-]*["']?\s*(?::[^:=]{1,80}=|[:=])(?!=)"""
)


def clean_line(text: str) -> str:
    match = _CREDENTIAL.search(text)
    if match and not is_code_reference(text[match.end():]):
        text = text[:match.start()] + "[REDACTED]"
    return neutralize_skill_delimiters(text)


def _clean_lines(lines):
    # A credential expression may span lines. If it continues beyond the first
    # line, withhold the rest of this side of the file from the remote model.
    hide_rest = False
    clean = []
    for text in lines:
        match = _CREDENTIAL.search(text)
        clean.append("[REDACTED]" if hide_rest else clean_line(text))
        if match and not is_code_reference(text[match.end():]):
            value = text[match.end():].strip()
            hide_rest |= (not value or value.endswith(("\\", "(", "[", "{"))
                          or '"""' in value or "'''" in value)
    return clean


def sanitize_evidence(conventions, changes):
    evidence = {}
    for path, change in changes.items():
        before = iter(_clean_lines(text for kind, _, text in change.evidence if kind != "+"))
        after = iter(_clean_lines(text for kind, _, text in change.evidence if kind != "-"))
        rows = []
        for kind, line, _ in change.evidence:
            old = next(before) if kind != "+" else ""
            new = next(after) if kind != "-" else ""
            # Context belongs to both sides. Honor redaction from either side.
            content = "[REDACTED]" if "[REDACTED]" in (old, new) else (new or old)
            rows.append((kind, line, content))
        evidence[path] = rows
    return {"conventions": "\n".join(_clean_lines(conventions.splitlines())), "diff": evidence}
