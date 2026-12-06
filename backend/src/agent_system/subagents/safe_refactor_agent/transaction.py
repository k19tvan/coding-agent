"""Isolated workspace, Git checkpoint transactions, and safe rollback for UC-10."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.safe_refactor_agent.contracts import RollbackRecord

CHECKPOINT_AUTHOR_NAME = "nhanbui246"
CHECKPOINT_AUTHOR_EMAIL = "24521226@gm.uit.edu.vn"

_IGNORED_DIRS = frozenset({
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".ropeproject",
})
_COPY_IGNORED = shutil.ignore_patterns(*sorted(_IGNORED_DIRS))
_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")


class CheckpointIdentityError(RuntimeError):
    """Raised when Git checkpoint author/committer identity does not match required identity."""


class WorkspaceBoundaryError(ValueError):
    """Raised when a workspace, symlink/junction, or Git boundary check fails."""


@dataclass
class StepSnapshot:
    """Deterministic filesystem + Git checkpoint snapshot taken before or after a step."""

    checkpoint_sha: str
    tree_sha256: str
    inventory: dict[str, str]
    dirs: set[str]
    initial_untracked: set[str] = field(default_factory=set)


def _normalize_win_long_prefix(raw: str) -> str:
    if raw.startswith("\\\\?\\UNC\\"):
        return "\\\\" + raw[8:]
    if raw.startswith("\\\\?\\"):
        return raw[4:]
    return raw


def _is_reparse_or_link(path: Path) -> bool:
    """Return True if *path* is a symlink, Windows junction, or NTFS reparse point."""
    try:
        if path.is_symlink():
            return True
    except OSError:
        pass
    is_junction_fn = getattr(path, "is_junction", None)
    if callable(is_junction_fn):
        try:
            if is_junction_fn():
                return True
        except OSError:
            pass
    try:
        st = os.lstat(path)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        if reparse_flag and bool(getattr(st, "st_file_attributes", 0) & reparse_flag):
            return True
    except OSError:
        pass
    return False


def _make_writable(path: Path, *, is_dir: bool = False) -> None:
    """Clear read-only attributes so unlink/rmdir succeeds on Windows & POSIX."""
    try:
        mode = stat.S_IWRITE | stat.S_IREAD
        if is_dir:
            mode |= stat.S_IEXEC
        os.chmod(path, mode)
    except OSError:
        pass


def _unlink_reparse_or_file(path: Path) -> None:
    """Unlink a file, symlink, or Windows junction without following its target."""
    try:
        path.unlink()
    except PermissionError:
        _make_writable(path, is_dir=False)
        try:
            path.unlink()
        except IsADirectoryError:
            os.rmdir(path)
    except IsADirectoryError:
        try:
            os.rmdir(path)
        except PermissionError:
            _make_writable(path, is_dir=True)
            os.rmdir(path)


def safe_rmtree(path: Path) -> None:
    """Recursively remove *path* without following symlinks or Windows junctions."""
    path = Path(path)
    if _is_reparse_or_link(path):
        _unlink_reparse_or_file(path)
        return
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode):
        try:
            with os.scandir(path) as entries:
                children = [Path(entry.path) for entry in entries]
        except PermissionError:
            _make_writable(path, is_dir=True)
            with os.scandir(path) as entries:
                children = [Path(entry.path) for entry in entries]
        for child in children:
            safe_rmtree(child)
        try:
            path.rmdir()
        except PermissionError:
            _make_writable(path, is_dir=True)
            path.rmdir()
    else:
        _unlink_reparse_or_file(path)


def _validate_identity(author_name: str, author_email: str) -> None:
    if author_name != CHECKPOINT_AUTHOR_NAME or author_email != CHECKPOINT_AUTHOR_EMAIL:
        raise CheckpointIdentityError(
            f"Checkpoint author identity mismatch: got {author_name!r} <{author_email!r}>, "
            f"expected {CHECKPOINT_AUTHOR_NAME!r} <{CHECKPOINT_AUTHOR_EMAIL!r}>."
        )


def _scan_source_repo(source_path: Path) -> set[str]:
    """Scan *source_path* for external/denied symlinks, junctions, or reparse points."""
    initial_links: set[str] = set()

    def _walk(current: Path) -> None:
        with os.scandir(current) as it:
            entries = list(it)
        for entry in entries:
            if entry.name in _IGNORED_DIRS:
                continue
            entry_path = Path(entry.path)
            rel_posix = entry_path.relative_to(source_path).as_posix()
            if _is_reparse_or_link(entry_path):
                if reason := denied_path_reason(rel_posix):
                    raise WorkspaceBoundaryError(
                        f"Denied reparse/symlink path in source repo '{rel_posix}': {reason}"
                    )
                try:
                    raw_target = _normalize_win_long_prefix(os.readlink(entry_path))
                    resolved_target = (entry_path.parent / raw_target).resolve()
                    resolved_target.relative_to(source_path)
                except (OSError, ValueError, RuntimeError) as exc:
                    raise WorkspaceBoundaryError(
                        f"Symlink/junction '{rel_posix}' escapes source repository."
                    ) from exc
                if reason := denied_path_reason(resolved_target):
                    raise WorkspaceBoundaryError(
                        f"Symlink/junction '{rel_posix}' targets denied path: {reason}"
                    )
                initial_links.add(rel_posix)
                continue
            if entry.is_dir(follow_symlinks=False):
                _walk(entry_path)

    _walk(source_path)
    return initial_links


def _clean_git_env(author_name: str | None = None, author_email: str | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    if author_name is not None:
        env["GIT_AUTHOR_NAME"] = author_name
        env["GIT_COMMITTER_NAME"] = author_name
    if author_email is not None:
        env["GIT_AUTHOR_EMAIL"] = author_email
        env["GIT_COMMITTER_EMAIL"] = author_email
    return env


def _read_source_initial_untracked(source_path: Path) -> set[str]:
    """Best-effort read of untracked files in *source_path* without mutating it."""
    git_entry = source_path / ".git"
    if not git_entry.exists() or _is_reparse_or_link(git_entry):
        return set()
    try:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(source_path),
                "-c",
                "core.hooksPath=/dev/null",
                "status",
                "--porcelain",
                "-uall",
            ],
            capture_output=True,
            text=True,
            errors="replace",
            env=_clean_git_env(),
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    if proc.returncode != 0:
        return set()
    untracked: set[str] = set()
    for line in proc.stdout.splitlines():
        if not line.startswith("?? "):
            continue
        raw_rel = line[3:].strip()
        if raw_rel.startswith('"') and raw_rel.endswith('"'):
            raw_rel = raw_rel[1:-1].encode("utf-8").decode("unicode_escape")
        norm = raw_rel.replace("\\", "/").lstrip("./")
        if norm and not any(part in _IGNORED_DIRS for part in norm.split("/")):
            untracked.add(norm)
    return untracked


def _compute_tree_sha256(inventory: dict[str, str], dirs: set[str]) -> str:
    h = hashlib.sha256()
    for rel_path in sorted(inventory):
        h.update(f"F:{rel_path}:{inventory[rel_path]}\n".encode("utf-8"))
    for dir_path in sorted(dirs):
        h.update(f"D:{dir_path}\n".encode("utf-8"))
    return h.hexdigest()


class OwnedRefactorWorkspace:
    """Host-owned isolated workspace copy with a dedicated Git checkpoint repository."""

    def __init__(
        self,
        root: str | Path,
        *,
        owns_root: bool = False,
        source_repo: Path | None = None,
        author_name: str = CHECKPOINT_AUTHOR_NAME,
        author_email: str = CHECKPOINT_AUTHOR_EMAIL,
        initial_untracked: set[str] | None = None,
        initial_links: set[str] | None = None,
    ) -> None:
        self.root = Path(root).resolve()
        self._owns_root = owns_root
        self.source_repo = source_repo
        self.author_name = author_name
        self.author_email = author_email
        self.initial_untracked: set[str] = set(initial_untracked or ())
        self._initial_links: set[str] = set(initial_links or ())
        self._policy = SecurityPolicy(self.root)
        self.baseline_sha: str = ""
        self.known_checkpoints: set[str] = set()
        self._staging_clones: list[Path] = []

    @classmethod
    def create(
        cls,
        source_repo: str | Path,
        *,
        author_name: str = CHECKPOINT_AUTHOR_NAME,
        author_email: str = CHECKPOINT_AUTHOR_EMAIL,
        base_dir: str | Path | None = None,
    ) -> OwnedRefactorWorkspace:
        """Create an isolated owned copy of *source_repo* with a fresh Git checkpoint repo."""
        _validate_identity(author_name, author_email)

        source_path = Path(source_repo).expanduser().resolve()
        if not source_path.exists() or not source_path.is_dir():
            raise WorkspaceBoundaryError(f"Source repo does not exist or is not a directory: {source_repo}")

        initial_links = _scan_source_repo(source_path)
        initial_untracked = _read_source_initial_untracked(source_path)

        parent = Path(tempfile.mkdtemp(prefix="uc10-ws-", dir=base_dir))
        target = parent / source_path.name
        try:
            shutil.copytree(source_path, target, symlinks=True, ignore=_COPY_IGNORED)
            # Ensure .git is completely stripped even if ignore_patterns missed a special entry.
            copied_git = target / ".git"
            if copied_git.exists() or _is_reparse_or_link(copied_git):
                safe_rmtree(copied_git)

            ws = cls(
                target,
                owns_root=True,
                source_repo=source_path,
                author_name=author_name,
                author_email=author_email,
                initial_untracked=initial_untracked,
                initial_links=initial_links,
            )
            ws._init_isolated_git()
            return ws
        except Exception:
            safe_rmtree(parent)
            raise

    @classmethod
    def reattach(
        cls,
        workspace_root: str | Path,
        *,
        baseline_sha: str,
        known_checkpoints: Iterable[str] = (),
        initial_untracked: Iterable[str] = (),
        source_repo: str | Path | None = None,
        author_name: str = CHECKPOINT_AUTHOR_NAME,
        author_email: str = CHECKPOINT_AUTHOR_EMAIL,
    ) -> OwnedRefactorWorkspace:
        """Reattach cleanly to an existing owned workspace on disk (cross-process SQLite resume)."""
        _validate_identity(author_name, author_email)
        root_path = Path(workspace_root).expanduser().resolve()
        ws = cls(
            root_path,
            owns_root=True,
            source_repo=Path(source_repo).expanduser().resolve() if source_repo else None,
            author_name=author_name,
            author_email=author_email,
            initial_untracked=set(initial_untracked),
        )
        ws.verify_git_boundary()
        ws.baseline_sha = baseline_sha
        all_shas = [s for s in dict.fromkeys([baseline_sha, *known_checkpoints]) if s]
        for sha in all_shas:
            ws._verify_commit_identity(sha)
            ws.known_checkpoints.add(sha)
        return ws

    def _git(self, args: list[str], *, check: bool = True) -> str:
        proc = subprocess.run(
            [
                "git",
                "-C",
                str(self.root),
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.autocrlf=false",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            env=_clean_git_env(self.author_name, self.author_email),
            timeout=30,
            check=False,
        )
        if check and proc.returncode != 0:
            raise RuntimeError(
                f"Git command failed ({' '.join(args)}): {(proc.stderr or proc.stdout).strip()}"
            )
        return proc.stdout

    def _init_isolated_git(self) -> None:
        init_proc = subprocess.run(
            ["git", "-C", str(self.root), "-c", "core.hooksPath=/dev/null", "init", "-b", "main"],
            capture_output=True,
            text=True,
            errors="replace",
            env=_clean_git_env(self.author_name, self.author_email),
            timeout=30,
            check=False,
        )
        if init_proc.returncode != 0:
            self._git(["init"])
            self._git(["checkout", "-B", "main"])

        self._git(["config", "user.name", self.author_name])
        self._git(["config", "user.email", self.author_email])
        self._git(["config", "core.autocrlf", "false"])
        self.verify_git_boundary()

        self._stage_non_denied_files(exclude_initial_untracked=True)
        self._git(["commit", "--allow-empty", "-m", "UC-10 baseline checkpoint"])
        sha = self._git(["rev-parse", "HEAD"]).strip()
        self._verify_commit_identity(sha)
        self.baseline_sha = sha
        self.known_checkpoints.add(sha)

    def _verify_commit_identity(self, sha: str) -> None:
        if not _HEX40_RE.match(sha):
            raise CheckpointIdentityError(f"Invalid checkpoint commit SHA: {sha!r}")
        verified = self._git(["rev-parse", "--verify", f"{sha}^{{commit}}"], check=False).strip()
        if verified != sha:
            raise CheckpointIdentityError(f"Checkpoint SHA {sha!r} is not a valid commit object.")
        ident = self._git(["show", "-s", "--format=%an|%ae|%cn|%ce", sha]).strip()
        expected = f"{self.author_name}|{self.author_email}|{self.author_name}|{self.author_email}"
        if ident != expected:
            raise CheckpointIdentityError(
                f"Commit {sha} has identity {ident!r}; expected {expected!r}."
            )

    def verify_git_boundary(self) -> None:
        """Verify *self.root* owns a self-contained .git directory with no external pointers."""
        if not self._owns_root:
            raise WorkspaceBoundaryError("OwnedRefactorWorkspace does not own its root directory.")
        if not self.root.exists() or not self.root.is_dir() or _is_reparse_or_link(self.root):
            raise WorkspaceBoundaryError(f"Owned workspace root is missing or invalid: {self.root}")

        git_dir_path = self.root / ".git"
        if _is_reparse_or_link(git_dir_path) or not git_dir_path.is_dir():
            raise WorkspaceBoundaryError(
                f"Owned workspace .git must be an isolated directory, not a file or link: {git_dir_path}"
            )

        expected_git_dir = git_dir_path.resolve()
        alternates = git_dir_path / "objects" / "info" / "alternates"
        if alternates.exists() or _is_reparse_or_link(alternates):
            raise WorkspaceBoundaryError("Git objects/info/alternates is prohibited in owned workspace.")

        abs_git_dir = Path(self._git(["rev-parse", "--absolute-git-dir"]).strip()).resolve()
        common_dir_raw = self._git(["rev-parse", "--git-common-dir"]).strip()
        common_dir = (
            Path(common_dir_raw).resolve()
            if Path(common_dir_raw).is_absolute()
            else (self.root / common_dir_raw).resolve()
        )
        if abs_git_dir != expected_git_dir or common_dir != expected_git_dir:
            raise WorkspaceBoundaryError(
                f"Git directory escape detected: git_dir={abs_git_dir}, common_dir={common_dir}, expected={expected_git_dir}"
            )

    def _scan_workspace(self, *, allow_new_links: bool) -> tuple[dict[str, str], set[str], list[str]]:
        inventory: dict[str, str] = {}
        dirs: set[str] = set()
        link_paths: list[str] = []

        def _walk(current: Path) -> None:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name)
            for entry in entries:
                if entry.name in _IGNORED_DIRS:
                    continue
                entry_path = Path(entry.path)
                rel_posix = entry_path.relative_to(self.root).as_posix()
                if _is_reparse_or_link(entry_path):
                    if not allow_new_links and rel_posix not in self._initial_links:
                        raise WorkspaceBoundaryError(
                            f"Newly introduced symlink, junction, or reparse point is prohibited: {rel_posix}"
                        )
                    link_paths.append(rel_posix)
                    continue
                if entry.is_dir(follow_symlinks=False):
                    dirs.add(rel_posix)
                    _walk(entry_path)
                elif entry.is_file(follow_symlinks=False):
                    digest = hashlib.sha256(entry_path.read_bytes()).hexdigest()
                    inventory[rel_posix] = digest

        _walk(self.root)
        return inventory, dirs, link_paths

    def snapshot_inventory(self) -> tuple[dict[str, str], set[str], str]:
        """Walk *self.root* safely and return (file_sha256_map, dir_rel_paths, tree_sha256)."""
        inventory, dirs, _ = self._scan_workspace(allow_new_links=False)
        return inventory, dirs, _compute_tree_sha256(inventory, dirs)

    def _stage_non_denied_files(self, *, exclude_initial_untracked: bool = True) -> None:
        # Stage modifications/deletions of already-tracked non-denied files.
        tracked_raw = self._git(["ls-files", "-z"])
        tracked_set = {
            p.replace("\\", "/") for p in tracked_raw.split("\x00") if p
        }
        if tracked_set:
            safe_tracked = [p for p in sorted(tracked_set) if denied_path_reason(p) is None]
            if safe_tracked:
                self._git(["add", "-u", "--", *safe_tracked])

        # Stage new non-denied, non-gitignored files (preserving initial_untracked as untracked).
        others_raw = self._git(["ls-files", "--others", "--exclude-standard", "-z"])
        to_add: list[str] = []
        for raw_rel in others_raw.split("\x00"):
            if not raw_rel:
                continue
            rel_posix = raw_rel.replace("\\", "/")
            if any(part in _IGNORED_DIRS for part in rel_posix.split("/")):
                continue
            if denied_path_reason(rel_posix) is not None:
                continue
            if exclude_initial_untracked and rel_posix in self.initial_untracked and rel_posix not in tracked_set:
                continue
            candidate = self.root / rel_posix
            if _is_reparse_or_link(candidate) or not candidate.is_file():
                continue
            to_add.append(rel_posix)

        for idx in range(0, len(to_add), 100):
            batch = to_add[idx:idx + 100]
            self._git(["add", "--", *batch])

    def create_checkpoint(self, step_id: str, message: str) -> StepSnapshot:
        """Verify identity & boundary, commit non-denied files, and return a StepSnapshot."""
        _validate_identity(self.author_name, self.author_email)
        self.verify_git_boundary()
        inventory, dirs, tree_sha256 = self.snapshot_inventory()

        self._stage_non_denied_files(exclude_initial_untracked=True)
        commit_msg = message.strip() or f"UC-10 checkpoint {step_id}"
        self._git(["commit", "--allow-empty", "-m", commit_msg])
        sha = self._git(["rev-parse", "HEAD"]).strip()
        self._verify_commit_identity(sha)
        self.known_checkpoints.add(sha)

        return StepSnapshot(
            checkpoint_sha=sha,
            tree_sha256=tree_sha256,
            inventory=inventory,
            dirs=dirs,
            initial_untracked=set(self.initial_untracked),
        )

    def create_staging_clone(self) -> Path:
        """Create a disposable copy of *self.root* without .git/caches for candidate previews."""
        self.verify_git_boundary()
        staging_parent = Path(tempfile.mkdtemp(prefix="uc10-stage-"))
        staging_root = staging_parent / self.root.name
        shutil.copytree(self.root, staging_root, symlinks=True, ignore=_COPY_IGNORED)
        self._staging_clones.append(staging_parent)
        return staging_root

    def rollback_to_checkpoint(
        self,
        checkpoint_sha: str,
        pre_snapshot: StepSnapshot,
        reason: str,
        *,
        step_id: str = "rollback",
        verify_api_fn: Callable[[], bool] | None = None,
        verify_tests_fn: Callable[[], bool] | None = None,
    ) -> RollbackRecord:
        """Roll back *self.root* to *checkpoint_sha*, remove step-created untracked artifacts, and verify."""
        self.verify_git_boundary()
        if not isinstance(checkpoint_sha, str) or not _HEX40_RE.match(checkpoint_sha):
            raise WorkspaceBoundaryError(f"Invalid checkpoint SHA: {checkpoint_sha!r}")
        if checkpoint_sha not in self.known_checkpoints:
            raise WorkspaceBoundaryError(
                f"Refusing rollback to unknown checkpoint SHA: {checkpoint_sha!r}"
            )
        self._verify_commit_identity(checkpoint_sha)

        before_inventory, before_dirs, before_links = self._scan_workspace(allow_new_links=True)
        before_tree_sha256 = _compute_tree_sha256(before_inventory, before_dirs)

        self._git(["reset", "--hard", checkpoint_sha])

        # Remove only step-created files, links/junctions, and empty dirs not in pre_snapshot.
        removed_untracked: list[str] = []
        current_inventory, current_dirs, current_links = self._scan_workspace(allow_new_links=True)

        for link_rel in sorted(current_links):
            if link_rel not in pre_snapshot.inventory and link_rel not in self._initial_links:
                _unlink_reparse_or_file(self.root / link_rel)
                removed_untracked.append(link_rel)

        for file_rel in sorted(current_inventory):
            if file_rel not in pre_snapshot.inventory:
                _unlink_reparse_or_file(self.root / file_rel)
                removed_untracked.append(file_rel)

        # Remove empty directories created during the step (deepest paths first).
        for dir_rel in sorted(current_dirs - pre_snapshot.dirs, key=lambda p: p.count("/"), reverse=True):
            dir_path = self.root / dir_rel
            if _is_reparse_or_link(dir_path):
                _unlink_reparse_or_file(dir_path)
                continue
            try:
                if dir_path.is_dir() and not any(dir_path.iterdir()):
                    dir_path.rmdir()
            except PermissionError:
                _make_writable(dir_path, is_dir=True)
                if dir_path.is_dir() and not any(dir_path.iterdir()):
                    dir_path.rmdir()
            except OSError:
                pass

        errors: list[str] = []
        after_tree_sha256 = before_tree_sha256
        after_inventory: dict[str, str] = {}
        inventory_verified = False
        try:
            after_inventory, after_dirs, after_tree_sha256 = self.snapshot_inventory()
            inventory_verified = (
                after_inventory == pre_snapshot.inventory
                and after_tree_sha256 == pre_snapshot.tree_sha256
            )
            if not inventory_verified:
                errors.append("Post-rollback file/directory inventory does not match pre-step snapshot.")
        except (WorkspaceBoundaryError, OSError) as exc:
            errors.append(f"Post-rollback inventory check failed: {exc}")

        api_verified = True
        if verify_api_fn is not None:
            try:
                api_verified = bool(verify_api_fn())
                if not api_verified:
                    errors.append("Post-rollback API verification returned False.")
            except Exception as exc:
                api_verified = False
                errors.append(f"Post-rollback API verification raised: {exc}")

        tests_verified = True
        if verify_tests_fn is not None:
            try:
                tests_verified = bool(verify_tests_fn())
                if not tests_verified:
                    errors.append("Post-rollback test verification returned False.")
            except Exception as exc:
                tests_verified = False
                errors.append(f"Post-rollback test verification raised: {exc}")

        restored_tracked = sorted(
            path
            for path, digest in after_inventory.items()
            if path not in pre_snapshot.initial_untracked
            and before_inventory.get(path) != digest
        )
        preserved_initial_untracked = sorted(
            path for path in pre_snapshot.initial_untracked if path in after_inventory
        )
        recovery_status = (
            "reverted" if (inventory_verified and api_verified and tests_verified) else "recovery_failed"
        )

        return RollbackRecord(
            step_id=step_id,
            checkpoint_sha=checkpoint_sha,
            before_tree_sha256=before_tree_sha256,
            after_tree_sha256=after_tree_sha256,
            removed_untracked_files=sorted(set(removed_untracked)),
            restored_tracked_files=restored_tracked,
            preserved_initial_untracked=preserved_initial_untracked,
            inventory_verified=inventory_verified,
            api_verified=api_verified,
            tests_verified=tests_verified,
            recovery_status=recovery_status,
            reason=reason,
            error="; ".join(errors) if errors else None,
        )

    def diff_from_baseline(self) -> str:
        """Return unified diff between baseline checkpoint and current working tree."""
        self.verify_git_boundary()
        if not self.baseline_sha:
            raise WorkspaceBoundaryError("Baseline checkpoint has not been initialized.")
        return self._git(["diff", self.baseline_sha])

    def cleanup(self) -> None:
        """Safely delete owned workspace and any disposable staging clones."""
        while self._staging_clones:
            clone_parent = self._staging_clones.pop()
            safe_rmtree(clone_parent)
        if self._owns_root:
            safe_rmtree(self.root.parent)

    def __enter__(self) -> OwnedRefactorWorkspace:
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()
