import pytest

from agent_system.subagents.issue_agent.tools.execution import ExecutionService


class RecordingRegistry:
    def __init__(self, response):
        self.calls = []
        self.response = response

    def call(self, name, tool_input):
        self.calls.append((name, tool_input.model_dump()))
        return self.response


@pytest.mark.parametrize("require_namespace", [True, False])
def test_execution_preserves_test_scope_and_failure_evidence(tmp_path, require_namespace):
    registry = RecordingRegistry({"success": False, "status": "timeout", "error": "timeout"})
    output = ExecutionService(tmp_path, registry).run_tests(
        ["tests/test_demo.py"], timeout=23, require_network_namespace=require_namespace,
    )
    name, request = registry.calls[0]
    assert name == "run_tests"
    assert request["repo_path"] == str(tmp_path)
    assert request["selector"] == ["tests/test_demo.py"]
    assert request["timeout"] == 23
    assert request["require_network_namespace"] is require_namespace
    assert output.status == "timeout" and output.error == "timeout"


def test_execution_returns_registry_patch_denial(tmp_path):
    registry = RecordingRegistry({"success": False, "error": "approval required"})
    output = ExecutionService(tmp_path, registry).apply_patch("diff")
    name, request = registry.calls[0]
    assert name == "apply_patch" and request["repo_path"] == str(tmp_path)
    assert request["diff"] == "diff" and not request["issue_says_test_is_wrong"]
    assert not output.success and output.error == "approval required"
