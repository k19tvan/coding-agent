"""Web adapter for the existing T11 reviewer and the shared chat history."""
from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from unidiff import PatchSet

from agent_system.core.trace import TraceRecorder
from agent_system.subagents.reviewer_agent import ReviewError, ReviewerAgent
from agent_system.subagents.reviewer_agent.diff import parse_diff
from agent_system.subagents.reviewer_agent.sanitize import sanitize_evidence

from .adapter import ConflictError, InvalidInputError


def safe_display_diff(diff: str, root: Path) -> str:
    # Use the same redacted evidence as the reviewer and retain original hunk offsets.
    evidence = sanitize_evidence("", parse_diff(diff, root))["diff"]
    output: list[str] = []
    for patch in PatchSet(diff):
        rows = iter(evidence[patch.path])
        output.extend((f"--- {patch.source_file}", f"+++ {patch.target_file}"))
        for hunk in patch:
            output.append(
                f"@@ -{hunk.source_start},{hunk.source_length} "
                f"+{hunk.target_start},{hunk.target_length} @@"
            )
            for line in hunk:
                kind = line.line_type
                if kind in {" ", "+", "-"}:
                    _, _, content = next(rows)
                    output.append(kind + content)
    return "\n".join(output) + "\n"


def handle_review(session_id: str, body: dict, store) -> dict:
    from .server import DEFAULT_SESSION_TITLE, _get_session_locked, _new_message, _now, resolve_repo_path

    diff = body.get("diff")
    if not isinstance(diff, str) or not diff.strip() or len(diff) > 100_000:
        raise InvalidInputError("Provide a unified diff between 1 and 100,000 characters.")

    with store._lock:
        session = _get_session_locked(session_id, store=store)
        if session.busy:
            raise ConflictError("Chat is still processing the previous message.")
        raw_repo = body.get("repo_path") or session.repo_path
        if not raw_repo or (isinstance(raw_repo, str) and raw_repo.startswith("bridge://")):
            raise InvalidInputError("Select a repository on the backend host before starting a review.")
        repo = resolve_repo_path(raw_repo)
        session.busy = True

    try:
        display_diff = safe_display_diff(diff, Path(repo))
        trace = TraceRecorder(uuid4().hex)
        report = ReviewerAgent(repo, trace=trace).review(diff)
        trace.finish_run("completed")
        trace.write()
        result = {
            "status": "completed", "run_id": trace.run_id, "trace": trace.steps,
            "review_report": report.model_dump(mode="json"), "review_diff": display_diff,
        }
        with store._lock:
            session.repo_path = repo
            session.messages.extend((
                _new_message("user", "/review"),
                _new_message("assistant", "", route="reviewer_agent", result=result),
            ))
            if session.title == DEFAULT_SESSION_TITLE:
                session.title = "Diff review"
            session.updated_at = _now()
        return result
    except ReviewError as exc:
        raise InvalidInputError(str(exc)) from exc
    finally:
        with store._lock:
            session.busy = False
