"""Unit tests for UC-10 Safe Refactor API Guard & Semantic Rename (T15)."""

from __future__ import annotations

from pathlib import Path

import pytest
from unidiff import PatchSet

from agent_system.subagents.issue_agent.tools.registry import default_registry
from agent_system.subagents.safe_refactor_agent.api_guard import (
    _extract_package_reexports,
    discover_api_surface_paths,
    evaluate_api_invariant,
    snapshot_workspace_api,
)
from agent_system.subagents.safe_refactor_agent.semantic_rename import (
    RenamePlanError,
    compute_semantic_rename_diff,
    verify_old_references,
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


class TestAPIGuard:
    def test_discover_api_surface_paths_ignores_caches_tests_and_includes_importers(
        self, tmp_path: Path
    ) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/__init__.py": "from .core import compute\n",
                "pkg/core.py": "def compute(x: int) -> int:\n    return x\n",
                "pkg/facade.py": "from .core import compute\n",
                "pkg/unrelated.py": "def other() -> int:\n    return 1\n",
                "tests/test_core.py": "from pkg.core import compute\n",
                ".venv/lib/site.py": "x = 1\n",
                "__pycache__/core.cpython-314.py": "x = 1\n",
                ".ropeproject/config.py": "x = 1\n",
            },
        )

        all_paths = discover_api_surface_paths(tmp_path)
        assert all_paths == [
            "pkg/__init__.py",
            "pkg/core.py",
            "pkg/facade.py",
            "pkg/unrelated.py",
        ]

        scoped_paths = discover_api_surface_paths(tmp_path, scope_paths=["pkg/core.py"])
        assert scoped_paths == [
            "pkg/__init__.py",
            "pkg/core.py",
            "pkg/facade.py",
        ]

    def test_private_helper_extraction_preserves_rich_signatures_and_all(
        self, tmp_path: Path
    ) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        rich_module_before = (
            '__all__ = ["compute", "AsyncClient", "DEFAULT_MODE"]\n\n'
            'DEFAULT_MODE = "fast"\n\n'
            "def compute(\n"
            "    pos: int,\n"
            "    /,\n"
            "    shared: str = 'ok',\n"
            "    *args: int,\n"
            "    strict: bool = True,\n"
            "    **kwargs: str,\n"
            ") -> int:\n"
            "    return pos + (1 if strict else 0)\n\n"
            "class AsyncClient:\n"
            "    async def fetch(self, key: str, *, retries: int = 2) -> str:\n"
            "        return f'{key}:{retries}'\n"
        )
        rich_module_after = (
            '__all__ = ["compute", "AsyncClient", "DEFAULT_MODE"]\n\n'
            'DEFAULT_MODE = "fast"\n\n'
            "def _normalize_flag(strict: bool) -> int:\n"
            "    return 1 if strict else 0\n\n"
            "def compute(\n"
            "    pos: int,\n"
            "    /,\n"
            "    shared: str = 'ok',\n"
            "    *args: int,\n"
            "    strict: bool = True,\n"
            "    **kwargs: str,\n"
            ") -> int:\n"
            "    return pos + _normalize_flag(strict)\n\n"
            "class AsyncClient:\n"
            "    async def fetch(self, key: str, *, retries: int = 2) -> str:\n"
            "        return self._format(key, retries)\n\n"
            "    def _format(self, key: str, retries: int) -> str:\n"
            "        return f'{key}:{retries}'\n"
        )

        _write_files(before_dir, {"pkg/__init__.py": "", "pkg/api.py": rich_module_before})
        _write_files(after_dir, {"pkg/__init__.py": "", "pkg/api.py": rich_module_after})

        snap_before = snapshot_workspace_api(before_dir)
        snap_after = snapshot_workspace_api(after_dir)
        result = evaluate_api_invariant(
            snap_before,
            snap_after,
            workspace_before=before_dir,
            workspace_after=after_dir,
        )

        assert result.invariant_status == "preserved"
        assert result.requires_approval is False
        assert result.has_breaking_changes is False
        assert result.has_unknown_changes is False
        assert result.breaking_changes == []
        assert result.non_breaking_changes == []

    def test_signature_parameter_and_async_changes_detected_via_t14(
        self, tmp_path: Path
    ) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        _write_files(
            before_dir,
            {
                "pkg/api.py": (
                    "def run(a: int, /, b: str = 'x', *args: int, flag: bool = False, **kw: str) -> int:\n"
                    "    return a\n"
                )
            },
        )
        _write_files(
            after_dir,
            {
                "pkg/api.py": (
                    "async def run(a: int, /, b: str, *, flag: bool, **kw: str) -> int:\n"
                    "    return a\n"
                )
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before_dir),
            snapshot_workspace_api(after_dir),
        )
        assert result.invariant_status == "changed"
        assert result.requires_approval is True
        assert result.has_breaking_changes is True

    def test_init_reexport_removal_and_alias_capture(self, tmp_path: Path) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        _write_files(
            before_dir,
            {
                "pkg/__init__.py": (
                    "from ._internal import helper as public_helper\n"
                    "from .core import build_widget\n"
                    "from ._internal import _secret\n"
                ),
                "pkg/_internal.py": "def helper() -> int:\n    return 1\ndef _secret() -> int:\n    return 2\n",
                "pkg/core.py": "def build_widget() -> str:\n    return 'w'\n",
            },
        )
        _write_files(
            after_dir,
            {
                "pkg/__init__.py": (
                    "from ._internal import helper as public_helper\n"
                    "from ._internal import _secret\n"
                ),
                "pkg/_internal.py": "def helper() -> int:\n    return 1\ndef _secret() -> int:\n    return 2\n",
                "pkg/core.py": "def build_widget() -> str:\n    return 'w'\n",
            },
        )

        reexports_before = _extract_package_reexports(before_dir, ["pkg/__init__.py"])
        assert reexports_before["pkg/__init__.py"] == {"public_helper", "build_widget"}

        result = evaluate_api_invariant(
            snapshot_workspace_api(before_dir),
            snapshot_workspace_api(after_dir),
            workspace_before=before_dir,
            workspace_after=after_dir,
        )
        assert result.invariant_status == "changed"
        assert result.requires_approval is True
        assert result.has_breaking_changes is True
        assert any(
            c.change_type == "export_removed"
            and c.symbol == "build_widget"
            and c.file_path == "pkg/__init__.py"
            for c in result.breaking_changes
        )

    def test_public_rename_requires_approval_even_when_all_callers_updated(
        self, tmp_path: Path
    ) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        _write_files(
            before_dir,
            {
                "pkg/__init__.py": "from .core import legacy_calc\n",
                "pkg/core.py": "def legacy_calc(x: int) -> int:\n    return x + 1\n",
                "pkg/caller.py": "from .core import legacy_calc\n\ndef use() -> int:\n    return legacy_calc(2)\n",
            },
        )
        _write_files(
            after_dir,
            {
                "pkg/__init__.py": "from .core import modern_calc\n",
                "pkg/core.py": "def modern_calc(x: int) -> int:\n    return x + 1\n",
                "pkg/caller.py": "from .core import modern_calc\n\ndef use() -> int:\n    return modern_calc(2)\n",
            },
        )

        result = evaluate_api_invariant(
            snapshot_workspace_api(before_dir),
            snapshot_workspace_api(after_dir),
            workspace_before=before_dir,
            workspace_after=after_dir,
        )
        assert result.invariant_status == "changed"
        assert result.requires_approval is True
        assert result.has_breaking_changes is True

    def test_strict_no_new_public_symbols_flag(self, tmp_path: Path) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        _write_files(before_dir, {"pkg/api.py": "def keep() -> int:\n    return 1\n"})
        _write_files(
            after_dir,
            {"pkg/api.py": "def keep() -> int:\n    return 1\n\ndef added() -> int:\n    return 2\n"},
        )

        snap_b = snapshot_workspace_api(before_dir)
        snap_a = snapshot_workspace_api(after_dir)

        strict_res = evaluate_api_invariant(snap_b, snap_a, strict_no_new_public_symbols=True)
        assert strict_res.invariant_status == "changed"
        assert strict_res.requires_approval is True

        relaxed_res = evaluate_api_invariant(snap_b, snap_a, strict_no_new_public_symbols=False)
        assert relaxed_res.invariant_status == "preserved"
        assert relaxed_res.requires_approval is False

    @pytest.mark.parametrize(
        "bad_after_source",
        [
            "def broken(:\n    pass\n",
            "__all__ = ['a']\n__all__.append('b')\n\ndef a() -> int:\n    return 1\n",
        ],
    )
    def test_syntax_error_and_dynamic_all_return_unknown(
        self, tmp_path: Path, bad_after_source: str
    ) -> None:
        before_dir = tmp_path / "before"
        after_dir = tmp_path / "after"

        _write_files(before_dir, {"pkg/api.py": "__all__ = ['a']\n\ndef a() -> int:\n    return 1\n"})
        _write_files(after_dir, {"pkg/api.py": bad_after_source})

        res = evaluate_api_invariant(
            snapshot_workspace_api(before_dir),
            snapshot_workspace_api(after_dir),
            workspace_before=before_dir,
            workspace_after=after_dir,
        )
        assert res.invariant_status == "unknown"
        assert res.has_unknown_changes is True
        assert res.requires_approval is False


class TestSemanticRenameAndVerification:
    def test_invalid_identifiers_raise_rename_plan_error(self, tmp_path: Path) -> None:
        _write_files(tmp_path, {"mod.py": "def ok():\n    pass\n"})
        with pytest.raises(RenamePlanError):
            compute_semantic_rename_diff(tmp_path, old_symbol="class", new_symbol="ok2")
        with pytest.raises(RenamePlanError):
            compute_semantic_rename_diff(tmp_path, old_symbol="1bad", new_symbol="ok2")
        with pytest.raises(RenamePlanError):
            compute_semantic_rename_diff(tmp_path, old_symbol="ok", new_symbol="ok")

    def test_multifile_rope_rename_and_verify_old_references(self, tmp_path: Path) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/__init__.py": (
                    "from .core import old_compute\r\n"
                    '__all__ = ["old_compute"]\r\n'
                ),
                "pkg/core.py": (
                    '__all__ = ["old_compute"]\n\n'
                    "def old_compute(value: int) -> int:\n"
                    '    """Compute via old_compute."""\n'
                    "    return value + 10\n"
                ),
                "pkg/caller.py": (
                    "from .core import old_compute\n"
                    "from .core import old_compute as fn\n\n"
                    "# Note: old_compute replaced carefully\n"
                    'LABEL = "please call old_compute safely"\n\n'
                    "def run() -> int:\n"
                    "    return old_compute(1) + fn(2)\n\n"
                    "def shadowed_example(old_compute: int) -> int:\n"
                    "    return old_compute * 3\n"
                ),
                "tests/test_pkg.py": (
                    "from pkg import old_compute\n\n"
                    "def test_compute() -> None:\n"
                    "    assert old_compute(5) == 15\n"
                ),
            },
        )

        candidate = compute_semantic_rename_diff(
            tmp_path,
            old_symbol="old_compute",
            new_symbol="new_compute",
            scope_paths=["pkg/core.py"],
        )

        assert candidate.unsupported_reasons == []
        assert candidate.operation_kind == "semantic_rename"
        assert candidate.allow_rename_test_updates is True
        assert set(candidate.target_files) == {
            "pkg/__init__.py",
            "pkg/caller.py",
            "pkg/core.py",
            "tests/test_pkg.py",
        }
        patch = PatchSet(candidate.unified_diff)
        assert len(patch) == 4

        init_bytes = (tmp_path / "pkg/__init__.py").read_bytes()
        assert b"\r\n" in init_bytes
        init_text = (tmp_path / "pkg/__init__.py").read_text(encoding="utf-8")
        assert "from .core import new_compute" in init_text
        assert '__all__ = ["new_compute"]' in init_text

        core_text = (tmp_path / "pkg/core.py").read_text(encoding="utf-8")
        assert '__all__ = ["new_compute"]' in core_text
        assert "def new_compute(value: int) -> int:" in core_text
        assert '"""Compute via old_compute."""' in core_text

        caller_text = (tmp_path / "pkg/caller.py").read_text(encoding="utf-8")
        assert "from .core import new_compute\n" in caller_text
        assert "from .core import new_compute as fn\n" in caller_text
        assert "return new_compute(1) + fn(2)" in caller_text
        assert "# Note: old_compute replaced carefully" in caller_text
        assert 'LABEL = "please call old_compute safely"' in caller_text
        assert "def shadowed_example(old_compute: int) -> int:\n    return old_compute * 3" in caller_text

        test_text = (tmp_path / "tests/test_pkg.py").read_text(encoding="utf-8")
        assert "from pkg import new_compute" in test_text
        assert "assert new_compute(5) == 15" in test_text

        registry = default_registry.for_workspace(tmp_path, run_id="test-verify")
        report = verify_old_references(
            registry,
            tmp_path,
            old_symbol="old_compute",
            new_symbol="new_compute",
        )
        assert report.zero_old_symbol_references is True
        assert report.remaining_symbol_references == []
        kinds = {m.kind for m in report.non_symbol_candidates}
        assert kinds == {"comment_or_docstring", "string_literal", "shadowed_local"}

    def test_class_method_hierarchy_rename(self, tmp_path: Path) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/__init__.py": "",
                "pkg/models.py": (
                    "class BaseWorker:\n"
                    "    def old_run(self, x: int) -> int:\n"
                    "        return x + 1\n\n"
                    "class ChildWorker(BaseWorker):\n"
                    "    def old_run(self, x: int) -> int:\n"
                    "        return x + 2\n"
                ),
                "pkg/other.py": (
                    "class Unrelated:\n"
                    "    def old_run(self) -> int:\n"
                    "        return 99\n"
                ),
                "pkg/service.py": (
                    "from .models import BaseWorker, ChildWorker\n"
                    "from .other import Unrelated\n\n"
                    "def execute(b: BaseWorker) -> int:\n"
                    "    c = ChildWorker()\n"
                    "    u = Unrelated()\n"
                    "    return b.old_run(1) + c.old_run(2) + u.old_run()\n"
                ),
            },
        )

        candidate = compute_semantic_rename_diff(
            tmp_path,
            old_symbol="old_run",
            new_symbol="new_run",
            scope_paths=["pkg/models.py"],
        )
        assert candidate.unsupported_reasons == []
        models_text = (tmp_path / "pkg/models.py").read_text(encoding="utf-8")
        assert "class BaseWorker:\n    def new_run" in models_text
        assert "class ChildWorker(BaseWorker):\n    def new_run" in models_text
        assert "class Unrelated:\n    def old_run" in (tmp_path / "pkg/other.py").read_text(encoding="utf-8")

        service_text = (tmp_path / "pkg/service.py").read_text(encoding="utf-8")
        assert "b.new_run(1) + c.new_run(2) + u.old_run()" in service_text

    def test_target_name_collision_and_builtin_shadowing_rejected(self, tmp_path: Path) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/mod.py": (
                    "def old_fn(x: int) -> int:\n"
                    "    return x\n\n"
                    "def existing_fn(x: int) -> int:\n"
                    "    return x + 1\n\n"
                    "def uses_builtin(items: list[int]) -> int:\n"
                    "    return len(items)\n"
                )
            },
        )

        collision = compute_semantic_rename_diff(
            tmp_path, old_symbol="old_fn", new_symbol="existing_fn"
        )
        assert collision.unsupported_reasons
        assert collision.unified_diff == ""
        assert "def old_fn" in (tmp_path / "pkg/mod.py").read_text(encoding="utf-8")

        builtin_shadow = compute_semantic_rename_diff(
            tmp_path, old_symbol="old_fn", new_symbol="len"
        )
        assert builtin_shadow.unsupported_reasons
        assert builtin_shadow.unified_diff == ""

    def test_ambiguous_and_missing_symbol_rejected(self, tmp_path: Path) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/a.py": "def dup_fn() -> int:\n    return 1\n",
                "pkg/b.py": "def dup_fn() -> int:\n    return 2\n",
            },
        )

        ambiguous = compute_semantic_rename_diff(
            tmp_path, old_symbol="dup_fn", new_symbol="unique_fn"
        )
        assert ambiguous.unsupported_reasons
        assert "ambiguous" in ambiguous.unsupported_reasons[0].lower()

        missing = compute_semantic_rename_diff(
            tmp_path, old_symbol="nonexistent_fn", new_symbol="unique_fn"
        )
        assert missing.unsupported_reasons

    def test_dynamic_getattr_and_mock_patch_warnings(self, tmp_path: Path) -> None:
        _write_files(
            tmp_path,
            {
                "pkg/__init__.py": "",
                "pkg/core.py": "def old_api(x: int) -> int:\n    return x\n",
                "pkg/dyn.py": (
                    "from . import core\n\n"
                    "def call_dynamic(x: int) -> int:\n"
                    '    fn = getattr(core, "old_api")\n'
                    "    return fn(x)\n"
                ),
            },
        )

        candidate = compute_semantic_rename_diff(
            tmp_path,
            old_symbol="old_api",
            new_symbol="new_api",
            scope_paths=["pkg/core.py"],
        )
        assert candidate.dynamic_warnings
        assert any("getattr" in w and "old_api" in w for w in candidate.dynamic_warnings)

        registry = default_registry.for_workspace(tmp_path, run_id="test-dyn")
        report = verify_old_references(
            registry,
            tmp_path,
            old_symbol="old_api",
            new_symbol="new_api",
        )
        assert report.zero_old_symbol_references is False
        assert any(m.kind == "dynamic_reference" for m in report.remaining_symbol_references)
        assert report.dynamic_warnings
