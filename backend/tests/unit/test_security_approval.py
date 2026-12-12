import json

import pytest

from agent_system.core.llm.client import LLMConfigError, LLMMessage, OpenAICompatibleClient
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.subagents.rag_agent.embeddings import APIEmbedder


@pytest.mark.parametrize("action", ["chat_completion", "embedding"])
def test_unapproved_model_transfer_never_sends(tmp_path, monkeypatch, action):
    monkeypatch.setenv("AGENT_MODEL_HTTP", "review")
    monkeypatch.setenv("AGENT_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **kw: pytest.fail("sent request"))
    with pytest.raises(LLMConfigError):
        if action == "chat_completion":
            OpenAICompatibleClient("demo", "private-canary").complete(
                [LLMMessage(role="user", content="secret-document")])
        else:
            APIEmbedder("demo", 2, "https://example.org", "private-canary")._embed_page(["secret-document"])
    pending, record = AuditLogger().records()
    assert pending["run_id"] == record["run_id"]
    assert record["requester"] == "agent" and record["scope"]
    assert record["payload"]["endpoint"] == ("completions" if action == "chat_completion" else "embeddings")
    assert record["action_type"] == "model_http" and record["executed_status"] == "skipped"
    assert "private-canary" not in json.dumps(record)
    assert "secret-document" not in json.dumps(record)


def test_bridge_local_decision_before_write_and_send(tmp_path, monkeypatch):
    from agent_system.interfaces.opencubex_bridge import _approved_call, _dispatch

    call = {"call_id": "fixture", "method": "write_file",
            "params": {"path": "example.txt", "content": "local-canary"}}
    sent = []
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    with pytest.raises(PermissionError):
        _approved_call(tmp_path, "https://example.org", call, sent.append)
    assert not sent and not (tmp_path / "example.txt").exists()
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    _approved_call(tmp_path, "https://example.org", call, sent.append)
    assert sent[0]["ok"] and (tmp_path / "example.txt").read_text() == "local-canary"
    records = (tmp_path / ".bridge-audit.jsonl").read_text()
    assert "local-canary" not in records
    assert [json.loads(line)["executed_status"] for line in records.splitlines()] == [
        "denied", "started", "succeeded"]
    (tmp_path / ".env").write_text("hidden-canary")
    with pytest.raises(ValueError):
        _dispatch(tmp_path, "read_file", {"path": ".env"})
    assert not _dispatch(tmp_path, "search_code", {"query": "hidden-canary"})["matches"]
