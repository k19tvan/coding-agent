"""End-to-end regression tests for UC-10 review fixes (F1, F2, F3)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from agent_system.core.config import config
from agent_system.core.llm.client import FakeLLM
from agent_system.core.redaction import REDACTED
from agent_system.core.security.audit_logger import AuditLogger, redact_payload
from agent_system.subagents.safe_refactor_agent.agent import (
    _ACTIVE_SESSIONS,
    SafeRefactorAgent,
    resume_safe_refactor,
)
from agent_system.subagents.safe_refactor_agent.contracts import (
    CandidateChange,
    RefactorRequest,
    RefactorStepPlan,
)
from agent_system.subagents.safe_refactor_agent.hitl_approval import DEFAULT_UC10_AUDIT_SUBDIR
from agent_system.subagents.safe_refactor_agent.transaction import (
    CHECKPOINT_AUTHOR_EMAIL,
    CHECKPOINT_AUTHOR_NAME,
    safe_rmtree,
)

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _offline_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "LLM_PROVIDER", "fake")


def _write_files(root: Path, files: dict[str, str | bytes]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            with path.open("w", encoding="utf-8", newline="") as fh:
                fh.write(content)


def _init_git_repo(
    tmp_path: Path,
    name: str,
    tracked_files: dict[str, str | bytes],
    untracked_files: dict[str, str | bytes] | None = None,
) -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _write_files(repo, tracked_files)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SystemRoot": os.environ.get("SystemRoot", "C:\\Windows"),
        "GIT_AUTHOR_NAME": CHECKPOINT_AUTHOR_NAME,
        "GIT_AUTHOR_EMAIL": CHECKPOINT_AUTHOR_EMAIL,
        "GIT_COMMITTER_NAME": CHECKPOINT_AUTHOR_NAME,
        "GIT_COMMITTER_EMAIL": CHECKPOINT_AUTHOR_EMAIL,
    }
    for args in (
        ["init", "-b", "main"],
        ["config", "user.name", CHECKPOINT_AUTHOR_NAME],
        ["config", "user.email", CHECKPOINT_AUTHOR_EMAIL],
        ["config", "core.autocrlf", "false"],
        ["add", "."],
        ["commit", "-m", "initial commit"],
    ):
        subprocess.run(
            ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *args],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
    if untracked_files:
        _write_files(repo, untracked_files)
    return repo


def _make_smoke_reexport_repo(tmp_path: Path, name: str = "smoke_pkg_repo") -> Path:
    return _init_git_repo(
        tmp_path,
        name,
        {
            "pkg/__init__.py": "from ._impl import _compute as compute\n",
            "pkg/_impl.py": "def _compute(x: int, y: int = 0) -> int:\n    return x\n",
            "tests/test_pkg.py": (
                "from pkg import compute\n\n\n"
                "def test_compute_smoke():\n"
                "    assert compute(1) == 1\n"
            ),
        },
    )


def _make_pricing_api_repo(tmp_path: Path, name: str = "pricing_api_repo") -> Path:
    return _init_git_repo(
        tmp_path,
        name,
        {
            "pricing.py": (
                "def calculate_discount(subtotal: float, rate: float) -> float:\n"
                "    if subtotal < 0:\n"
                "        raise ValueError('negative subtotal')\n"
                "    return round(subtotal * rate, 2)\n\n"
                "def quote(subtotal: float) -> float:\n"
                "    return round(subtotal - calculate_discount(subtotal, 0.1), 2)\n"
            ),
            "tests/test_pricing.py": (
                "from pricing import quote\n\n\n"
                "def test_quote():\n"
                "    assert quote(100.0) == 90.0\n"
            ),
        },
    )


def _plan_json(
    *,
    target_files: list[str],
    title: str = "Refactor target module",
    objective: str = "Apply refactor step",
    expected_api_change: bool = False,
) -> dict:
    return {
        "summary": title,
        "steps": [
            {
                "step_id": "step-1",
                "title": title,
                "objective": objective,
                "operation_kind": "patch",
                "target_files": target_files,
                "target_symbol": None,
                "new_symbol_name": None,
                "preconditions": ["baseline tests pass"],
                "postconditions": ["smoke tests pass"],
                "test_selector": None,
                "expected_api_change": expected_api_change,
                "rationale": objective,
            }
        ],
        "risks": [],
    }


def _patch_json(
    *,
    target_files: list[str],
    unified_diff: str,
    rationale: str = "Apply candidate patch",
) -> dict:
    return {
        "target_files": target_files,
        "unified_diff": unified_diff,
        "rationale": rationale,
        "allow_rename_test_updates": False,
    }


_DROP_Y_DIFF = (
    "--- a/pkg/_impl.py\n"
    "+++ b/pkg/_impl.py\n"
    "@@ -1,2 +1,2 @@\n"
    "-def _compute(x: int, y: int = 0) -> int:\n"
    "+def _compute(x: int) -> int:\n"
    "     return x\n"
)


# ---------------------------------------------------------------------------
# F1 E2E: Smoke test does NOT catch 2-arg call -> API guard & HITL enforce
# ---------------------------------------------------------------------------


class TestF1ReexportAPIGuardE2E:
    def test_smoke_test_misses_dropped_optional_param_blocked_by_api_guard(
        self, tmp_path: Path
    ) -> None:
        repo = _make_smoke_reexport_repo(tmp_path)
        orig_impl = (repo / "pkg" / "_impl.py").read_text(encoding="utf-8")

        fake_llm = FakeLLM(
            [
                _plan_json(
                    target_files=["pkg/_impl.py"],
                    title="Drop unused y parameter from _compute",
                    objective="Remove y=0 from _compute",
                ),
                _patch_json(
                    target_files=["pkg/_impl.py"],
                    unified_diff=_DROP_Y_DIFF,
                    rationale="Drop unused y parameter",
                ),
            ]
        )

        agent = SafeRefactorAgent(llm_client=fake_llm, audit_root=tmp_path)
        report = agent.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Simplify _compute by removing unused parameter",
                scope_paths=["pkg/_impl.py"],
                allow_api_change=False,
            )
        )

        assert report.status == "blocked"
        assert report.approvals == []
        assert report.final_diff == ""
        assert len(report.steps) == 1
        assert report.steps[0].status == "blocked"
        assert report.steps[0].post_tree_sha256 is None
        assert report.steps[0].api_check is not None
        assert report.steps[0].api_check.requires_approval is True
        assert report.steps[0].api_check.has_breaking_changes is True
        assert (repo / "pkg" / "_impl.py").read_text(encoding="utf-8") == orig_impl

    def test_smoke_test_reexport_break_with_allow_api_change_reject_and_approve(
        self, tmp_path: Path
    ) -> None:
        # 1) Reject branch
        repo_rej = _make_smoke_reexport_repo(tmp_path, "smoke_rej_repo")
        orig_impl_rej = (repo_rej / "pkg" / "_impl.py").read_text(encoding="utf-8")
        agent_rej = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(
                        target_files=["pkg/_impl.py"],
                        title="Drop y from _compute",
                        expected_api_change=True,
                    ),
                    _patch_json(target_files=["pkg/_impl.py"], unified_diff=_DROP_Y_DIFF),
                ]
            ),
            audit_root=tmp_path,
        )
        paused_rej = agent_rej.run(
            RefactorRequest(
                repo_path=str(repo_rej),
                goal="Change public compute signature via _compute",
                scope_paths=["pkg/_impl.py"],
                allow_api_change=True,
                thread_id="f1-e2e-reject",
                run_id="f1-e2e-reject-run",
            )
        )
        assert paused_rej.status == "awaiting_approval"
        assert paused_rej.pending_approval is not None
        assert paused_rej.pending_approval.action_type == "api_change"
        assert paused_rej.api_invariants is not None
        assert paused_rej.api_invariants.invariant_status == "changed"

        rejected = agent_rej.resume(
            "f1-e2e-reject",
            {
                "thread_id": "f1-e2e-reject",
                "run_id": "f1-e2e-reject-run",
                "request_id": paused_rej.pending_approval.request_id,
                "decision": "reject",
                "approver": "api-reviewer",
            },
        )
        assert rejected.status == "rejected"
        assert rejected.final_diff == ""
        assert (repo_rej / "pkg" / "_impl.py").read_text(encoding="utf-8") == orig_impl_rej
        rej_records = AuditLogger(rejected.audit_log_path).records()
        assert any(r.get("user_decision") == "reject" for r in rej_records)

        # 2) Approve branch
        repo_app = _make_smoke_reexport_repo(tmp_path, "smoke_app_repo")
        agent_app = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(
                        target_files=["pkg/_impl.py"],
                        title="Drop y from _compute",
                        expected_api_change=True,
                    ),
                    _patch_json(target_files=["pkg/_impl.py"], unified_diff=_DROP_Y_DIFF),
                ]
            ),
            audit_root=tmp_path,
        )
        paused_app = agent_app.run(
            RefactorRequest(
                repo_path=str(repo_app),
                goal="Change public compute signature via _compute",
                scope_paths=["pkg/_impl.py"],
                allow_api_change=True,
                thread_id="f1-e2e-approve",
                run_id="f1-e2e-approve-run",
            )
        )
        assert paused_app.status == "awaiting_approval"
        assert paused_app.pending_approval is not None
        assert paused_app.pending_approval.action_type == "api_change"
        assert paused_app.api_invariants is not None
        assert paused_app.api_invariants.invariant_status == "changed"

        completed = agent_app.resume(
            "f1-e2e-approve",
            {
                "thread_id": "f1-e2e-approve",
                "run_id": "f1-e2e-approve-run",
                "request_id": paused_app.pending_approval.request_id,
                "decision": "approve",
                "approver": "api-reviewer",
            },
        )
        assert completed.status == "completed", completed.reason
        assert completed.api_invariants is not None
        assert completed.api_invariants.invariant_status == "changed"
        assert completed.api_invariants.has_breaking_changes is True
        assert completed.final_tests is not None and completed.final_tests.success is True
        assert agent_app.node_call_counts["init_and_baseline"] == 1
        assert agent_app.node_call_counts["plan_steps"] == 1
        app_records = AuditLogger(completed.audit_log_path).records()
        assert any(
            r.get("executed_status") == "authorized" and r.get("approver") == "api-reviewer"
            for r in app_records
        )

    @pytest.mark.parametrize("mode", ["cycle", "star_without_all"])
    def test_cycle_or_unresolvable_local_star_returns_inconclusive_before_mutation(
        self, tmp_path: Path, mode: str
    ) -> None:
        if mode == "cycle":
            repo = _init_git_repo(
                tmp_path,
                "cycle_e2e_repo",
                {
                    "pkg/__init__.py": "from ._a import ping\n",
                    "pkg/_a.py": "def ping() -> int:\n    return 1\n",
                    "pkg/_b.py": "def pong() -> int:\n    return 2\n",
                    "tests/test_pkg.py": (
                        "from pkg import ping\n\n\ndef test_ping():\n    assert ping() == 1\n"
                    ),
                },
            )
            diff = (
                "--- a/pkg/_a.py\n"
                "+++ b/pkg/_a.py\n"
                "@@ -1,2 +1 @@\n"
                "-def ping() -> int:\n"
                "-    return 1\n"
                "+from ._b import ping\n"
                "--- a/pkg/_b.py\n"
                "+++ b/pkg/_b.py\n"
                "@@ -1,2 +1 @@\n"
                "-def pong() -> int:\n"
                "-    return 2\n"
                "+from ._a import ping\n"
            )
            targets = ["pkg/_a.py", "pkg/_b.py"]
        else:
            repo = _init_git_repo(
                tmp_path,
                "star_e2e_repo",
                {
                    "pkg/__init__.py": "from ._dyn import ping\n",
                    "pkg/_dyn.py": "def ping() -> int:\n    return 1\n",
                    "tests/test_pkg.py": (
                        "from pkg import ping\n\n\ndef test_ping():\n    assert ping() == 1\n"
                    ),
                },
            )
            diff = (
                "--- a/pkg/__init__.py\n"
                "+++ b/pkg/__init__.py\n"
                "@@ -1 +1 @@\n"
                "-from ._dyn import ping\n"
                "+from ._dyn import *\n"
            )
            targets = ["pkg/__init__.py"]

        agent = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(target_files=targets, title="Introduce unresolved export"),
                    _patch_json(target_files=targets, unified_diff=diff),
                ]
            ),
            audit_root=tmp_path,
        )
        report = agent.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Refactor pkg exports",
                scope_paths=targets,
                allow_api_change=True,
            )
        )

        assert report.status == "inconclusive"
        assert report.final_diff == ""
        assert len(report.steps) == 1
        assert report.steps[0].status == "inconclusive"
        assert report.steps[0].post_tree_sha256 is None
        assert report.steps[0].api_check is not None
        assert report.steps[0].api_check.invariant_status == "unknown"


# ---------------------------------------------------------------------------
# F2 E2E: Agent Rollback + Cross-Process SQLite Resume with initial_untracked
# ---------------------------------------------------------------------------


class TestF2AgentRollbackAndSQLiteResumeE2E:
    def test_two_step_agent_rollback_preserves_step1_removes_new_tmp_and_restores_draft(
        self, tmp_path: Path
    ) -> None:
        repo = _init_git_repo(
            tmp_path,
            "two_step_untracked_repo",
            {
                "mod_a.py": (
                    "def compute_a(values):\n"
                    "    if not values:\n"
                    '        raise ValueError("empty")\n'
                    "    total = 0\n"
                    "    for v in values:\n"
                    "        if v < 0:\n"
                    '            raise ValueError("negative")\n'
                    "        total += v * 2\n"
                    "    return total\n"
                ),
                "mod_b.py": (
                    "def compute_b(values):\n"
                    "    if not values:\n"
                    '        raise ValueError("empty")\n'
                    "    total = 0\n"
                    "    for v in values:\n"
                    "        total += v + 1\n"
                    "    return total\n"
                ),
                "tests/test_mods.py": (
                    "import pytest\n"
                    "from mod_a import compute_a\n"
                    "from mod_b import compute_b\n\n\n"
                    "def test_mod_a():\n"
                    "    assert compute_a([1, 2, 3]) == 12\n\n\n"
                    "def test_mod_b():\n"
                    "    assert compute_b([1, 2, 3]) == 9\n"
                ),
            },
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )

        def proposer(step: RefactorStepPlan, workspace, staging_root: Path) -> CandidateChange:
            if step.step_id == "step-1":
                diff = (
                    "--- a/mod_a.py\n"
                    "+++ b/mod_a.py\n"
                    "@@ -1,9 +1,13 @@\n"
                    "+def _validate_nonempty(values):\n"
                    "+    if not values:\n"
                    '+        raise ValueError("empty")\n'
                    "+\n"
                    "+\n"
                    " def compute_a(values):\n"
                    "-    if not values:\n"
                    '-        raise ValueError("empty")\n'
                    "+    _validate_nonempty(values)\n"
                    "     total = 0\n"
                    "     for v in values:\n"
                    "         if v < 0:\n"
                    '             raise ValueError("negative")\n'
                    "         total += v * 2\n"
                    "     return total\n"
                )
                return CandidateChange(
                    step_id=step.step_id,
                    operation_kind="patch",
                    target_files=["mod_a.py"],
                    unified_diff=diff,
                    rationale="Extract private helper in mod_a.py",
                )

            # Simulate step 2 mutating draft.py and creating new_tmp.py while breaking mod_b.py
            (workspace.root / "draft.py").write_bytes(b"BROKEN = 2\n")
            (workspace.root / "new_tmp.py").write_text("TEMP = 1\n", encoding="utf-8")
            bad_diff = (
                "--- a/mod_b.py\n"
                "+++ b/mod_b.py\n"
                "@@ -4,4 +4,4 @@\n"
                "     total = 0\n"
                "     for v in values:\n"
                "-        total += v + 1\n"
                "+        total += v + 99\n"
                "     return total\n"
            )
            return CandidateChange(
                step_id=step.step_id,
                operation_kind="patch",
                target_files=["mod_b.py"],
                unified_diff=bad_diff,
                rationale="Faulty step 2 edit on mod_b.py",
            )

        agent = SafeRefactorAgent(step_proposer=proposer, audit_root=tmp_path)
        report = agent.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Multi-step refactor of mod_a and mod_b",
                scope_paths=["mod_a.py", "mod_b.py"],
                allow_api_change=False,
                keep_workspace=True,
            )
        )
        ws_root = Path(report.owned_workspace_path) if report.owned_workspace_path else None
        try:
            assert report.status == "reverted"
            assert len(report.steps) == 2
            assert report.steps[0].status == "verified"
            assert report.steps[1].status == "reverted"
            rb = report.steps[1].rollback
            assert rb is not None
            assert rb.recovery_status == "reverted"
            assert rb.inventory_verified is True
            assert rb.api_verified is True
            assert rb.tests_verified is True
            assert rb.preserved_initial_untracked == ["draft.py"]
            assert "new_tmp.py" in rb.removed_untracked_files

            assert ws_root is not None
            assert "_validate_nonempty" in (ws_root / "mod_a.py").read_text(encoding="utf-8")
            assert "v + 99" not in (ws_root / "mod_b.py").read_text(encoding="utf-8")
            assert not (ws_root / "new_tmp.py").exists()
            assert (ws_root / "draft.py").read_bytes() == b"ORIGINAL = 1\n"
            assert (repo / "draft.py").read_bytes() == b"ORIGINAL = 1\n"
        finally:
            if ws_root is not None:
                safe_rmtree(ws_root.parent)

    def test_cross_process_sqlite_hitl_resume_rollback_restores_initial_untracked(
        self, tmp_path: Path
    ) -> None:
        repo = _init_git_repo(
            tmp_path,
            "sqlite_resume_rollback_repo",
            {
                "mod_a.py": "def compute_a(x: int) -> int:\n    return x * 2\n",
                "tests/test_mods.py": (
                    "from mod_a import compute_a\n\n\n"
                    "def test_mod_a():\n"
                    "    assert compute_a(3) == 6\n"
                ),
            },
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )
        db_path = tmp_path / "uc10_f2_resume.db"
        thread_id = "f2-sqlite-resume-rollback"
        run_id = "f2-sqlite-resume-rollback-run"

        breaking_bad_diff = (
            "--- a/mod_a.py\n"
            "+++ b/mod_a.py\n"
            "@@ -1,2 +1,2 @@\n"
            "-def compute_a(x: int) -> int:\n"
            "-    return x * 2\n"
            "+def compute_a(x: int, scale: int = 9) -> int:\n"
            "+    return x * scale\n"
            "--- a/draft.py\n"
            "+++ b/draft.py\n"
            "@@ -1 +1 @@\n"
            "-ORIGINAL = 1\n"
            "+BROKEN = 2\n"
        )

        agent1 = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(
                        target_files=["mod_a.py", "draft.py"],
                        title="Change compute_a and touch draft",
                        expected_api_change=True,
                    ),
                    _patch_json(
                        target_files=["mod_a.py", "draft.py"],
                        unified_diff=breaking_bad_diff,
                    ),
                ]
            ),
            audit_root=tmp_path,
        )
        paused = agent1.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Change public API of compute_a",
                scope_paths=[],
                allow_api_change=True,
                thread_id=thread_id,
                run_id=run_id,
                checkpoint_db_path=str(db_path),
                keep_workspace=True,
            )
        )
        assert paused.status == "awaiting_approval"
        assert paused.pending_approval is not None
        ws_root = Path(paused.owned_workspace_path) if paused.owned_workspace_path else None

        try:
            # Simulate a fresh process: drop in-memory session state and resume via SQLite DB
            _ACTIVE_SESSIONS.clear()
            agent2 = SafeRefactorAgent(audit_root=tmp_path)
            resumed = agent2.resume(
                thread_id,
                {
                    "thread_id": thread_id,
                    "run_id": run_id,
                    "request_id": paused.pending_approval.request_id,
                    "decision": "approve",
                    "approver": "sqlite-lead",
                },
                checkpoint_db_path=db_path,
            )

            assert resumed.status == "reverted"
            assert len(resumed.steps) == 1
            rb = resumed.steps[0].rollback
            assert rb is not None
            assert rb.recovery_status == "reverted"
            assert rb.inventory_verified is True
            assert rb.preserved_initial_untracked == ["draft.py"]
            assert ws_root is not None
            assert (ws_root / "draft.py").read_bytes() == b"ORIGINAL = 1\n"
            assert (ws_root / "mod_a.py").read_text(encoding="utf-8") == (
                "def compute_a(x: int) -> int:\n    return x * 2\n"
            )
            assert (repo / "draft.py").read_bytes() == b"ORIGINAL = 1\n"
        finally:
            _ACTIVE_SESSIONS.clear()
            if ws_root is not None:
                safe_rmtree(ws_root.parent)


# ---------------------------------------------------------------------------
# F3 E2E: Default Audit Retention with keep_workspace=False & audit_log_path=None
# ---------------------------------------------------------------------------


class TestF3DefaultAuditRetentionE2E:
    @pytest.mark.parametrize("use_os_temp_default", [False, True], ids=["audit_root_tmp", "os_temp_default"])
    def test_approve_completed_retains_default_audit_after_workspace_cleanup(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, use_os_temp_default: bool
    ) -> None:
        repo = _make_pricing_api_repo(tmp_path, f"pricing_app_{use_os_temp_default}")
        thread_id = f"f3-approve-{use_os_temp_default}"
        run_id = f"f3-approve-run-{use_os_temp_default}"

        if use_os_temp_default:
            monkeypatch.delenv("UC10_AUDIT_ROOT", raising=False)
            agent = SafeRefactorAgent()
        else:
            agent = SafeRefactorAgent(audit_root=tmp_path)

        audit_file_to_clean: Path | None = None
        try:
            paused = agent.run(
                RefactorRequest(
                    repo_path=str(repo),
                    goal="Change public API signature of calculate_discount to add parameter mode",
                    scope_paths=["pricing.py"],
                    allow_api_change=True,
                    thread_id=thread_id,
                    run_id=run_id,
                    keep_workspace=False,
                    audit_log_path=None,
                )
            )
            assert paused.status == "awaiting_approval"
            assert paused.pending_approval is not None
            assert paused.owned_workspace_path is not None
            paused_ws = Path(paused.owned_workspace_path)
            assert paused.audit_log_path is not None
            audit_file_to_clean = Path(paused.audit_log_path)

            if use_os_temp_default:
                expected_dir = (Path(tempfile.gettempdir()) / DEFAULT_UC10_AUDIT_SUBDIR).resolve()
                assert audit_file_to_clean.resolve().parent == expected_dir

            completed = agent.resume(
                thread_id,
                {
                    "thread_id": thread_id,
                    "run_id": run_id,
                    "request_id": paused.pending_approval.request_id,
                    "decision": "approve",
                    "approver": "audit-lead",
                },
            )

            assert completed.status == "completed", completed.reason
            assert completed.owned_workspace_path is None
            assert not paused_ws.exists()
            assert not paused_ws.parent.exists()
            assert completed.audit_log_path == paused.audit_log_path
            assert Path(completed.audit_log_path).is_file()

            records = AuditLogger(completed.audit_log_path).records()
            assert len(records) >= 2
            auth = [r for r in records if r.get("executed_status") == "authorized"]
            assert len(auth) == 1
            assert auth[0]["approver"] == "audit-lead"
            assert auth[0]["user_decision"] == "approve"
            assert auth[0]["run_id"] == run_id
            assert auth[0]["thread_id"] == thread_id
        finally:
            if use_os_temp_default and audit_file_to_clean is not None and audit_file_to_clean.exists():
                audit_file_to_clean.unlink()

    def test_reject_retains_default_audit_after_workspace_cleanup(self, tmp_path: Path) -> None:
        repo = _make_pricing_api_repo(tmp_path, "pricing_rej")
        agent = SafeRefactorAgent(audit_root=tmp_path)
        thread_id = "f3-reject-thread"
        run_id = "f3-reject-run"

        paused = agent.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Change public API signature of calculate_discount to add parameter mode",
                scope_paths=["pricing.py"],
                allow_api_change=True,
                thread_id=thread_id,
                run_id=run_id,
                keep_workspace=False,
                audit_log_path=None,
            )
        )
        assert paused.status == "awaiting_approval"
        assert paused.pending_approval is not None
        paused_ws = Path(paused.owned_workspace_path)

        rejected = agent.resume(
            thread_id,
            {
                "thread_id": thread_id,
                "run_id": run_id,
                "request_id": paused.pending_approval.request_id,
                "decision": "reject",
                "approver": "sec-reviewer",
            },
        )
        assert rejected.status == "rejected"
        assert rejected.owned_workspace_path is None
        assert not paused_ws.exists()
        assert not paused_ws.parent.exists()
        assert rejected.audit_log_path is not None
        assert Path(rejected.audit_log_path).is_file()

        records = AuditLogger(rejected.audit_log_path).records()
        assert any(
            r.get("user_decision") == "reject" and r.get("approver") == "sec-reviewer"
            for r in records
        )

    def test_edit_reapproval_and_post_approve_rollback_retain_complete_audit_chain(
        self, tmp_path: Path
    ) -> None:
        # 1) Edit / Reapproval chain
        repo_edit = _make_pricing_api_repo(tmp_path, "pricing_edit_chain")
        agent_edit = SafeRefactorAgent(audit_root=tmp_path)
        tid_edit = "f3-edit-chain"
        rid_edit = "f3-edit-chain-run"

        paused_edit = agent_edit.run(
            RefactorRequest(
                repo_path=str(repo_edit),
                goal="Change public API signature of calculate_discount to add parameter mode",
                scope_paths=["pricing.py"],
                allow_api_change=True,
                thread_id=tid_edit,
                run_id=rid_edit,
                keep_workspace=False,
                audit_log_path=None,
            )
        )
        assert paused_edit.status == "awaiting_approval"
        assert paused_edit.pending_approval is not None
        paused_ws_edit = Path(paused_edit.owned_workspace_path)

        edited_diff = (
            "--- a/pricing.py\n"
            "+++ b/pricing.py\n"
            "@@ -1,4 +1,4 @@\n"
            "-def calculate_discount(subtotal: float, rate: float) -> float:\n"
            "+def calculate_discount(subtotal: float, rate: float, region: str | None = None) -> float:\n"
            "     if subtotal < 0:\n"
            "         raise ValueError('negative subtotal')\n"
            "     return round(subtotal * rate, 2)\n"
        )
        repaused = agent_edit.resume(
            tid_edit,
            {
                "thread_id": tid_edit,
                "run_id": rid_edit,
                "request_id": paused_edit.pending_approval.request_id,
                "decision": "edit",
                "approver": "tech-lead",
                "edited_payload": {"unified_diff": edited_diff},
            },
        )
        assert repaused.status == "awaiting_approval"
        assert repaused.pending_approval is not None
        assert repaused.pending_approval.request_id != paused_edit.pending_approval.request_id

        completed_edit = agent_edit.resume(
            tid_edit,
            {
                "thread_id": tid_edit,
                "run_id": rid_edit,
                "request_id": repaused.pending_approval.request_id,
                "decision": "approve",
                "approver": "tech-lead",
            },
        )
        assert completed_edit.status == "completed", completed_edit.reason
        assert completed_edit.owned_workspace_path is None
        assert not paused_ws_edit.exists()
        assert Path(completed_edit.audit_log_path).is_file()
        edit_records = [
            r
            for r in AuditLogger(completed_edit.audit_log_path).records()
            if r.get("action_type") == "api_change"
        ]
        assert [r["executed_status"] for r in edit_records] == [
            "pending",
            "reapproval_required",
            "pending",
            "authorized",
        ]

        # 2) Post-approve rollback retains audit chain
        repo_rb = _make_pricing_api_repo(tmp_path, "pricing_post_approve_rb")
        bad_api_diff = (
            "--- a/pricing.py\n"
            "+++ b/pricing.py\n"
            "@@ -1,4 +1,4 @@\n"
            "-def calculate_discount(subtotal: float, rate: float) -> float:\n"
            "+def calculate_discount(subtotal: float, rate: float, bonus: float = 99.0) -> float:\n"
            "     if subtotal < 0:\n"
            "         raise ValueError('negative subtotal')\n"
            "-    return round(subtotal * rate, 2)\n"
            "+    return round(subtotal * rate + bonus, 2)\n"
        )
        agent_rb = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(
                        target_files=["pricing.py"],
                        title="Add bonus parameter to calculate_discount",
                        expected_api_change=True,
                    ),
                    _patch_json(target_files=["pricing.py"], unified_diff=bad_api_diff),
                ]
            ),
            audit_root=tmp_path,
        )
        tid_rb = "f3-post-approve-rb"
        rid_rb = "f3-post-approve-rb-run"
        paused_rb = agent_rb.run(
            RefactorRequest(
                repo_path=str(repo_rb),
                goal="Add bonus parameter to calculate_discount",
                scope_paths=["pricing.py"],
                allow_api_change=True,
                thread_id=tid_rb,
                run_id=rid_rb,
                keep_workspace=False,
                audit_log_path=None,
            )
        )
        assert paused_rb.status == "awaiting_approval"
        assert paused_rb.pending_approval is not None
        paused_ws_rb = Path(paused_rb.owned_workspace_path)

        reverted = agent_rb.resume(
            tid_rb,
            {
                "thread_id": tid_rb,
                "run_id": rid_rb,
                "request_id": paused_rb.pending_approval.request_id,
                "decision": "approve",
                "approver": "rb-reviewer",
            },
        )
        assert reverted.status == "reverted"
        assert reverted.owned_workspace_path is None
        assert not paused_ws_rb.exists()
        assert Path(reverted.audit_log_path).is_file()
        rb_records = [
            r
            for r in AuditLogger(reverted.audit_log_path).records()
            if r.get("action_type") == "api_change"
        ]
        assert [r["executed_status"] for r in rb_records] == ["pending", "authorized"]

    def test_cross_process_cli_sqlite_pause_resume_with_uc10_audit_root(
        self, tmp_path: Path
    ) -> None:
        repo = _make_pricing_api_repo(tmp_path, "cli_default_audit_repo")
        audit_root = tmp_path / "cli_audit_root"
        db_path = tmp_path / "cli_default_audit.db"
        thread_id = "f3-cli-cross-proc"

        env = dict(os.environ)
        env["LLM_PROVIDER"] = "fake"
        env["UC10_AUDIT_ROOT"] = str(audit_root)

        proc1 = subprocess.run(
            [
                sys.executable,
                "-m",
                "agent_system.subagents.safe_refactor_agent",
                "--repo-path",
                str(repo),
                "--goal",
                "Change public API signature of calculate_discount to add parameter mode",
                "--scope",
                "pricing.py",
                "--allow-api-change",
                "--thread-id",
                thread_id,
                "--checkpoint-db",
                str(db_path),
                "--json",
            ],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc1.returncode == 2, proc1.stderr
        paused = json.loads(proc1.stdout)
        assert paused["status"] == "awaiting_approval"
        assert paused["audit_log_path"] is not None
        audit_path = Path(paused["audit_log_path"])
        assert audit_path.resolve().parent == audit_root.resolve()
        paused_ws = Path(paused["owned_workspace_path"])
        assert paused_ws.exists()

        proc2 = subprocess.run(
            [
                sys.executable,
                "-m",
                "agent_system.subagents.safe_refactor_agent",
                "--resume",
                thread_id,
                "--checkpoint-db",
                str(db_path),
                "--decision",
                "approve",
                "--approver",
                "cli-rev",
                "--json",
            ],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc2.returncode == 0, proc2.stderr
        resumed = json.loads(proc2.stdout)
        assert resumed["status"] == "completed"
        assert resumed["owned_workspace_path"] is None
        assert not paused_ws.exists()
        assert not paused_ws.parent.exists()
        assert resumed["audit_log_path"] == paused["audit_log_path"]
        assert audit_path.is_file()

        records = [
            r
            for r in AuditLogger(audit_path).records()
            if r.get("action_type") == "api_change"
        ]
        assert [r["executed_status"] for r in records] == ["pending", "authorized"]
        assert records[1]["approver"] == "cli-rev"
        assert records[1]["user_decision"] == "approve"

    def test_explicit_audit_log_retained_and_secrets_and_canaries_redacted(
        self, tmp_path: Path
    ) -> None:
        # 1) redact_payload strips secrets directly
        redacted = redact_payload(
            {
                "api_key": "super-secret-value",
                "token": "tok-12345",
                "nested": [
                    "Authorization: Bearer abcdef123456",
                    "API_KEY=inline_secret_value_999",
                    "sk-projSecretKey1234567890",
                ],
            }
        )
        serialized = json.dumps(redacted)
        assert "super-secret-value" not in serialized
        assert "tok-12345" not in serialized
        assert "abcdef123456" not in serialized
        assert "inline_secret_value_999" not in serialized
        assert "sk-projSecretKey1234567890" not in serialized
        assert REDACTED in serialized

        # 2) Explicit audit_log_path survives keep_workspace=False and scrubs secrets/canaries
        repo = _init_git_repo(
            tmp_path,
            "explicit_audit_redact_repo",
            {
                "README.md": "Docs\nCANARY_SECRET_TOKEN_987654\nAPI_KEY=readme_secret_val\n",
                "pricing.py": (
                    "def calculate_discount(subtotal: float, rate: float) -> float:\n"
                    "    return round(subtotal * rate, 2)\n"
                ),
                "tests/test_pricing.py": (
                    "from pricing import calculate_discount\n\n\n"
                    "def test_calc():\n"
                    "    assert calculate_discount(100.0, 0.1) == 10.0\n"
                ),
            },
        )
        explicit_audit = tmp_path / "explicit_audit.jsonl"
        diff_with_secret = (
            "--- a/pricing.py\n"
            "+++ b/pricing.py\n"
            "@@ -1,2 +1,3 @@\n"
            "-def calculate_discount(subtotal: float, rate: float) -> float:\n"
            "+def calculate_discount(subtotal: float, rate: float, mode: str = 'std') -> float:\n"
            "+    # Bearer secret_bearer_token_xyz API_KEY=diff_secret_val\n"
            "     return round(subtotal * rate, 2)\n"
        )
        agent = SafeRefactorAgent(
            llm_client=FakeLLM(
                [
                    _plan_json(
                        target_files=["pricing.py"],
                        title="Add mode parameter",
                        expected_api_change=True,
                    ),
                    _patch_json(
                        target_files=["pricing.py"],
                        unified_diff=diff_with_secret,
                        rationale="Add mode parameter API_KEY=rationale_secret_val",
                    ),
                ]
            )
        )
        paused = agent.run(
            RefactorRequest(
                repo_path=str(repo),
                goal="Add mode parameter to calculate_discount",
                scope_paths=["pricing.py"],
                allow_api_change=True,
                thread_id="f3-explicit-redact",
                run_id="f3-explicit-redact-run",
                audit_log_path=str(explicit_audit),
                keep_workspace=False,
            )
        )
        assert paused.status == "awaiting_approval"
        assert paused.pending_approval is not None
        paused_ws = Path(paused.owned_workspace_path)

        completed = agent.resume(
            "f3-explicit-redact",
            {
                "thread_id": "f3-explicit-redact",
                "run_id": "f3-explicit-redact-run",
                "request_id": paused.pending_approval.request_id,
                "decision": "approve",
                "approver": "sec-lead",
            },
        )
        assert completed.status == "completed", completed.reason
        assert completed.owned_workspace_path is None
        assert not paused_ws.exists()
        assert explicit_audit.is_file()

        raw_audit_text = explicit_audit.read_text(encoding="utf-8")
        assert "secret_bearer_token_xyz" not in raw_audit_text
        assert "diff_secret_val" not in raw_audit_text
        assert REDACTED in raw_audit_text

        report_json = completed.model_dump_json()
        assert "CANARY_SECRET_TOKEN_987654" not in report_json
        assert "readme_secret_val" not in report_json
