"""UC-07 unit test generation subagent package."""

from __future__ import annotations

from agent_system.subagents.test_generation_agent.contracts import (
    AssertionCheckResult,
    AssertionFinding,
    BugReport,
    CoverageComparison,
    CoverageSnapshot,
    ModuleASTAnalysis,
    RequirementSpec,
    TestGenerationError,
    TestGenerationReport,
    TestGenerationRequest,
    TestGenerationStatus,
    TestRunSummary,
    WorkspaceInvarianceProof,
)

__all__ = [
    "AssertionCheckResult",
    "AssertionFinding",
    "BugReport",
    "CoverageComparison",
    "CoverageSnapshot",
    "ModuleASTAnalysis",
    "RequirementSpec",
    "TestGenerationError",
    "TestGenerationReport",
    "TestGenerationRequest",
    "TestGenerationStatus",
    "TestRunSummary",
    "WorkspaceInvarianceProof",
]
