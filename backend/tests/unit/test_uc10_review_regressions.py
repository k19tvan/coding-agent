"""Unit regression tests for UC-10 review fixes (F1 API guard, F2 preimage rollback, F3 audit path)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from agent_system.analysis import PublicAPISnapshot
from agent_system.core.security.audit_logger import AuditLogError
from agent_system.subagents.safe_refactor_agent.api_guard import (
    discover_api_surface_paths,
    evaluate_api_invariant,
    snapshot_workspace_api,
)
from agent_system.subagents.safe_refactor_agent.hitl_approval import (
    DEFAULT_UC10_AUDIT_SUBDIR,
    resolve_default_audit_path,
)
from agent_system.subagents.safe_refactor_agent.transaction import (
    CHECKPOINT_AUTHOR_EMAIL,
    CHECKPOINT_AUTHOR_NAME,
    OwnedRefactorWorkspace,
    safe_rmtree,
)

EXPECTED_GIT_IDENTITY = (
    f"{CHECKPOINT_AUTHOR_NAME}|{CHECKPOINT_AUTHOR_EMAIL}|"
    f"{CHECKPOINT_AUTHOR_NAME}|{CHECKPOINT_AUTHOR_EMAIL}"
)


def _write_files(root: Path, files: dict[str, str | bytes]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            with path.open("w", encoding="utf-8", newline="") as fh:
                fh.write(content)


def _git(repo: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SystemRoot": os.environ.get("SystemRoot", "C:\\Windows"),
        "GIT_AUTHOR_NAME": CHECKPOINT_AUTHOR_NAME,
        "GIT_AUTHOR_EMAIL": CHECKPOINT_AUTHOR_EMAIL,
        "GIT_COMMITTER_NAME": CHECKPOINT_AUTHOR_NAME,
        "GIT_COMMITTER_EMAIL": CHECKPOINT_AUTHOR_EMAIL,
    }
    proc = subprocess.run(
        ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "core.quotepath=false", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        check=True,
    )
    return proc.stdout.strip()


def _create_git_repo(
    tmp_path: Path,
    name: str,
    tracked_files: dict[str, str | bytes],
    untracked_files: dict[str, str | bytes] | None = None,
) -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _write_files(repo, tracked_files)
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.name", CHECKPOINT_AUTHOR_NAME)
    _git(repo, "config", "user.email", CHECKPOINT_AUTHOR_EMAIL)
    _git(repo, "config", "core.autocrlf", "false")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    if untracked_files:
        _write_files(repo, untracked_files)
    return repo


def _make_link(target: Path, link_path: Path) -> None:
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        import _winapi

        if target.is_dir():
            _winapi.CreateJunction(str(target), str(link_path))
        else:
            os.symlink(target, link_path)
    else:
        os.symlink(target, link_path)


# ---------------------------------------------------------------------------
# F1: Public API Re-Export & Facade Resolution (api_guard.py)
# ---------------------------------------------------------------------------


class TestF1PublicAPIReexportAndFacadeResolution:
    def test_alias_from_private_module_signature_break_detected(self, tmp_path: Path) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._impl import _compute as compute\n",
                "pkg/_impl.py": "def _compute(x: int, y: int = 0) -> int:\n    return x + y\n",
            },
        )
        _write_files(
            after,
            {
                "pkg/__init__.py": "from ._impl import _compute as compute\n",
                "pkg/_impl.py": "def _compute(x: int) -> int:\n    return x\n",
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after),
            workspace_before=before,
            workspace_after=after,
        )

        assert result.invariant_status == "changed"
        assert result.requires_approval is True
        assert result.has_breaking_changes is True
        assert any(
            c.classification == "breaking"
            and c.file_path == "pkg/__init__.py"
            and "compute" in c.symbol
            for c in result.breaking_changes
        )

    @pytest.mark.parametrize(
        "mutated_core_fn",
        [
            "def _core_fn(a: int) -> int:\n    return a\n",
            "def _core_fn(z: int, b: int = 1) -> int:\n    return z + b\n",
            "def _core_fn(a: int, *, b: int) -> int:\n    return a + b\n",
        ],
        ids=["dropped_optional_param", "renamed_param", "kwonly_required_param"],
    )
    def test_relative_imports_and_multihop_reexport_chain(
        self, tmp_path: Path, mutated_core_fn: str
    ) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        chain_files = {
            "pkg/__init__.py": "from .facade import public_fn\n",
            "pkg/facade.py": "from ._mid import _inner_fn as public_fn\n",
            "pkg/_mid.py": "from ._impl import _core_fn as _inner_fn\n",
            "pkg/_impl.py": "def _core_fn(a: int, b: int = 1) -> int:\n    return a + b\n",
        }
        _write_files(before, chain_files)
        _write_files(after, {**chain_files, "pkg/_impl.py": mutated_core_fn})

        surface = discover_api_surface_paths(before, ["pkg/_impl.py"])
        for expected in ("pkg/_impl.py", "pkg/_mid.py", "pkg/facade.py", "pkg/__init__.py"):
            assert expected in surface

        result = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after),
            workspace_before=before,
            workspace_after=after,
        )
        assert result.invariant_status == "changed"
        assert result.requires_approval is True
        assert result.has_breaking_changes is True
        assert any(c.classification == "breaking" for c in result.breaking_changes)

    def test_exported_private_class_breaking_and_private_method_preserved(
        self, tmp_path: Path
    ) -> None:
        base_init = "from ._models import _Widget as Widget\n"
        base_models = (
            "class _Widget:\n"
            "    def __init__(self, name: str) -> None:\n"
            "        self.name = name\n\n"
            "    def step(self, count: int = 1) -> int:\n"
            "        return self._internal() + count\n\n"
            "    def _internal(self) -> int:\n"
            "        return 1\n"
        )

        # 1) Adding required param to _Widget.__init__ -> changed / breaking
        before_1 = tmp_path / "b1"
        after_1 = tmp_path / "a1"
        _write_files(before_1, {"pkg/__init__.py": base_init, "pkg/_models.py": base_models})
        _write_files(
            after_1,
            {
                "pkg/__init__.py": base_init,
                "pkg/_models.py": base_models.replace(
                    "def __init__(self, name: str) -> None:",
                    "def __init__(self, name: str, mode: str) -> None:",
                ),
            },
        )
        res_init = evaluate_api_invariant(
            snapshot_workspace_api(before_1),
            snapshot_workspace_api(after_1),
            workspace_before=before_1,
            workspace_after=after_1,
        )
        assert res_init.invariant_status == "changed"
        assert res_init.requires_approval is True
        assert res_init.has_breaking_changes is True

        # 2) Breaking public method Widget.step -> changed / breaking
        before_2 = tmp_path / "b2"
        after_2 = tmp_path / "a2"
        _write_files(before_2, {"pkg/__init__.py": base_init, "pkg/_models.py": base_models})
        _write_files(
            after_2,
            {
                "pkg/__init__.py": base_init,
                "pkg/_models.py": base_models.replace(
                    "def step(self, count: int = 1) -> int:",
                    "def step(self, count: int) -> int:",
                ),
            },
        )
        res_step = evaluate_api_invariant(
            snapshot_workspace_api(before_2),
            snapshot_workspace_api(after_2),
            workspace_before=before_2,
            workspace_after=after_2,
        )
        assert res_step.invariant_status == "changed"
        assert res_step.requires_approval is True
        assert res_step.has_breaking_changes is True

        # 3) Removing private helper method _internal on _Widget -> preserved
        before_3 = tmp_path / "b3"
        after_3 = tmp_path / "a3"
        _write_files(before_3, {"pkg/__init__.py": base_init, "pkg/_models.py": base_models})
        _write_files(
            after_3,
            {
                "pkg/__init__.py": base_init,
                "pkg/_models.py": (
                    "class _Widget:\n"
                    "    def __init__(self, name: str) -> None:\n"
                    "        self.name = name\n\n"
                    "    def step(self, count: int = 1) -> int:\n"
                    "        return 1 + count\n"
                ),
            },
        )
        res_priv = evaluate_api_invariant(
            snapshot_workspace_api(before_3),
            snapshot_workspace_api(after_3),
            workspace_before=before_3,
            workspace_after=after_3,
        )
        assert res_priv.invariant_status == "preserved"
        assert res_priv.requires_approval is False
        assert res_priv.has_breaking_changes is False
        assert res_priv.breaking_changes == []

    def test_implementation_only_body_change_preserving_signature_and_external_imports(
        self, tmp_path: Path
    ) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._impl import _compute as compute\n",
                "pkg/_impl.py": (
                    "import json\n"
                    "from pathlib import Path\n\n"
                    "def _compute(x: int, y: int = 0) -> int:\n"
                    "    _ = Path('.').name\n"
                    "    return json.loads(str(x + y))\n"
                ),
            },
        )
        _write_files(
            after,
            {
                "pkg/__init__.py": "from ._impl import _compute as compute\n",
                "pkg/_impl.py": (
                    "import json\n"
                    "from pathlib import Path\n\n"
                    "def _helper_sum(a: int, b: int) -> int:\n"
                    "    return a + b\n\n"
                    "def _compute(x: int, y: int = 0) -> int:\n"
                    "    _ = Path('.').name\n"
                    "    raw = _helper_sum(x, y)\n"
                    "    return int(json.dumps(raw))\n"
                ),
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after),
            workspace_before=before,
            workspace_after=after,
        )

        assert result.invariant_status == "preserved"
        assert result.requires_approval is False
        assert result.breaking_changes == []
        assert result.unknown_changes == []

    def test_reexport_cycle_terminates_and_returns_unknown(self, tmp_path: Path) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._a import ping\n",
                "pkg/_a.py": "def ping() -> int:\n    return 1\n",
                "pkg/_b.py": "def pong() -> int:\n    return 2\n",
            },
        )
        _write_files(
            after,
            {
                "pkg/__init__.py": "from ._a import ping\n",
                "pkg/_a.py": "from ._b import ping\n",
                "pkg/_b.py": "from ._a import ping\n",
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after),
            workspace_before=before,
            workspace_after=after,
        )
        assert result.invariant_status == "unknown"
        assert result.has_unknown_changes is True
        assert result.requires_approval is False

    def test_local_star_import_without_all_returns_unknown(self, tmp_path: Path) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._dyn import safe_fn\n",
                "pkg/_dyn.py": "def safe_fn(x: int) -> int:\n    return x\n",
            },
        )
        _write_files(
            after,
            {
                "pkg/__init__.py": "from ._dyn import *\n",
                "pkg/_dyn.py": "def safe_fn(x: int) -> int:\n    return x\n",
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after),
            workspace_before=before,
            workspace_after=after,
        )
        assert result.invariant_status == "unknown"
        assert result.has_unknown_changes is True
        assert result.requires_approval is False

    def test_local_star_import_with_static_all_resolves_and_detects_break(
        self, tmp_path: Path
    ) -> None:
        before = tmp_path / "before"
        after_preserved = tmp_path / "after_preserved"
        after_broken = tmp_path / "after_broken"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._dyn import *\n",
                "pkg/_dyn.py": (
                    '__all__ = ["safe_fn"]\n\n'
                    "def safe_fn(x: int, y: int = 0) -> int:\n"
                    "    return x + y\n"
                ),
            },
        )
        _write_files(
            after_preserved,
            {
                "pkg/__init__.py": "from ._dyn import *\n",
                "pkg/_dyn.py": (
                    '__all__ = ["safe_fn"]\n\n'
                    "def _internal(a: int, b: int) -> int:\n"
                    "    return a + b\n\n"
                    "def safe_fn(x: int, y: int = 0) -> int:\n"
                    "    return _internal(x, y)\n"
                ),
            },
        )
        _write_files(
            after_broken,
            {
                "pkg/__init__.py": "from ._dyn import *\n",
                "pkg/_dyn.py": (
                    '__all__ = ["safe_fn"]\n\n'
                    "def safe_fn(x: int) -> int:\n"
                    "    return x\n"
                ),
            },
        )

        res_ok = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after_preserved),
            workspace_before=before,
            workspace_after=after_preserved,
        )
        assert res_ok.invariant_status == "preserved"
        assert res_ok.requires_approval is False

        res_break = evaluate_api_invariant(
            snapshot_workspace_api(before),
            snapshot_workspace_api(after_broken),
            workspace_before=before,
            workspace_after=after_broken,
        )
        assert res_break.invariant_status == "changed"
        assert res_break.requires_approval is True
        assert res_break.has_breaking_changes is True
        assert any(
            c.classification == "breaking"
            and c.file_path == "pkg/__init__.py"
            and "safe_fn" in c.symbol
            for c in res_break.breaking_changes
        )

    @pytest.mark.parametrize(
        "bad_mod_source",
        [
            'globals()["injected_fn"] = lambda x: x\n',
            "def injected_fn(:\n    pass\n",
        ],
        ids=["dynamic_attribute_injection", "syntax_error_in_private_module"],
    )
    def test_dynamic_injection_or_syntax_error_fails_closed_and_survives_roundtrip(
        self, tmp_path: Path, bad_mod_source: str
    ) -> None:
        before = tmp_path / "before"
        after = tmp_path / "after"

        _write_files(
            before,
            {
                "pkg/__init__.py": "from ._mod import injected_fn\n",
                "pkg/_mod.py": "def injected_fn(x: int) -> int:\n    return x\n",
            },
        )
        _write_files(
            after,
            {
                "pkg/__init__.py": "from ._mod import injected_fn\n",
                "pkg/_mod.py": bad_mod_source,
            },
        )

        snap_before = snapshot_workspace_api(before)
        snap_after = snapshot_workspace_api(after)
        snap_before_rt = PublicAPISnapshot.model_validate(snap_before.model_dump(mode="json"))
        snap_after_rt = PublicAPISnapshot.model_validate(snap_after.model_dump(mode="json"))

        result = evaluate_api_invariant(
            snap_before_rt,
            snap_after_rt,
            workspace_before=before,
            workspace_after=after,
        )
        assert result.invariant_status == "unknown"
        assert result.has_unknown_changes is True
        assert result.requires_approval is False


# ---------------------------------------------------------------------------
# F2: Host-Owned Preimages & Untracked Rollback (transaction.py)
# ---------------------------------------------------------------------------


class TestF2HostOwnedPreimagesAndUntrackedRollback:
    def test_modify_initial_untracked_then_rollback_restores_exact_bytes(
        self, tmp_path: Path
    ) -> None:
        repo = _create_git_repo(
            tmp_path,
            "repo_mod",
            {"app.py": "def run():\n    return 1\n"},
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )

        with OwnedRefactorWorkspace.create(repo) as ws:
            snap = ws.create_checkpoint("step-1", "before edit")
            (ws.root / "draft.py").write_bytes(b"BROKEN = 2\n")

            rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "step failed")
            assert rec.recovery_status == "reverted"
            assert rec.inventory_verified is True
            assert rec.preserved_initial_untracked == ["draft.py"]
            assert (ws.root / "draft.py").read_bytes() == b"ORIGINAL = 1\n"

    def test_delete_and_rename_initial_untracked_then_rollback(self, tmp_path: Path) -> None:
        repo = _create_git_repo(
            tmp_path,
            "repo_del_ren",
            {"app.py": "def run():\n    return 1\n"},
            untracked_files={
                "notes/draft.py": b"NESTED_ORIGINAL = 1\n",
                "draft.py": b"TOP_ORIGINAL = 2\n",
            },
        )

        with OwnedRefactorWorkspace.create(repo) as ws:
            snap1 = ws.create_checkpoint("step-1", "before delete")
            safe_rmtree(ws.root / "notes")
            assert not (ws.root / "notes").exists()

            rec1 = ws.rollback_to_checkpoint(snap1.checkpoint_sha, snap1, "deleted nested untracked")
            assert rec1.recovery_status == "reverted"
            assert rec1.inventory_verified is True
            assert (ws.root / "notes" / "draft.py").read_bytes() == b"NESTED_ORIGINAL = 1\n"

            snap2 = ws.create_checkpoint("step-2", "before rename")
            (ws.root / "draft.py").rename(ws.root / "moved_draft.py")
            assert not (ws.root / "draft.py").exists()

            rec2 = ws.rollback_to_checkpoint(snap2.checkpoint_sha, snap2, "renamed untracked")
            assert rec2.recovery_status == "reverted"
            assert rec2.inventory_verified is True
            assert "moved_draft.py" in rec2.removed_untracked_files
            assert not (ws.root / "moved_draft.py").exists()
            assert (ws.root / "draft.py").read_bytes() == b"TOP_ORIGINAL = 2\n"

    def test_multistep_partial_progress_rollback_keeps_step1_and_restores_untracked(
        self, tmp_path: Path
    ) -> None:
        repo = _create_git_repo(
            tmp_path,
            "repo_multistep",
            {"tracked.py": "VAL = 1\n"},
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )

        with OwnedRefactorWorkspace.create(repo) as ws:
            # Step 1 commits good change
            (ws.root / "tracked.py").write_text("VAL = 10\n", encoding="utf-8")
            step2_snap = ws.create_checkpoint("step-2", "step 1 committed")

            # Step 2 mutates tracked.py, mutates draft.py, and creates step2_scratch.py
            (ws.root / "tracked.py").write_text("VAL = 999\n", encoding="utf-8")
            (ws.root / "draft.py").write_bytes(b"CORRUPTED = 999\n")
            (ws.root / "step2_scratch.py").write_text("SCRATCH = True\n", encoding="utf-8")

            rec = ws.rollback_to_checkpoint(step2_snap.checkpoint_sha, step2_snap, "step 2 reverted")
            assert rec.recovery_status == "reverted"
            assert rec.inventory_verified is True
            assert "tracked.py" in rec.restored_tracked_files
            assert "step2_scratch.py" in rec.removed_untracked_files
            assert rec.preserved_initial_untracked == ["draft.py"]
            assert (ws.root / "tracked.py").read_text(encoding="utf-8") == "VAL = 10\n"
            assert (ws.root / "draft.py").read_bytes() == b"ORIGINAL = 1\n"
            assert not (ws.root / "step2_scratch.py").exists()

    def test_binary_unicode_crlf_and_permissions_restored_byte_for_byte(
        self, tmp_path: Path
    ) -> None:
        bin_rel = "nháp/tệp_bản_thảo_αβγ.bin"
        bin_bytes = b"\x00\xffPNG\r\n\x1a\n\x00\x01\x02\x89\xfe\xff\x7f"
        crlf_rel = "crlf_notes.txt"
        crlf_bytes = b"line1\r\nline2\r\n"
        ro_rel = "readonly_draft.txt"
        ro_bytes = b"read only content\n"

        repo = _create_git_repo(
            tmp_path,
            "repo_binary_unicode",
            {"app.py": "X = 1\n"},
            untracked_files={
                bin_rel: bin_bytes,
                crlf_rel: crlf_bytes,
                ro_rel: ro_bytes,
            },
        )
        os.chmod(repo / ro_rel, stat.S_IREAD)
        try:
            with OwnedRefactorWorkspace.create(repo) as ws:
                assert bin_rel in ws.initial_untracked
                assert crlf_rel in ws.initial_untracked
                assert ro_rel in ws.initial_untracked

                snap = ws.create_checkpoint("step-1", "before binary edit")
                (ws.root / bin_rel).write_bytes(b"corrupted")
                (ws.root / crlf_rel).write_bytes(b"line1\nline2\n")
                os.chmod(ws.root / ro_rel, stat.S_IWRITE | stat.S_IREAD)
                (ws.root / ro_rel).write_bytes(b"overwritten")

                rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "restore binary/unicode/crlf")
                assert rec.recovery_status == "reverted"
                assert rec.inventory_verified is True
                assert (ws.root / bin_rel).read_bytes() == bin_bytes
                assert (ws.root / crlf_rel).read_bytes() == crlf_bytes
                assert (ws.root / ro_rel).read_bytes() == ro_bytes
                ro_mode = stat.S_IMODE(os.lstat(ws.root / ro_rel).st_mode)
                assert (ro_mode & stat.S_IWRITE) == 0
        finally:
            os.chmod(repo / ro_rel, stat.S_IWRITE | stat.S_IREAD)

    def test_tampered_or_missing_preimage_or_junction_fails_closed(
        self, tmp_path: Path
    ) -> None:
        # 1) Corrupted preimage object blob
        repo1 = _create_git_repo(
            tmp_path,
            "repo_tamper_obj",
            {"app.py": "X = 1\n"},
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )
        with OwnedRefactorWorkspace.create(repo1) as ws:
            snap = ws.create_checkpoint("step-1", "pre")
            obj_sha = hashlib.sha256(b"ORIGINAL = 1\n").hexdigest()
            obj_path = ws._preimage_dir / "objects" / obj_sha
            os.chmod(obj_path, stat.S_IWRITE | stat.S_IREAD)
            obj_path.write_bytes(b"TAMPERED")
            (ws.root / "draft.py").write_bytes(b"BROKEN = 2\n")

            rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "corrupt blob")
            assert rec.recovery_status == "recovery_failed"
            assert rec.inventory_verified is False

        # 2) Missing checkpoint manifest JSON
        repo2 = _create_git_repo(
            tmp_path,
            "repo_missing_manifest",
            {"app.py": "X = 1\n"},
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )
        with OwnedRefactorWorkspace.create(repo2) as ws:
            snap = ws.create_checkpoint("step-1", "pre")
            manifest_path = ws._preimage_dir / "checkpoints" / f"{snap.checkpoint_sha}.json"
            manifest_path.unlink()
            (ws.root / "draft.py").write_bytes(b"BROKEN = 2\n")

            rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "missing manifest")
            assert rec.recovery_status == "recovery_failed"
            assert rec.inventory_verified is False

        # 3) Junction placed inside preimage store fails closed
        repo3 = _create_git_repo(
            tmp_path,
            "repo_junction_restore",
            {"app.py": "X = 1\n"},
            untracked_files={"sub/draft.py": b"ORIGINAL = 1\n"},
        )
        outside = tmp_path / "outside_target"
        outside.mkdir()
        with OwnedRefactorWorkspace.create(repo3) as ws:
            snap = ws.create_checkpoint("step-1", "pre")
            objects_dir = ws._preimage_dir / "objects"
            safe_rmtree(objects_dir)
            _make_link(outside, objects_dir)
            (ws.root / "sub" / "draft.py").write_bytes(b"BROKEN = 2\n")

            rec = ws.rollback_to_checkpoint(snap.checkpoint_sha, snap, "junction trap")
            assert rec.recovery_status == "recovery_failed"
            assert rec.inventory_verified is False
            assert not (outside / "draft.py").exists()

    def test_denied_path_in_initial_untracked_not_copied_to_preimages(
        self, tmp_path: Path
    ) -> None:
        secret_bytes = b"API_KEY=super_secret_value\n"
        repo = _create_git_repo(
            tmp_path,
            "repo_denied_untracked",
            {"app.py": "X = 1\n"},
            untracked_files={
                ".env": secret_bytes,
                "draft.py": b"ORIGINAL = 1\n",
            },
        )
        env_sha = hashlib.sha256(secret_bytes).hexdigest()
        draft_sha = hashlib.sha256(b"ORIGINAL = 1\n").hexdigest()

        with OwnedRefactorWorkspace.create(repo) as ws:
            snap = ws.create_checkpoint("step-1", "pre")
            objects_dir = ws._preimage_dir / "objects"
            assert (objects_dir / draft_sha).is_file()
            assert not (objects_dir / env_sha).exists()

            manifest = json.loads(
                (ws._preimage_dir / "checkpoints" / f"{snap.checkpoint_sha}.json").read_text(
                    encoding="utf-8"
                )
            )
            assert "draft.py" in manifest
            assert ".env" not in manifest

    def test_source_repo_untouched_and_checkpoint_identities_exact(
        self, tmp_path: Path
    ) -> None:
        repo = _create_git_repo(
            tmp_path,
            "repo_identity",
            {"app.py": "X = 1\n"},
            untracked_files={"draft.py": b"ORIGINAL = 1\n"},
        )
        before_status = _git(repo, "status", "--porcelain", "-uall")
        before_head = _git(repo, "rev-parse", "HEAD")

        with OwnedRefactorWorkspace.create(repo) as ws:
            (ws.root / "app.py").write_text("X = 2\n", encoding="utf-8")
            snap1 = ws.create_checkpoint("step-1", "s1")
            (ws.root / "app.py").write_text("X = 3\n", encoding="utf-8")
            (ws.root / "draft.py").write_bytes(b"MOD = 9\n")
            snap2 = ws.create_checkpoint("step-2", "s2")
            ws.rollback_to_checkpoint(snap2.checkpoint_sha, snap2, "revert s2")

            for sha in (ws.baseline_sha, snap1.checkpoint_sha, snap2.checkpoint_sha):
                ident = _git(ws.root, "show", "-s", "--format=%an|%ae|%cn|%ce", sha)
                assert ident == EXPECTED_GIT_IDENTITY

        assert _git(repo, "status", "--porcelain", "-uall") == before_status
        assert _git(repo, "rev-parse", "HEAD") == before_head
        assert (repo / "app.py").read_text(encoding="utf-8") == "X = 1\n"
        assert (repo / "draft.py").read_bytes() == b"ORIGINAL = 1\n"


# ---------------------------------------------------------------------------
# F3: Default Audit Resolution Helpers (hitl_approval.py)
# ---------------------------------------------------------------------------


class TestF3DefaultAuditResolutionHelpers:
    def test_resolve_default_audit_path_precedence_and_uuid_basename(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 1) Default OS temp subdir when audit_root is None and UC10_AUDIT_ROOT unset
        monkeypatch.delenv("UC10_AUDIT_ROOT", raising=False)
        default_path = resolve_default_audit_path()
        try:
            expected_parent = (Path(tempfile.gettempdir()) / DEFAULT_UC10_AUDIT_SUBDIR).resolve()
            assert default_path.parent == expected_parent
            assert expected_parent.is_dir()
            assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", default_path.name)
        finally:
            if default_path.exists():
                default_path.unlink()

        # 2) UC10_AUDIT_ROOT env var overrides OS temp default
        env_root = tmp_path / "env_audit_root"
        monkeypatch.setenv("UC10_AUDIT_ROOT", str(env_root))
        env_path_1 = resolve_default_audit_path()
        env_path_2 = resolve_default_audit_path()
        assert env_path_1.parent == env_root.resolve()
        assert env_path_2.parent == env_root.resolve()
        assert env_path_1.name != env_path_2.name
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", env_path_1.name)
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", env_path_2.name)

        # 3) Explicit audit_root overrides UC10_AUDIT_ROOT
        explicit_root = tmp_path / "explicit_audit_root"
        explicit_path = resolve_default_audit_path(audit_root=explicit_root)
        assert explicit_path.parent == explicit_root.resolve()
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", explicit_path.name)

    def test_resolve_default_audit_path_rejects_invalid_and_junction_roots(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("UC10_AUDIT_ROOT", raising=False)

        for bad_root in ("", "   ", str(tmp_path / "bad\x00dir"), str(tmp_path / "a/../b")):
            with pytest.raises(AuditLogError):
                resolve_default_audit_path(audit_root=bad_root)

        regular_file = tmp_path / "not_a_dir.txt"
        regular_file.write_text("file", encoding="utf-8")
        with pytest.raises(AuditLogError):
            resolve_default_audit_path(audit_root=regular_file)

        # Windows junction (or POSIX symlink) must be rejected with AuditLogError
        real_dir = tmp_path / "real_audit_target"
        real_dir.mkdir()
        link_dir = tmp_path / "junction_audit_root"
        _make_link(real_dir, link_dir)
        try:
            with pytest.raises(AuditLogError):
                resolve_default_audit_path(audit_root=link_dir)
            with pytest.raises(AuditLogError):
                resolve_default_audit_path(audit_root=link_dir / "nested")
        finally:
            safe_rmtree(link_dir)
