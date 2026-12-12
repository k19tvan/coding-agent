import pytest

from agent_system.subagents.test_generation_agent.bug_classifier import _verify_requirement_excerpt


SPEC = "For `charge(cost)`, return `cost - 2` rounded up."
POOL = [{"source": "spec_file:pricing.md", "text": "# Fees\n" + SPEC + "\n"}]


def test_rendered_inline_code_copied_from_declared_specification():
    result = _verify_requirement_excerpt("For charge(cost), return cost - 2  rounded up.", "pricing.md", POOL)
    assert result["quote"] == SPEC
    assert "quote" not in POOL[0]


@pytest.mark.parametrize(("quote", "source"), [
    ("For charge(cost), return cost - 2 rounded up.", "other.md"),
    ("return cost + 2 rounded up.", "pricing.md"),
    ("return cost - 3 rounded up.", "pricing.md"),
    ("return cost - 2 rounded down.", "pricing.md"),
    ("return COST - 2 rounded up.", "pricing.md"),
])
def test_changed_requirement_is_not_a_quote(quote, source):
    assert _verify_requirement_excerpt(quote, source, POOL) is None
