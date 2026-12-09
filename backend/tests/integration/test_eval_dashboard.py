"""Dashboard API contracts and decisions bound to the selected session."""

import json
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from agent_system.core.security.audit_logger import AuditLogger
from agent_system.interfaces import server
from evals.run import suite_result, write_report
from tests.integration.test_khoi_http import app, post  # noqa: F401


def get(base, route):
    with urlopen(base + route, timeout=10) as response:
        return json.load(response)


def test_report_index_is_sorted_and_details_keep_case_evidence(app, monkeypatch, tmp_path):
    base, _ = app
    root = tmp_path / "reports"
    monkeypatch.setenv("EVAL_REPORT_DIR", str(root))
    for run_id in ("old", "new"):
        write_report({
            "run_id": run_id, "created_at": "2026-12-08" if run_id == "new" else "2026-12-07",
            "mode": "offline", "embedder": "hash", "llm_provider": "fake", "note": "",
            "suites": [suite_result("uc01", [{"id": "routing", "status": "passed"}])],
        }, root)
    (root / "comparison.json").write_text("{}")
    (root / "broken.json").write_text("{")
    reports = get(base, "/api/evals/reports")["reports"]
    assert [row["id"] for row in reports] == ["report_new.json", "report_old.json"]
    assert "cases" not in reports[0]["suites"][0]
    assert get(base, "/api/evals/reports/report_new.json")["suites"][0]["cases"][0]["id"] == "routing"
    with pytest.raises(HTTPError) as error:
        get(base, "/api/evals/reports/%2e%2e%2freport_new.json")
    assert error.value.code == 400


def test_queue_decision_targets_one_session_and_audit_omits_payload(app, monkeypatch, tmp_path):
    base, store = app
    monkeypatch.setenv("AGENT_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    sessions = [store.create(str(tmp_path)) for _ in range(2)]
    for i, session in enumerate(sessions):
        store.register_approval({
            "approval_id": f"request-{i}", "tool_name": "apply_patch", "action_type": "apply_patch",
            "payload": {"diff": f"private patch {i}"}, "reason": "Approval required",
        }, session_id=session.id, run_id=f"run-{i}")

    def resume(run_id, decision):
        AuditLogger().append(run_id=run_id, action_type="apply_patch", payload={"diff": "private patch 1"},
                             user_decision=decision["decision"], executed_status="not_executed")
        return {"status": "completed", "run_id": run_id, "message": "Decision recorded."}, []

    monkeypatch.setattr(server, "_TEST_RESUMER", resume)
    queue = get(base, "/api/approvals?status=all")["approvals"]
    assert {request["session_id"] for request in queue} == {session.id for session in sessions}
    result = post(base, "/api/approvals/request-1/respond", {
        "decision": "reject", "session_id": sessions[1].id, "run_id": "run-1",
    })
    assert result["approval"]["status"] == "rejected"
    assert result["session"]["id"] == sessions[1].id
    assert store.get_approval("request-0")["status"] == "pending"
    assert not store.get(sessions[0].id).messages
    events = get(base, "/api/audit")["events"]
    assert [(event["run_id"], event["user_decision"]) for event in events] == [("run-1", "reject")]
    assert "private patch" not in json.dumps(events)
