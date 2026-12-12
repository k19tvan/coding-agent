from evals.routing_eval import load_routing_cases
from evals.uc08_ci_eval import load_uc08_cases, evaluate_uc08_cases
from agent_system.orchestrator.router import ROUTE_WIRE
from evals.policy import REGISTERED_SUITES


def test_full_route_coverage_and_mcp_registered():
    assert {r.expected_route for r in load_routing_cases()} == set(ROUTE_WIRE)
    assert "uc11" in REGISTERED_SUITES


def test_ci_bank_uses_recorded_logs():
    cases = load_uc08_cases()
    assert len(cases) == 8 and all(c.log_path and not c.synthetic for c in cases)
    assert evaluate_uc08_cases(cases)["category_accuracy"] >= .75
