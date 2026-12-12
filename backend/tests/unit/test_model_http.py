"""Provider review is one-shot, auditable and independent of model instructions."""
from io import BytesIO
from unittest.mock import Mock

import pytest

from agent_system.core.llm import model_http
from agent_system.core.llm.client import LLMConfigError, LLMMessage, OpenAICompatibleClient
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.subagents.rag_agent.embeddings import APIEmbedder


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_MODEL_HTTP", "review")
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("AGENT_AUDIT_LOG", str(path))
    opener = Mock()
    monkeypatch.setattr(model_http.urllib.request, "build_opener", lambda *args: opener)
    chat = OpenAICompatibleClient("example", "private-value", base_url="https://provider.invalid/v1")
    return chat, opener, AuditLogger(path)


def test_view_body_and_destination_before_sending_once(setup, monkeypatch):
    client, opener, journal = setup
    seen = []
    monkeypatch.setattr(model_http, "_confirm", lambda view, code: seen.append(view) is None and len(seen) == 1)
    opener.open.return_value = BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}')
    messages = [LLMMessage("user", "source example")]
    assert client.complete(messages).text == "ok"
    with pytest.raises(LLMConfigError):
        client.complete(messages)
    opener.open.assert_called_once()
    assert all("provider.invalid" in s and "source example" in s and "private-value" not in s for s in seen)
    rows = journal.records()
    assert [r["executed_status"] for r in rows] == ["pending", "started", "succeeded", "pending", "skipped"]
    assert rows[-1]["approver"] and rows[-1]["user_decision"] == "reject"
    assert "source example" not in str(rows) and "private-value" not in str(rows)
    assert rows[0]["payload"]["preview_sha256"] == rows[2]["payload"]["preview_sha256"]


def test_noninteractive_embedding_denied(setup, monkeypatch):
    _, opener, journal = setup
    monkeypatch.setattr(model_http.sys, "stdin", BytesIO())
    with pytest.raises(LLMConfigError):
        APIEmbedder("encoder", 2, "https://provider.invalid", "").embed(["source"])
    assert journal.records()[-1]["executed_status"] == "skipped"
    opener.open.assert_not_called()


def test_audit_error_blocks_http(setup, monkeypatch):
    client, opener, _ = setup
    monkeypatch.setattr(AuditLogger, "append", Mock(side_effect=OSError("disk full")))
    with pytest.raises(OSError):
        client.complete([LLMMessage("user", "example")])
    opener.open.assert_not_called()


def test_failed_http_is_audited_without_replay(setup, monkeypatch):
    client, opener, journal = setup
    monkeypatch.setattr(model_http, "_confirm", lambda *args: True)
    opener.open.side_effect = OSError("network unavailable")
    with pytest.raises(OSError):
        client.complete([LLMMessage("user", "example")])
    assert journal.records()[-1]["executed_status"] == "failed"
    opener.open.assert_called_once()
