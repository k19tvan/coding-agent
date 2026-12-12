"""Markdown summary renderer for UC-07 TestGenerationReport."""

from __future__ import annotations

from agent_system.subagents.test_generation_agent.contracts import TestGenerationReport


def render_test_generation_markdown(report: TestGenerationReport) -> str:
    """Render a concise, human-readable Markdown report for a UC-07 run."""
    lines: list[str] = [
        f"# UC-07 Unit Test Generation Report (`{report.status}`)",
        "",
        f"- **Run ID:** `{report.run_id}`",
        f"- **Target File:** `{report.target_file}`",
    ]
    if report.import_module:
        lines.append(f"- **Import Module:** `{report.import_module}`")
    if report.generated_test_path:
        lines.append(f"- **Generated Test File:** `{report.generated_test_path}`")
    if report.error_code:
        lines.append(f"- **Error Code:** `{report.error_code}`")
    lines.append(f"- **Summary:** {report.message}")

    if report.coverage is not None:
        cov = report.coverage
        lines.extend(
            [
                "",
                "## Coverage",
                f"- **Before:** {cov.before.percent_covered:.2f}% "
                f"({cov.before.covered_statements}/{cov.before.num_statements} statements, "
                f"mode=`{cov.before.measurement_mode}`)",
                f"- **After:** {cov.after.percent_covered:.2f}% "
                f"({cov.after.covered_statements}/{cov.after.num_statements} statements, "
                f"mode=`{cov.after.measurement_mode}`)",
                f"- **Delta:** {cov.delta_percentage_points:+.2f} pp "
                f"(required >= {cov.min_required_delta:.2f} pp, "
                f"attainable={cov.threshold_attainable}, met={cov.threshold_met})",
            ]
        )

    run_sections = [
        ("Baseline Tests", report.baseline_tests),
        ("Generated Tests Run", report.generated_tests_run),
        ("Full Suite Run", report.full_suite_run),
    ]
    if any(sec is not None for _, sec in run_sections):
        lines.extend(["", "## Test Execution"])
        for label, summary in run_sections:
            if summary is None:
                continue
            lines.append(
                f"- **{label}:** status=`{summary.status}` "
                f"(collected={summary.collected}, passed={summary.passed}, "
                f"failed={summary.failed}, errors={summary.errors}, skipped={summary.skipped})"
            )

    if report.assertion_check is not None:
        ac = report.assertion_check
        lines.extend(
            [
                "",
                "## Static Assertion Quality Check",
                f"- **Passed:** {ac.passed} ({ac.valid_test_count}/{ac.test_count} valid tests)",
            ]
        )
        error_findings = [f for f in ac.findings if f.severity == "error"]
        for finding in error_findings[:10]:
            lines.append(f"  - `{finding.code}` ({finding.test_name or 'module'}): {finding.message}")

    if report.bug_reports:
        lines.extend(["", f"## Detected Source Bugs ({len(report.bug_reports)})"])
        for bug in report.bug_reports:
            lines.extend(
                [
                    f"### `{bug.bug_id}` — `{bug.target_symbol}` (`{bug.source_file}:{bug.source_line}`)",
                    f"- **Requirement Source:** `{bug.requirement_source}`",
                    f"- **Requirement Excerpt:** {bug.requirement_excerpt}",
                    f"- **Expected Behavior:** {bug.expected_behavior}",
                    f"- **Actual Behavior:** {bug.actual_behavior}",
                    f"- **Reproduction Test:** `{bug.reproduction_test_file}::{bug.reproduction_test_name}`",
                ]
            )

    if report.repair_history:
        lines.extend(["", f"## Repair History ({len(report.repair_history)} attempt(s))"])
        for attempt in report.repair_history:
            lines.append(
                f"- **Attempt {attempt.attempt}** (`{attempt.trigger}`): {attempt.reason} -> {attempt.action_taken}"
            )

    if report.invariance is not None:
        inv = report.invariance
        lines.extend(
            [
                "",
                "## Workspace Invariance Proof",
                f"- **Verified:** {inv.verified} (preexisting files checked={inv.preexisting_file_count})",
                f"- **Run-Created Test File:** `{inv.run_created_test_file or '(none)'}`",
            ]
        )
        if inv.modified_preexisting_files:
            lines.append(f"- **Modified Preexisting Files:** {', '.join(inv.modified_preexisting_files)}")
        if inv.deleted_preexisting_files:
            lines.append(f"- **Deleted Preexisting Files:** {', '.join(inv.deleted_preexisting_files)}")
        if inv.unexpected_new_files:
            lines.append(f"- **Unexpected New Files:** {', '.join(inv.unexpected_new_files)}")

    if report.mutation is not None and report.mutation.enabled:
        mut = report.mutation
        score_text = f"{mut.mutation_score:.2%}" if mut.mutation_score is not None else "N/A"
        lines.extend(
            [
                "",
                "## Mutation Check (Opt-In)",
                f"- **Status:** `{mut.status}`",
                f"- **Score:** {score_text} (`{mut.score_formula}`, denominator={mut.evaluated_denominator})",
                (
                    f"- **Counts:** total={mut.total_generated}, killed={mut.killed}, "
                    f"survived={mut.survived}, invalid={mut.invalid}, "
                    f"timeout={mut.timeout}, error={mut.error}"
                ),
            ]
        )
        for note in mut.notes:
            lines.append(f"- **Note:** {note}")

    if report.warnings:
        lines.extend(["", "## Warnings"])
        for warning in report.warnings:
            lines.append(f"- {warning}")

    return "\n".join(lines) + "\n"
