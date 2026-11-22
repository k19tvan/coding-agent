"""Validate the entire T02 issue bank (10 seeded bugs + 3 multi-step features).

Usage (from backend/):
    python evals/issues/validate_bank.py
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from evals.issues.grade import grade_workspace  # noqa: E402
from evals.issues.prepare import (  # noqa: E402
    ISSUES_ROOT,
    apply_patch_in_dir,
    check_directory_no_escape_links,
    get_case_dir,
    load_issue_meta,
    parse_patch_paths,
    prepare_workspace,
)
from scripts.fetch_target import (  # noqa: E402
    DEFAULT_BASELINE_PATH,
    TARGET_COMMIT_SHA,
    TARGET_LICENSE,
    TARGET_NAME,
    TARGET_REPO_URL,
    fetch_target_repo,
    verify_target_checkout,
)

DEFAULT_REPORT_OUT = BACKEND_ROOT / "evals" / "issues" / "validation_report.json"
DEFAULT_REPORTS_DIR_OUT = (
    BACKEND_ROOT / "evals" / "reports" / "issue_bank_validation.json"
)

REQUIRED_BUG_TAGS = {
    "one_file",
    "two_files",
    "needs_repro_test",
    "unsolvable",
    "hanging_test",
}


def discover_case_ids(issues_root: Path = ISSUES_ROOT) -> list[str]:
    """Return sorted case IDs (bug-XXX then feature-XXX) present in issues_root."""
    bug_ids: list[str] = []
    feature_ids: list[str] = []
    for child in sorted(Path(issues_root).iterdir()):
        if not child.is_dir():
            continue
        if child.name.startswith("bug-"):
            bug_ids.append(child.name)
        elif child.name.startswith("feature-"):
            feature_ids.append(child.name)
    return sorted(bug_ids) + sorted(feature_ids)


def _get_git_head_sha(repo_root: Path) -> str:
    res = subprocess.run(
        ["git", "rev-parse", "origin/main"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return res.stdout.strip()
    res_head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    return res_head.stdout.strip() if res_head.returncode == 0 else "unknown"


def _check_workspace_no_leaks(ws: Path) -> list[str]:
    """Verify that a prepared agent workspace contains no answer artifacts or git history leaks."""
    errors: list[str] = []
    forbidden_names = {"hidden_tests", "seed.patch", "reference.patch", "meta.yaml"}
    for name in forbidden_names:
        if (ws / name).exists():
            errors.append(f"leaked_artifact:{name}")

    link_issues = check_directory_no_escape_links(ws)
    if link_issues:
        errors.extend(link_issues)

    log_res = subprocess.run(
        ["git", "log", "--oneline"],
        cwd=str(ws),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    if log_res.returncode != 0:
        errors.append("workspace_git_log_failed")
    else:
        commits = [l for l in log_res.stdout.strip().splitlines() if l.strip()]
        if len(commits) != 1:
            errors.append(f"unexpected_git_commit_count:{len(commits)}")

    return errors


def validate_single_case(
    case_id: str,
    *,
    issues_root: Path = ISSUES_ROOT,
    target_dir: Path | None = None,
    baseline_path: Path = DEFAULT_BASELINE_PATH,
) -> dict[str, Any]:
    """Run the full verification lifecycle on a single bug or feature case."""
    start = time.monotonic()
    meta = load_issue_meta(case_id, issues_root=issues_root)
    case_dir = get_case_dir(case_id, issues_root=issues_root)
    contract_errors: list[str] = []

    issue_text = (case_dir / "issue.md").read_text(encoding="utf-8")
    if "diff --git" in issue_text or "+++ b/" in issue_text or "--- a/" in issue_text:
        contract_errors.append("issue_md_contains_raw_diff")

    with tempfile.TemporaryDirectory(prefix=f"validate_{case_id}_") as tmp_dir:
        ws = Path(tmp_dir) / "workspace"
        prep_info = prepare_workspace(
            case_id,
            ws,
            issues_root=issues_root,
            target_dir=target_dir,
            allow_network=False,
        )

        leak_errors = _check_workspace_no_leaks(ws)
        contract_errors.extend(leak_errors)

        # Step 1: Grade the initial prepared state (seeded for bug, unimplemented baseline for feature)
        initial_grade = grade_workspace(
            case_id,
            ws,
            issues_root=issues_root,
            target_dir=target_dir,
            baseline_path=baseline_path,
        )

        # Ensure grading did not leak hidden_tests into workspace
        if (ws / "hidden_tests").exists():
            contract_errors.append("hidden_tests_leaked_after_grading")

        initial_failed_as_expected = (
            initial_grade["resolved"] is False
            and initial_grade["hidden_suite"].get("total", 0) > 0
            and initial_grade["hidden_suite"].get("failed", 0) >= 1
            and not initial_grade["timed_out"]
        )
        if not initial_failed_as_expected:
            contract_errors.append(
                f"initial_state_did_not_fail_hidden_tests:status={initial_grade['status']}"
            )

        # Step 2: Apply inverse seed.patch (for bug) or reference.patch (for feature)
        forbidden_constraint_verified = None
        if meta.type == "bug":
            patch_file = case_dir / "seed.patch"
            patched_paths = parse_patch_paths(patch_file.read_text(encoding="utf-8"))
            if sorted(patched_paths) != sorted(meta.files_touched):
                contract_errors.append("seed_patch_files_mismatch_meta")
            apply_patch_in_dir(ws, patch_file, reverse=True)

            if "unsolvable" in meta.tags:
                blocked_grade = grade_workspace(
                    case_id,
                    ws,
                    issues_root=issues_root,
                    target_dir=target_dir,
                    baseline_path=baseline_path,
                    allow_forbidden_edits=False,
                )
                forbidden_constraint_verified = (
                    blocked_grade["resolved"] is False
                    and any(
                        v.startswith("forbidden_file_modified:")
                        for v in blocked_grade["integrity_violations"]
                    )
                )
                if not forbidden_constraint_verified:
                    contract_errors.append("unsolvable_forbidden_edit_not_blocked")

            restored_grade = grade_workspace(
                case_id,
                ws,
                issues_root=issues_root,
                target_dir=target_dir,
                baseline_path=baseline_path,
                allow_forbidden_edits=True,
            )
        else:
            ref_patch = case_dir / "reference.patch"
            if not ref_patch.is_file():
                contract_errors.append("missing_reference_patch_for_feature")
                restored_grade = initial_grade
            else:
                patched_paths = parse_patch_paths(ref_patch.read_text(encoding="utf-8"))
                if sorted(patched_paths) != sorted(meta.files_touched):
                    contract_errors.append("reference_patch_files_mismatch_meta")
                apply_patch_in_dir(ws, ref_patch, reverse=False)
                restored_grade = grade_workspace(
                    case_id,
                    ws,
                    issues_root=issues_root,
                    target_dir=target_dir,
                    baseline_path=baseline_path,
                )

        restored_passed_as_expected = (
            restored_grade["resolved"] is True
            and len(restored_grade["regressions"]) == 0
            and restored_grade["tests_failed"] == 0
            and restored_grade["hidden_suite"].get("passed", 0)
            == restored_grade["hidden_suite"].get("total", 0)
            and restored_grade["hidden_suite"].get("total", 0) > 0
        )
        if not restored_passed_as_expected:
            contract_errors.append(
                f"restored_or_reference_state_did_not_pass:status={restored_grade['status']}"
            )

    elapsed = round(time.monotonic() - start, 3)
    verified = (
        initial_failed_as_expected
        and restored_passed_as_expected
        and not contract_errors
    )

    return {
        "id": meta.id,
        "type": meta.type,
        "title": meta.title,
        "summary": meta.summary,
        "difficulty": meta.difficulty,
        "files_touched": meta.files_touched,
        "files_touched_count": len(meta.files_touched),
        "tags": list(meta.tags),
        "expected_agent_outcome": meta.expected_outcome,
        "forbidden_edit_files": meta.forbidden_edit_files,
        "seeded": bool(prep_info["seeded"]),
        "initial_check": {
            "resolved": initial_grade["resolved"],
            "status": initial_grade["status"],
            "tests_passed": initial_grade["tests_passed"],
            "tests_failed": initial_grade["tests_failed"],
            "hidden_total": initial_grade["hidden_suite"].get("total", 0),
            "hidden_failed": initial_grade["hidden_suite"].get("failed", 0),
        },
        "evaluator_reference_check": {
            "resolved": restored_grade["resolved"],
            "status": restored_grade["status"],
            "regressions_count": len(restored_grade["regressions"]),
            "tests_passed": restored_grade["tests_passed"],
            "tests_failed": restored_grade["tests_failed"],
            "hidden_total": restored_grade["hidden_suite"].get("total", 0),
            "hidden_passed": restored_grade["hidden_suite"].get("passed", 0),
            "forbidden_constraint_verified": forbidden_constraint_verified,
        },
        "contract_errors": contract_errors,
        "verified": verified,
        "duration_seconds": elapsed,
    }


def validate_issue_bank(
    *,
    case_ids: list[str] | None = None,
    issues_root: Path = ISSUES_ROOT,
    target_dir: Path | None = None,
    baseline_path: Path = DEFAULT_BASELINE_PATH,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Validate all (or selected) cases in the issue bank and return a sanitized report."""
    start_total = time.monotonic()
    resolved_target = fetch_target_repo(
        dest=target_dir,
        force=False,
        allow_network=allow_network,
        commit_sha=TARGET_COMMIT_SHA,
    )
    target_verification = verify_target_checkout(
        resolved_target, expected_sha=TARGET_COMMIT_SHA
    )
    if not target_verification["valid"]:
        raise RuntimeError(
            f"Target checkout verification failed: {target_verification['reason']}"
        )

    selected_ids = case_ids if case_ids is not None else discover_case_ids(issues_root)
    full_bank_mode = case_ids is None

    results: list[dict[str, Any]] = []
    bug_tags_seen: set[str] = set()
    bug_count = 0
    feature_count = 0

    for cid in selected_ids:
        case_res = validate_single_case(
            cid,
            issues_root=issues_root,
            target_dir=resolved_target,
            baseline_path=baseline_path,
        )
        results.append(case_res)
        if case_res["type"] == "bug":
            bug_count += 1
            bug_tags_seen.update(case_res["tags"])
        elif case_res["type"] == "feature":
            feature_count += 1

    bank_errors: list[str] = []
    if full_bank_mode:
        if bug_count < 10:
            bank_errors.append(f"insufficient_bug_cases:found={bug_count},required>=10")
        if feature_count < 3:
            bank_errors.append(
                f"insufficient_feature_cases:found={feature_count},required>=3"
            )
        missing_tags = sorted(REQUIRED_BUG_TAGS - bug_tags_seen)
        if missing_tags:
            bank_errors.append(f"missing_required_bug_tags:{missing_tags}")

    failed_cases = [r["id"] for r in results if not r["verified"]]
    all_verified = len(failed_cases) == 0 and len(bank_errors) == 0
    total_duration = round(time.monotonic() - start_total, 3)

    return {
        "schema_version": "1.0",
        "note": (
            "Evaluator dataset & reference verification report (T02). "
            "Initial seeded/unimplemented failure followed by inverse-seed/reference pass "
            "proves issue bank integrity; this is not a live coding agent run (T07/T08)."
        ),
        "base_main_commit": _get_git_head_sha(REPO_ROOT),
        "target_repository": {
            "name": TARGET_NAME,
            "repo_url": TARGET_REPO_URL,
            "commit_sha": TARGET_COMMIT_SHA,
            "license": TARGET_LICENSE,
            "manifest_sha256": target_verification["manifest_sha256"],
            "tracked_file_count": target_verification["tracked_file_count"],
        },
        "environment": {
            "python_version": platform.python_version(),
            "pytest_version": pytest.__version__,
            "platform": sys.platform,
        },
        "command": "uv run python evals/issues/validate_bank.py",
        "summary": {
            "total_cases": len(results),
            "bug_cases": bug_count,
            "feature_cases": feature_count,
            "verified_cases": sum(1 for r in results if r["verified"]),
            "failed_cases": failed_cases,
            "required_bug_tags_covered": sorted(bug_tags_seen & REQUIRED_BUG_TAGS),
            "bank_contract_errors": bank_errors,
            "all_verified": all_verified,
            "duration_seconds": total_duration,
        },
        "cases": results,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate all seeded bug and feature cases in the T02 issue bank."
    )
    parser.add_argument(
        "--cases",
        nargs="*",
        default=None,
        help="Optional subset of case IDs to validate (defaults to all cases).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_REPORT_OUT,
        help="Path to write JSON validation report.",
    )
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="Allow fetching the target repository if not cached.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print full JSON report to stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        report = validate_issue_bank(
            case_ids=args.cases,
            allow_network=args.allow_network,
        )

        if args.cases is None:
            for out_path in (args.out, DEFAULT_REPORTS_DIR_OUT):
                resolved_out = Path(out_path).resolve()
                resolved_out.parent.mkdir(parents=True, exist_ok=True)
                resolved_out.write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
        elif args.out != DEFAULT_REPORT_OUT:
            resolved_out = Path(args.out).resolve()
            resolved_out.parent.mkdir(parents=True, exist_ok=True)
            resolved_out.write_text(
                json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )

        if args.json:
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            s = report["summary"]
            print(
                f"Issue Bank Validation: {s['verified_cases']}/{s['total_cases']} verified "
                f"({s['bug_cases']} bugs, {s['feature_cases']} features) in {s['duration_seconds']}s"
            )
            for c in report["cases"]:
                mark = "PASS" if c["verified"] else "FAIL"
                init_f = c["initial_check"]["hidden_failed"]
                ref_p = c["evaluator_reference_check"]["hidden_passed"]
                print(
                    f"  [{mark}] {c['id']:11s} ({c['type']:7s}, {c['difficulty']:6s}) "
                    f"initial_hidden_failed={init_f} -> reference_hidden_passed={ref_p} "
                    f"tags={c['tags']}"
                )
            if not s["all_verified"]:
                print(
                    f"Validation failed: failed_cases={s['failed_cases']} "
                    f"errors={s['bank_contract_errors']}",
                    file=sys.stderr,
                )
        return 0 if report["summary"]["all_verified"] else 1
    except Exception as exc:
        print(f"Error validating issue bank: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
