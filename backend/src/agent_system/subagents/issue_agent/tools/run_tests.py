"""Run the workspace's pytest suite with a timeout and no network access.

Network isolation: (1) a `sitecustomize` guard injected through PYTHONPATH makes every socket
connection raise, and (2) when `unshare -rn` works on the host the process also runs in an empty
network namespace. Results are parsed from `--junitxml`, never from console text.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from agent_system.core.redaction import redact_secrets
from agent_system.core.contracts import FailedTest, RunTestsInput, RunTestsOutput
from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError

logger = logging.getLogger(__name__)

_NETWORK_GUARD = '''\
import socket

def _blocked(*args, **kwargs):
    raise OSError("Network access is disabled inside run_tests")

socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
'''
_SECRET_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL")
_TAIL_CHARS = 4000


@lru_cache(maxsize=1)
def _unshare_works() -> bool:
    if not shutil.which("unshare"):
        return False
    try:
        return subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def write_network_guard(directory: Path) -> None:
    (directory / "sitecustomize.py").write_text(_NETWORK_GUARD)


def sandbox_env(guard_dir: Path | None = None) -> dict[str, str]:
    """Environment without secrets; with `guard_dir`, Python processes also get the socket guard."""
    env = {k: v for k, v in os.environ.items() if not any(m in k.upper() for m in _SECRET_MARKERS)}
    if guard_dir is not None:
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(guard_dir), env.get("PYTHONPATH", "")]))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONBREAKPOINT"] = "0"
    return env


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()


def run_sandboxed(
    argv: list[str], cwd: Path, timeout: float, env: dict[str, str], *, offline: bool = True
) -> tuple[int | None, str, str, bool]:
    """Run argv without a shell; kill the whole process group on timeout."""
    if offline and _unshare_works():
        argv = ["unshare", "-rn", *argv]
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout, stderr, False
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        stdout, stderr = proc.communicate()
        return None, stdout or "", stderr or "", True


def _parse_junit(path: Path) -> tuple[int, int, int, float, list[FailedTest]]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    total = failed = errors = skipped = 0
    duration = 0.0
    for suite in suites:
        total += int(suite.get("tests", 0))
        failed += int(suite.get("failures", 0))
        errors += int(suite.get("errors", 0))
        skipped += int(suite.get("skipped", 0))
        duration += float(suite.get("time", 0))
    failures: list[FailedTest] = []
    for case in root.iter("testcase"):
        for kind in ("failure", "error"):
            node = case.find(kind)
            if node is not None:
                name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
                frames = re.findall(r"(?m)^([\w./-]+\.py):(\d{1,7}):", node.text or "")
                location = ""
                for file, line in reversed(frames):
                    if not file.startswith("/") and ".." not in Path(file).parts:
                        location = f"{file}:L{line}"
                        break
                failures.append(FailedTest(name=name, kind=kind, location=location,
                                           message=redact_secrets(node.get("message") or "")[:2000]))
    return total - failed - errors - skipped, failed, errors, duration, failures


def _test_outcomes(path: Path) -> dict[str, str]:
    """Stable JUnit IDs shared by targeted and full-suite invocations."""
    outcomes = {}
    for case in ET.parse(path).getroot().iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        if not name or name in outcomes:
            raise ValueError("Missing or duplicate test ID in pytest report")
        skipped = case.find("skipped")
        status = ("error" if case.find("error") is not None else
                  "failed" if case.find("failure") is not None else
                  ("xfailed" if skipped.get("type") == "pytest.xfail" else "skipped")
                  if skipped is not None else "passed")
        outcomes[name] = status
    return outcomes


def run_tests(tool_input: RunTestsInput) -> RunTestsOutput:
    try:
        ws = Workspace(tool_input.repo_path)
        selectors = tool_input.selector or []
        if isinstance(selectors, str):
            selectors = [selectors]
        for selector in selectors:
            path = selector.split("::", 1)[0]
            if (not path or path.startswith("-") or Path(path).is_absolute()
                    or ".." in Path(path).parts or "\\" in path):
                return RunTestsOutput(success=False, status="error", error="Selector must be a relative repository path, not an option.")
            ws.resolve(path)
        isolated = _unshare_works()
        if tool_input.require_network_namespace and not isolated:
            return RunTestsOutput(success=False, status="error", error="OS network namespace unavailable; refusing execution.")
    except WorkspaceError as exc:
        return RunTestsOutput(success=False, status="error", error=str(exc))

    with tempfile.TemporaryDirectory(prefix="run-tests-") as tmp:
        tmp_path = Path(tmp)
        write_network_guard(tmp_path)
        junit = tmp_path / "junit.xml"
        argv = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--junitxml={junit}", "-q"]
        argv.extend([f"--rootdir={ws.root}", *selectors])
        env = sandbox_env(tmp_path)
        env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), str(ws.root)])
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        env.pop("PYTEST_ADDOPTS", None)
        code, stdout, stderr, timed_out = run_sandboxed(
            argv, ws.root, tool_input.timeout, env
        )
        tail = redact_secrets((stdout + stderr)[-_TAIL_CHARS:])
        if timed_out:
            return RunTestsOutput(
                success=False, status="timeout", output_tail=tail,
                error=f"Tests exceeded the {tool_input.timeout}s timeout and were killed.",
            )
        if not junit.exists():
            return RunTestsOutput(
                success=False, status="error", output_tail=tail,
                error=f"pytest did not produce a report (exit code {code}).",
            )
        try:
            passed, failed, errors, duration, failures = _parse_junit(junit)
            outcomes = _test_outcomes(junit)
        except (ET.ParseError, ValueError, OSError) as exc:
            return RunTestsOutput(success=False, status="error", error=f"Invalid pytest report: {type(exc).__name__}")

    status = "passed" if code == 0 else "failed" if (failed or errors) else "error"
    return RunTestsOutput(
        success=status == "passed", status=status, passed=passed, failed=failed, errors=errors,
        duration=duration, failures=failures, output_tail=tail,
        outcomes=outcomes, network_isolated=isolated,
        error=None if status == "passed" else f"pytest exit code {code}",
    )
