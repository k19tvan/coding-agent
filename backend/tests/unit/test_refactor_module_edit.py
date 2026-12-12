"""Small-module live proposals use a host-generated, verified diff."""
import pytest
from unidiff import PatchSet

from agent_system.core.llm.client import OpenAICompatibleClient
from agent_system.subagents.issue_agent.tools.apply_patch import _apply_hunks
from agent_system.subagents.safe_refactor_agent.module_edit import render_module_diff, single_module

SOURCE = "def size(xs):\n    return len(xs)\n"


def test_render_and_replay():
    target = SOURCE.replace("xs", "items")
    patch = PatchSet(render_module_diff("pkg/api.py", SOURCE, target.rstrip()))[0]
    assert patch.path == "pkg/api.py" and _apply_hunks(SOURCE, patch) == target


@pytest.mark.parametrize("invalid", [SOURCE, SOURCE + "# blank\n", "def", "return 2"])
def test_invalid_edit(invalid):
    with pytest.raises(ValueError):
        render_module_diff("api.py", SOURCE, invalid)


def test_module_bounds():
    client = OpenAICompatibleClient("local", base_url="http://localhost")
    contents = {"api.py": SOURCE}
    assert single_module(client, ["api.py"], contents) == "api.py"
    assert single_module(client, ["api.py", "b.py"], contents) is None
    for path, text in [("x.txt", SOURCE), ("test_x.py", SOURCE), ("tests/api.py", SOURCE),
                       ("api.py", SOURCE.rstrip()), ("api.py", SOURCE * 500)]:
        assert single_module(client, [path], {path: text}) is None


@pytest.mark.parametrize("argument", ["limit=7", "*, label='short'"])
def test_reject_invented_defaults_when_exposing_an_optional_parameter(argument):
    changed = SOURCE.replace("size(xs)", f"size(xs, {argument})")
    with pytest.raises(ValueError, match="Unspecified default"):
        render_module_diff("lib.py", SOURCE, changed, api_goal="Expose a new optional argument")
    assert render_module_diff("lib.py", SOURCE, changed, api_goal=f"Add {argument}")
    neutral = SOURCE.replace("size(xs)", "size(xs, label=None)")
    assert render_module_diff("lib.py", SOURCE, neutral, api_goal="Expose a new optional argument")
