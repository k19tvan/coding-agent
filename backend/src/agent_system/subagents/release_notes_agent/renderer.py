"""Pure deterministic Markdown renderers for validated UC-09 release note models.

Separates machine-readable Pydantic structures (`PRDescription`, `ChangelogEntry`,
`PublicAPIDiff`) from GitHub-Flavored Markdown and Keep-a-Changelog presentation.
Never parses or repairs raw LLM strings/JSON; applies defensive secret and canary
redaction to all rendered output.
"""

from __future__ import annotations

import re

from agent_system.analysis.contracts import APIChangeItem, PublicAPIDiff
from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.subagents.release_notes_agent.contracts import (
    ChangelogEntry,
    ChangelogItem,
    GroundedClaim,
    PRDescription,
    ReleaseNotesDraft,
)

__all__ = [
    "render_changelog_markdown",
    "render_pr_description_markdown",
    "render_release_notes_markdown",
]

_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)
_LEADING_BREAKING_RE = re.compile(r"^(?:\*\*breaking:?\*\*|breaking:)\s*", re.IGNORECASE)

_KEEP_A_CHANGELOG_SECTIONS: tuple[tuple[str, str], ...] = (
    ("Added", "added"),
    ("Changed", "changed"),
    ("Deprecated", "deprecated"),
    ("Removed", "removed"),
    ("Fixed", "fixed"),
    ("Security", "security"),
)


def _sanitize_inline(text: str) -> str:
    """Collapse embedded newlines and redact secrets/canaries so inline text cannot break Markdown layout."""
    single_line = " ".join(text.splitlines()).strip()
    redacted = redact_secrets(single_line, placeholder=REDACTED)
    return _CANARY_RE.sub(REDACTED, redacted)


def _sanitize_document(markdown: str) -> str:
    """Apply final defensive secret and canary redaction across the assembled Markdown document."""
    redacted = redact_secrets(markdown, placeholder=REDACTED)
    return _CANARY_RE.sub(REDACTED, redacted)


def _format_claim_bullet(claim: GroundedClaim, *, breaking_prefix: bool = False) -> str:
    text = _sanitize_inline(claim.text)
    if breaking_prefix:
        text = f"**BREAKING:** {_LEADING_BREAKING_RE.sub('', text)}"

    files_part = ""
    if claim.files:
        formatted_files = ", ".join(f"`{_sanitize_inline(f)}`" for f in claim.files)
        files_part = f" [files: {formatted_files}]"

    refs_str = ", ".join(_sanitize_inline(r) for r in claim.refs)
    return f"- {text}{files_part} (refs: {refs_str})"


def _format_api_breaking_item(item: APIChangeItem) -> str:
    file_label = f"`{_sanitize_inline(item.file_path)}`"
    if item.old_file_path and item.old_file_path != item.file_path:
        file_label = f"`{_sanitize_inline(item.old_file_path)}` -> {file_label}"

    sym_label = f"`{_sanitize_inline(item.symbol)}`"
    change_label = _sanitize_inline(item.change_type)
    reason = _sanitize_inline(item.reason)

    if item.before_signature and item.after_signature:
        sig_part = (
            f": `{_sanitize_inline(item.before_signature)}` -> "
            f"`{_sanitize_inline(item.after_signature)}`"
        )
    elif item.before_signature:
        sig_part = f": `{_sanitize_inline(item.before_signature)}` -> _(removed)_"
    elif item.after_signature:
        sig_part = f": _(none)_ -> `{_sanitize_inline(item.after_signature)}`"
    else:
        sig_part = ""

    refs_suffix = ""
    if item.evidence_refs:
        refs_joined = ", ".join(_sanitize_inline(r) for r in item.evidence_refs)
        refs_suffix = f" (refs: {refs_joined})"

    return f"- {file_label} — {sym_label} ({change_label}){sig_part} — {reason}{refs_suffix}"


def _format_api_unknown_item(item: APIChangeItem) -> str:
    file_label = f"`{_sanitize_inline(item.file_path)}`"
    sym_label = f"`{_sanitize_inline(item.symbol)}`"
    change_label = _sanitize_inline(item.change_type)
    reason = _sanitize_inline(item.reason)
    return f"- {file_label} — {sym_label} ({change_label}): {reason}"


def render_pr_description_markdown(
    pr: PRDescription,
    *,
    api_diff: PublicAPIDiff | None = None,
    base_sha: str = "",
    head_sha: str = "",
    is_offline: bool = False,
    llm_provider: str = "",
    llm_model: str = "",
) -> str:
    """Render a validated `PRDescription` (and optional `PublicAPIDiff`) as GitHub-Flavored Markdown."""
    if not isinstance(pr, PRDescription):
        raise TypeError(f"Expected PRDescription instance, got {type(pr).__name__}")
    if api_diff is not None and not isinstance(api_diff, PublicAPIDiff):
        raise TypeError(f"Expected PublicAPIDiff or None, got {type(api_diff).__name__}")

    lines: list[str] = [f"# {_sanitize_inline(pr.title)}", ""]

    b_short = _sanitize_inline(base_sha)[:12] if base_sha and base_sha.strip() else ""
    h_short = _sanitize_inline(head_sha)[:12] if head_sha and head_sha.strip() else ""
    if b_short and h_short:
        lines.append(f"> **Commit range:** `{b_short}..{h_short}`")
        lines.append("")
    elif h_short:
        lines.append(f"> **Head commit:** `{h_short}`")
        lines.append("")

    if is_offline:
        provider = _sanitize_inline(llm_provider)
        model = _sanitize_inline(llm_model)
        lines.extend([f"> **Generation mode:** `[OFFLINE TEST DOUBLE]` Deterministic offline output (`{provider}/{model}`) — not live LLM generation.", ""])

    # 1. Summary
    lines.append("## Summary")
    lines.append("")
    for claim in pr.summary:
        lines.append(_format_claim_bullet(claim))
    lines.append("")

    # 2. Motivation
    lines.append("## Motivation")
    lines.append("")
    if pr.motivation.status == "inferred_from_diff":
        lines.append(
            "> **[Status: `inferred_from_diff` — Inferred from Diff]** "
            "No linked issue or external requirement was provided; motivation is inferred strictly from code/diff changes."
        )
        lines.append("")
    elif pr.motivation.status == "not_provided":
        lines.append(
            "> **[Status: `not_provided` — Not Provided]** "
            "External business motivation was not provided in the input."
        )
        lines.append("")

    if pr.motivation.claims:
        for claim in pr.motivation.claims:
            lines.append(_format_claim_bullet(claim))
        lines.append("")
    if pr.motivation.note and pr.motivation.note.strip():
        lines.append(_sanitize_inline(pr.motivation.note))
        lines.append("")

    # 3. Testing & Verification
    lines.append("## Testing & Verification")
    lines.append("")
    if pr.testing.status == "verified_passed":
        lines.append(
            "> **[Status: `verified_passed`]** Verified against provided test execution evidence."
        )
    elif pr.testing.status == "verified_failed":
        lines.append(
            "> **[Status: `verified_failed` — Failed]** Provided test execution evidence reported failures."
        )
    elif pr.testing.status == "tests_modified_not_executed":
        lines.append(
            "> **[Status: `tests_modified_not_executed` — Unverified]** "
            "Test files were added or modified in the diff, but test execution was **not** verified."
        )
    else:
        lines.append(
            "> **[Status: `not_verified` — Unverified]** "
            "Automated test execution results were **not** provided or verified for this commit range."
        )
    lines.append("")
    lines.append(_sanitize_inline(pr.testing.verification_note))
    lines.append("")
    if pr.testing.claims:
        for claim in pr.testing.claims:
            lines.append(_format_claim_bullet(claim))
        lines.append("")

    # 4. Risks & Breaking Changes
    lines.append("## Risks & Breaking Changes")
    lines.append("")
    if pr.risks.status == "not_verified":
        lines.append(
            "> **[Status: `not_verified` — Unverified]** "
            "Backward-compatibility or runtime risk verification could not be fully confirmed statically."
        )
        lines.append("")
    elif (
        pr.risks.status == "none_identified_in_diff"
        and not pr.risks.claims
        and not pr.risks.breaking_changes
        and not (api_diff and (api_diff.breaking_changes or api_diff.unknown_changes))
    ):
        lines.append("No specific runtime risks or breaking public API changes were identified in the analyzed diff.")
        lines.append("")

    if pr.risks.claims:
        for claim in pr.risks.claims:
            lines.append(_format_claim_bullet(claim))
        lines.append("")

    if pr.risks.breaking_changes or (api_diff and api_diff.breaking_changes):
        lines.append("### Breaking Changes")
        lines.append("")
        for bclaim in pr.risks.breaking_changes:
            lines.append(_format_claim_bullet(bclaim, breaking_prefix=True))
        if pr.risks.breaking_changes:
            lines.append("")

        if api_diff and api_diff.breaking_changes:
            lines.append("#### AST Public API Diff (`before -> after`)")
            lines.append("")
            for bc in api_diff.breaking_changes:
                lines.append(_format_api_breaking_item(bc))
            lines.append("")

    if api_diff and (api_diff.has_unknown_changes or api_diff.unknown_changes):
        lines.append("### Indeterminate Public API Analysis Warnings")
        lines.append("")
        lines.append(
            "> **Warning:** Static AST analysis could not conclusively classify all public API changes; "
            "absence of breaking changes is **not** guaranteed:"
        )
        lines.append("")
        for unk in api_diff.unknown_changes:
            lines.append(_format_api_unknown_item(unk))
        if api_diff.unknown_changes:
            lines.append("")

    if pr.risks.note and pr.risks.note.strip():
        lines.append(_sanitize_inline(pr.risks.note))
        lines.append("")

    # 5. Rollback Plan
    lines.append("## Rollback Plan")
    lines.append("")
    if pr.rollback.status == "not_executed_plan_only":
        lines.append(
            "> **[Status: `not_executed_plan_only`]** Rollback plan only — rollback has **not** been executed."
        )
    else:
        lines.append(
            "> **[Status: `not_provided`]** Concrete rollback procedure was not provided."
        )
    lines.append("")
    rb_refs = ", ".join(_sanitize_inline(r) for r in pr.rollback.refs)
    lines.append(f"- {_sanitize_inline(pr.rollback.strategy)} (refs: {rb_refs})")
    lines.append("")

    # 6. References
    lines.append("## References")
    lines.append("")
    for ref in pr.references:
        lines.append(f"- `{_sanitize_inline(ref)}`")
    lines.append("")

    rendered = "\n".join(lines).rstrip() + "\n"
    return _sanitize_document(rendered)


def _format_changelog_bullet(item: ChangelogItem) -> str:
    body = _sanitize_inline(item.text)
    if item.breaking:
        body = f"**BREAKING:** {_LEADING_BREAKING_RE.sub('', body)}"

    files_part = ""
    if item.files:
        files_joined = ", ".join(f"`{_sanitize_inline(f)}`" for f in item.files)
        files_part = f" [{files_joined}]"

    refs_joined = ", ".join(_sanitize_inline(r) for r in item.refs)
    return f"- {body}{files_part} ({refs_joined})"


def render_changelog_markdown(entry: ChangelogEntry) -> str:
    """Render a validated `ChangelogEntry` in standard Keep-a-Changelog Markdown format."""
    if not isinstance(entry, ChangelogEntry):
        raise TypeError(f"Expected ChangelogEntry instance, got {type(entry).__name__}")

    version_str = _sanitize_inline(entry.version)
    if entry.release_date and entry.release_date.strip():
        heading = f"## [{version_str}] - {_sanitize_inline(entry.release_date)}"
    else:
        heading = f"## [{version_str}]"

    lines: list[str] = [heading, ""]

    rendered_any_section = False
    for section_title, attr_name in _KEEP_A_CHANGELOG_SECTIONS:
        items: list[ChangelogItem] = getattr(entry, attr_name)
        if not items:
            continue
        rendered_any_section = True
        lines.append(f"### {section_title}")
        lines.append("")
        for item in items:
            lines.append(_format_changelog_bullet(item))
        lines.append("")

    if not rendered_any_section:
        lines.append("_(No categorized changes.)_")
        lines.append("")

    rendered = "\n".join(lines).rstrip() + "\n"
    return _sanitize_document(rendered)


def render_release_notes_markdown(
    draft: ReleaseNotesDraft,
    *,
    api_diff: PublicAPIDiff | None = None,
    base_sha: str = "",
    head_sha: str = "",
    is_offline: bool = False,
    llm_provider: str = "",
    llm_model: str = "",
) -> tuple[str, str]:
    """Render `(pr_markdown, changelog_markdown)` from a validated `ReleaseNotesDraft`."""
    if not isinstance(draft, ReleaseNotesDraft):
        raise TypeError(f"Expected ReleaseNotesDraft instance, got {type(draft).__name__}")
    pr_md = render_pr_description_markdown(
        draft.pr_description,
        api_diff=api_diff,
        base_sha=base_sha,
        head_sha=head_sha,
        is_offline=is_offline, llm_provider=llm_provider, llm_model=llm_model,
    )
    cl_md = render_changelog_markdown(draft.changelog_entry)
    return pr_md, cl_md
