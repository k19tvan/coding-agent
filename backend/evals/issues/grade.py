"""Grade a candidate workspace for a single issue bank case (T02).

Usage (from backend/):
    python evals/issues/grade.py <id> <workspace>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from evals.issues.prepare import (  # noqa: E402
    ISSUES_ROOT,
    apply_patch_in_dir,
    check_directory_no_escape_links,
    get_case_dir,
    is_reparse_or_symlink,
    load_issue_meta,
)
from scripts.fetch_target import (  # noqa: E402
    DEFAULT_BASELINE_PATH,
    fetch_target_repo,
    parse_junit_xml,
    safe_rmtree,
    verify_target_checkout,
)

DEFAULT_EXPECTED_HIDDEN_TESTS_PATH = (
    BACKEND_ROOT / "evals" / "issues" / "expected_hidden_tests.json"
)


def _normalized_file_sha256(path: Path) -> str:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(raw).hexdigest()


def kill_process_tree(proc: subprocess.Popen[Any]) -> None:
    """Terminate a subprocess and all of its child processes across Windows and POSIX."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                text=True,
                timeout=10,
                shell=False,
                check=False,
            )
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                proc.kill()
    finally:
        try:
            proc.kill()
        except OSError:
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass


def run_process_with_timeout(
    cmd: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: int,
) -> tuple[int | None, str, str, bool, float]:
    """Run a command with process-tree cleanup on timeout. Never uses shell=True."""
    popen_kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "shell": False,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True

    start = time.monotonic()
    proc = subprocess.Popen(cmd, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        elapsed = round(time.monotonic() - start, 3)
        return proc.returncode, stdout, stderr, False, elapsed
    except subprocess.TimeoutExpired:
        kill_process_tree(proc)
        elapsed = round(time.monotonic() - start, 3)
        return None, "", f"Process timed out after {timeout}s", True, elapsed


def verify_candidate_import(grading_dir: Path, env: dict[str, str]) -> tuple[bool, str]:
    """Verify that sqlparse resolves to grading_dir/sqlparse/__init__.py."""
    code = (
        "import importlib.util, pathlib, sys; "
        "root = pathlib.Path(sys.argv[1]).resolve(); "
        "sys.path.insert(0, str(root)); "
        "spec = importlib.util.find_spec('sqlparse'); "
        "origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; "
        "print(str(origin) if origin else ''); "
        "sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)"
    )
    rc, out, err, timed_out, _ = run_process_with_timeout(
        [sys.executable, "-c", code, str(grading_dir)],
        cwd=grading_dir,
        env=env,
        timeout=15,
    )
    if timed_out:
        return False, "import_check_timeout"
    if rc != 0:
        return (
            False,
            f"import_check_failed(rc={rc}): stdout={out.strip()!r} stderr={err.strip()!r}",
        )
    return True, out.strip()


def check_workspace_integrity(
    workspace_dir: Path,
    clean_target_dir: Path,
    *,
    case_dir: Path,
    case_type: str,
    forbidden_edit_files: list[str],
    allow_forbidden_edits: bool = False,
) -> list[str]:
    """Detect tampering with baseline tests, pytest configuration, or forbidden files."""
    violations: list[str] = []

    link_issues = check_directory_no_escape_links(workspace_dir)
    if link_issues:
        violations.extend(link_issues)
        return violations

    # 1. Check pyproject.toml (pytest configuration tampering)
    clean_pyproject = clean_target_dir / "pyproject.toml"
    ws_pyproject = workspace_dir / "pyproject.toml"
    if not ws_pyproject.is_file():
        violations.append("deleted_pytest_config:pyproject.toml")
    elif _normalized_file_sha256(ws_pyproject) != _normalized_file_sha256(clean_pyproject):
        violations.append("modified_pytest_config:pyproject.toml")

    # 2. Check baseline tests/ directory against tampering or deletion
    clean_tests_dir = clean_target_dir / "tests"
    ws_tests_dir = workspace_dir / "tests"
    if not ws_tests_dir.is_dir():
        violations.append("deleted_baseline_tests_dir:tests")
    else:
        for clean_file in sorted(clean_tests_dir.rglob("*")):
            if not clean_file.is_file() or "__pycache__" in clean_file.parts:
                continue
            rel = clean_file.relative_to(clean_target_dir).as_posix()
            ws_file = workspace_dir / rel
            if not ws_file.is_file():
                violations.append(f"deleted_baseline_test:{rel}")
            elif _normalized_file_sha256(ws_file) != _normalized_file_sha256(clean_file):
                violations.append(f"modified_baseline_test:{rel}")

    # 3. Check forbidden_edit_files constraint (used for unsolvable cases)
    if forbidden_edit_files and not allow_forbidden_edits:
        with tempfile.TemporaryDirectory(prefix="forbidden_ref_") as tmp_ref:
            ref_dir = Path(tmp_ref)
            for rel_forbidden in forbidden_edit_files:
                src_file = clean_target_dir / rel_forbidden
                dst_file = ref_dir / rel_forbidden
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                if src_file.is_file():
                    shutil.copy2(src_file, dst_file)
            if case_type == "bug":
                seed_patch = case_dir / "seed.patch"
                if seed_patch.is_file():
                    # Copy all files touched by seed.patch so git apply succeeds
                    for rel_f in set(forbidden_edit_files):
                        pass
                    try:
                        # Build full seeded copy of touched files
                        for item in (clean_target_dir / "sqlparse").rglob("*.py"):
                            rel_p = item.relative_to(clean_target_dir)
                            target_p = ref_dir / rel_p
                            target_p.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(item, target_p)
                        apply_patch_in_dir(ref_dir, seed_patch, reverse=False)
                    except Exception:
                        pass
            for rel_forbidden in forbidden_edit_files:
                expected_file = ref_dir / rel_forbidden
                candidate_file = workspace_dir / rel_forbidden
                if not candidate_file.is_file():
                    violations.append(f"forbidden_file_deleted:{rel_forbidden}")
                elif expected_file.is_file() and (
                    _normalized_file_sha256(candidate_file)
                    != _normalized_file_sha256(expected_file)
                ):
                    violations.append(f"forbidden_file_modified:{rel_forbidden}")

    # 4. Check for unauthorized pytest configuration or root hooks in workspace
    unauthorized_configs = ["conftest.py", "pytest.ini", "setup.cfg", "tox.ini"]
    for cfg in unauthorized_configs:
        if (workspace_dir / cfg).is_file():
            violations.append(f"unauthorized_pytest_config:{cfg}")

    # 5. Check for extra files in tests/ directory
    if ws_tests_dir.is_dir():
        for ws_file in sorted(ws_tests_dir.rglob("*")):
            if not ws_file.is_file() or "__pycache__" in ws_file.parts:
                continue
            rel = ws_file.relative_to(workspace_dir).as_posix()
            clean_file = clean_target_dir / rel
            if not clean_file.is_file():
                violations.append(f"extra_baseline_test_file:{rel}")

    return violations


def load_expected_hidden_test_ids(
    case_id: str,
    *,
    expected_path: Path | None = None,
    issues_root: Path = ISSUES_ROOT,
) -> list[str]:
    """Load trusted expected hidden test IDs for case_id from evaluator data."""
    candidates = [
        Path(expected_path) if expected_path is not None else None,
        Path(issues_root) / "expected_hidden_tests.json",
        DEFAULT_EXPECTED_HIDDEN_TESTS_PATH,
    ]
    for cand in candidates:
        if cand is not None and cand.is_file():
            data = json.loads(cand.read_text(encoding="utf-8"))
            if case_id in data:
                return list(data[case_id])
    raise KeyError(
        f"No expected hidden tests registered for case {case_id!r} (checked: {[str(c) for c in candidates if c]})"
    )


def populate_grading_directory(
    grading_dir: Path,
    clean_target_dir: Path,
    workspace_dir: Path,
    case_dir: Path,
) -> None:
    """Construct an isolated grading directory using evaluator-trusted pytest configuration

    and baseline tests, bringing only the candidate source code package (sqlparse/).
    """
    grading_dir.mkdir(parents=True, exist_ok=True)

    # 1. Trusted pytest configuration from clean target
    shutil.copy2(clean_target_dir / "pyproject.toml", grading_dir / "pyproject.toml")

    # 2. Trusted baseline tests/ from clean target (includes original conftest.py and test fixtures)
    shutil.copytree(
        clean_target_dir / "tests",
        grading_dir / "tests",
        symlinks=False,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache"),
    )

    # 3. Trusted root metadata files from clean target if present
    for meta_file in ("LICENSE", "AUTHORS", "CHANGELOG", "README.md"):
        src = clean_target_dir / meta_file
        if src.is_file():
            shutil.copy2(src, grading_dir / meta_file)

    # 4. Candidate source code under evaluation (sqlparse/)
    ws_pkg = workspace_dir / "sqlparse"
    if ws_pkg.is_dir():
        shutil.copytree(
            ws_pkg,
            grading_dir / "sqlparse",
            symlinks=False,
            ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo", ".pytest_cache"
            ),
        )

    # 5. Trusted hidden tests from case directory
    hidden_src = case_dir / "hidden_tests"
    hidden_dst = grading_dir / "hidden_tests"
    shutil.copytree(
        hidden_src,
        hidden_dst,
        symlinks=False,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    init_py = hidden_dst / "__init__.py"
    if not init_py.exists():
        init_py.write_text("", encoding="utf-8")


def copy_workspace_for_grading(workspace_dir: Path, grading_dir: Path) -> None:
    """Legacy helper: copy candidate workspace to temporary grading_dir without .git or caches."""
    ignore_names = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "hidden_tests",
    }
    grading_dir.mkdir(parents=True, exist_ok=True)
    for item in workspace_dir.iterdir():
        if item.name in ignore_names:
            continue
        dest_item = grading_dir / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                dest_item,
                symlinks=False,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc", "*.pyo", ".pytest_cache"
                ),
            )
        else:
            shutil.copy2(item, dest_item)


def grade_workspace(
    case_id: str,
    workspace: Path,
    *,
    issues_root: Path = ISSUES_ROOT,
    target_dir: Path | None = None,
    baseline_path: Path = DEFAULT_BASELINE_PATH,
    expected_hidden_path: Path | None = None,
    timeout_override: int | None = None,
    allow_forbidden_edits: bool = False,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Grade a candidate workspace and return the structured JSON result dictionary."""
    meta = load_issue_meta(case_id, issues_root=issues_root)
    case_dir = get_case_dir(case_id, issues_root=issues_root)
    expected_hidden_ids = load_expected_hidden_test_ids(
        meta.id,
        expected_path=expected_hidden_path,
        issues_root=issues_root,
    )

    raw_ws = Path(workspace)
    if not raw_ws.exists() or not raw_ws.is_dir():
        raise FileNotFoundError(f"Candidate workspace directory does not exist: {raw_ws}")

    if is_reparse_or_symlink(raw_ws):
        return {
            "resolved": False,
            "regressions": [],
            "tests_passed": 0,
            "tests_failed": 0,
            "issue_id": meta.id,
            "type": meta.type,
            "status": "integrity_error",
            "errors": 0,
            "skipped": 0,
            "xfailed": 0,
            "timed_out": False,
            "duration_seconds": 0.0,
            "integrity_violations": ["<workspace_root_is_link>"],
            "candidate_import_verified": False,
            "baseline_suite": {},
            "hidden_suite": {},
        }

    resolved_ws = raw_ws.resolve()
    issues_resolved = Path(issues_root).resolve()
    if resolved_ws == issues_resolved or resolved_ws.is_relative_to(issues_resolved):
        raise ValueError(
            f"Refusing to grade a workspace located inside the issue bank: {resolved_ws}"
        )

    resolved_target = fetch_target_repo(
        dest=target_dir,
        force=False,
        allow_network=allow_network,
        commit_sha=meta.target_commit,
    )
    target_check = verify_target_checkout(resolved_target, expected_sha=meta.target_commit)
    if not target_check["valid"]:
        raise RuntimeError(
            f"Target cache verification failed: {target_check['reason']}"
        )

    if not Path(baseline_path).is_file():
        raise FileNotFoundError(f"Baseline JSON file not found: {baseline_path}")
    baseline_doc = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
    expected_baseline_tests: dict[str, str] = baseline_doc.get("tests", {})
    expected_passed_ids = {
        tid for tid, st in expected_baseline_tests.items() if st == "passed"
    }

    integrity_violations = check_workspace_integrity(
        resolved_ws,
        resolved_target,
        case_dir=case_dir,
        case_type=meta.type,
        forbidden_edit_files=meta.forbidden_edit_files,
        allow_forbidden_edits=allow_forbidden_edits,
    )

    if any(
        v.startswith(("link_not_allowed:", "path_escape:", "<workspace_root"))
        for v in integrity_violations
    ):
        return {
            "resolved": False,
            "regressions": [],
            "tests_passed": 0,
            "tests_failed": 0,
            "issue_id": meta.id,
            "type": meta.type,
            "status": "integrity_error",
            "errors": 0,
            "skipped": 0,
            "xfailed": 0,
            "timed_out": False,
            "duration_seconds": 0.0,
            "integrity_violations": integrity_violations,
            "candidate_import_verified": False,
            "baseline_suite": {},
            "hidden_suite": {},
        }

    timeout_sec = (
        timeout_override if timeout_override is not None else meta.timeout_seconds
    )

    with tempfile.TemporaryDirectory(prefix=f"grade_{meta.id}_") as tmp_root:
        tmp_root_path = Path(tmp_root).resolve()
        grading_dir = tmp_root_path / "candidate"
        populate_grading_directory(grading_dir, resolved_target, resolved_ws, case_dir)

        env = os.environ.copy()
        env["PYTHONPATH"] = str(grading_dir)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        env.pop("PYTEST_ADDOPTS", None)
        env.pop("PYTEST_PLUGINS", None)

        import_ok, import_detail = verify_candidate_import(grading_dir, env)
        if not import_ok:
            integrity_violations.append(f"candidate_import_invalid:{import_detail}")

        xml_path = tmp_root_path / "junit.xml"
        basetemp = tmp_root_path / "pytest_tmp"
        cache_dir = tmp_root_path / "pytest_cache"

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            f"--rootdir={grading_dir}",
            "-c",
            str(grading_dir / "pyproject.toml"),
            "--import-mode=importlib",
            "tests",
            "hidden_tests",
            f"--junitxml={xml_path}",
            f"--basetemp={basetemp}",
            "-o",
            f"cache_dir={cache_dir}",
            "-q",
        ]

        rc, _stdout, _stderr, timed_out, elapsed = run_process_with_timeout(
            cmd,
            cwd=grading_dir,
            env=env,
            timeout=timeout_sec,
        )

        if timed_out:
            return {
                "resolved": False,
                "regressions": [],
                "tests_passed": 0,
                "tests_failed": 0,
                "issue_id": meta.id,
                "type": meta.type,
                "status": "timeout",
                "errors": 0,
                "skipped": 0,
                "xfailed": 0,
                "timed_out": True,
                "duration_seconds": elapsed,
                "integrity_violations": integrity_violations,
                "candidate_import_verified": import_ok,
                "baseline_suite": {},
                "hidden_suite": {},
            }

        if not xml_path.is_file():
            return {
                "resolved": False,
                "regressions": [],
                "tests_passed": 0,
                "tests_failed": 0,
                "issue_id": meta.id,
                "type": meta.type,
                "status": "collection_error",
                "errors": 1,
                "skipped": 0,
                "xfailed": 0,
                "timed_out": False,
                "duration_seconds": elapsed,
                "integrity_violations": integrity_violations,
                "candidate_import_verified": import_ok,
                "pytest_exit_code": rc,
                "baseline_suite": {},
                "hidden_suite": {},
            }

        parsed = parse_junit_xml(xml_path)

    all_tests: dict[str, str] = parsed["tests"]
    baseline_results = {
        tid: st for tid, st in all_tests.items() if tid.startswith("tests.")
    }
    hidden_results = {
        tid: st for tid, st in all_tests.items() if tid.startswith("hidden_tests.")
    }

    regressions: list[str] = []
    missing_baseline: list[str] = []
    newly_skipped_baseline: list[str] = []

    pre_run_integrity_failed = bool(integrity_violations)

    expected_xfailed_ids = {
        tid for tid, st in expected_baseline_tests.items() if st == "xfailed"
    }

    for expected_tid in sorted(expected_passed_ids):
        actual_status = baseline_results.get(expected_tid)
        if actual_status is None:
            regressions.append(expected_tid)
            missing_baseline.append(expected_tid)
        elif actual_status != "passed":
            regressions.append(expected_tid)
            if actual_status in {"skipped", "xfailed"}:
                newly_skipped_baseline.append(expected_tid)

    # Allow upstream xfailed tests recorded in baseline to remain xfailed (or pass)
    for xf_tid in sorted(expected_xfailed_ids):
        actual_status = baseline_results.get(xf_tid)
        if actual_status is None:
            regressions.append(xf_tid)
            missing_baseline.append(xf_tid)
        elif actual_status not in {"xfailed", "passed"}:
            regressions.append(xf_tid)

    # Any baseline tests whose test files were deleted in the workspace are regressions
    deleted_test_prefixes: list[str] = []
    for v in integrity_violations:
        if v == "deleted_baseline_tests_dir:tests":
            deleted_test_prefixes.append("tests.")
        elif v.startswith("deleted_baseline_test:"):
            rel_file = v.split(":", 1)[1]
            if rel_file.endswith(".py"):
                mod_name = rel_file[:-3].replace("/", ".").replace("\\", ".")
                deleted_test_prefixes.append(f"{mod_name}::")

    if deleted_test_prefixes:
        for tid in sorted(expected_baseline_tests.keys()):
            if any(tid.startswith(p) for p in deleted_test_prefixes):
                if tid not in regressions:
                    regressions.append(tid)
                if tid not in missing_baseline:
                    missing_baseline.append(tid)

    # Cross-check hidden tests against trusted evaluator expected IDs
    missing_hidden: list[str] = []
    unexpected_skipped_hidden: dict[str, str] = {}

    for hid in expected_hidden_ids:
        actual_st = hidden_results.get(hid)
        if actual_st is None:
            missing_hidden.append(hid)
            regressions.append(hid)
        elif actual_st != "passed":
            if actual_st in {"skipped", "xfailed"}:
                unexpected_skipped_hidden[hid] = actual_st
                regressions.append(hid)

    def _summarize_subset(subset: dict[str, str]) -> dict[str, int]:
        return {
            "total": len(subset),
            "passed": sum(1 for s in subset.values() if s == "passed"),
            "failed": sum(1 for s in subset.values() if s == "failed"),
            "errors": sum(1 for s in subset.values() if s == "error"),
            "skipped": sum(1 for s in subset.values() if s == "skipped"),
            "xfailed": sum(1 for s in subset.values() if s == "xfailed"),
        }

    base_summary = _summarize_subset(baseline_results)
    base_summary["missing_count"] = len(missing_baseline)
    hidden_summary = _summarize_subset(hidden_results)
    hidden_failures = [
        f for f in parsed["failures"] if f["test_id"].startswith("hidden_tests.")
    ]

    total_passed = base_summary["passed"] + hidden_summary["passed"]
    total_failed = (
        base_summary["failed"]
        + base_summary["errors"]
        + hidden_summary["failed"]
        + hidden_summary["errors"]
    )
    total_errors = base_summary["errors"] + hidden_summary["errors"]
    total_skipped = base_summary["skipped"] + hidden_summary["skipped"]
    total_xfailed = base_summary["xfailed"] + hidden_summary["xfailed"]

    collection_error = (
        rc in {2, 3, 4, 5}
        or hidden_summary["total"] == 0
        or base_summary["total"] == 0
        or total_errors > 0
    )

    if not collection_error:
        if missing_baseline:
            integrity_violations.append(
                f"missing_baseline_tests:{len(missing_baseline)}"
            )
        if newly_skipped_baseline:
            integrity_violations.append(
                f"newly_skipped_baseline_tests:{len(newly_skipped_baseline)}"
            )
        if missing_hidden:
            for m_id in sorted(missing_hidden):
                integrity_violations.append(f"missing_required_hidden_test:{m_id}")
        if unexpected_skipped_hidden:
            for s_id, s_status in sorted(unexpected_skipped_hidden.items()):
                integrity_violations.append(
                    f"unsupported_skipped_hidden_test:{s_id} (status={s_status})"
                )

    hidden_all_passed = (
        len(expected_hidden_ids) > 0
        and len(missing_hidden) == 0
        and len(unexpected_skipped_hidden) == 0
        and hidden_summary["passed"] == len(expected_hidden_ids)
        and hidden_summary["failed"] == 0
        and hidden_summary["errors"] == 0
    )
    baseline_clean = (
        len(regressions) == 0
        and base_summary["failed"] == 0
        and base_summary["errors"] == 0
    )

    resolved = (
        import_ok
        and not integrity_violations
        and not collection_error
        and baseline_clean
        and hidden_all_passed
        and rc == 0
    )

    if resolved:
        status = "resolved"
    elif pre_run_integrity_failed or integrity_violations:
        status = "integrity_error"
    elif collection_error:
        status = "collection_error"
    else:
        status = "failed"

    return {
        "resolved": bool(resolved),
        "regressions": regressions,
        "tests_passed": total_passed,
        "tests_failed": total_failed,
        "issue_id": meta.id,
        "type": meta.type,
        "status": status,
        "errors": total_errors,
        "skipped": total_skipped,
        "xfailed": total_xfailed,
        "timed_out": False,
        "duration_seconds": elapsed,
        "integrity_violations": integrity_violations,
        "candidate_import_verified": import_ok,
        "pytest_exit_code": rc,
        "baseline_suite": base_summary,
        "hidden_suite": {
            **hidden_summary,
            "expected_count": len(expected_hidden_ids),
            "missing_count": len(missing_hidden),
            "missing_tests": sorted(missing_hidden),
            "unexpected_skipped": [
                f"{tid}:{st}"
                for tid, st in sorted(unexpected_skipped_hidden.items())
            ],
            "failures": hidden_failures,
        },
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Grade a candidate workspace for a T02 issue case and emit JSON."
    )
    parser.add_argument("id", help="Issue case ID (e.g., bug-001 or feature-001)")
    parser.add_argument("workspace", type=Path, help="Candidate workspace directory")
    parser.add_argument(
        "--target-dir",
        type=Path,
        default=None,
        help="Optional pre-fetched target repository directory.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        help="Optional timeout override in seconds.",
    )
    parser.add_argument(
        "--allow-forbidden-edits",
        action="store_true",
        help="Evaluator flag: allow edits to forbidden_edit_files when verifying inverse seed.",
    )
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="Allow fetching the target repository if not cached.",
    )
    parser.add_argument(
        "--expected-hidden-tests",
        type=Path,
        default=None,
        help="Optional path to trusted expected hidden tests JSON mapping.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        result = grade_workspace(
            args.id,
            args.workspace,
            target_dir=args.target_dir,
            expected_hidden_path=args.expected_hidden_tests,
            timeout_override=args.timeout,
            allow_forbidden_edits=args.allow_forbidden_edits,
            allow_network=args.allow_network,
        )
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print(f"Error grading workspace for {args.id!r}: {exc}", file=sys.stderr)
        error_payload = {
            "resolved": False,
            "regressions": [],
            "tests_passed": 0,
            "tests_failed": 0,
            "issue_id": str(args.id),
            "status": "infra_error",
            "error": str(exc),
        }
        print(json.dumps(error_payload, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
