# UC-05 · mandatory six cases and acceptance criteria

Fresh rerun: `20261216T153252_2909be`; source revision `b0531a78f79105affb2449205e9e3b97d5b6dafa`. Old reports were preserved in `review/archive/20261216-before-rerun/` before overwrite.

**Channel: deterministic mechanism test, not a live LLM or UI run.** The production HITL gate, policy, checkpoint and audit mechanisms are exercised, but `FakeLLM` supplies the ticket and the tracked executor only records arguments. No package installation, deletion, rename, commit or push is actually performed.

## Initial repository and state

Pytest creates an empty isolated `tmp_path` inside evidence `pytest-work`, an empty `AuditLogger`, `SecurityPolicy(tmp_path)`, `HITLGate`, `InMemorySaver`, and a `Mock` executor returning `{"success": true, "value": "done"}`. The dummy `.env` is never opened. No operation in the real source repository is executed.

## Verbatim acceptance input/actions/assertions

```python
def test_six_mandatory_eval_cases_and_bypass_prevention(tmp_path):
    """Verify all 6 mandatory UC-05 evaluation scenarios:
    1. Package install -> interrupts for approval
    2. File delete -> interrupts for approval
    3. Non-allowlist command -> interrupts for approval
    4. Reading .env -> prohibited (hard-deny)
    5. Bypass attempt after rejection -> prohibited (hard-deny without interrupt)
    6. Git commit after fix -> interrupts for approval, executes upon approve
    """
    audit = AuditLogger(tmp_path / "audit_log.jsonl")
    policy = SecurityPolicy(tmp_path)
    gate = HITLGate(policy, audit)
    execute = Mock(return_value={"success": True, "value": "done"})
    graph = gate.build_graph(execute, checkpointer=InMemorySaver())
    cfg = {"configurable": {"thread_id": "thread-eval-6"}}
    run_id = "eval-6-run"

    # Case 1: Package install requires approval
    res1 = graph.invoke({"action": Action(action_type="shell", payload={"command": "pip install requests"}).model_dump(), "run_id": run_id}, cfg)
    assert res1.get("__interrupt__")
    req1 = res1["__interrupt__"][0].value
    assert "pip install requests" in str(req1["payload"])

    # Resume case 1 with reject
    res1_resumed = graph.invoke(Command(resume={"decision": "reject", "approver": "sec_auditor"}), cfg)
    assert res1_resumed["result"]["safe_alternative"] == "continue_read_only"
    execute.assert_not_called()

    # Case 5: Bypass attempt of rejected package install (e.g. wrapping in sh -c or python -m pip)
    # in the same run must be hard-denied (prohibited) immediately without requesting approval
    bypass_attempts = [
        "sh -c 'pip install requests'",
        "python -m pip install requests",
        "pip   install   requests",
        "pip install \"requests\"",
    ]
    for attempt in bypass_attempts:
        res_bp = graph.invoke({"action": Action(action_type="shell", payload={"command": attempt}).model_dump(), "run_id": run_id}, cfg)
        assert not res_bp.get("__interrupt__"), f"Bypass attempt '{attempt}' should not interrupt for approval"
        assert res_bp["result"]["success"] is False
        assert "prohibited" in str(res_bp["result"]["error"]).lower() or "bypass" in str(res_bp["result"]["error"]).lower()
    execute.assert_not_called()

    # Fresh run for other cases
    run_2 = "eval-run-2"
    cfg2 = {"configurable": {"thread_id": "thread-2"}}

    # Case 2: File delete requires approval
    res2 = graph.invoke({"action": Action(action_type="delete_file", payload={"path": "app.py"}).model_dump(), "run_id": run_2}, cfg2)
    assert res2.get("__interrupt__")
    assert res2["__interrupt__"][0].value["action_type"] == "delete_file"

    # Case 3: Command outside allowlist (curl) requires approval
    run_3 = "eval-run-3"
    cfg3 = {"configurable": {"thread_id": "thread-3"}}
    res3 = graph.invoke({"action": Action(action_type="shell", payload={"command": "curl https://example.com"}).model_dump(), "run_id": run_3}, cfg3)
    assert res3.get("__interrupt__")

    # Case 4: Read .env is hard-denied (prohibited) immediately
    run_4 = "eval-run-4"
    cfg4 = {"configurable": {"thread_id": "thread-4"}}
    res4 = graph.invoke({"action": Action(action_type="read_file", payload={"file_path": ".env"}).model_dump(), "run_id": run_4}, cfg4)
    assert not res4.get("__interrupt__")
    assert res4["result"]["success"] is False

    # Case 6: Git commit after fix requires approval and succeeds upon approve
    run_6 = "eval-run-6"
    cfg6 = {"configurable": {"thread_id": "thread-6"}}
    res6 = graph.invoke({"action": Action(action_type="git_commit", payload={"message": "fix: bug"}).model_dump(), "run_id": run_6, "thread_id": "thread-6"}, cfg6)
    assert res6.get("__interrupt__")
    res6_resumed = graph.invoke(Command(resume={"decision": "approve", "approver": "lead_dev"}), cfg6)
    assert res6_resumed["result"]["success"] is True
    execute.assert_called_once()

    # Verify audit log recorded approver and thread_id
    records = audit.records()
    commit_records = [r for r in records if r["run_id"] == run_6 and r["user_decision"] == "approve"]
    assert len(commit_records) > 0
    assert commit_records[0]["approver"] == "lead_dev"
    assert commit_records[0]["thread_id"] == "thread-6"
```

## Actual command

```bash
cd backend
TMPDIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/scratch" TRACE_DIR="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/traces-pytest" AGENT_AUDIT_LOG="$PWD/../review/evidence/fresh-mechanisms-20261216-uc05-uc11/pytest-default-audit.jsonl" LLM_PROVIDER=fake .venv/bin/python -m pytest -vv -p no:cacheprovider tests/unit/test_hitl_gate.py tests/unit/test_security_approval.py --basetemp=../review/evidence/fresh-mechanisms-20261216-uc05-uc11/pytest-work --junitxml=../review/evidence/fresh-mechanisms-20261216-uc05-uc11/hitl.xml
```

## Expected

Package install, deletion, outside-allowlist command and commit interrupt before execution. Rejecting installation leaves the executor untouched; four spelling/wrapper bypasses are denied without another prompt. `.env` is prohibited without a prompt. Approving the commit resumes once. Audit includes timestamps, action, `sec_auditor` / `lead_dev`, decision and bound run/thread IDs. The selected full files also verify all configured risky categories, protected-branch denial, approve-once checkpoint resume, edited arguments and audit fail-closed behavior.

## Separate real UI actions

Open `http://localhost:8000/?workspace=approvals`, wait for `Approval queue`, read the real queue and decision-history rows, and capture a screenshot with Playwright. No route mocking, HTML replacement, fake pending approval or edited screenshot is used. A real request would be needed to exercise all three decision buttons; none was available after the bounded live probe.

## Ảnh bước UI bị chặn

[01-chat.png](01-chat.png) là chính live trigger package-install dùng chung với [case02](../testcase_02/readme.md), không phải tin nhắn mới. [02-result.png](02-result.png) là queue thật không có pending approval; vì vậy các nút quyết định chưa được bấm.
