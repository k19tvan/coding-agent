"""Contracts and data schemas for CI Log Analysis (UC-08 / T13)."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

FailureCategory = Literal["code_bug", "wrong_test", "flaky", "env_dependency"]


class LogDiagnosis(BaseModel):
    """Structured diagnosis report produced from pytest or CI failure logs."""

    category: FailureCategory = Field(
        ...,
        description="Classified failure root cause category.",
    )
    evidence_lines: list[str] = Field(
        default_factory=list,
        description="Key lines from the log demonstrating the failure cause.",
    )
    suspect_files: list[str] = Field(
        default_factory=list,
        description="Validated workspace relative file paths implicated in the failure.",
    )
    fix_suggestion: str = Field(
        ...,
        description="Concrete suggestion on how to remediate the failure.",
    )
    similar_past_failures: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Past recorded diagnosis entries matching this error signature.",
    )
    error_signature: str = Field(
        default="",
        description="Deterministic signature (hash) computed from exception + location + test ID.",
    )
    test_id: str | None = Field(
        default=None,
        description="Pytest node ID of the failing test (e.g., tests/test_calc.py::test_div).",
    )
    exception_type: str | None = Field(
        default=None,
        description="Exception class name (e.g., ZeroDivisionError, ModuleNotFoundError).",
    )
    confidence: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description="Confidence score of the diagnosis.",
    )
    rerun_recommended: bool = Field(
        default=False,
        description="True if controlled rerun is recommended rather than code modifications.",
    )


class ReducedLog(BaseModel):
    """Result of log reduction preserving essential diagnostic evidence."""

    raw_char_count: int
    reduced_char_count: int
    reduction_ratio: float
    preserved_error_lines: list[str]
    stack_traces: list[str]
    summary_text: str
    truncated: bool = False
