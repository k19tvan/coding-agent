"""The live journal preserves token counters and leaves T05 trace IDs intact."""
from agent_system.core.run_events import publish, read_events
from agent_system.core.trace import TraceRecorder, subscribe_trace


def test_live_journal_redacts_before_encoding(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path))
    trace = TraceRecorder("checkpoint-run")
    with subscribe_trace(lambda event: publish("browser-job", event)):
        trace.add("llm_response", api_key="hiddenvalue", usage={"prompt_tokens": 7})

    [event] = read_events("browser-job")
    assert event["api_key"] == "[REDACTED]"
    assert event["usage"]["prompt_tokens"] == 7
    assert trace.run_id == "checkpoint-run"
    assert not read_events(trace.run_id)
