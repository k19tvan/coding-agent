"""Run a single command in the workspace without a shell.

Whether a command runs automatically or needs approval is decided by SecurityPolicy before this
function is reached. Allowlisted commands (pytest/ruff/mypy/read-only git) also run offline.
"""

from __future__ import annotations

import shlex
import sys
import tempfile
from pathlib import Path

from agent_system.core.contracts import RunCommandInput, RunCommandOutput
from agent_system.core.security.policy import (
    Action,
    RiskLevel,
    SecurityPolicy,
    is_allowlisted_command,
)
from agent_system.subagents.issue_agent.tools.run_tests import (
    run_sandboxed,
    sandbox_env,
    write_network_guard,
)

_MAX_OUTPUT_CHARS = 8000


def run_command(tool_input: RunCommandInput) -> RunCommandOutput:
    try:
        tokens = shlex.split(tool_input.command)
    except ValueError as exc:
        return RunCommandOutput(success=False, error=f"Cannot parse command: {exc}")
    if not tokens:
        return RunCommandOutput(success=False, error="Empty command.")

    root = Path(tool_input.repo_path).resolve()
    # Defence in depth: the gate already classified this, but never execute a hard-denied command.
    action = Action(action_type="run_command", payload={"input": {"command": tool_input.command}, "kwargs": {}})
    decision = SecurityPolicy(root).classify(action)
    if decision.risk == RiskLevel.PROHIBITED:
        return RunCommandOutput(success=False, error=decision.reason)

    offline = is_allowlisted_command(tokens)
    argv = [sys.executable if tokens[0] in {"python", "python3"} else tokens[0], *tokens[1:]]
    with tempfile.TemporaryDirectory(prefix="run-command-") as tmp:
        guard_dir = Path(tmp)
        write_network_guard(guard_dir)
        try:
            code, stdout, stderr, timed_out = run_sandboxed(
                argv, root, tool_input.timeout, sandbox_env(guard_dir if offline else None), offline=offline,
            )
        except FileNotFoundError:
            return RunCommandOutput(success=False, error=f"Command not found: {tokens[0]}")
        except OSError as exc:
            return RunCommandOutput(success=False, error=f"Cannot run command: {exc}")

    return RunCommandOutput(
        success=code == 0 and not timed_out,
        exit_code=code,
        stdout=stdout[-_MAX_OUTPUT_CHARS:],
        stderr=stderr[-_MAX_OUTPUT_CHARS:],
        timed_out=timed_out,
        error="Command timed out and was killed." if timed_out else (None if code == 0 else f"Exit code {code}"),
    )
