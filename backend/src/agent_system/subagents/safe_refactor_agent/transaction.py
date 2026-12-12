"""Isolated workspace, Git checkpoint transactions, and safe rollback for UC-10."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Iterable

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
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_PREIMAGE_DIR_NAME = ".uc10_preimages"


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


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    """Write raw bytes to *target* atomically in the same parent directory."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _is_valid_rel_posix(rel_posix: str) -> bool:
    """Return True if *rel_posix* is a safe normalized repo-relative POSIX path."""
    if not isinstance(rel_posix, str) or not rel_posix or "\x00" in rel_posix or "\\" in rel_posix:
        return False
    if rel_posix.startswith("/") or PureWindowsPath(rel_posix).drive:
        return False
    parts = rel_posix.split("/")
    if any(part in ("", ".", "..") or part in _IGNORED_DIRS for part in parts):
        return False
    return True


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
                "-c",
                "core.quotepath=false",
                "status",
                "--porcelain",
                "-uall",
                "-z",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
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
    tokens = proc.stdout.split("\x00")
    idx = 0
    while idx < len(tokens):
        entry = tokens[idx]
        idx += 1
        if not entry:
            continue
        # In `git status --porcelain -z`, renames/copies emit a second NUL-terminated path.
        if len(entry) >= 3 and (entry[0] in ("R", "C") or entry[1] in ("R", "C")):
            idx += 1
            continue
        if not entry.startswith("?? "):
            continue
        norm = entry[3:].replace("\\", "/")
        while norm.startswith("./"):
            norm = norm[2:]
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
        self._preimage_dir = self.root.parent / _PREIMAGE_DIR_NAME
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
        initial_links: Iterable[str] = (),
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
            initial_links=set(initial_links),
        )
        ws.verify_git_boundary()
        ws._verify_preimage_boundary(create=False, require_exists=False)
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
                "core.quotepath=false",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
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
            encoding="utf-8",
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
        self._capture_preimage(sha, None)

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

    def _verify_preimage_boundary(
        self, *, create: bool = False, require_exists: bool = False
    ) -> tuple[Path, Path]:
        """Verify host-owned preimage directory and its subdirs are safe non-link directories."""
        preimage_root = self._preimage_dir
        if preimage_root == self.root or self.root.parent == self.root:
            raise WorkspaceBoundaryError("Invalid workspace parent for preimage store.")
        if _is_reparse_or_link(preimage_root):
            raise WorkspaceBoundaryError(
                f"Preimage store must not be a symlink or reparse point: {preimage_root}"
            )
        if preimage_root.exists():
            if not preimage_root.is_dir():
                raise WorkspaceBoundaryError(
                    f"Preimage store path is not a directory: {preimage_root}"
                )
        elif create:
            preimage_root.mkdir(parents=True, exist_ok=True)
        elif require_exists:
            raise WorkspaceBoundaryError(f"Preimage store is missing: {preimage_root}")

        objects_dir = preimage_root / "objects"
        checkpoints_dir = preimage_root / "checkpoints"
        for sub in (objects_dir, checkpoints_dir):
            if _is_reparse_or_link(sub):
                raise WorkspaceBoundaryError(
                    f"Preimage subdirectory must not be a symlink or reparse point: {sub}"
                )
            if sub.exists():
                if not sub.is_dir():
                    raise WorkspaceBoundaryError(
                        f"Preimage subdirectory is not a directory: {sub}"
                    )
            elif create:
                sub.mkdir(parents=True, exist_ok=True)
            elif require_exists:
                raise WorkspaceBoundaryError(f"Preimage subdirectory is missing: {sub}")

        if preimage_root.exists():
            resolved_preimage = preimage_root.resolve()
            for sub in (objects_dir, checkpoints_dir):
                if sub.exists():
                    try:
                        sub.resolve().relative_to(resolved_preimage)
                    except (OSError, ValueError) as exc:
                        raise WorkspaceBoundaryError(
                            f"Preimage subdirectory escapes preimage store: {sub}"
                        ) from exc
        return objects_dir, checkpoints_dir

    def _capture_preimage(
        self,
        checkpoint_sha: str,
        snapshot_inventory: dict[str, str] | None = None,
    ) -> None:
        """Capture content-addressed raw preimages for non-denied regular files in initial_untracked."""
        if not _HEX40_RE.match(checkpoint_sha):
            raise WorkspaceBoundaryError(f"Invalid checkpoint SHA for preimage: {checkpoint_sha!r}")
        objects_dir, checkpoints_dir = self._verify_preimage_boundary(create=True)
        resolved_objects = objects_dir.resolve()
        resolved_checkpoints = checkpoints_dir.resolve()

        manifest: dict[str, dict[str, Any]] = {}
        for rel_posix in sorted(self.initial_untracked):
            if not _is_valid_rel_posix(rel_posix):
                raise WorkspaceBoundaryError(
                    f"Invalid initial_untracked path for preimage capture: {rel_posix!r}"
                )
            if denied_path_reason(rel_posix) is not None:
                continue

            current = self.root
            traversed_link = False
            for part in rel_posix.split("/"):
                current = current / part
                if _is_reparse_or_link(current):
                    traversed_link = True
                    break
            if traversed_link:
                continue
            try:
                st = os.lstat(current)
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            try:
                current.resolve().relative_to(self.root)
            except (OSError, ValueError) as exc:
                raise WorkspaceBoundaryError(
                    f"Preimage source path escapes workspace root: {rel_posix}"
                ) from exc

            raw_bytes = current.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
            if (
                snapshot_inventory is not None
                and rel_posix in snapshot_inventory
                and snapshot_inventory[rel_posix] != digest
            ):
                raise WorkspaceBoundaryError(
                    f"Preimage digest mismatch with snapshot inventory for {rel_posix}"
                )

            obj_path = objects_dir / digest
            if _is_reparse_or_link(obj_path):
                raise WorkspaceBoundaryError(
                    f"Preimage object path is a symlink/reparse point: {obj_path}"
                )
            try:
                obj_path.resolve().relative_to(resolved_objects)
            except (OSError, ValueError) as exc:
                raise WorkspaceBoundaryError(
                    f"Preimage object path escapes objects store: {obj_path}"
                ) from exc
            if obj_path.exists():
                if not obj_path.is_file():
                    raise WorkspaceBoundaryError(
                        f"Preimage object path is not a regular file: {obj_path}"
                    )
                if hashlib.sha256(obj_path.read_bytes()).hexdigest() != digest:
                    _make_writable(obj_path, is_dir=False)
                    _atomic_write_bytes(obj_path, raw_bytes)
            else:
                _atomic_write_bytes(obj_path, raw_bytes)

            manifest[rel_posix] = {
                "sha256": digest,
                "mode": stat.S_IMODE(st.st_mode),
            }

        manifest_path = checkpoints_dir / f"{checkpoint_sha}.json"
        if _is_reparse_or_link(manifest_path):
            raise WorkspaceBoundaryError(
                f"Preimage manifest path is a symlink/reparse point: {manifest_path}"
            )
        try:
            manifest_path.resolve().relative_to(resolved_checkpoints)
        except (OSError, ValueError) as exc:
            raise WorkspaceBoundaryError(
                f"Preimage manifest path escapes checkpoints store: {manifest_path}"
            ) from exc
        if manifest_path.exists() and not manifest_path.is_file():
            raise WorkspaceBoundaryError(
                f"Preimage manifest path is not a regular file: {manifest_path}"
            )
        manifest_bytes = json.dumps(
            manifest, sort_keys=True, ensure_ascii=False, indent=2
        ).encode("utf-8")
        _atomic_write_bytes(manifest_path, manifest_bytes)

    def _prepare_safe_restore_target(self, rel_posix: str) -> Path:
        """Create missing parent dirs safely without traversing symlinks/junctions."""
        parts = rel_posix.split("/")
        current = self.root
        for part in parts[:-1]:
            current = current / part
            if _is_reparse_or_link(current):
                raise WorkspaceBoundaryError(
                    f"Refusing preimage restore through symlink/junction: {current}"
                )
            if current.exists():
                if not current.is_dir():
                    raise WorkspaceBoundaryError(
                        f"Parent path for preimage restore is not a directory: {current}"
                    )
            else:
                current.mkdir()
        target = current / parts[-1]
        if _is_reparse_or_link(target):
            if rel_posix in self._initial_links:
                raise WorkspaceBoundaryError(
                    f"Preimage restore target is an initial link: {rel_posix}"
                )
            _unlink_reparse_or_file(target)
        elif target.exists() and target.is_dir():
            safe_rmtree(target)
        try:
            target.parent.resolve().relative_to(self.root)
        except (OSError, ValueError) as exc:
            raise WorkspaceBoundaryError(
                f"Preimage restore target escapes workspace root: {rel_posix}"
            ) from exc
        return target

    def _restore_preimage(self, checkpoint_sha: str, pre_snapshot: StepSnapshot) -> list[str]:
        """Restore initial_untracked files from host-owned preimage manifest, failing closed on corruption."""
        expected_untracked = {
            p for p in pre_snapshot.initial_untracked if denied_path_reason(p) is None
        }
        has_any_untracked = bool(pre_snapshot.initial_untracked)
        try:
            objects_dir, checkpoints_dir = self._verify_preimage_boundary(
                create=False,
                require_exists=has_any_untracked,
            )
        except (WorkspaceBoundaryError, OSError) as exc:
            return [f"Preimage store boundary check failed: {exc}"]

        manifest_path = checkpoints_dir / f"{checkpoint_sha}.json"
        if _is_reparse_or_link(manifest_path):
            return [f"Preimage manifest is a symlink/reparse point: {manifest_path}"]

        if not manifest_path.exists():
            if has_any_untracked:
                return [f"Preimage manifest missing for checkpoint {checkpoint_sha}."]
            return []

        if not manifest_path.is_file():
            return [f"Preimage manifest is not a regular file: {manifest_path}"]
        try:
            manifest_path.resolve().relative_to(checkpoints_dir.resolve())
        except (OSError, ValueError) as exc:
            return [f"Preimage manifest escapes checkpoints store: {exc}"]

        try:
            manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return [f"Preimage manifest is unreadable or corrupt for {checkpoint_sha}: {exc}"]

        if not isinstance(manifest, dict):
            return [f"Preimage manifest has invalid root type for {checkpoint_sha}."]

        errors: list[str] = []
        resolved_objects = objects_dir.resolve()

        for key in manifest:
            if not _is_valid_rel_posix(key):
                return [f"Invalid path key in preimage manifest: {key!r}"]
            if key not in expected_untracked:
                return [f"Unexpected path in preimage manifest: {key!r}"]
            if key not in pre_snapshot.inventory:
                return [
                    f"Preimage manifest contains path absent from pre-step inventory: {key!r}"
                ]

        for rel_posix in sorted(expected_untracked):
            if not _is_valid_rel_posix(rel_posix):
                errors.append(f"Invalid initial_untracked path in snapshot: {rel_posix!r}")
                continue
            if rel_posix not in pre_snapshot.inventory:
                continue

            expected_digest = pre_snapshot.inventory[rel_posix]
            entry = manifest.get(rel_posix)
            if not isinstance(entry, dict):
                errors.append(f"Missing preimage manifest entry for '{rel_posix}'.")
                continue

            manifest_digest = entry.get("sha256")
            mode = entry.get("mode")
            if not isinstance(manifest_digest, str) or not _HEX64_RE.match(manifest_digest):
                errors.append(f"Invalid preimage SHA-256 in manifest for '{rel_posix}'.")
                continue
            if manifest_digest != expected_digest:
                errors.append(
                    f"Preimage manifest SHA-256 mismatch for '{rel_posix}': "
                    f"manifest={manifest_digest}, expected={expected_digest}."
                )
                continue
            if not isinstance(mode, int) or isinstance(mode, bool) or mode < 0 or mode > 0o7777:
                errors.append(
                    f"Invalid file mode in preimage manifest for '{rel_posix}': {mode!r}"
                )
                continue

            obj_path = objects_dir / expected_digest
            if _is_reparse_or_link(obj_path):
                errors.append(f"Preimage object is a symlink/reparse point: {obj_path}")
                continue
            if not obj_path.exists() or not obj_path.is_file():
                errors.append(
                    f"Missing preimage object blob for '{rel_posix}': {expected_digest}"
                )
                continue
            try:
                obj_path.resolve().relative_to(resolved_objects)
                blob_bytes = obj_path.read_bytes()
            except (OSError, ValueError) as exc:
                errors.append(f"Failed to read preimage object for '{rel_posix}': {exc}")
                continue

            actual_digest = hashlib.sha256(blob_bytes).hexdigest()
            if actual_digest != manifest_digest or actual_digest != expected_digest:
                errors.append(
                    f"Corrupted preimage object blob for '{rel_posix}': "
                    f"actual={actual_digest}, expected={expected_digest}."
                )
                continue

            try:
                target = self._prepare_safe_restore_target(rel_posix)
                if target.exists():
                    _make_writable(target, is_dir=False)
                _atomic_write_bytes(target, blob_bytes)
                os.chmod(target, mode)
            except (WorkspaceBoundaryError, OSError) as exc:
                errors.append(f"Failed to restore preimage file '{rel_posix}': {exc}")
                continue

        return errors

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
        self._capture_preimage(sha, inventory)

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
            if link_rel not in self._initial_links:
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
        preimage_errors = self._restore_preimage(checkpoint_sha, pre_snapshot)
        errors.extend(preimage_errors)

        after_tree_sha256 = before_tree_sha256
        after_inventory: dict[str, str] = {}
        inventory_verified = False
        try:
            after_inventory, after_dirs, after_tree_sha256 = self.snapshot_inventory()
            inventory_verified = (
                not preimage_errors
                and after_inventory == pre_snapshot.inventory
                and after_tree_sha256 == pre_snapshot.tree_sha256
            )
            if not preimage_errors and not inventory_verified:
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
