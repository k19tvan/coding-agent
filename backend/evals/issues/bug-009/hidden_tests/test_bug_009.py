"""Hidden acceptance tests for bug-009: hanging_test with subprocess timeout protection."""

import os
import pathlib
import subprocess
import sys

import pytest


def _run_aligned_format_in_subprocess(sql: str, timeout: float = 2.0) -> str:
    repo_root = pathlib.Path(__file__).resolve().parents[1]
    code = (
        "import sys, sqlparse; "
        "sys.stdout.write(sqlparse.format(sys.argv[1], reindent_aligned=True))"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code, sql],
            cwd=str(repo_root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            shell=False,
            check=True,
        )
        return proc.stdout
    except subprocess.TimeoutExpired:
        pytest.fail(
            f"sqlparse.format(..., reindent_aligned=True) hung and timed out after {timeout}s on SQL: {sql!r}"
        )


def test_reindent_aligned_union_does_not_hang():
    sql = "select a from t1 union select a from t2"
    out = _run_aligned_format_in_subprocess(sql, timeout=2.0)
    assert "\n union" in out


def test_reindent_aligned_except_does_not_hang():
    sql = "select a from t1 except select a from t2"
    out = _run_aligned_format_in_subprocess(sql, timeout=2.0)
    assert "\nexcept" in out
