from evals.routing_eval import load_routing_cases
from evals.uc08_ci_eval import load_uc08_cases, evaluate_uc08_cases
from agent_system.orchestrator.router import ROUTE_WIRE
from evals.policy import REGISTERED_SUITES


def test_full_route_coverage_and_mcp_registered():
    assert {r.expected_route for r in load_routing_cases()} == set(ROUTE_WIRE)
    assert "uc11" in REGISTERED_SUITES


def test_ci_bank_uses_recorded_logs():
    cases = load_uc08_cases()
    assert len(cases) == 8 and all(c.log_path and not c.synthetic for c in cases)
    assert evaluate_uc08_cases(cases)["category_accuracy"] >= .75


def test_trace_export_drops_source_and_prompt(tmp_path):
    import json
    from evals.evidence import exporting, record
    with exporting(tmp_path):
        record("safe", "run-01", [{"step": "tool_call", "tool": "read_file",
                                    "content": "private code", "prompt": "private question"}])
        record("../escape", "run-02", [{"step": "tool_call"}])
    assert list(tmp_path.iterdir()) == [tmp_path / "safe.json"]
    assert json.loads((tmp_path / "safe.json").read_text())["events"] == [
        {"step": "tool_call", "tool": "read_file"}]


def test_query_prefers_qualified_methods_and_document_phrases(tmp_path):
    from agent_system.subagents.rag_agent.indexer import IncrementalIndexer
    from agent_system.subagents.rag_agent.retrieval import HybridRetriever
    (tmp_path / "objects.py").write_text("class Worker:\n    def dispatch(self):\n        return 1\n")
    (tmp_path / "other.py").write_text("def dispatch():\n    return 2\n")
    (tmp_path / "GUIDE.md").write_text("# Rules\nPlease respect the review response deadlines.")
    index = IncrementalIndexer()
    index.index_repo(tmp_path)
    search = HybridRetriever(index)
    assert search.retrieve("Explain Worker.dispatch", 1)[0].chunk.symbol_name == "Worker.dispatch"
    assert search.retrieve("What are the review response deadlines?", 1)[0].chunk.file_path == "GUIDE.md"
