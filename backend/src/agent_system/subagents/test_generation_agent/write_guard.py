"""Strict write confinement, audit logging, and workspace invariance proof for UC-07."""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from uuid import uuid4

from unidiff import PatchSet
from unidiff.errors import UnidiffParseError

from agent_system.core.contracts import (
    ApplyPatchInput,
    ApplyPatchOutput,
    ListFilesInput,
    ListFilesOutput,
    ReadFileInput,
    ReadFileOutput,
    RunTestsInput,
    RunTestsOutput,
    SearchCodeInput,
    SearchCodeOutput,
)
from agent_system.core.security.audit_logger import AuditLogError, AuditLogger
from agent_system.subagents.issue_agent.tools.apply_patch import (
    PatchError,
    _apply_hunks,
    _strip_prefix,
    apply_patch,
)
from agent_system.subagents.issue_agent.tools.list_files import list_files
from agent_system.subagents.issue_agent.tools.read_file import read_file
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry
from agent_system.subagents.issue_agent.tools.run_tests import run_tests_with_env
from agent_system.subagents.issue_agent.tools.search_code import search_code
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError
from agent_system.subagents.test_generation_agent.contracts import (
    ModuleASTAnalysis,
    WorkspaceInvarianceProof,
)

_SNAPSHOT_IGNORED_DIRS = frozenset({".git", ".venv", "__pycache__", ".pytest_cache"})
_FORBIDDEN_FILENAMES = frozenset({"conftest.py", "pyproject.toml"})


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction):
        try:
            if is_junction():
                return True
        except OSError:
            return True
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    if reparse_flag and (getattr(st, "st_file_attributes", 0) & reparse_flag):
        return True
    return False


def _has_reparse_in_chain(path: Path, stop_at: Path | None = None) -> bool:
    current = path
    while True:
        if _is_reparse_or_symlink(current):
            return True
        if stop_at is not None and current == stop_at:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    return False


def _normalize_rel_path(path: str) -> str:
    norm = path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def create_confined_audit_logger(audit_root: Path | None = None) -> AuditLogger:
    """Create an AuditLogger with a server-owned UUID filename strictly inside `audit_root`."""
    root = Path(audit_root) if audit_root is not None else (Path(tempfile.gettempdir()) / "se373-uc07-audit")
    root_abs = root.absolute()
    if _has_reparse_in_chain(root_abs):
        raise AuditLogError("Audit root path must not contain symlinks or directory junctions.")
    try:
        root_abs.mkdir(parents=True, exist_ok=True)
        resolved_root = root_abs.resolve()
        if _has_reparse_in_chain(resolved_root):
            raise AuditLogError("Resolved audit root must not contain symlinks or directory junctions.")
        audit_path = resolved_root / f"audit-{uuid4().hex}.jsonl"
        audit_path.resolve().relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise AuditLogError("Cannot establish confined audit directory.") from exc
    return AuditLogger(audit_path)


@dataclass(frozen=True)
class WorkspaceSnapshot:
    """Immutable SHA-256 snapshot of workspace files for post-run invariance verification."""

    root: Path
    file_hashes: dict[str, str] = field(default_factory=dict)

    @classmethod
    def capture(cls, root: Path) -> WorkspaceSnapshot:
        resolved_root = Path(root).resolve()
        hashes: dict[str, str] = {}
        for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
            current_dir = Path(dirpath)
            kept_dirs: list[str] = []
            for d in sorted(dirnames):
                if d in _SNAPSHOT_IGNORED_DIRS or d.startswith(".coverage"):
                    continue
                if _is_reparse_or_symlink(current_dir / d):
                    continue
                kept_dirs.append(d)
            dirnames[:] = kept_dirs

            for filename in sorted(filenames):
                if filename.startswith(".coverage"):
                    continue
                file_path = current_dir / filename
                if _is_reparse_or_symlink(file_path) or not file_path.is_file():
                    continue
                try:
                    resolved_file = file_path.resolve()
                    resolved_file.relative_to(resolved_root)
                    digest = hashlib.sha256(resolved_file.read_bytes()).hexdigest()
                    rel = file_path.relative_to(resolved_root).as_posix()
                except (OSError, ValueError):
                    continue
                hashes[rel] = digest
        return cls(root=resolved_root, file_hashes=hashes)

    def verify_invariance(
        self,
        target_file: str,
        *,
        run_created_test_file: str | None = None,
    ) -> WorkspaceInvarianceProof:
        """Prove that preexisting files are unmodified/undeleted and only the run test was added."""
        target_norm = _normalize_rel_path(target_file)
        created_norm = _normalize_rel_path(run_created_test_file) if run_created_test_file else None
        after = WorkspaceSnapshot.capture(self.root)

        before_target_hash = self.file_hashes.get(target_norm, "0" * 64)
        after_target_hash = after.file_hashes.get(target_norm, "0" * 64)

        modified = sorted(
            p for p, old_hash in self.file_hashes.items()
            if p in after.file_hashes and after.file_hashes[p] != old_hash
        )
        deleted = sorted(p for p in self.file_hashes if p not in after.file_hashes)
        unexpected_new = sorted(
            p for p in after.file_hashes
            if p not in self.file_hashes and p != created_norm
        )

        verified = (
            target_norm in self.file_hashes
            and target_norm in after.file_hashes
            and before_target_hash == after_target_hash
            and not modified
            and not deleted
            and not unexpected_new
        )
        return WorkspaceInvarianceProof(
            verified=verified,
            target_source_sha256_before=before_target_hash,
            target_source_sha256_after=after_target_hash,
            preexisting_file_count=len(self.file_hashes),
            modified_preexisting_files=modified,
            deleted_preexisting_files=deleted,
            unexpected_new_files=unexpected_new,
            run_created_test_file=created_norm if (created_norm and created_norm in after.file_hashes) else None,
        )


def build_unified_add_diff(rel_path: str, content: str) -> str:
    """Build a clean added-file unified diff for `rel_path`."""
    norm_path = _normalize_rel_path(rel_path)
    lines = content.splitlines(keepends=True)
    if not lines:
        return f"--- /dev/null\n+++ b/{norm_path}\n@@ -0,0 +0,0 @@\n"
    body_parts: list[str] = []
    for line in lines:
        if line.endswith("\n"):
            body_parts.append(f"+{line}")
        else:
            body_parts.append(f"+{line}\n\\ No newline at end of file\n")
    return f"--- /dev/null\n+++ b/{norm_path}\n@@ -0,0 +1,{len(lines)} @@\n{''.join(body_parts)}"


def make_scoped_test_apply_patch(
    ws: Workspace,
    analysis: ModuleASTAnalysis,
    *,
    target_symbols: list[str] | None = None,
) -> Callable[[ApplyPatchInput], ApplyPatchOutput]:
    """Return an `apply_patch` wrapper confined strictly to `analysis.generated_test_path`."""
    expected_rel = _normalize_rel_path(analysis.generated_test_path)
    target_src_rel = _normalize_rel_path(analysis.target_file)
    run_owned_created = False

    def scoped_apply_patch(tool_input: ApplyPatchInput) -> ApplyPatchOutput:
        nonlocal run_owned_created
        if tool_input.issue_says_test_is_wrong:
            return ApplyPatchOutput(
                success=False,
                error="Scoped test writer prohibits issue_says_test_is_wrong=True.",
            )
        try:
            if Path(tool_input.repo_path).resolve() != ws.root:
                return ApplyPatchOutput(
                    success=False,
                    error="Tool input repo_path does not match bound workspace root.",
                )
        except OSError as exc:
            return ApplyPatchOutput(success=False, error=f"Invalid repo_path: {exc}")

        try:
            patch = PatchSet(tool_input.diff)
        except UnidiffParseError as exc:
            return ApplyPatchOutput(success=False, error=f"Invalid unified diff: {exc}")

        if len(patch) != 1:
            return ApplyPatchOutput(
                success=False,
                error=f"Scoped test writer requires strictly 1 file per patch (got {len(patch)}).",
            )

        pf = patch[0]
        if pf.is_removed_file:
            return ApplyPatchOutput(
                success=False,
                error="Scoped test writer prohibits deleting files.",
            )
        if not pf.is_added_file and _strip_prefix(pf.source_file) != _strip_prefix(pf.target_file):
            return ApplyPatchOutput(
                success=False,
                error="Scoped test writer prohibits renaming files.",
            )

        pf_rel = _normalize_rel_path(pf.path)
        pf_name = Path(pf_rel).name.casefold()
        if pf_name in _FORBIDDEN_FILENAMES or pf_rel == target_src_rel or pf_rel != expected_rel:
            return ApplyPatchOutput(
                success=False,
                error=(
                    f"Scoped test writer only permits writing '{expected_rel}', "
                    f"refused '{pf_rel}'."
                ),
            )
        if pf.is_added_file and _normalize_rel_path(_strip_prefix(pf.target_file)) != expected_rel:
            return ApplyPatchOutput(
                success=False,
                error=f"Target path '{pf.target_file}' must match '{expected_rel}'.",
            )
        if not pf.is_added_file and (
            _normalize_rel_path(_strip_prefix(pf.source_file)) != expected_rel
            or _normalize_rel_path(_strip_prefix(pf.target_file)) != expected_rel
        ):
            return ApplyPatchOutput(
                success=False,
                error=f"Patch source/target must match '{expected_rel}'.",
            )

        try:
            resolved_target = ws.resolve(expected_rel)
        except WorkspaceError as exc:
            return ApplyPatchOutput(success=False, error=str(exc))

        if _has_reparse_in_chain(ws.root / expected_rel, stop_at=ws.root):
            return ApplyPatchOutput(
                success=False,
                error=f"Symlink or directory junction detected in target path '{expected_rel}'.",
            )

        from agent_system.subagents.test_generation_agent.assertion_checker import (
            check_generated_test_source,
        )

        if not run_owned_created:
            if not pf.is_added_file:
                return ApplyPatchOutput(
                    success=False,
                    error=f"First write to '{expected_rel}' must add a new file (--- /dev/null).",
                )
            if resolved_target.exists() or _is_reparse_or_symlink(resolved_target):
                return ApplyPatchOutput(
                    success=False,
                    error=f"Refusing to overwrite preexisting test file '{expected_rel}'.",
                )
            try:
                new_content = _apply_hunks("", pf)
            except PatchError as exc:
                return ApplyPatchOutput(success=False, error=str(exc))

            check_result = check_generated_test_source(
                new_content, analysis, target_symbols=target_symbols
            )
            if not check_result.passed:
                reasons = [f.message for f in check_result.findings if f.severity == "error"]
                if not reasons:
                    reasons = [f.message for f in check_result.findings]
                return ApplyPatchOutput(
                    success=False,
                    error="Assertion quality check failed: " + "; ".join(reasons or ["invalid test"]),
                )

            out = apply_patch(
                ApplyPatchInput(
                    repo_path=str(ws.root),
                    diff=tool_input.diff,
                    issue_says_test_is_wrong=False,
                )
            )
            if out.success:
                run_owned_created = True
            return out

        # Retry update on the same run-owned generated test draft.
        old_draft: str | None = None
        if resolved_target.is_file():
            try:
                old_draft = resolved_target.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                return ApplyPatchOutput(success=False, error=f"Cannot read run-owned draft: {exc}")

        try:
            base_text = "" if pf.is_added_file else (old_draft or "")
            new_content = _apply_hunks(base_text, pf)
        except PatchError as exc:
            return ApplyPatchOutput(success=False, error=str(exc))

        check_result = check_generated_test_source(
            new_content, analysis, target_symbols=target_symbols
        )
        if not check_result.passed:
            reasons = [f.message for f in check_result.findings if f.severity == "error"]
            if not reasons:
                reasons = [f.message for f in check_result.findings]
            return ApplyPatchOutput(
                success=False,
                error="Assertion quality check failed: " + "; ".join(reasons or ["invalid test"]),
            )

        clean_diff = build_unified_add_diff(expected_rel, new_content)
        try:
            if resolved_target.exists():
                resolved_target.unlink()
            out = apply_patch(
                ApplyPatchInput(
                    repo_path=str(ws.root),
                    diff=clean_diff,
                    issue_says_test_is_wrong=False,
                )
            )
        except Exception as exc:
            if old_draft is not None:
                resolved_target.parent.mkdir(parents=True, exist_ok=True)
                resolved_target.write_text(old_draft, encoding="utf-8")
            return ApplyPatchOutput(success=False, error=f"Retry patch failed: {exc}")

        if not out.success and old_draft is not None:
            resolved_target.parent.mkdir(parents=True, exist_ok=True)
            resolved_target.write_text(old_draft, encoding="utf-8")
        return out

    return scoped_apply_patch


def build_test_generation_registry(
    ws: Workspace,
    analysis: ModuleASTAnalysis,
    *,
    audit_logger: AuditLogger,
    run_id: str,
    target_symbols: list[str] | None = None,
) -> ToolRegistry:
    """Create a workspace-bound ToolRegistry limited to read tools, scoped apply_patch, and run_tests."""
    registry = ToolRegistry(ws.root, run_id=run_id, audit_logger=audit_logger)

    registry.register(
        name="list_files",
        fn=list_files,
        description="List files in the workspace.",
        input_schema=ListFilesInput,
        output_schema=ListFilesOutput,
    )
    registry.register(
        name="read_file",
        fn=read_file,
        description="Read a file inside the workspace.",
        input_schema=ReadFileInput,
        output_schema=ReadFileOutput,
    )
    registry.register(
        name="search_code",
        fn=search_code,
        description="Search code inside the workspace.",
        input_schema=SearchCodeInput,
        output_schema=SearchCodeOutput,
    )
    registry.register(
        name="apply_patch",
        fn=make_scoped_test_apply_patch(ws, analysis, target_symbols=target_symbols),
        description=f"Atomically create or update only '{analysis.generated_test_path}'.",
        input_schema=ApplyPatchInput,
        output_schema=ApplyPatchOutput,
        action_type="apply_patch",
    )

    def _run_tests_bound(tool_input: RunTestsInput) -> RunTestsOutput:
        return run_tests_with_env(tool_input, extra_pythonpath=analysis.pythonpath_entries)

    registry.register(
        name="run_tests",
        fn=_run_tests_bound,
        description="Run sandboxed pytest with optional coverage measurement.",
        input_schema=RunTestsInput,
        output_schema=RunTestsOutput,
        action_type="run_tests",
    )
    return registry
