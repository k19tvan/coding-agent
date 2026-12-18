"""T03 production adapter. Only the host chooses the workspace and tool registry.

The snapshot is run-relative (a seeded bug is the starting state), includes new
files, and never stages, commits, resets or cleans the caller's repository.
"""

from __future__ import annotations

import difflib
import os
import re
import time
from pathlib import Path

from agent_system.core.contracts import GitOutput, GitReadInput
from agent_system.core.security.policy import denied_path_reason
from agent_system.subagents.issue_agent.tools.execution import ExecutionService
from agent_system.subagents.issue_agent.tools.registry import default_registry
from agent_system.subagents.issue_agent.tools.workspace import Workspace

from .contracts import PatchCommand, PatchResult, TestCommand, TestRun
from .patches import inspect_diff, validate_selector

_IGNORED = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
            ".mypy_cache", ".ruff_cache", ".target_cache", ".agent_memory"}


class WorkspaceSnapshot:
    """Bounded, guarded bytes for read-only diff evidence, outside model control."""

    def __init__(self, workspace: Workspace):
        self.workspace = workspace
        self.original = self.read(timeout=10)

    def read(self, *, timeout: float) -> dict[str, bytes]:
        deadline = time.monotonic() + timeout
        result, size = {}, 0
        for directory, dirs, files in os.walk(self.workspace.root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in _IGNORED
                             and not denied_path_reason(d)
                             and not (Path(directory) / d).is_symlink())
            for name in sorted(files):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Workspace snapshot deadline exceeded")
                relative = (Path(directory) / name).relative_to(self.workspace.root).as_posix()
                if denied_path_reason(relative):
                    continue
                if (self.workspace.root / relative).is_symlink():
                    raise ValueError("Symlink files cannot enter a repair snapshot")
                path = self.workspace.resolve(relative)
                if not path.is_file() or path.is_symlink():
                    raise ValueError("Snapshot requires regular workspace files")
                if path.stat().st_size > 2_000_000 or len(result) >= 5000:
                    raise ValueError("Workspace snapshot file limit exceeded")
                content = path.read_bytes()
                size += len(content)
                if size > 32_000_000:
                    raise ValueError("Workspace snapshot size limit exceeded")
                result[relative] = content
        return result

    def diff(self, *, timeout: float) -> str:
        current = self.read(timeout=timeout)
        parts = []
        for path in sorted(self.original.keys() | current.keys()):
            before, after = self.original.get(path), current.get(path)
            if before == after:
                continue
            old, new = (before or b"").decode("utf-8"), (after or b"").decode("utf-8")
            if "\x00" in old + new:
                raise ValueError("Binary changes cannot be represented as repair evidence")
            # Compare logical lines for source edits. Keep an EOL-only change
            # visible to the final changed-file and frozen-file checks.
            old_lf = old.replace("\r\n", "\n")
            new_lf = new.replace("\r\n", "\n")
            if old_lf != new_lf:
                old, new = old_lf, new_lf
            lines = difflib.unified_diff(
                old.splitlines(keepends=True), new.splitlines(keepends=True),
                fromfile=f"a/{path}" if before is not None else "/dev/null",
                tofile=f"b/{path}" if after is not None else "/dev/null",
            )
            for line in lines:
                parts.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
        diff = "".join(parts)
        if len(diff) > 200_000:
            raise ValueError("Complete workspace diff exceeds report limit; refusing truncation")
        return diff


class T03RepairBackend:
    """Bind ONLY to a fresh, host-created isolated workspace.

    run_tests and apply_patch are the actual T03 tools. git_diff is a guarded
    read-only snapshot consumer registered through the same policy/HITL path;
    native Git cannot report untracked files relative to a seeded run snapshot.
    """

    def __init__(self, workspace: str | Path, run_id: str, *, registry=None,
                 require_network_namespace: bool = True):
        self.workspace_root = Path(workspace).resolve()
        if not self.workspace_root.is_dir():
            raise ValueError("Workspace must exist")
        self.run_id = run_id
        self.registry = (registry or default_registry).for_workspace(self.workspace_root, run_id=run_id)
        self.execution = ExecutionService(self.workspace_root, self.registry)
        self.snapshot = WorkspaceSnapshot(Workspace(self.workspace_root))
        self.require_network_namespace = require_network_namespace
        self._diff_timeout = 5.0
        self.registry.register("git_diff", self._snapshot_diff,
                               input_schema=GitReadInput, output_schema=GitOutput)

    def _snapshot_diff(self, tool_input: GitReadInput) -> GitOutput:
        if tool_input.ref is not None:
            return GitOutput(success=False, error="Repair diff uses the host's run snapshot only")
        try:
            return GitOutput(success=True, output=self.snapshot.diff(timeout=self._diff_timeout))
        except (ValueError, OSError, TimeoutError) as exc:
            return GitOutput(success=False, error=str(exc))

    def run_tests(self, command: TestCommand) -> TestRun:
        validate_selector(command.selector, self.workspace_root)
        result = self.execution.run_tests(
            command.selector,
            timeout=min(command.timeout, 1800),
            require_network_namespace=self.require_network_namespace,
        )
        status = ("completed" if result.status in {"passed", "failed"} else result.status)
        if status == "completed" and not result.outcomes:
            status = "error"
        # Only relative frames belonging to the run's original snapshot are evidence.
        # Test stdout is untrusted; never use it to open an arbitrary path.
        frames = re.findall(r"(?m)^([\w./-]+\.py):(\d+):", result.output_tail)
        locations = list(dict.fromkeys(
            f"{path}:L{line}" for path, line in frames if path in self.snapshot.original
        ))
        # The console tail can contain only the final failure in a long suite.
        # Preserve the innermost frame of each of the first few failing tests.
        primary = list(dict.fromkeys(f.location for f in result.failures
                                     if f.location.rpartition(":L")[0] in self.snapshot.original))[:4]
        locations = list(dict.fromkeys([*locations[-8:], *primary]))
        # A caught NameError may only appear in pytest's captured output. Keep
        # bounded identifiers, never arbitrary stdout or paths as model input.
        undefined = re.findall(r"""\bname ['"]([A-Za-z_]\w{0,79})['"] is not defined\b""", result.output_tail)
        return TestRun(
            undefined_names=list(dict.fromkeys(undefined))[:5] if result.failures else [],
            source_locations=locations[-12:], status=status, outcomes=result.outcomes, duration=result.duration,
            failures=[f"{f.name}: {f.message}" + (f" at {f.location}" if f.location in primary else "")
                      for f in result.failures],
            failure_details={f.name: f.details for f in result.failures[:4] if f.details},
            error=result.error or ("Missing per-test evidence" if status == "error" else ""),
        )

    def apply_patch(self, command: PatchCommand) -> PatchResult:
        # Defense in depth for direct host callers and resumed operations.
        inspect_diff(command.diff, self.workspace_root)
        result = self.execution.apply_patch(command.diff)
        return PatchResult(applied=result.success, error=result.error or "")

    def get_diff(self, *, timeout: float) -> str:
        self._diff_timeout = timeout
        result = self.registry.call("git_diff", GitReadInput(repo_path=str(self.workspace_root)))
        if not result.success:
            raise ValueError(result.error)
        return result.output


def create_backend(workspace: Path, run_id: str) -> T03RepairBackend:
    """Trusted factory for evals.uc03; T02 already created an isolated workspace."""
    return T03RepairBackend(workspace, run_id)
