"""Verify the HTTP routes used by the review and feature task views."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from agent_system.interfaces import server
from tests.integration.test_khoi_http import app, post  # noqa: F401


def test_review_job_persists_anchored_verdict_and_redacts_diff(app, tmp_path):
    base, store = app
    session = store.create(str(tmp_path))
    diff = (
        "--- a/config.py\n+++ b/config.py\n@@ -1 +1 @@\n"
        "-API_KEY = load_secret()\n+API_KEY = 'synthetic-fixture-value'\n"
    )
    job = post(base, "/api/runs", {"kind": "review", "session_id": session.id, "body": {"diff": diff}})
    with urlopen(f"{base}/api/runs/{job['run_id']}/events", timeout=20) as response:
        stream = response.read().decode()
    assert "event: done" in stream and "review_report" in stream
    assert "synthetic-fixture-value" not in stream
    with urlopen(f"{base}/api/sessions/{session.id}", timeout=10) as response:
        result = json.load(response)["messages"][-1]["result"]
    assert result["review_report"]["verdict"] == "request_changes"
    assert [(f["file"], f["line"]) for f in result["review_report"]["findings"]] == [("config.py", 1)]
    assert "+[REDACTED]" in result["review_diff"]
    assert not (Path(session.repo_path) / "config.py").exists()


def test_task_resume_rejects_a_second_writer(app, monkeypatch):
    base, _ = app
    started = Event()
    finish = Event()

    def resume(task_id, *, agent=None):
        assert task_id == "resumable"
        started.set()
        assert finish.wait(timeout=10)
        return {"task_id": task_id, "status": "completed"}

    monkeypatch.setattr(server, "call_resume_task", resume)
    route = "/api/tasks/resumable/resume"
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(post, base, route, {})
        try:
            assert started.wait(timeout=10)
            with pytest.raises(HTTPError) as error:
                post(base, route, {})
            assert error.value.code == 409
        finally:
            finish.set()
        assert first.result()["status"] == "completed"
    assert post(base, route, {})["status"] == "completed"
