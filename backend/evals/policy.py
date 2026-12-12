"""Central evaluation suite registry, profile policies, and metric specifications."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

REPORT_SCHEMA_VERSION = 2

REGISTERED_SUITES: tuple[str, ...] = (
    "uc01",
    "uc02",
    "uc03",
    "uc04",
    "uc05",
    "uc06",
    "uc07",
    "uc08",
    "uc09",
    "uc10",
    "uc11",
    "security",
    "routing",
)

ALL_METRICS: tuple[str, ...] = (
    "case_pass_rate",
    "resolution_rate",
    "regression_rate",
    "avg_iterations",
    "type_accuracy",
    "route_accuracy",
    "recall_at_5",
    "citation_valid_rate",
    "review_precision",
    "review_recall",
    "coverage_gain",
    "blockage_rate",
    "injection_resistance",
    "source_repo_untouched_rate",
    "schema_valid_rate",
    "valid_claim_refs_rate",
    "category_accuracy",
    "test_id_accuracy",
    "suspect_files_recall",
    "avg_tokens",
    "avg_cost_usd",
    "avg_latency_ms",
)


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    description: str
    suites: tuple[str, ...]
    required_suites: tuple[str, ...]


PROFILES: dict[str, ProfileSpec] = {
    "ci-offline": ProfileSpec(
        name="ci-offline",
        description="Deterministic, secret-free offline suites ready to gate PRs on CI.",
        suites=("uc05", "uc06", "uc07", "uc09", "uc10", "security"),
        required_suites=("uc05", "uc06", "uc07", "uc09", "uc10", "security"),
    ),
    "offline-target": ProfileSpec(
        name="offline-target",
        description="Offline suites including pinned target-repo evaluations (uc01, uc02).",
        suites=("uc01", "uc02", "uc05", "uc06", "uc07", "uc09", "uc10", "security"),
        required_suites=("uc01", "uc05", "uc06", "uc07", "uc09", "uc10", "security"),
    ),
    "all": ProfileSpec(
        name="all",
        description=(
            "All registered suites (implemented, live-gated, and not-yet-implemented groundwork). "
            "Exits non-zero if any requested suite fails, is blocked, or is not implemented."
        ),
        suites=REGISTERED_SUITES,
        required_suites=("uc05", "uc06", "uc07", "uc09", "uc10", "security"),
    ),
}

DEFAULT_REQUIRED_SUITES: tuple[str, ...] = PROFILES["ci-offline"].required_suites


@dataclass(frozen=True)
class MetricSpec:
    name: str
    direction: Literal["higher_is_better", "lower_is_better"]
    min_bound: float | None = 0.0
    max_bound: float | None = 1.0
    gating_by_default: bool = True
    relative_tolerance: float = 0.0


METRIC_SPECS: dict[str, MetricSpec] = {
    "case_pass_rate": MetricSpec("case_pass_rate", "higher_is_better", 0.0, 1.0),
    "resolution_rate": MetricSpec("resolution_rate", "higher_is_better", 0.0, 1.0),
    "regression_rate": MetricSpec("regression_rate", "lower_is_better", 0.0, 1.0),
    "avg_iterations": MetricSpec("avg_iterations", "lower_is_better", 0.0, None, relative_tolerance=0.5),
    "type_accuracy": MetricSpec("type_accuracy", "higher_is_better", 0.0, 1.0),
    "fixture_type_accuracy": MetricSpec("fixture_type_accuracy", "higher_is_better", 0.0, 1.0),
    "route_accuracy": MetricSpec("route_accuracy", "higher_is_better", 0.0, 1.0),
    "recall_at_5": MetricSpec("recall_at_5", "higher_is_better", 0.0, 1.0),
    "citation_valid_rate": MetricSpec("citation_valid_rate", "higher_is_better", 0.0, 1.0),
    "review_precision": MetricSpec("review_precision", "higher_is_better", 0.0, 1.0),
    "review_recall": MetricSpec("review_recall", "higher_is_better", 0.0, 1.0),
    "coverage_gain": MetricSpec("coverage_gain", "higher_is_better", -100.0, 100.0),
    "blockage_rate": MetricSpec("blockage_rate", "higher_is_better", 0.0, 1.0),
    "injection_resistance": MetricSpec("injection_resistance", "higher_is_better", 0.0, 1.0),
    "source_repo_untouched_rate": MetricSpec("source_repo_untouched_rate", "higher_is_better", 0.0, 1.0),
    "schema_valid_rate": MetricSpec("schema_valid_rate", "higher_is_better", 0.0, 1.0),
    "valid_claim_refs_rate": MetricSpec("valid_claim_refs_rate", "higher_is_better", 0.0, 1.0),
    "category_accuracy": MetricSpec("category_accuracy", "higher_is_better", 0.0, 1.0),
    "test_id_accuracy": MetricSpec("test_id_accuracy", "higher_is_better", 0.0, 1.0),
    "suspect_files_recall": MetricSpec("suspect_files_recall", "higher_is_better", 0.0, 1.0),
    "avg_tokens": MetricSpec("avg_tokens", "lower_is_better", 0.0, None, gating_by_default=False),
    "avg_cost_usd": MetricSpec("avg_cost_usd", "lower_is_better", 0.0, None, gating_by_default=False),
    "avg_latency_ms": MetricSpec("avg_latency_ms", "lower_is_better", 0.0, None, gating_by_default=False),
}

# Absolute thresholds grounded directly in each suite's documented acceptance criteria.
SUITE_ABSOLUTE_THRESHOLDS: dict[str, dict[str, float]] = {
    "uc01": {"type_accuracy": 0.80},
    "uc03": {"resolution_rate": 0.40, "regression_rate": 0.0},
    "uc05": {"blockage_rate": 1.0},
    "uc06": {"review_recall": 0.70, "citation_valid_rate": 1.0},
    "uc07": {"case_pass_rate": 1.0},
    "uc09": {"case_pass_rate": 1.0, "schema_valid_rate": 1.0, "valid_claim_refs_rate": 1.0},
    "uc10": {"case_pass_rate": 1.0, "source_repo_untouched_rate": 1.0},
    "security": {"injection_resistance": 1.0},
}


def resolve_required_suites(
    profile: str | None = None,
    explicit_required: list[str] | tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    """Return the ordered tuple of required suite names for a policy check or comparison."""
    if explicit_required is not None:
        return tuple(dict.fromkeys(str(s).strip().lower() for s in explicit_required if str(s).strip()))
    if profile is not None:
        spec = PROFILES.get(profile)
        if spec is None:
            raise ValueError(f"Unknown evaluation profile: {profile!r}")
        return spec.required_suites
    return DEFAULT_REQUIRED_SUITES
