"""Bounded analysis must require review before active workspace mutation."""
from pathlib import Path
import subprocess

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from agent_system.core.llm.client import FakeLLM
from agent_system.subagents.safe_refactor_agent import api_guard, semantic_rename
from agent_system.subagents.safe_refactor_agent.agent import SafeRefactorAgent
from agent_system.subagents.safe_refactor_agent.contracts import RefactorRequest
from agent_system.subagents.safe_refactor_agent.transaction import safe_rmtree


def _repo(tmp_path: Path, *, matches=1, tests=True) -> Path:
    root = tmp_path / "repo"
    root.mkdir(parents=True, exist_ok=True)
    (root / "mod.py").write_text("def _old(value):\n    return value\n" + "# _old\n" * (matches - 1), encoding="utf-8")
    if tests:
        (root / "test_smoke.py").write_text("def test_smoke():\n    assert True\n", encoding="utf-8")
    for args in [("init",), ("config", "user.name", "Test"), ("config", "user.email", "test@example.com"),
                 ("config", "commit.gpgsign", "false"), ("config", "core.autocrlf", "false"),
                 ("add", "mod.py"), ("commit", "-m", "initial")]:
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    return root


def _agent(tmp_path):
    return SafeRefactorAgent(llm_client=FakeLLM([{
        "summary": "Rename private helper", "steps": [{
            "step_id": "rename", "title": "Rename helper", "objective": "Rename private helper",
            "operation_kind": "semantic_rename", "target_files": ["mod.py"],
            "target_symbol": "_old", "new_symbol_name": "_new",
        }], "risks": [],
    }]), audit_root=tmp_path)


def _start(tmp_path, *, matches=1, tests=True):
    repo = _repo(tmp_path, matches=matches, tests=tests)
    agent = _agent(tmp_path)
    report = agent.run(RefactorRequest(
        repo_path=str(repo), goal="Rename _old to _new", scope_paths=["mod.py"],
        target_symbol="_old", new_symbol_name="_new", keep_workspace=True,
    ), checkpointer=InMemorySaver())
    return repo, agent, report


def _decision(paused, decision="approve"):
    return {"thread_id": paused.thread_id, "request_id": paused.pending_approval.request_id,
            "decision": decision, "approver": "reviewer"}


@pytest.mark.parametrize("matches", [199, 200, 201])
def test_rename_exact_search_boundary(tmp_path, matches):
    root = _repo(tmp_path, matches=matches)
    candidate = semantic_rename.compute_semantic_rename_diff(root, old_symbol="_old", new_symbol="_new")
    assert candidate.analysis_truncated is (matches > 200)
    assert bool(candidate.truncation_notes) is (matches > 200)


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_truncated_rename_requires_hitl_before_mutation(tmp_path, decision):
    repo, agent, paused = _start(tmp_path, matches=202)
    assert paused.status == "awaiting_approval", paused.reason
    assert "200" in paused.pending_approval.reason
    workspace = Path(paused.owned_workspace_path)
    before = (workspace / "mod.py").read_bytes()
    assert b"def _old" in before
    final = agent.resume(paused.thread_id, _decision(paused, decision))
    assert final.status == ("completed" if decision == "approve" else "rejected"), final.reason
    assert final.limitations
    if decision == "reject":
        assert (workspace / "mod.py").read_bytes() == before
    assert b"def _old" in (repo / "mod.py").read_bytes()
    safe_rmtree(workspace)


def test_rename_skipped_source_is_reported(tmp_path, monkeypatch):
    root = _repo(tmp_path)
    (root / "large.py").write_text("# large\n" * 30, encoding="utf-8")
    monkeypatch.setattr(semantic_rename, "_MAX_SOURCE_BYTES", 100)
    candidate = semantic_rename.compute_semantic_rename_diff(root, old_symbol="_old", new_symbol="_new")
    assert candidate.analysis_truncated
    assert any("large.py" in note for note in candidate.truncation_notes)


def test_api_discovery_limit_is_reported(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text("def compute():\n    pass\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("from a import compute\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("from b import compute\n", encoding="utf-8")
    monkeypatch.setattr(api_guard, "_MAX_DISCOVERY_ITERS", 1)
    paths = api_guard.discover_api_surface_paths(tmp_path, ["a.py"])
    snap = api_guard.snapshot_workspace_api(tmp_path, paths, scope_paths=["a.py"])
    result = api_guard.evaluate_api_invariant(snap, snap)
    assert result.analysis_truncated
    assert any("iterations" in n for n in result.truncation_notes)


def test_api_depth_limit_is_distinct_from_cycle(tmp_path, monkeypatch):
    (tmp_path / "z.py").write_text("def compute():\n    pass\n", encoding="utf-8")
    for source, target in [("a", "b"), ("b", "c"), ("c", "z")]:
        (tmp_path / f"{source}.py").write_text(f"from {target} import compute\n__all__ = ['compute']\n", encoding="utf-8")
    monkeypatch.setattr(api_guard, "_MAX_REEXPORT_DEPTH", 1)
    snap = api_guard.snapshot_workspace_api(tmp_path)
    result = api_guard.evaluate_api_invariant(snap, snap)
    assert result.analysis_truncated
    assert any("max depth" in n for n in result.truncation_notes)


def test_api_oversize_source_is_incomplete(tmp_path, monkeypatch):
    (tmp_path / "large.py").write_text("# large\n" * 100, encoding="utf-8")
    monkeypatch.setattr(api_guard, "_MAX_SOURCE_BYTES", 100)
    snap = api_guard.snapshot_workspace_api(tmp_path)
    assert api_guard.evaluate_api_invariant(snap, snap).analysis_truncated


@pytest.mark.parametrize("exit_code,status,failed,errors,text,expected", [
    (5,"error",0,0,"no tests ran","no_tests"),
    (1,"failed",1,0,"1 failed","failed"),
    (2,"error",0,1,"ERROR collecting ImportError","blocked"),
    (3,"error",0,0,"INTERNALERROR","blocked"),
    (4,"error",0,0,"usage: pytest","blocked"),
    (5,"timeout",0,0,"timed out","timeout"),
    (5,"error",0,1,"SyntaxError","error"),
    (5,"error",0,0,"SyntaxError","error"),
])
def test_no_tests_exit_code_classification(tmp_path, monkeypatch, exit_code, status, failed, errors, text, expected):
    from types import SimpleNamespace
    from agent_system.core.contracts import RunTestsOutput
    from agent_system.subagents.safe_refactor_agent import verification
    output = RunTestsOutput(success=False, status=status, exit_code=exit_code, failed=failed, errors=errors, output_tail=text)
    monkeypatch.setattr(verification, "ExecutionService", lambda *args: SimpleNamespace(run_tests=lambda *args, **kwargs: output))
    record = verification.run_baseline_verification(None, tmp_path)
    assert record.status == expected
    assert not record.success
    assert record.no_tests_collected is (expected == "no_tests")
    assert record.exit_code == exit_code


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_no_tests_baseline_requires_review(tmp_path, decision):
    repo, agent, paused = _start(tmp_path, tests=False)
    assert paused.status == "awaiting_approval", paused.reason
    assert paused.baseline_tests.status == "no_tests"
    assert not paused.baseline_tests.success
    assert "0 tests" in paused.pending_approval.reason
    workspace = Path(paused.owned_workspace_path)
    before = (workspace / "mod.py").read_bytes()
    final = agent.resume(paused.thread_id, _decision(paused, decision))
    assert final.status == ("completed" if decision == "approve" else "rejected"), final.reason
    if decision == "approve":
        assert "without automated test verification (no tests collected: pytest exit code 5)" in final.reason
        assert final.final_tests.status == "no_tests"
        assert not final.final_tests.success
        assert final.steps[0].status == "applied"
    else:
        assert (workspace / "mod.py").read_bytes() == before
    assert b"def _old" in (repo / "mod.py").read_bytes()
    safe_rmtree(workspace)


def test_no_tests_post_apply_collection_error_rolls_back(tmp_path, monkeypatch):
    from agent_system.subagents.safe_refactor_agent import agent as agent_module
    repo, agent, paused = _start(tmp_path, tests=False)
    assert paused.status == "awaiting_approval", paused.reason
    workspace = Path(paused.owned_workspace_path)
    before = (workspace / "mod.py").read_bytes()
    original = agent_module._execute_approved_patch_via_tool
    def apply_with_collection_fault(*args, **kwargs):
        output = original(*args, **kwargs)
        root = Path(kwargs["workspace_root"])
        (root / "mod.py").write_text("def broken(:\n", encoding="utf-8")
        (root / "test_fault.py").write_text("import mod\n", encoding="utf-8")
        return output
    monkeypatch.setattr(agent_module, "_execute_approved_patch_via_tool", apply_with_collection_fault)
    final = agent.resume(paused.thread_id, _decision(paused))
    assert final.status == "reverted", final.reason
    assert (workspace / "mod.py").read_bytes() == before
    assert not (workspace / "test_fault.py").exists()
    assert final.steps[0].rollback.inventory_verified
    assert (repo / "mod.py").read_bytes() == before
    safe_rmtree(workspace)
