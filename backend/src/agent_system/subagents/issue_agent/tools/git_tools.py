"""Git tools for the workspace. Read tools are safe; commit and push always need approval."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path, PureWindowsPath

from agent_system.core.contracts import (
    GitCommitInput,
    GitOutput,
    GitPushInput,
    GitReadInput,
    GitResolveRefsInput,
    GitResolveRefsOutput,
    GitShowFileInput,
    GitShowFileOutput,
)
from agent_system.core.security.policy import (
    SecurityPolicy,
    denied_path_reason,
    pushes_to_protected_branch,
)
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError

_TIMEOUT = 60
_MAX_OUTPUT_CHARS = 20_000
# Hooks live in the (copied) repo and would execute arbitrary code.
_BASE = ["git", "-c", "core.hooksPath=/dev/null", "--no-pager"]

_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _git_env() -> dict[str, str]:
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}


def _git(
    root: Path,
    *args: str,
    timeout: int = _TIMEOUT,
    max_chars: int = _MAX_OUTPUT_CHARS,
) -> GitOutput:
    env = _git_env()
    try:
        proc = subprocess.run(
            [*_BASE, *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return GitOutput(success=False, error=f"git {args[0]} timed out after {timeout}s")
    except OSError as exc:
        return GitOutput(success=False, error=f"Cannot run git: {exc}")
    if proc.returncode != 0:
        return GitOutput(
            success=False,
            error=(proc.stderr or proc.stdout).strip()[:max_chars],
        )
    total_chars = len(proc.stdout)
    truncated = total_chars > max_chars
    return GitOutput(
        success=True,
        output=proc.stdout[:max_chars],
        truncated=truncated,
        total_chars=total_chars,
    )


def _root(repo_path: str) -> Path:
    return Workspace(repo_path).root


def _validate_ref_or_range(ref: str, *, label: str = "ref") -> str | None:
    """Validate a Git revision or range expression for git_diff / git_log."""
    if not isinstance(ref, str) or not ref.strip():
        return f"{label} must be a non-empty string."
    if ref.startswith("-") or ref.lstrip().startswith("-"):
        return f"{label} must not be an option."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in ref):
        return f"{label} must not contain whitespace, null bytes, or control characters."
    if ":" in ref or "@{" in ref or "\\" in ref:
        return f"{label} must not contain ':', '@{{', or '\\' (blob/reflog syntax blocked)."
    return None


def _validate_single_revision(ref: str, *, label: str = "ref") -> str | None:
    """Validate a single Git commit/branch/tag reference (blocks options, ranges, and refspecs)."""
    if not isinstance(ref, str):
        return f"{label} must be a string."
    cleaned = ref.strip()
    if not cleaned:
        return f"{label} must not be empty."
    if cleaned.startswith("-") or ref.startswith("-"):
        return f"{label} must not be an option."
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        return f"{label} must not contain whitespace, null bytes, or control characters."
    if ".." in cleaned or "@{" in cleaned or ":" in cleaned or "\\" in cleaned:
        return f"{label} must be a single commit/branch/tag revision, not a range or refspec."
    return None


def _validate_rel_repo_path(root: Path, raw_path: str) -> tuple[str | None, str | None]:
    """Validate a workspace-relative path (works even for deleted historical files)."""
    if not isinstance(raw_path, str):
        return None, "Path must be a string."
    if not raw_path or "\x00" in raw_path:
        return None, "Invalid path is prohibited."
    if raw_path.startswith("-") or raw_path.lstrip().startswith("-"):
        return None, "Path must not start with '-' (option injection blocked)."
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
        return None, "Path contains prohibited control characters."

    normalized = raw_path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.rstrip("/")

    if not normalized:
        return None, "Path must be a relative file path inside the workspace."
    if (
        normalized.startswith(("/", "~"))
        or PureWindowsPath(raw_path).drive
        or (len(normalized) >= 2 and normalized[1] == ":")
    ):
        return None, "Path traversal outside the workspace is prohibited."

    parts = normalized.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None, "Path traversal outside the workspace is prohibited."
    if any(part.casefold() == ".git" for part in parts):
        return None, "Path is on the security denylist (.git metadata)."

    if reason := denied_path_reason(normalized):
        return None, reason
    if reason := SecurityPolicy(root).check_path(normalized):
        return None, reason
    return normalized, None


def _validate_paths_list(root: Path, paths: list[str]) -> tuple[list[str] | None, str | None]:
    validated: list[str] = []
    for raw_p in paths:
        norm_p, err = _validate_rel_repo_path(root, raw_p)
        if err is not None or norm_p is None:
            return None, err or "Invalid path."
        validated.append(norm_p)
    return validated, None


def git_status(tool_input: GitReadInput) -> GitOutput:
    return _git(
        _root(tool_input.repo_path),
        "status",
        "--porcelain=v1",
        "--branch",
        max_chars=tool_input.max_chars,
    )


def git_diff(tool_input: GitReadInput) -> GitOutput:
    root = _root(tool_input.repo_path)
    ref = tool_input.ref
    if ref is not None:
        if err := _validate_ref_or_range(ref, label="ref"):
            return GitOutput(success=False, error=err)

    validated_paths, path_err = _validate_paths_list(root, tool_input.paths)
    if path_err is not None or validated_paths is None:
        return GitOutput(success=False, error=path_err)

    args = ["diff", "--no-ext-diff", "--no-textconv"]
    if tool_input.staged:
        args.append("--cached")
    if tool_input.name_status:
        args.extend(["--name-status", "-M"])
    elif tool_input.unified is not None:
        args.append(f"-U{tool_input.unified}")

    if ref:
        args.append(ref)
    if ref or validated_paths:
        args.append("--")
        args.extend(validated_paths)

    return _git(root, *args, max_chars=tool_input.max_chars)


def git_log(tool_input: GitReadInput) -> GitOutput:
    root = _root(tool_input.repo_path)
    ref = tool_input.ref
    if ref is not None:
        if err := _validate_ref_or_range(ref, label="ref"):
            return GitOutput(success=False, error=err)

    validated_paths, path_err = _validate_paths_list(root, tool_input.paths)
    if path_err is not None or validated_paths is None:
        return GitOutput(success=False, error=path_err)

    args = ["log", f"--max-count={tool_input.max_count}"]
    if tool_input.skip > 0:
        args.append(f"--skip={tool_input.skip}")

    if tool_input.format == "oneline":
        args.extend(["--oneline", "--decorate"])
    elif tool_input.format == "medium":
        args.append("--format=medium")
    elif tool_input.format == "structured":
        args.extend([
            "--format=%x1e%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%b%x1d",
            "--name-only",
        ])
    else:
        return GitOutput(success=False, error=f"Unsupported git_log format: {tool_input.format!r}")

    if ref:
        args.append(ref)
    if ref or validated_paths:
        args.append("--")
        args.extend(validated_paths)

    return _git(root, *args, max_chars=tool_input.max_chars)


def git_resolve_refs(tool_input: GitResolveRefsInput) -> GitResolveRefsOutput:
    """Verify repository worktree, resolve base_ref and head_ref to 40-hex SHAs, and compute merge-base."""
    if err := _validate_single_revision(tool_input.base_ref, label="base_ref"):
        return GitResolveRefsOutput(success=False, error=err)
    if err := _validate_single_revision(tool_input.head_ref, label="head_ref"):
        return GitResolveRefsOutput(success=False, error=err)

    raw_repo = Path(tool_input.repo_path).expanduser()
    if not raw_repo.exists() or not raw_repo.is_dir():
        return GitResolveRefsOutput(
            success=False,
            error=f"Repository path does not exist or is not a directory: {tool_input.repo_path}",
        )

    root = _root(tool_input.repo_path)
    inside = _git(root, "rev-parse", "--is-inside-work-tree")
    if not inside.success or inside.output.strip().lower() != "true":
        return GitResolveRefsOutput(
            success=False,
            error=inside.error or f"Path is not a Git repository worktree: {tool_input.repo_path}",
        )

    toplevel = _git(root, "rev-parse", "--show-toplevel")
    if not toplevel.success:
        return GitResolveRefsOutput(
            success=False,
            error=toplevel.error or "Failed to verify Git repository root.",
        )
    try:
        if Path(toplevel.output.strip()).resolve() != root.resolve():
            return GitResolveRefsOutput(
                success=False,
                error=f"Path '{tool_input.repo_path}' is not the root of a Git repository.",
            )
    except OSError as exc:
        return GitResolveRefsOutput(success=False, error=f"Invalid Git repository root: {exc}")

    base_ref = tool_input.base_ref.strip()
    head_ref = tool_input.head_ref.strip()

    base_out = _git(root, "rev-parse", "--verify", "--quiet", f"{base_ref}^{{commit}}")
    resolved_base = base_out.output.strip().lower()
    if not base_out.success or not _FULL_SHA_RE.fullmatch(resolved_base):
        return GitResolveRefsOutput(
            success=False,
            error=f"Cannot resolve base_ref '{base_ref}' to a valid commit.",
        )

    head_out = _git(root, "rev-parse", "--verify", "--quiet", f"{head_ref}^{{commit}}")
    resolved_head = head_out.output.strip().lower()
    if not head_out.success or not _FULL_SHA_RE.fullmatch(resolved_head):
        return GitResolveRefsOutput(
            success=False,
            resolved_base_sha=resolved_base,
            error=f"Cannot resolve head_ref '{head_ref}' to a valid commit.",
        )

    if tool_input.comparison_mode == "merge_base":
        mb_out = _git(root, "merge-base", resolved_base, resolved_head)
        effective_base = mb_out.output.strip().lower()
        if not mb_out.success or not _FULL_SHA_RE.fullmatch(effective_base):
            return GitResolveRefsOutput(
                success=False,
                resolved_base_sha=resolved_base,
                resolved_head_sha=resolved_head,
                error=(
                    f"No common merge-base exists between base_ref '{base_ref}' "
                    f"({resolved_base[:7]}) and head_ref '{head_ref}' ({resolved_head[:7]})."
                ),
            )
    else:
        effective_base = resolved_base

    return GitResolveRefsOutput(
        success=True,
        resolved_base_sha=resolved_base,
        effective_base_sha=effective_base,
        resolved_head_sha=resolved_head,
    )


def git_show_file(tool_input: GitShowFileInput) -> GitShowFileOutput:
    """Read a historical file blob at commit_sha:file_path (or staged :file_path when commit_sha='INDEX') without checkout."""
    commit_sha = tool_input.commit_sha.strip() if isinstance(tool_input.commit_sha, str) else ""
    is_index = commit_sha.upper() == "INDEX"
    if not is_index and not _COMMIT_SHA_RE.fullmatch(commit_sha):
        return GitShowFileOutput(
            success=False,
            error="Invalid commit_sha: must be 7-40 hexadecimal characters or 'INDEX'.",
        )

    raw_repo = Path(tool_input.repo_path).expanduser()
    if not raw_repo.exists() or not raw_repo.is_dir():
        return GitShowFileOutput(
            success=False,
            error=f"Repository path does not exist or is not a directory: {tool_input.repo_path}",
        )

    root = _root(tool_input.repo_path)
    posix_path, path_err = _validate_rel_repo_path(root, tool_input.file_path)
    if path_err is not None or posix_path is None:
        return GitShowFileOutput(success=False, error=path_err or "Invalid file_path.")

    if is_index:
        spec = f":{posix_path}"
    else:
        commit_check = _git(root, "rev-parse", "--verify", "--quiet", f"{commit_sha}^{{commit}}")
        resolved_commit = commit_check.output.strip().lower()
        if not commit_check.success or not _FULL_SHA_RE.fullmatch(resolved_commit):
            return GitShowFileOutput(
                success=False,
                exists=False,
                error=f"Commit '{commit_sha}' does not exist in repository.",
            )
        spec = f"{resolved_commit}:{posix_path}"
    env = _git_env()

    try:
        type_proc = subprocess.run(
            [*_BASE, "cat-file", "-t", spec],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return GitShowFileOutput(success=False, error=f"git cat-file timed out after {_TIMEOUT}s")
    except OSError as exc:
        return GitShowFileOutput(success=False, error=f"Cannot run git: {exc}")

    if type_proc.returncode != 0:
        return GitShowFileOutput(success=True, exists=False)

    obj_type = type_proc.stdout.strip()
    if obj_type != "blob":
        return GitShowFileOutput(
            success=False,
            exists=False,
            error=f"Object is '{obj_type}', not a file blob",
        )

    try:
        size_proc = subprocess.run(
            [*_BASE, "cat-file", "-s", spec],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return GitShowFileOutput(success=False, error=f"git cat-file timed out after {_TIMEOUT}s")
    except OSError as exc:
        return GitShowFileOutput(success=False, error=f"Cannot run git: {exc}")

    if size_proc.returncode != 0:
        return GitShowFileOutput(
            success=False,
            exists=False,
            error=(size_proc.stderr or size_proc.stdout).strip() or "Failed to inspect blob size.",
        )

    try:
        blob_size = int(size_proc.stdout.strip())
    except ValueError:
        return GitShowFileOutput(success=False, error="Unexpected output from git cat-file -s.")

    if blob_size > tool_input.max_bytes:
        return GitShowFileOutput(
            success=True,
            exists=True,
            size_bytes=blob_size,
            too_large=True,
            truncated=True,
        )

    try:
        blob_proc = subprocess.run(
            [*_BASE, "cat-file", "blob", spec],
            cwd=root,
            env=env,
            capture_output=True,
            timeout=_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return GitShowFileOutput(success=False, error=f"git cat-file timed out after {_TIMEOUT}s")
    except OSError as exc:
        return GitShowFileOutput(success=False, error=f"Cannot run git: {exc}")

    if blob_proc.returncode != 0:
        err_msg = blob_proc.stderr.decode("utf-8", errors="replace").strip()
        return GitShowFileOutput(
            success=False,
            exists=False,
            error=err_msg or "Failed to read blob contents.",
        )

    raw = blob_proc.stdout
    actual_size = len(raw)
    if b"\x00" in raw:
        return GitShowFileOutput(
            success=True,
            exists=True,
            size_bytes=actual_size,
            is_binary=True,
        )

    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        try:
            decoded = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return GitShowFileOutput(
                success=True,
                exists=True,
                size_bytes=actual_size,
                is_binary=True,
            )

    return GitShowFileOutput(
        success=True,
        exists=True,
        content=decoded,
        size_bytes=actual_size,
        is_binary=False,
        too_large=False,
        truncated=False,
    )


def git_commit(tool_input: GitCommitInput) -> GitOutput:
    ws = Workspace(tool_input.repo_path)
    try:
        if tool_input.paths:
            files = [str(ws.resolve(p).relative_to(ws.root)) for p in tool_input.paths]
        else:
            listing = _git(ws.root, "ls-files", "--modified", "--others", "--exclude-standard", "--deleted")
            if not listing.success:
                return listing
            # Never stage credentials, even when "all changes" was requested.
            files = sorted({f for f in listing.output.splitlines() if f and not denied_path_reason(f)})
    except WorkspaceError as exc:
        return GitOutput(success=False, error=str(exc))
    if not files:
        return GitOutput(success=False, error="Nothing to commit.")

    staged = _git(ws.root, "add", "--", *files)
    if not staged.success:
        return staged
    identity: list[str] = []
    if not _git(ws.root, "config", "user.name").output.strip():
        identity = ["-c", "user.name=issue-agent", "-c", "user.email=issue-agent@localhost"]
    return _git(ws.root, *identity, "commit", "--no-verify", "-m", tool_input.message)


def git_push(tool_input: GitPushInput) -> GitOutput:
    if tool_input.branch.startswith("-") or tool_input.remote.startswith("-"):
        return GitOutput(success=False, error="remote and branch must not be options.")
    if pushes_to_protected_branch(["git", "push", tool_input.remote, tool_input.branch]):
        return GitOutput(success=False, error="Pushing to main/master is prohibited.")
    return _git(_root(tool_input.repo_path), "push", "--", tool_input.remote, tool_input.branch, timeout=120)
