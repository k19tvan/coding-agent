import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent_system.core.security.audit_logger import AuditLogError, AuditLogger


def event(logger, **kwargs):
    return logger.append(run_id="test-run", action_type="shell", payload={"command": "echo hello"},
                         user_decision="approve", executed_status="succeeded", **kwargs)


def test_append_preserves_previous_bytes_and_required_fields(tmp_path):
    logger = AuditLogger(tmp_path / "audit_log.jsonl")
    event(logger)
    original = logger.path.read_bytes()
    event(logger)
    assert logger.path.read_bytes().startswith(original)
    records = logger.records()
    assert len(records) == 2
    assert {"timestamp", "run_id", "action_type", "payload", "user_decision", "user_modifications", "executed_status"} <= records[0].keys()
    assert records[1]["previous_hash"] == records[0]["hash"]
    assert records[0]["timestamp"].endswith("+00:00")


def test_idempotent_events_cannot_be_changed(tmp_path):
    logger = AuditLogger(tmp_path / "audit_log.jsonl")
    event(logger, event_id="same")
    event(logger, event_id="same")
    assert len(logger.records()) == 1
    with pytest.raises(AuditLogError, match="cannot be modified"):
        logger.append(run_id="different", action_type="shell", payload={}, user_decision="reject",
                      executed_status="skipped", event_id="same")


def test_concurrent_logger_instances_append_complete_lines(tmp_path):
    path = tmp_path / "audit_log.jsonl"
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _: event(AuditLogger(path)), range(40)))
    assert len(AuditLogger(path).records()) == 40


def test_tampering_fails_closed(tmp_path):
    logger = AuditLogger(tmp_path / "audit_log.jsonl")
    event(logger)
    data = json.loads(logger.path.read_text())
    data["user_decision"] = "reject"
    logger.path.write_text(json.dumps(data) + "\n")
    with pytest.raises(AuditLogError, match="integrity"):
        event(logger)


def test_sensitive_payloads_and_modifications_are_redacted(tmp_path):
    logger = AuditLogger(tmp_path / "audit_log.jsonl")
    logger.append(run_id="run", action_type="shell", payload={"api_key": "fake-test-value", "nested": {"password": "fake-password"}},
                  user_decision="edit", user_modifications={"command": "API_KEY=fake-value echo hello"}, executed_status="succeeded")
    text = logger.path.read_text()
    assert "fake-test-value" not in text and "fake-password" not in text and "fake-value" not in text
    assert "[REDACTED]" in text


def test_symlink_log_is_refused_without_touching_target(tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("unchanged")
    path = tmp_path / "audit_log.jsonl"
    path.symlink_to(target)
    with pytest.raises(AuditLogError, match="symlinks"):
        event(AuditLogger(path))
    assert target.read_text() == "unchanged"


def test_authorization_headers_flags_and_key_material_are_redacted(tmp_path):
    from agent_system.core.security.audit_logger import redact_payload
    from agent_system.subagents.issue_agent.tracing import _summarize_tool_input

    payload = {"command": "client --api-key 'fixture secret' --token fixture-token -H 'Authorization: Bearer fixture-bearer'",
               "content": "-----BEGIN PRIVATE KEY-----\nfixture key\n-----END PRIVATE KEY-----"}
    for sanitized in [redact_payload(payload), _summarize_tool_input(payload)]:
        assert "fixture" not in json.dumps(sanitized)
        assert "[REDACTED]" in json.dumps(sanitized)
