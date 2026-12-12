"""Shared workspace execution for bug fixes, feature steps and safe refactors."""

from pathlib import Path
from typing import Protocol

from agent_system.core.contracts import (
    ApplyPatchInput,
    ApplyPatchOutput,
    RunTestsInput,
    RunTestsOutput,
)


class ExecutionRegistry(Protocol):
    def call(self, name: str, tool_input: object) -> object: ...


class ExecutionService:
    """Use the caller's registry so its permissions, tracing and gates apply."""

    def __init__(self, workspace: str | Path, registry: ExecutionRegistry):
        self.workspace = str(workspace)
        self.registry = registry

    def apply_patch(self, diff: str) -> ApplyPatchOutput:
        request = ApplyPatchInput(repo_path=self.workspace, diff=diff)
        return ApplyPatchOutput.model_validate(self.registry.call("apply_patch", request))

    def run_tests(
        self, selector: str | list[str] | None, *, timeout: float, require_network_namespace: bool
    ) -> RunTestsOutput:
        request = RunTestsInput(
            repo_path=self.workspace,
            selector=selector,
            timeout=timeout,
            require_network_namespace=require_network_namespace,
        )
        return RunTestsOutput.model_validate(self.registry.call("run_tests", request))
