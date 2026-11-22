"""Explicit integration boundary for T03.

An adapter supplied by the host must execute only in its isolated workspace,
enforce SecurityPolicy/HITLGate and test integrity, use a network-disabled test
runner, and terminate subprocess trees on timeout. T07 does not bypass the
registry or implement a shell/patch executor. No production adapter is installed
until T03's actual interface is available and integration-tested.
"""

from pathlib import Path
from typing import Protocol

from agent_system.core.trace import TraceRecorder

from .contracts import BugFixRequest, LocatedContext, PatchCommand, PatchResult, TestCommand, TestRun


class RepairBackend(Protocol):
    workspace_root: Path

    def run_tests(self, command: TestCommand) -> TestRun: ...

    def apply_patch(self, command: PatchCommand) -> PatchResult: ...

    def get_diff(self, *, timeout: float) -> str:
        """Return the complete workspace diff since the run began, including new files."""
        ...


class ContextProvider(Protocol):
    def locate(self, request: BugFixRequest, trace: TraceRecorder) -> LocatedContext: ...


class MissingDependency(RuntimeError):
    """The host has not supplied the T03 execution adapter."""
