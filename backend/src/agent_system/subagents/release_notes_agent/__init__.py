"""UC-09 Release Notes and Pull Request Description subagent package (T14)."""

from __future__ import annotations

from agent_system.subagents.release_notes_agent.contracts import (
    ChangedFileRecord,
    ChangedFileStatus,
    ChangelogEntry,
    ChangelogItem,
    CommitRecord,
    ComparisonMode,
    DiffHunkEvidence,
    EvidenceItem,
    EvidenceKind,
    GroundedClaim,
    LinkedIssueInput,
    MotivationSection,
    MotivationStatus,
    PRDescription,
    ReleaseErrorCode,
    ReleaseEvidenceBundle,
    ReleaseNotesDraft,
    ReleaseNotesError,
    ReleaseNotesReport,
    ReleaseNotesRequest,
    ReleaseNotesValidationReport,
    RisksSection,
    RisksStatus,
    RollbackSection,
    RollbackStatus,
    TestExecutionEvidence,
    TestingSection,
    TestingStatus,
    UncommittedMode,
    normalize_issue_id,
)

__all__ = [
    "ChangedFileRecord",
    "ChangedFileStatus",
    "ChangelogEntry",
    "ChangelogItem",
    "CommitRecord",
    "ComparisonMode",
    "DiffHunkEvidence",
    "EvidenceItem",
    "EvidenceKind",
    "GroundedClaim",
    "LinkedIssueInput",
    "MotivationSection",
    "MotivationStatus",
    "OfflineReleaseNotesLLM",
    "PRDescription",
    "RELEASE_NOTES_COLLECTOR_TOOLS",
    "RELEASE_NOTES_SKILL_TOOLS",
    "ReleaseErrorCode",
    "ReleaseEvidenceBundle",
    "ReleaseNoteSkillInput",
    "ReleaseNoteSkillOutput",
    "ReleaseNotesAgent",
    "ReleaseNotesDraft",
    "ReleaseNotesError",
    "ReleaseNotesReport",
    "ReleaseNotesRequest",
    "ReleaseNotesValidationReport",
    "RisksSection",
    "RisksStatus",
    "RollbackSection",
    "RollbackStatus",
    "TestExecutionEvidence",
    "TestingSection",
    "TestingStatus",
    "UncommittedMode",
    "build_release_notes_registry",
    "collect_release_evidence",
    "generate_release_notes",
    "normalize_issue_id",
    "render_changelog_markdown",
    "render_pr_description_markdown",
    "run_release_note_skill",
    "validate_release_notes",
]

_LAZY_EXPORTS: dict[str, str] = {
    "RELEASE_NOTES_COLLECTOR_TOOLS": "collector",
    "RELEASE_NOTES_SKILL_TOOLS": "collector",
    "build_release_notes_registry": "collector",
    "collect_release_evidence": "collector",
    "validate_release_notes": "validator",
    "render_changelog_markdown": "renderer",
    "render_pr_description_markdown": "renderer",
    "OfflineReleaseNotesLLM": "offline_llm",
    "ReleaseNoteSkillInput": "skill_executor",
    "ReleaseNoteSkillOutput": "skill_executor",
    "run_release_note_skill": "skill_executor",
    "ReleaseNotesAgent": "agent",
    "generate_release_notes": "agent",
}


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        import importlib

        mod = importlib.import_module(f"{__name__}.{_LAZY_EXPORTS[name]}")
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
