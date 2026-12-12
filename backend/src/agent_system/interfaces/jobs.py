"""Background HTTP jobs with durable results; traces remain replayable after reload."""
from __future__ import annotations

import json
import threading
import uuid

from agent_system.core.run_events import publish, read_events, redact_trace, run_path, trace_root
from agent_system.core.trace import subscribe_trace

_running: set[str] = set()
_lock = threading.RLock()


def has_active_jobs() -> bool:
    """Check workers and operator-owned Linux repair locks without loading traces."""
    with _lock:
        if _running:
            return True
    try:
        for marker in trace_root().iterdir():
            if marker.suffix != ".owner":
                continue
            import fcntl

            try:
                with marker.open() as owner:
                    fcntl.flock(owner, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except FileNotFoundError:
                continue  # The repair completed during the check.
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass  # No journal directory before the first job.
    return False


def result_path(run_id: str):
    return run_path(run_id).with_suffix(".result.json")


def submit_job(fn) -> str:
    run_id = uuid.uuid4().hex
    # Publish before returning the ID, so an immediate SSE connection can replay it.
    publish(run_id, {"step": "run_start", "status": "running"})
    with _lock:
        _running.add(run_id)

    def work():
        try:
            with subscribe_trace(lambda event: publish(run_id, event)):
                result = fn()
            payload = {"run_id": run_id, "status": "completed", "result": result}
        except Exception as exc:
            payload = {"run_id": run_id, "status": "failed", "error": str(exc)}
        # Atomic result publication ensures clients never read a partial JSON document.
        # Finish the journal before publishing a terminal status to SSE readers.
        if not any(e.get("step") == "run_summary" for e in read_events(run_id)):
            publish(run_id, {"step": "run_summary", "status": payload["status"]})
        path = result_path(run_id)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(redact_trace(payload), ensure_ascii=False), encoding="utf-8")
        temporary.replace(path)
        with _lock:
            _running.discard(run_id)

    threading.Thread(target=work, name=f"run-{run_id}", daemon=True).start()
    return run_id


def get_job(run_id: str) -> dict:
    from .adapter import NotFoundError
    try:
        events_path = run_path(run_id)
    except ValueError as exc:
        raise NotFoundError("Run not found") from exc
    if not events_path.exists():
        raise NotFoundError("Run not found")
    path = result_path(run_id)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    # External evaluators share the journal directory with the HTTP process.
    marker = run_path(run_id).with_suffix(".owner")
    if marker.exists():
        import fcntl
        try:
            with marker.open() as owner:
                fcntl.flock(owner, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"run_id": run_id, "status": "running"}
        except FileNotFoundError:
            pass
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    with _lock:
        status = "running" if run_id in _running else "interrupted"
    return {"run_id": run_id, "status": status}


def observe_repair(run_id: str, case_id: str, run):
    """Publish an operator-started Linux repair to the same read-only web monitor."""
    import fcntl

    marker = run_path(run_id).with_suffix(".owner")
    marker.parent.mkdir(parents=True, exist_ok=True)
    with marker.open("x") as owner:
        # The OS releases this lock on process exit, including a killed worker.
        fcntl.flock(owner, fcntl.LOCK_EX)
        publish(run_id, {"step": "run_start", "case_id": case_id})
        print(f"UC-03 {case_id}: /?run={run_id}", flush=True)
        try:
            def on_event(event):
                publish(run_id, event)
                print(f"[agent] {event['step']} {event.get('node', '')}".rstrip(), flush=True)

            with subscribe_trace(on_event):
                report = run()
            publish(run_id, {"step": "run_summary", "status": report.status})
            result = {"status": report.status, "stop_reason": report.stop_reason}
            payload = {"status": "completed", "result": {"bugfix_report": result}}
            return report
        except BaseException as exc:
            payload = {"status": "failed", "error": type(exc).__name__}
            raise
        finally:
            temp = result_path(run_id).with_suffix(".tmp")
            temp.write_text(json.dumps(redact_trace({"run_id": run_id, **payload})), encoding="utf-8")
            temp.replace(result_path(run_id))
            marker.unlink(missing_ok=True)
