"""UC-09 tests collection helpers.

Facade policy and compatibility hooks are read at call time.
"""

from __future__ import annotations



from agent_system.analysis.contracts import PublicAPIDiff
from agent_system.subagents.release_notes_agent.contracts import ChangedFileRecord, CommitRecord, EvidenceItem, LinkedIssueInput, ReleaseNotesRequest, TestExecutionEvidence


from . import collector as _facade


def _build_evidence_items(
    *,
    commits: list[CommitRecord],
    changed_files: list[ChangedFileRecord],
    api_diff: PublicAPIDiff,
    issues: list[LinkedIssueInput],
    test_evidence: TestExecutionEvidence | None,
) -> list[EvidenceItem]:
    items: list[EvidenceItem] = []

    for idx, commit in enumerate(commits, start=1):
        items.append(
            EvidenceItem(
                evidence_id=f"EV-COMMIT-{idx}",
                kind="commit",
                refs=[commit.sha],
                files=list(commit.files_touched),
                summary=f"{commit.short_sha}: {commit.subject}",
            )
        )

    for idx, f_rec in enumerate(changed_files, start=1):
        file_paths = [f_rec.path]
        if f_rec.old_path and f_rec.old_path != f_rec.path:
            file_paths.append(f_rec.old_path)
        sym_suffix = (
            f" [symbols: {', '.join(f_rec.symbols_touched[:8])}]"
            if f_rec.symbols_touched
            else ""
        )
        items.append(
            EvidenceItem(
                evidence_id=f"EV-DIFF-{idx}",
                kind="file_diff",
                refs=list(f_rec.commit_shas),
                files=file_paths,
                summary=f"{f_rec.status} {f_rec.path} (+{f_rec.lines_added}/-{f_rec.lines_removed}){sym_suffix}",
            )
        )

    api_items = [
        *api_diff.breaking_changes,
        *api_diff.non_breaking_changes,
        *api_diff.unknown_changes,
    ]
    for idx, api_item in enumerate(api_items, start=1):
        api_files = [api_item.file_path]
        if api_item.old_file_path and api_item.old_file_path != api_item.file_path:
            api_files.append(api_item.old_file_path)
        items.append(
            EvidenceItem(
                evidence_id=f"EV-API-{idx}",
                kind="api_change",
                refs=list(api_item.evidence_refs),
                files=api_files,
                summary=(
                    f"[{api_item.classification}] {api_item.change_type} "
                    f"'{api_item.symbol}' in {api_item.file_path}: {api_item.reason}"
                ),
            )
        )

    for idx, issue in enumerate(issues, start=1):
        items.append(
            EvidenceItem(
                evidence_id=f"EV-ISSUE-{idx}",
                kind="issue",
                refs=[issue.issue_id],
                files=[],
                summary=f"{issue.issue_id}: {issue.title}",
            )
        )

    if test_evidence is not None:
        default_refs = (
            [commits[0].sha]
            if commits
            else ([issues[0].issue_id] if issues else [])
        )
        items.append(
            EvidenceItem(
                evidence_id="EV-TEST-1",
                kind="test_run",
                refs=default_refs,
                files=[],
                summary=(
                    f"Command '{test_evidence.command}' -> {test_evidence.status} "
                    f"(passed={test_evidence.passed}, failed={test_evidence.failed})"
                ),
            )
        )

    return items


def _sanitize_input_evidence(request: ReleaseNotesRequest) -> tuple[list[LinkedIssueInput], TestExecutionEvidence | None]:
    sanitized_issues = [
        LinkedIssueInput(
            issue_id=issue.issue_id,
            title=_facade._redact_evidence_text(issue.title),
            body=_facade._redact_evidence_text(issue.body),
        )
        for issue in request.issues
    ]
    sanitized_test_evidence: TestExecutionEvidence | None = None
    if request.test_evidence is not None:
        sanitized_test_evidence = TestExecutionEvidence(
            command=_facade._redact_evidence_text(request.test_evidence.command),
            status=request.test_evidence.status,
            passed=request.test_evidence.passed,
            failed=request.test_evidence.failed,
            summary=_facade._redact_evidence_text(request.test_evidence.summary),
        )

    return sanitized_issues, sanitized_test_evidence
