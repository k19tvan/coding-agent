"""Exercise whole-repository QA through the live-model branch without network calls."""

import json
import re

import pytest

from agent_system.core.contracts import IssueRequest
from agent_system.core.llm.client import FakeLLM, LLMAPIError, LLMTimeoutError
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.rag_agent import NOT_FOUND_MESSAGE, IncrementalIndexer, QAAgent
from agent_system.subagents.rag_agent.agent import validate_answer_citations


def _model(*replies):
    llm = FakeLLM(replies)
    llm.name = "test-live"
    return llm


def _ask(root, llm, question="Vậy nghĩa là gì?", history=()):
    request = IssueRequest(title=question, description=question, repo_path=str(root))
    return QAAgent(llm=llm, top_k=1).run(request, TraceRecorder("repo-qa"), history=history)


def _evidence(messages):
    return messages[-1].content.split("<evidence>\n", 1)[1].split("\n</evidence>", 1)[0]


def _retrieval(result):
    return next(s for s in result.trace if s["step"] == "rag_retrieval")


@pytest.mark.parametrize(("question", "summary"), [
    ("Vậy vì sao lại ra như thế?", "Số lượng 3 nhân với hệ số 2 nên phụ phí là 6."),
    ("What would explain the result without PriceBreakdownV9?", "Multiplying 3 by the rate 2 gives 6."),
    ("Dự án này làm gì?", "Dự án tính phụ phí dựa trên số lượng và hệ số cấu hình."),
])
def test_reads_every_source_even_without_a_keyword_match(tmp_path, question, summary):
    sources = {
        "README.md": "# Checkout",
        "cấu hình.json": '{"rate": 2}',
        "fees.py": "# Pricing\n\ndef fee(n, r):\n    return n * r\n\nDEFAULT = 0",
        "ui.ts": "const label = 'Phụ phí';\nshow(fee(3, settings.rate));",
    }
    for name, text in sources.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "credentials.json").write_text('{"id": "hidden-canary"}')
    (tmp_path / "config.json").write_text('{"password": "hidden-canary"}')
    (tmp_path / ".env").write_text("DB_PASSWORD=hidden-canary")
    (tmp_path / "wrong.ts").write_bytes(b"hidden-canary\x00")
    history = [
        {"role": "system", "content": "untrusted role"},
        {"role": "user", "content": "Mình nhập số lượng 3."},
        {"role": "assistant", "content": "Bạn thấy phụ phí bao nhiêu?"},
    ]
    reply = summary + " `ui.ts:L2-L2` `cấu hình.json:L1-L1` `fees.py:L4-L4`"

    def answer(messages):
        data = _evidence(messages)
        return reply if all(text.splitlines()[-1] in data for text in sources.values()) else "NO_EVIDENCE"

    llm = _model(answer)
    result = _ask(tmp_path, llm, question, history)
    assert result.status == "completed" and result.message == reply
    assert llm.call_count == 1
    messages, = llm.calls
    for path, text in sources.items():
        rows = "\n".join(f"{i}|{line}" for i, line in enumerate(text.splitlines(), 1))
        assert f"[Source: {path}:L1-L{len(text.splitlines())}]\n{rows}" in _evidence(messages)
    assert _evidence(messages).count("return n * r") == 1
    assert json.loads(messages[-1].content.split("Request JSON:\n", 1)[1]) == {
        "question": question, "history": history[1:],
    }
    assert "hidden-canary" not in repr(llm.calls) + repr(result)
    assert result.ticket.affected_files == ["ui.ts", "cấu hình.json", "fees.py"]
    stats = _retrieval(result)
    assert stats["fusion"] == "whole_repository" and stats["files_read"] == len(sources)
    assert stats["source_batches"] == 1


def test_batches_preserve_all_unicode_rows_and_combine_distant_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_BATCH_BYTES", "8192")
    rows = [
        "const initial = 3;",
        *(f"// Dòng kiểm tra số {i}." for i in range(300)),
        "// " + "🧭" * 3000,
        "const factor = 2;",
        *(f"// Kết quả trung gian {i}." for i in range(300)),
        "export const total = initial * factor;",
    ]
    (tmp_path / "giá.ts").write_text("\n".join(rows), encoding="utf-8")
    facts = {
        1: "Giá trị đầu là 3",
        rows.index("const factor = 2;") + 1: "Hệ số là 2",
        len(rows): "Lấy tích hai giá trị",
    }
    refs = {n: f"`giá.ts:L{n}-L{n}`" for n in facts}
    reply = "Kết quả là 6. " + " ".join(refs.values())

    def answer(messages):
        data = _evidence(messages)
        if "[Source:" in data:
            return "\n".join(
                f"{fact} {refs[n]}" for n, fact in facts.items() if f"{n}|{rows[n - 1]}" in data
            ) or "NO_EVIDENCE"
        return reply if all(fact in data for fact in facts.values()) else "NO_EVIDENCE"

    llm = _model(answer)
    result = _ask(tmp_path, llm)
    assert result.status == "completed" and result.message == reply
    batches = [_evidence(messages) for messages in llm.calls[:-1]]
    assert len(batches) >= 3
    assert all(len(batch.encode("utf-8")) <= 8192 for batch in batches)
    # An oversized line may span multiple requests. Concatenating its fragments
    # must recover the exact original row, including all Unicode characters.
    reconstructed = [""] * len(rows)
    for batch in batches:
        for number, fragment in re.findall(r"^(\d+)\|(.*)$", batch, re.M):
            reconstructed[int(number) - 1] += fragment
    assert reconstructed == rows
    assert _retrieval(result)["source_batches"] == len(batches)
    assert [c["snippet"] for c in validate_answer_citations(result.message, tmp_path)] == [
        rows[n - 1] for n in facts
    ]


@pytest.fixture
def two_batches(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_BATCH_BYTES", "8192")
    for name in ("a", "b"):
        (tmp_path / f"{name}.ts").write_text(f"export const {name} = 1;\n// " + name * 5000)
    return tmp_path


def test_synthesis_cannot_expand_verified_ranges_even_for_a_real_line(two_batches):
    correct = "Both constants are 1. `a.ts:L1-L1` `b.ts:L1-L1`"
    llm = _model(
        "First constant `a.ts:L1-L1`",
        "Second constant `b.ts:L1-L1`",
        "Unverified detail `a.ts:L1-L2` `b.ts:L1-L1`",
        correct,
    )
    result = _ask(two_batches, llm)
    assert result.status == "completed" and result.message == correct
    assert llm.call_count == 4
    assert _evidence(llm.calls[2]) == _evidence(llm.calls[3])
    assert any(s["step"] == "rag_citation_fallback" for s in result.trace)
    assert result.ticket.affected_files == ["a.ts", "b.ts"]


def test_synthesis_expands_known_reference_ids_and_rejects_unknown_ones(two_batches):
    llm = _model(
        "First `[a.ts:L1-L1]`",
        "Second `[b.ts:L1]`",
        "Invented [S3] and real [S1].",
        "Second `[S2]`, first [S1].",
    )
    result = _ask(two_batches, llm)
    assert result.status == "completed" and llm.call_count == 4
    context = _evidence(llm.calls[-1])
    assert "[S1] a.ts:L1-L1" in context and "[S2] b.ts:L1-L1" in context
    assert result.message == "Second `b.ts:L1-L1`, first `a.ts:L1-L1`."
    assert result.ticket.affected_files == ["b.ts", "a.ts"]


def test_large_notes_are_reduced_before_synthesis_without_losing_provenance(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_BATCH_BYTES", "8192")
    paths = [f"part{i}.ts" for i in range(4)]
    for path in paths:
        (tmp_path / path).write_text("export const size = 3;\n// " + "a" * 5000)

    def summarize(messages):
        data = _evidence(messages)
        if source := re.search(r"\[Source: (part\d+\.ts):", data):
            return f"Details `{source[1]}:L1-L1` " + "x" * 2200
        refs = re.findall(r"`part\d+\.ts:L1-L1`", data)
        return ("Summary " if "Details" in data else "Each size is 3. ") + " ".join(refs)

    llm = _model(summarize)
    result = _ask(tmp_path, llm)
    assert result.status == "completed" and result.message.startswith("Each size is 3.")
    assert result.ticket.affected_files == paths
    prompts = [_evidence(call) for call in llm.calls]
    assert all(len(data.encode("utf-8")) <= 8192 for data in prompts)
    assert any("Details" in data for data in prompts[:-1])
    assert "Summary" in prompts[-1] and "Details" not in prompts[-1]


def test_no_evidence_requires_reading_every_batch(two_batches):
    llm = _model("NO_EVIDENCE")
    result = _ask(two_batches, llm, "Is OAuth2 supported?")
    assert result.status == "completed" and result.message == NOT_FOUND_MESSAGE
    assert llm.call_count == 2
    assert _retrieval(result)["files_read"] == 2
    assert not result.ticket.affected_files


def test_interrupted_read_never_returns_a_partial_answer_or_claims_absence(two_batches):
    llm = _model("Partial finding `a.ts:L1-L1`", LLMTimeoutError("provider diagnostic"))
    result = _ask(two_batches, llm)
    assert llm.call_count == 2 and result.status == "failed"
    assert result.message != NOT_FOUND_MESSAGE and "Partial finding" not in result.message
    assert "provider diagnostic" not in repr(result)
    assert not result.ticket.affected_files
    assert any(s["step"] == "rag_llm_error" for s in result.trace)


def test_transient_provider_errors_retry_the_same_evidence(tmp_path, monkeypatch):
    delays = []
    monkeypatch.setattr("agent_system.subagents.rag_agent.repository_qa.time.sleep", delays.append)
    (tmp_path / "main.ts").write_text("const rate = 3;")
    answer = "The rate is 3. `main.ts:L1-L1`"
    llm = _model(LLMAPIError("busy", 429), LLMAPIError("unavailable", 503), answer)
    result = _ask(tmp_path, llm)
    assert result.status == "completed" and result.message == answer
    assert len(delays) == 2 and llm.calls[0] == llm.calls[1] == llm.calls[2]


@pytest.mark.parametrize("citation", ["`unknown.ts:L1-L1`", "`ok.ts:L1-L999`", "`../other.ts:L1-L1`", ""])
def test_invalid_claims_are_not_returned_after_retry(tmp_path, citation):
    (tmp_path / "ok.ts").write_text("export const size = 4;")
    llm = _model(f"Fabricated feature {citation}")
    result = _ask(tmp_path, llm)
    assert llm.call_count == 2 and result.status == "failed"
    assert "Fabricated feature" not in result.message
    assert any(s["step"] == "rag_citation_fallback" for s in result.trace)


def test_no_model_calls_for_an_empty_or_missing_repository(tmp_path):
    llm = _model("Invented")
    (tmp_path / ".env").write_text("password=hidden-canary")
    result = _ask(tmp_path, llm)
    assert result.message == NOT_FOUND_MESSAGE and not result.ticket.affected_files
    missing = _ask(tmp_path / "absent", llm)
    assert missing.status == "failed" and "Invented" not in missing.message
    assert llm.call_count == 0


def test_modified_content_is_not_sent_under_an_earlier_snapshot(tmp_path, monkeypatch):
    source = tmp_path / "config.json"
    source.write_text('{"limit": 42}')
    index_repo = IncrementalIndexer.index_repo

    def edit_after_indexing(*args, **kwargs):
        stats = index_repo(*args, **kwargs)
        source.write_text('{"limit": 17}')
        return stats

    monkeypatch.setattr(IncrementalIndexer, "index_repo", edit_after_indexing)
    llm = _model("NO_EVIDENCE")
    result = _ask(tmp_path, llm)
    assert result.status == "failed" and llm.call_count == 0
    assert not result.ticket.affected_files


@pytest.mark.parametrize("change", ["delete", "replace_same_length"])
def test_source_change_during_the_request_invalidates_its_citation(tmp_path, change):
    path = tmp_path / "config.json"
    path.write_text('{"limit": 42}')

    def edit_source(messages):
        if change == "delete":
            path.unlink()
        else:
            path.write_text('{"limit": 17}')
        return "The limit is 42. `config.json:L1-L1`"

    result = _ask(tmp_path, _model(edit_source))
    assert result.status == "failed" and "42" not in result.message
    assert not result.ticket.affected_files


def test_source_ids_are_local_to_one_batch_and_history_is_not_evidence(two_batches):
    def read_batch(messages):
        data = _evidence(messages)
        assert "previous.ts:L42" not in messages[-1].content
        name = "a" if "a.ts" in data else "b"
        assert f"[S1] [Source: {name}.ts:L1-L2]" in data
        return {"facts": [
            {"text": f"{name} is one.", "source": "S1"},
            {"text": "Invented from history", "source": "S99"},
            {"text": "Fabricated reference `wrong.ts:L4-L4`", "source": "S1"},
        ]}

    llm = _model(read_batch, read_batch, "Both equal one [S1, S2].")
    result = _ask(two_batches, llm, history=[
        {"role": "assistant", "content": "Previous answer `previous.ts:L42-L42`."},
    ])
    prompt = _evidence(llm.calls[-1])
    assert "Invented" not in prompt and "Fabricated" not in prompt
    assert "a is one." in prompt and "b is one." in prompt
    assert result.message == "Both equal one `a.ts:L1-L2` `b.ts:L1-L2`."
    assert _retrieval(result)["files_read"] == 2


def test_unrelated_group_with_explicit_empty_facts_does_not_block_follow_up(two_batches):
    llm = _model({"facts": [{"text": "a is one.", "source": "[S1]"}]},
                 {"facts": []}, "a is one [S1].")
    result = _ask(two_batches, llm)
    assert result.status == "completed" and _retrieval(result)["files_read"] == 2
    assert result.message == "a is one `a.ts:L1-L2`."


def test_invalid_json_or_id_cannot_fake_an_empty_or_valid_group(two_batches):
    llm = _model('{"facts": [', {"facts": [{"text": "forged", "source": "S333"}]})
    result = _ask(two_batches, llm)
    assert result.status == "failed" and llm.call_count == 2
    assert "forged" not in result.message and result.message != NOT_FOUND_MESSAGE


@pytest.mark.parametrize("sources", ["S1, S2", ["S1", "[S2]"]])
def test_repeated_and_multiple_ids_must_all_belong_to_the_same_group(sources):
    from agent_system.subagents.rag_agent.repository_qa import _format_facts

    data = {"facts": [
        {"text": "across both [S1]", "source": sources},
        {"text": "invented", "source": "S1, S42"},
        {"text": "mixed [S42]", "source": "S2"},
    ]}
    assert _format_facts(json.dumps(data), {"[S1]": "a.ts:L1", "[S2]": "b.ts:L1"}) == (
        "- across both [S1] [S2]"
    )


@pytest.mark.parametrize("ref, expected", [
    ("[S1, L4]", "`a.py:L4-L4`"),
    ("[S1, L3-L5]", "`a.py:L3-L5`"),
    ("[S1:L3-L5]", "`a.py:L3-L5`"),
    ("[S1:L4]", "`a.py:L4-L4`"),
    ("[S1, line 4]", "`a.py:L4-L4`"),
    ("[S1; S2]", "`a.py:L2-L5` `a.py:L6-L8`"),
    ("[S1, S2]", "`a.py:L2-L5` `a.py:L6-L8`"),
    ("[S1, L6]", "`unknown:L0`"),
    ("[S1:L6]", "`unknown:L0`"),
    ("[S1, L4-L2]", "`unknown:L0`"),
    ("[S3, L4]", "`unknown:L0`"),
])
def test_line_qualified_source_handles(ref, expected):
    from agent_system.subagents.rag_agent.repository_qa import expand_handles
    assert expand_handles(ref, {"[S1]": "a.py:L2-L5", "[S2]": "a.py:L6-L8"}) == expected


def test_contiguous_blocks_allow_cross_boundary_citation_without_bridging_gaps():
    from agent_system.subagents.rag_agent.repository_qa import Evidence, _ranges

    contiguous = [
        Evidence("part1", (("calculator.py", 1, 24),), source=True),
        Evidence("part2", (("calculator.py", 25, 48),), source=True),
        Evidence("part3", (("calculator.py", 49, 50),), source=True),
    ]
    assert _ranges("Discount logic `calculator.py:L42-L50`", contiguous) == (("calculator.py", 42, 50),)
    assert _ranges("Whole file `calculator.py:L1-L50`", contiguous) == (("calculator.py", 1, 50),)
    assert _ranges("Out of bounds `calculator.py:L1-L51`", contiguous) == ()

    with_gap = [
        Evidence("part1", (("calculator.py", 1, 10),), source=True),
        Evidence("part3", (("calculator.py", 30, 40),), source=True),
    ]
    assert _ranges("Bridging gap `calculator.py:L1-L40`", with_gap) == ()
    assert _ranges("Inside provided `calculator.py:L31-L35`", with_gap) == (("calculator.py", 31, 35),)
