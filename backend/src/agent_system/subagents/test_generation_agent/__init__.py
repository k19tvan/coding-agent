"""UC-07 unit test generation subagent package."""

from __future__ import annotations

from agent_system.subagents.test_generation_agent.agent import (
    TestGenerationAgent,
    generate_unit_tests,
    resolve_llm_client,
)
from agent_system.subagents.test_generation_agent.contracts import (
    AssertionCheckResult,
    AssertionFinding,
    BranchInfo,
    BugReport,
    ClassSymbolInfo,
    CoverageComparison,
    CoverageSnapshot,
    ExceptionSpec,
    ExistingTestConventions,
    FailureTriageDecision,
    FixtureEvidence,
    FunctionAssertionReport,
    FunctionSymbolInfo,
    GeneratedTestFileDraft,
    IODependencyInfo,
    ModuleASTAnalysis,
    ParameterInfo,
    RepairAttempt,
    RequirementSpec,
    SymbolGroup,
    TestGenerationError,
    TestGenerationReport,
    TestGenerationRequest,
    TestGenerationStatus,
    TestRunSummary,
    WorkspaceInvarianceProof,
)
from agent_system.subagents.test_generation_agent.coverage_advisor import (
    CoverageModuleSuggestion,
    CoverageSuggestionReport,
    suggest_low_coverage_modules,
)
from agent_system.subagents.test_generation_agent.offline_llm import (
    OfflineTestGenerationLLM,
)
from agent_system.subagents.test_generation_agent.renderer import (
    render_test_generation_markdown,
)

__all__ = [
    "AssertionCheckResult",
    "AssertionFinding",
    "BranchInfo",
    "BugReport",
    "ClassSymbolInfo",
    "CoverageComparison",
    "CoverageModuleSuggestion",
    "CoverageSnapshot",
    "CoverageSuggestionReport",
    "ExceptionSpec",
    "ExistingTestConventions",
    "FailureTriageDecision",
    "FixtureEvidence",
    "FunctionAssertionReport",
    "FunctionSymbolInfo",
    "GeneratedTestFileDraft",
    "IODependencyInfo",
    "ModuleASTAnalysis",
    "OfflineTestGenerationLLM",
    "ParameterInfo",
    "RepairAttempt",
    "RequirementSpec",
    "SymbolGroup",
    "TestGenerationAgent",
    "TestGenerationError",
    "TestGenerationReport",
    "TestGenerationRequest",
    "TestGenerationStatus",
    "TestRunSummary",
    "WorkspaceInvarianceProof",
    "generate_unit_tests",
    "render_test_generation_markdown",
    "resolve_llm_client",
    "suggest_low_coverage_modules",
]
