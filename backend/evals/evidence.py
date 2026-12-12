"""Export allowlisted evaluation metadata without prompts, source or credentials."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import json
import re

from agent_system.core.redaction import redact_secrets

_folder: ContextVar[Path | None] = ContextVar("case_folder", default=None)
_FIELDS = frozenset("step seq ts node tool skill status selected decision verdict success passed "
                    "duration_ms prompt_tokens completion_tokens round step_id applied tests count unchanged rounds "
                    "error_type action_type executed_status user_decision category".split())


@contextmanager
def exporting(folder: Path):
    token = _folder.set(folder)
    try:
        yield
    finally:
        _folder.reset(token)


def record(case_id: str, run_id: str, events: list[dict]):
    folder = _folder.get()
    if folder is None or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", case_id):
        return
    clean = []
    for event in events:
        row = {k: v for k, v in event.items() if k in _FIELDS and
               (isinstance(v, (bool, int, float)) or
                isinstance(v, str) and re.fullmatch(r"[\w.:+ -]{1,90}", v) and redact_secrets(v) == v)}
        if row:
            clean.append(row)
    if clean:
        folder.mkdir(exist_ok=True, parents=True)
        safe_id = redact_secrets(str(run_id))
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", safe_id):
            safe_id = "redacted"
        data = {"case": case_id, "run_id": safe_id, "events": clean}
        (folder / f"{case_id}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
