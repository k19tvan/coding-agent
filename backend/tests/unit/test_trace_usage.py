"""Token/cost accounting, run_summary and JSONL trace files."""

from __future__ import annotations

import json
from pathlib import Path

from agent_system.core.trace import TraceRecorder, estimate_cost_usd

PRICING = {"gpt-4o-mini": (0.15, 0.60), "custom": (1.0, 2.0)}


def test_cost_uses_per_million_prices_and_prefix_match() -> None:
    assert estimate_cost_usd("custom", 1_000_000, 500_000, PRICING) == 2.0
    assert estimate_cost_usd("gpt-4o-mini-2024-07-18", 1_000_000, 0, PRICING) == 0.15
    assert estimate_cost_usd("unknown-model", 10, 10, PRICING) == 0.0


def test_summary_accumulates_usage_from_steps() -> None:
    trace = TraceRecorder("r1")
    trace.add("tool_call", tool="read_file")
    trace.add("tool_call", tool="search_code")
    trace.add_llm_call("gpt-4o-mini", {"prompt_tokens": 100, "completion_tokens": 50}, 12)
    trace.add_llm_call("gpt-4o-mini", {"prompt_tokens": 200, "completion_tokens": 0}, 8)
    trace.finish_run("completed")
    run = trace.steps[-1]
    assert run["step"] == "run_summary" and run["status"] == "completed"
    assert run["tokens"] == {"prompt": 300, "completion": 50, "total": 350}
    assert run["tool_calls"] == 2 and run["llm_calls"] == 2
    assert run["cost_usd"] > 0 and run["duration_ms"] >= 0


def test_finish_run_twice_keeps_single_summary() -> None:
    trace = TraceRecorder("r1")
    trace.finish_run("needs_user")
    trace.finish_run("completed")
    summaries = [s for s in trace.steps if s["step"] == "run_summary"]
    assert len(summaries) == 1 and summaries[0]["status"] == "completed"


def test_write_creates_dated_jsonl_with_run_summary(tmp_path: Path) -> None:
    trace = TraceRecorder("abc123")
    trace.add("route", selected="issue")
    trace.finish_run("completed")
    path = trace.write(tmp_path)
    assert path is not None and path.parent.parent == tmp_path and path.name == "abc123.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert [r["step"] for r in rows] == ["route", "run_summary"]
    assert all(r["run_id"] == "abc123" for r in rows)


def test_write_redacts_secrets_and_keeps_valid_json(tmp_path: Path) -> None:
    trace = TraceRecorder("secrets")
    trace.add("input", text="my key is sk-CANARY1234567890abcdef and API_KEY=hunter2hunter2 ok")
    trace.add("tool_call", tool="x", input={"api_key": "CANARYVALUE", "note": "fine"})
    trace.finish_run("completed")
    content = trace.write(tmp_path).read_text()
    assert "CANARY" not in content and "hunter2" not in content
    for line in content.splitlines():
        json.loads(line)


def test_run_id_cannot_escape_trace_dir(tmp_path: Path) -> None:
    trace = TraceRecorder("../../evil")
    trace.finish_run("completed")
    path = trace.write(tmp_path)
    assert tmp_path in path.parents


def test_read_trace_file_roundtrip_and_unsafe_ids(tmp_path, monkeypatch):
    from agent_system.core.trace import read_trace_file

    monkeypatch.setenv("TRACE_DIR", str(tmp_path))
    trace = TraceRecorder(run_id="abc123")
    trace.add("finish", status="success")
    trace.finish_run("success")
    trace.write()
    steps = read_trace_file("abc123")
    assert steps and steps[-1]["step"] == "run_summary"
    assert read_trace_file("missing") is None
    assert read_trace_file("../abc123") is None


def test_review_after_subagent_summary_keeps_unique_sequence_numbers():
    trace = TraceRecorder("review")
    for step in ("bugfix_finish", "review_report", "specialist_end"):
        trace.add(step)
        trace.finish_run("completed")
    assert [e["seq"] for e in trace.steps] == [1, 2, 3, 4]
    assert [e["step"] for e in trace.steps] == [
        "bugfix_finish", "review_report", "specialist_end", "run_summary"
    ]


def test_child_usage_is_counted_once_without_republishing():
    from agent_system.core.trace import subscribe_trace

    events = []
    parent, child = TraceRecorder("p"), TraceRecorder("c")
    with subscribe_trace(events.append), parent.collect_child_usage():
        parent.add_llm_call("model", {"input_tokens": 3, "output_tokens": 2}, 7)
        child.add("llm_call", usage={"prompt_tokens": 17, "completion_tokens": 1}, duration_ms=5)
    summary = parent.summary("completed")
    assert len(events) == summary["llm_calls"] == 2
    assert summary["tokens"]["total"] == 23 and summary["llm_duration_ms"] == 12
    assert summary["usage_complete"]
    parent.add_llm_call("model", {}, 2)
    assert not parent.summary("completed")["usage_complete"]
