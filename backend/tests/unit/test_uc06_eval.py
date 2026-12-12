import json

import pytest

from agent_system.core.config import config
from agent_system.subagents.reviewer_agent.diff import parse_diff
from evals import uc06


@pytest.fixture
def cases():
    return [json.loads(line) for line in uc06.DATA.read_text(encoding="utf-8").splitlines()]


def test_cases_have_unique_ids_and_grounded_labels(tmp_path, cases):
    assert len({case["id"] for case in cases}) == len(cases)
    for case in cases:
        changes = parse_diff(case["diff"], tmp_path)
        assert case["anchors"] == {path: sorted(change.anchors) for path, change in changes.items()}
        for path, line, _ in case["expected"]:
            assert line in changes[path].anchors


def test_same_diff_with_and_without_consumer(tmp_path, monkeypatch, cases):
    monkeypatch.setattr(config, "LLM_PROVIDER", "fake")
    first = next(case for case in cases if case["id"] == "http-get-default")
    second = {**first, "id": "no-client", "files": {"api.py": first["files"]["api.py"]}, "expected": []}
    data = tmp_path / "cases.jsonl"
    data.write_text(json.dumps(first) + "\n" + json.dumps(second), encoding="utf-8")
    monkeypatch.setattr(uc06, "DATA", data)
    result = uc06.evaluate()
    assert [row["verdict"] for row in result["cases"]] == ["request_changes", "approve"]
    assert result["true_positives"] == 1 and result["false_positives"] == 0


@pytest.mark.parametrize("name", ["../api.py", "nested/client.ts", "AGENTS.md"])
def test_unexpected_fixture_names_rejected_before_writing(tmp_path, name):
    with pytest.raises(ValueError, match="fixture filename"):
        uc06._prepare_checkout(tmp_path / "case", {"api.py": "", name: ""})
    assert not list(tmp_path.iterdir())
