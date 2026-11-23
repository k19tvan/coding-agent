"""Git tools for the workspace. Read tools are safe; commit and push always need approval."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from agent_system.core.contracts import GitCommitInput, GitOutput, GitPushInput, GitReadInput
from agent_system.core.security.policy import denied_path_reason, pushes_to_protected_branch
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError

_TIMEOUT = 60
_MAX_OUTPUT_CHARS = 20_000
# Hooks live in the (copied) repo and would execute arbitrary code.
_BASE = ["git", "-c", "core.hooksPath=/dev/null", "--no-pager"]


def _git(root: Path, *args: str, timeout: int = _TIMEOUT) -> GitOutput:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}
    try:
        proc = subprocess.run(
            [*_BASE, *args], cwd=root, env=env, capture_output=True, text=True,
            errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return GitOutput(success=False, error=f"git {args[0]} timed out after {timeout}s")
    except OSError as exc:
        return GitOutput(success=False, error=f"Cannot run git: {exc}")
    if proc.returncode != 0:
        return GitOutput(success=False, error=(proc.stderr or proc.stdout).strip()[:_MAX_OUTPUT_CHARS])
    return GitOutput(success=True, output=proc.stdout[:_MAX_OUTPUT_CHARS])


def _root(repo_path: str) -> Path:
    return Workspace(repo_path).root


def git_status(tool_input: GitReadInput) -> GitOutput:
    return _git(_root(tool_input.repo_path), "status", "--porcelain=v1", "--branch")


def git_diff(tool_input: GitReadInput) -> GitOutput:
    ref = tool_input.ref
    if ref is not None and ref.startswith("-"):
        return GitOutput(success=False, error="ref must not be an option.")
    args = ["diff", "--no-ext-diff", "--no-textconv"]
    if ref:
        args += [ref, "--"]
    return _git(_root(tool_input.repo_path), *args)


def git_log(tool_input: GitReadInput) -> GitOutput:
    return _git(_root(tool_input.repo_path), "log", f"--max-count={tool_input.max_count}", "--oneline", "--decorate")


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
