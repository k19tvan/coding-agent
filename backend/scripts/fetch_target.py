"""Fetch, cache, and verify the pinned external target repository for Phase 3 evaluations.

Target repository:
- Name: sqlparse (andialbrecht/sqlparse)
- URL: https://github.com/andialbrecht/sqlparse.git
- Pinned Commit SHA: 09dbe1eec31ed1b3cd05366748865f11ba427d32
- License: BSD-3-Clause
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TARGET_NAME = "sqlparse"
TARGET_REPO_URL = "https://github.com/andialbrecht/sqlparse.git"
TARGET_COMMIT_SHA = "09dbe1eec31ed1b3cd05366748865f11ba427d32"
TARGET_LICENSE = "BSD-3-Clause"
TARGET_COPYRIGHT = "Copyright (c) 2016, Andi Albrecht <albrecht.andi@gmail.com>"

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CACHE_ROOT = BACKEND_ROOT / ".target_cache"
DEFAULT_BASELINE_PATH = BACKEND_ROOT / "evals" / "issues" / "baseline_sqlparse.json"


def validate_commit_sha(commit_sha: str) -> str:
    """Ensure commit_sha is a full 40-character lowercase hexadecimal Git SHA."""
    normalized = (commit_sha or "").strip().lower()
    if not _SHA40_RE.match(normalized):
        raise ValueError(
            f"Target commit SHA must be a full 40-character hex SHA, got: {commit_sha!r}"
        )
    return normalized


def get_default_target_dir(
    cache_root: Path | None = None,
    commit_sha: str = TARGET_COMMIT_SHA,
) -> Path:
    """Return the resolved path where the pinned target repository is cached."""
    sha = validate_commit_sha(commit_sha)
    env_override = os.environ.get("TARGET_CACHE_DIR", "").strip()
    if cache_root is not None:
        base = Path(cache_root).resolve()
    elif env_override:
        return Path(env_override).resolve()
    else:
        base = DEFAULT_CACHE_ROOT.resolve()
    return base / f"{TARGET_NAME}-{sha}"


def _remove_readonly(func: Any, path: str, _exc_info: Any) -> None:
    """Clear read-only bit on Windows (.git packfiles) and retry removal."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def safe_rmtree(path: Path) -> None:
    """Remove a directory tree safely across Windows and POSIX."""
    if not path.exists() and not path.is_symlink():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_remove_readonly)
    else:
        shutil.rmtree(path, onerror=_remove_readonly)


def _run_git(args: list[str], cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    """Run a git command without shell=True."""
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        shell=False,
        check=False,
    )


def compute_source_manifest(repo_dir: Path) -> dict[str, str]:
    """Compute SHA-256 hashes of all Python source and test files in the target repo."""
    manifest: dict[str, str] = {}
    for sub in ("sqlparse", "tests"):
        sub_path = repo_dir / sub
        if not sub_path.is_dir():
            continue
        for file_path in sorted(sub_path.rglob("*")):
            if not file_path.is_file() or "__pycache__" in file_path.parts:
                continue
            if file_path.suffix not in {".py", ".sql"}:
                continue
            rel = file_path.relative_to(repo_dir).as_posix()
            raw = file_path.read_bytes().replace(b"\r\n", b"\n")
            manifest[rel] = hashlib.sha256(raw).hexdigest()
    return manifest


def compute_loc_metrics(repo_dir: Path) -> dict[str, Any]:
    """Count lines of code for target source package vs tests, excluding caches/venv/docs."""
    pkg_dir = repo_dir / "sqlparse"
    tests_dir = repo_dir / "tests"

    def _count_py_dir(directory: Path) -> dict[str, int]:
        files = 0
        total_lines = 0
        code_lines = 0
        comment_lines = 0
        blank_lines = 0
        if directory.is_dir():
            for py_file in sorted(directory.rglob("*.py")):
                if "__pycache__" in py_file.parts:
                    continue
                files += 1
                for line in py_file.read_text(encoding="utf-8", errors="replace").splitlines():
                    total_lines += 1
                    stripped = line.strip()
                    if not stripped:
                        blank_lines += 1
                    elif stripped.startswith("#"):
                        comment_lines += 1
                    else:
                        code_lines += 1
        return {
            "files": files,
            "total_lines": total_lines,
            "code_lines_non_empty_non_comment": code_lines,
            "comment_lines": comment_lines,
            "blank_lines": blank_lines,
        }

    return {
        "methodology": (
            "Counted UTF-8 lines across tracked *.py files in sqlparse/ (source package) "
            "and separately in tests/, excluding __pycache__, .git, .venv, docs, and build artifacts."
        ),
        "source_package": _count_py_dir(pkg_dir),
        "test_suite": _count_py_dir(tests_dir),
    }


def verify_target_checkout(
    repo_dir: Path,
    expected_sha: str = TARGET_COMMIT_SHA,
    expected_manifest_hash: str | None = None,
) -> dict[str, Any]:
    """Verify that repo_dir contains a clean checkout of the target repo at expected_sha."""
    sha = validate_commit_sha(expected_sha)
    resolved = Path(repo_dir).resolve()
    if not resolved.is_dir():
        return {"valid": False, "reason": "directory_missing", "path": str(resolved)}

    required_paths = [
        resolved / "sqlparse" / "__init__.py",
        resolved / "tests" / "test_parse.py",
        resolved / "pyproject.toml",
        resolved / "LICENSE",
    ]
    for req in required_paths:
        if not req.exists():
            return {
                "valid": False,
                "reason": f"missing_required_path:{req.name}",
                "path": str(resolved),
            }

    git_dir = resolved / ".git"
    actual_sha: str | None = None
    if git_dir.exists():
        rev = _run_git(["rev-parse", "HEAD"], cwd=resolved)
        if rev.returncode != 0:
            return {
                "valid": False,
                "reason": f"git_rev_parse_failed:{rev.stderr.strip()}",
                "path": str(resolved),
            }
        actual_sha = rev.stdout.strip().lower()
        if actual_sha != sha:
            return {
                "valid": False,
                "reason": f"sha_mismatch:expected={sha},actual={actual_sha}",
                "path": str(resolved),
                "actual_sha": actual_sha,
            }
        status = _run_git(["status", "--porcelain"], cwd=resolved)
        if status.returncode != 0 or status.stdout.strip():
            return {
                "valid": False,
                "reason": "working_tree_dirty",
                "path": str(resolved),
                "actual_sha": actual_sha,
            }

    manifest = compute_source_manifest(resolved)
    manifest_digest = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode("utf-8")
    ).hexdigest()

    if expected_manifest_hash and manifest_digest != expected_manifest_hash:
        return {
            "valid": False,
            "reason": (
                f"manifest_hash_mismatch:expected={expected_manifest_hash},"
                f"actual={manifest_digest}"
            ),
            "path": str(resolved),
            "actual_sha": actual_sha,
            "manifest_sha256": manifest_digest,
        }

    return {
        "valid": True,
        "path": str(resolved),
        "expected_sha": sha,
        "actual_sha": actual_sha or sha,
        "manifest_sha256": manifest_digest,
        "tracked_file_count": len(manifest),
    }


def fetch_target_repo(
    dest: Path | None = None,
    *,
    force: bool = False,
    allow_network: bool = True,
    repo_url: str = TARGET_REPO_URL,
    commit_sha: str = TARGET_COMMIT_SHA,
) -> Path:
    """Ensure the pinned target repository is available at dest and verified at commit_sha."""
    sha = validate_commit_sha(commit_sha)
    target_dir = Path(dest).resolve() if dest is not None else get_default_target_dir(commit_sha=sha)

    expected_manifest_hash: str | None = None
    if DEFAULT_BASELINE_PATH.is_file() and sha == TARGET_COMMIT_SHA:
        try:
            baseline_data = json.loads(DEFAULT_BASELINE_PATH.read_text(encoding="utf-8"))
            expected_manifest_hash = baseline_data.get("manifest_sha256")
        except (OSError, json.JSONDecodeError):
            expected_manifest_hash = None

    if target_dir.exists() and not force:
        check = verify_target_checkout(
            target_dir,
            expected_sha=sha,
            expected_manifest_hash=expected_manifest_hash,
        )
        if check["valid"]:
            return target_dir

    if not allow_network:
        raise RuntimeError(
            f"Target repository cache at {target_dir} is missing or unverified, "
            "and allow_network=False prevents downloading."
        )

    target_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(prefix=f".fetch_{TARGET_NAME}_", dir=str(target_dir.parent))
    )
    try:
        init_res = _run_git(["init"], cwd=staging_dir)
        if init_res.returncode != 0:
            raise RuntimeError(f"git init failed: {init_res.stderr.strip()}")

        remote_res = _run_git(["remote", "add", "origin", repo_url], cwd=staging_dir)
        if remote_res.returncode != 0:
            raise RuntimeError(f"git remote add failed: {remote_res.stderr.strip()}")

        fetch_res = _run_git(
            ["fetch", "--depth", "1", "origin", sha],
            cwd=staging_dir,
            timeout=180,
        )
        if fetch_res.returncode != 0:
            raise RuntimeError(
                f"git fetch origin {sha} failed: {fetch_res.stderr.strip()}"
            )

        checkout_res = _run_git(
            ["checkout", "--force", "--detach", "FETCH_HEAD"],
            cwd=staging_dir,
        )
        if checkout_res.returncode != 0:
            raise RuntimeError(f"git checkout failed: {checkout_res.stderr.strip()}")

        verify = verify_target_checkout(
            staging_dir,
            expected_sha=sha,
            expected_manifest_hash=expected_manifest_hash,
        )
        if not verify["valid"]:
            raise RuntimeError(f"Fetched repository failed verification: {verify['reason']}")

        if target_dir.exists():
            safe_rmtree(target_dir)
        staging_dir.replace(target_dir)
        return target_dir
    except Exception:
        if staging_dir.exists():
            safe_rmtree(staging_dir)
        raise


def _normalize_classname(classname: str) -> str:
    """Strip any parent directory prefix before 'hidden_tests.' or 'tests.'."""
    for marker in ("hidden_tests.", "tests."):
        if classname.startswith(marker):
            return classname
        dot_marker = f".{marker}"
        idx = classname.find(dot_marker)
        if idx >= 0:
            return classname[idx + 1 :]
    if classname.endswith(".hidden_tests"):
        return "hidden_tests"
    if classname.endswith(".tests"):
        return "tests"
    return classname


def parse_junit_xml(xml_path: Path) -> dict[str, Any]:
    """Parse a pytest JUnit XML file into structured per-test outcomes and counts."""
    if not xml_path.is_file():
        raise FileNotFoundError(f"JUnit XML file not found: {xml_path}")

    tree = ET.parse(xml_path)
    root = tree.getroot()
    suites = root.findall("testsuite") if root.tag == "testsuites" else [root]

    tests: dict[str, str] = {}
    failures: list[dict[str, str]] = []
    counts = {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 0,
    }
    duration_seconds = 0.0

    for suite in suites:
        try:
            duration_seconds += float(suite.attrib.get("time", "0") or 0.0)
        except ValueError:
            pass
        for tc in suite.findall("testcase"):
            classname = _normalize_classname(tc.attrib.get("classname", ""))
            name = tc.attrib.get("name", "")
            test_id = f"{classname}::{name}" if classname else name
            counts["total"] += 1

            failure_el = tc.find("failure")
            error_el = tc.find("error")
            skipped_el = tc.find("skipped")

            if failure_el is not None:
                status = "failed"
                counts["failed"] += 1
                failures.append(
                    {
                        "test_id": test_id,
                        "kind": "failure",
                        "message": (failure_el.attrib.get("message") or "").splitlines()[0]
                        if failure_el.attrib.get("message")
                        else "AssertionError",
                    }
                )
            elif error_el is not None:
                status = "error"
                counts["errors"] += 1
                failures.append(
                    {
                        "test_id": test_id,
                        "kind": "error",
                        "message": (error_el.attrib.get("message") or "").splitlines()[0]
                        if error_el.attrib.get("message")
                        else "ExecutionError",
                    }
                )
            elif skipped_el is not None:
                skip_type = skipped_el.attrib.get("type", "")
                if skip_type == "pytest.xfail":
                    status = "xfailed"
                    counts["xfailed"] += 1
                else:
                    status = "skipped"
                    counts["skipped"] += 1
            else:
                status = "passed"
                counts["passed"] += 1

            tests[test_id] = status

    return {
        "summary": counts,
        "duration_seconds": round(duration_seconds, 3),
        "tests": dict(sorted(tests.items())),
        "failures": failures,
    }


def capture_baseline(
    repo_dir: Path,
    output_path: Path | None = None,
    timeout: int = 120,
) -> dict[str, Any]:
    """Run pytest on the clean target repo and record per-test baseline outcomes."""
    resolved = Path(repo_dir).resolve()
    verification = verify_target_checkout(resolved, expected_sha=TARGET_COMMIT_SHA)
    if not verification["valid"]:
        raise RuntimeError(f"Cannot capture baseline on unverified target: {verification}")

    with tempfile.TemporaryDirectory(prefix="sqlparse_baseline_") as tmp_dir:
        xml_path = Path(tmp_dir) / "junit.xml"
        basetemp = Path(tmp_dir) / "pytest_tmp"
        cache_dir = Path(tmp_dir) / "pytest_cache"

        env = os.environ.copy()
        env["PYTHONPATH"] = str(resolved)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"

        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                f"--rootdir={resolved}",
                "-c",
                str(resolved / "pyproject.toml"),
                "--import-mode=importlib",
                "tests",
                f"--junitxml={xml_path}",
                f"--basetemp={basetemp}",
                "-o",
                f"cache_dir={cache_dir}",
                "-q",
            ],
            cwd=str(resolved),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
            check=False,
        )

        if proc.returncode != 0:
            raise RuntimeError(
                f"Target baseline pytest exited with code {proc.returncode}:\n"
                f"{proc.stdout}\n{proc.stderr}"
            )

        parsed = parse_junit_xml(xml_path)

    baseline_doc: dict[str, Any] = {
        "target_name": TARGET_NAME,
        "repo_url": TARGET_REPO_URL,
        "commit_sha": TARGET_COMMIT_SHA,
        "license": TARGET_LICENSE,
        "copyright": TARGET_COPYRIGHT,
        "manifest_sha256": verification["manifest_sha256"],
        "tracked_file_count": verification["tracked_file_count"],
        "loc_metrics": compute_loc_metrics(resolved),
        "upstream_notes": {
            "xfailed_tests": [
                tid for tid, st in parsed["tests"].items() if st == "xfailed"
            ],
            "xpassed_non_strict_tests": [
                "tests.test_regressions::test_issue484_comments_and_newlines"
            ],
            "explanation": (
                "Upstream sqlparse marks 3 tests with @pytest.mark.xfail. Two fail as expected "
                "(recorded as xfailed in JUnit XML) and one non-strict xfail currently passes "
                "(recorded as passed in JUnit XML)."
            ),
        },
        "summary": parsed["summary"],
        "tests": parsed["tests"],
    }

    if output_path is not None:
        out = Path(output_path).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(baseline_doc, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    return baseline_doc


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch, cache, and verify the pinned sqlparse target repository."
    )
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="Optional target cache directory (defaults to backend/.target_cache/sqlparse-<sha>).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-fetch target repository even if cache exists.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify existing cache without network access.",
    )
    parser.add_argument(
        "--capture-baseline",
        action="store_true",
        help="Run the target repository pytest suite and capture baseline JSON.",
    )
    parser.add_argument(
        "--baseline-out",
        type=Path,
        default=DEFAULT_BASELINE_PATH,
        help="Output path for captured baseline JSON.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        if args.verify_only:
            target_dir = (
                args.dest.resolve() if args.dest is not None else get_default_target_dir()
            )
            verification = verify_target_checkout(target_dir, expected_sha=TARGET_COMMIT_SHA)
            if not verification["valid"]:
                if args.json:
                    print(json.dumps(verification, indent=2))
                else:
                    print(
                        f"Verification failed: {verification['reason']}",
                        file=sys.stderr,
                    )
                return 1
        else:
            target_dir = fetch_target_repo(args.dest, force=args.force, allow_network=True)
            verification = verify_target_checkout(target_dir, expected_sha=TARGET_COMMIT_SHA)

        result: dict[str, Any] = {
            "target_name": TARGET_NAME,
            "repo_url": TARGET_REPO_URL,
            "commit_sha": TARGET_COMMIT_SHA,
            "license": TARGET_LICENSE,
            "cache_dir": str(target_dir),
            "verification": verification,
        }

        if args.capture_baseline:
            baseline = capture_baseline(target_dir, output_path=args.baseline_out)
            result["baseline_summary"] = baseline["summary"]
            result["baseline_output"] = str(args.baseline_out.resolve())

        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"Target repository ready: {TARGET_NAME} @ {TARGET_COMMIT_SHA}")
            print(f"Cache directory: {target_dir}")
            print(f"Manifest SHA-256: {verification['manifest_sha256']}")
            if "baseline_summary" in result:
                s = result["baseline_summary"]
                print(
                    f"Baseline tests: {s['total']} total "
                    f"({s['passed']} passed, {s['xfailed']} xfailed, "
                    f"{s['failed']} failed, {s['errors']} errors)"
                )
        return 0
    except Exception as exc:
        if args.json:
            print(json.dumps({"error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
