"""Run the workspace's pytest suite with a timeout and no network access.

Network isolation: (1) a `sitecustomize` guard injected through PYTHONPATH makes every socket
connection raise, and (2) when `unshare -rn` works on the host the process also runs in an empty
network namespace. Results are parsed from `--junitxml`, never from console text.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path, PureWindowsPath
from typing import Any

from agent_system.core.redaction import redact_secrets
from agent_system.core.contracts import FailedTest, RunTestsInput, RunTestsOutput
from agent_system.core.redaction import redact_secrets
from agent_system.core.security.policy import denied_path_reason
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
_DOTTED_MODULE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")
_FORBIDDEN_COV_CHARS = frozenset("=,\x00:*?[];&|$`~")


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


def sandbox_env(
    guard_dir: Path | None = None,
    *,
    extra_pythonpath: list[str | Path] | None = None,
) -> dict[str, str]:
    """Environment without secrets; with `guard_dir`, Python processes also get the socket guard."""
    env = {k: v for k, v in os.environ.items() if not any(m in k.upper() for m in _SECRET_MARKERS)}
    parts: list[str] = []
    if guard_dir is not None:
        parts.append(str(guard_dir))
    if extra_pythonpath:
        for entry in extra_pythonpath:
            entry_str = str(entry)
            if entry_str and entry_str not in parts:
                parts.append(entry_str)
    existing_pp = env.get("PYTHONPATH", "")
    if existing_pp:
        for entry_str in existing_pp.split(os.pathsep):
            if entry_str and entry_str not in parts:
                parts.append(entry_str)
    if parts:
        env["PYTHONPATH"] = os.pathsep.join(parts)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONBREAKPOINT"] = "0"
    return env


def _kill_group(proc: subprocess.Popen) -> None:
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                check=False,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            if proc.poll() is None:
                proc.kill()
        except OSError:
            pass
        return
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
    popen_kwargs: dict[str, Any] = {
        "cwd": cwd,
        "env": env,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "errors": "replace",
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(argv, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout, stderr, False
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        try:
            stdout, stderr = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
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
                raw_details = redact_secrets((node.text or "").strip() or (node.get("message") or ""))
                failures.append(
                    FailedTest(
                        name=name,
                        kind=kind,
                        location=location,
                        message=redact_secrets(node.get("message") or "")[:2000],
                        details=raw_details[:1500],
                    )
                )
    passed = max(0, total - failed - errors - skipped)
    return passed, failed, errors, duration, failures


def _junit_counts_and_ids(path: Path) -> tuple[int, int, list[str]]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    total = sum(int(suite.get("tests", 0)) for suite in suites)
    skipped = sum(int(suite.get("skipped", 0)) for suite in suites)
    test_ids: list[str] = []
    for case in root.iter("testcase"):
        test_id = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
        if test_id:
            test_ids.append(test_id)
    return total, skipped, test_ids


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


def _resolve_workspace_pythonpath_entry(ws: Workspace, entry: str | Path) -> Path | None:
    """Resolve a pythonpath entry strictly inside `ws.root`, or return None."""
    raw = str(entry).strip()
    if not raw or "\x00" in raw:
        return None
    try:
        candidate = Path(raw)
        if candidate.is_absolute():
            resolved = candidate.resolve()
            rel = resolved.relative_to(ws.root)
            resolved = ws.resolve("." if str(rel) == "." else rel.as_posix())
        else:
            resolved = ws.resolve(raw)
    except (WorkspaceError, ValueError, OSError):
        return None
    if not resolved.is_dir():
        return None
    return resolved


def _collect_pythonpath_entries(
    ws: Workspace, extra_pythonpath: list[str | Path] | None = None
) -> list[Path]:
    """Collect validated workspace-local pythonpath directories in priority order."""
    entries: list[Path] = []

    def _add(path: Path | None) -> None:
        if path is not None and path not in entries:
            entries.append(path)

    if extra_pythonpath:
        for item in extra_pythonpath:
            _add(_resolve_workspace_pythonpath_entry(ws, item))

    pyproject = ws.root / "pyproject.toml"
    if pyproject.is_file():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            pytest_opts = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
            pp_val = pytest_opts.get("pythonpath")
            if isinstance(pp_val, str):
                for item in pp_val.split():
                    _add(_resolve_workspace_pythonpath_entry(ws, item))
            elif isinstance(pp_val, list):
                for item in pp_val:
                    if isinstance(item, str):
                        _add(_resolve_workspace_pythonpath_entry(ws, item))
        except (OSError, tomllib.TOMLDecodeError, AttributeError):
            pass

    src_dir = ws.root / "src"
    if src_dir.is_dir():
        _add(_resolve_workspace_pythonpath_entry(ws, "src"))

    _add(ws.root)
    return entries


def _validate_and_resolve_cov_target(
    ws: Workspace, cov_target: str, pythonpath_bases: list[Path]
) -> str:
    """Validate `cov_target` strictly inside `ws.root` and return the pytest-cov target arg."""
    if not isinstance(cov_target, str) or not cov_target:
        raise WorkspaceError("cov_target must be a non-empty string.")
    if any(ch.isspace() for ch in cov_target):
        raise WorkspaceError("cov_target must not contain whitespace.")
    if cov_target.startswith("-"):
        raise WorkspaceError("cov_target must not start with '-'.")
    if any(ch in _FORBIDDEN_COV_CHARS for ch in cov_target):
        raise WorkspaceError("cov_target contains prohibited characters.")
    if ".." in cov_target:
        raise WorkspaceError("cov_target must not contain '..'.")
    if (
        cov_target.startswith(("/", "\\"))
        or Path(cov_target).is_absolute()
        or PureWindowsPath(cov_target).drive
    ):
        raise WorkspaceError("cov_target must be a workspace-relative path or dotted module.")
    if reason := denied_path_reason(cov_target):
        raise WorkspaceError(reason)

    is_path_form = "/" in cov_target or "\\" in cov_target or cov_target.endswith(".py")
    if is_path_form:
        resolved = ws.resolve(cov_target)
        if not resolved.exists():
            raise WorkspaceError(f"cov_target path does not exist inside workspace: '{cov_target}'.")
        if resolved.is_dir():
            return cov_target.replace("\\", "/").rstrip("/")
        if not resolved.is_file() or resolved.suffix != ".py":
            raise WorkspaceError(f"cov_target must be a .py file or package directory: '{cov_target}'.")
        for base in pythonpath_bases:
            try:
                rel = resolved.relative_to(base)
            except ValueError:
                continue
            if rel.name == "__init__.py":
                if not rel.parent.parts:
                    raise WorkspaceError("cov_target cannot be root __init__.py.")
                return ".".join(rel.parent.parts)
            return ".".join((*rel.parent.parts, rel.stem))
        rel = resolved.relative_to(ws.root)
        if rel.name == "__init__.py" and rel.parent.parts:
            return ".".join(rel.parent.parts)
        return ".".join((*rel.parent.parts, rel.stem))

    if not _DOTTED_MODULE_RE.fullmatch(cov_target):
        raise WorkspaceError(f"Invalid dotted cov_target '{cov_target}'.")
    parts = cov_target.split(".")
    for base in pythonpath_bases:
        file_cand = base.joinpath(*parts).with_suffix(".py")
        dir_cand = base.joinpath(*parts)
        for cand in (file_cand, dir_cand):
            if cand.exists():
                rel_to_root = cand.relative_to(ws.root).as_posix()
                ws.resolve(rel_to_root)
                return cov_target
    raise WorkspaceError(f"cov_target '{cov_target}' does not resolve to a module or package inside the workspace.")


def _sanitize_command(argv: list[str], tmp_path: Path) -> list[str]:
    tmp_str = str(tmp_path)
    sanitized: list[str] = []
    for idx, token in enumerate(argv):
        if idx == 0 and token == sys.executable:
            sanitized.append(Path(token).name)
        elif tmp_str in token:
            sanitized.append(token.replace(tmp_str, "<tmp>").replace("\\", "/"))
        else:
            sanitized.append(token)
    return sanitized


def run_tests_with_env(
    tool_input: RunTestsInput,
    *,
    extra_pythonpath: list[str | Path] | None = None,
) -> RunTestsOutput:
    """Execute pytest inside a sandboxed offline environment with optional coverage & PYTHONPATH."""
    try:
        ws = Workspace(tool_input.repo_path)
        selectors = tool_input.selector or []
        if isinstance(selectors, str):
            selectors = [selectors]
        for selector in selectors:
            path = selector.split("::", 1)[0]
            if (
                not path
                or path.startswith("-")
                or Path(path).is_absolute()
                or PureWindowsPath(path).drive
                or ".." in Path(path).parts
                or "\\" in path
            ):
                return RunTestsOutput(
                    success=False,
                    status="error",
                    error="Selector must be a relative repository path, not an option.",
                )
            ws.resolve(path)
        isolated = _unshare_works()
        if tool_input.require_network_namespace and not isolated:
            return RunTestsOutput(
                success=False,
                status="error",
                error="OS network namespace unavailable; refusing execution.",
            )
        pythonpath_entries = _collect_pythonpath_entries(ws, extra_pythonpath)
        cov_arg: str | None = None
        if tool_input.cov_target is not None:
            cov_arg = _validate_and_resolve_cov_target(ws, tool_input.cov_target, pythonpath_entries)
    except WorkspaceError as exc:
        return RunTestsOutput(success=False, status="error", error=str(exc))

    if cov_arg is not None:
        if importlib.util.find_spec("pytest_cov") is None or importlib.util.find_spec("coverage") is None:
            return RunTestsOutput(
                success=False,
                status="error",
                error="Missing dependency: pytest-cov / coverage is required.",
            )

    with tempfile.TemporaryDirectory(prefix="run-tests-") as tmp:
        tmp_path = Path(tmp)
        write_network_guard(tmp_path)
        junit = tmp_path / "junit.xml"
        cov_json_path = tmp_path / "coverage.json"

        argv = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", f"--junitxml={junit}", "-q"]
        if cov_arg is not None:
            argv.extend(["-p", "pytest_cov", f"--cov={cov_arg}", f"--cov-report=json:{cov_json_path}"])
        argv.extend([f"--rootdir={ws.root}", *selectors])

        env = sandbox_env(tmp_path, extra_pythonpath=pythonpath_entries)
        env["COVERAGE_FILE"] = str(tmp_path / ".coverage")
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        env.pop("PYTEST_ADDOPTS", None)

        sanitized_cmd = _sanitize_command(argv, tmp_path)
        code, stdout, stderr, timed_out = run_sandboxed(argv, ws.root, tool_input.timeout, env)
        tail = redact_secrets((stdout + stderr)[-_TAIL_CHARS:])
        if timed_out:
            return RunTestsOutput(
                success=False,
                status="timeout",
                exit_code=None,
                command=sanitized_cmd,
                output_tail=tail,
                error=f"Tests exceeded the {tool_input.timeout}s timeout and were killed.",
            )

        coverage_json: dict[str, Any] | None = None
        if cov_arg is not None and cov_json_path.is_file():
            try:
                parsed_cov = json.loads(cov_json_path.read_text(encoding="utf-8"))
                if isinstance(parsed_cov, dict):
                    coverage_json = parsed_cov
            except (OSError, json.JSONDecodeError):
                coverage_json = None

        no_tests_collected = code == 5
        if not junit.exists():
            return RunTestsOutput(
                success=False,
                status="error",
                exit_code=code,
                no_tests_collected=no_tests_collected,
                coverage_json=coverage_json,
                command=sanitized_cmd,
                output_tail=tail,
                error=f"pytest did not produce a report (exit code {code}).",
            )
        try:
            passed, failed, errors, duration, failures = _parse_junit(junit)
            collected, skipped, test_ids = _junit_counts_and_ids(junit)
            outcomes = _test_outcomes(junit)
        except (ET.ParseError, ValueError, OSError) as exc:
            return RunTestsOutput(
                success=False,
                status="error",
                exit_code=code,
                no_tests_collected=no_tests_collected,
                coverage_json=coverage_json,
                command=sanitized_cmd,
                output_tail=tail,
                network_isolated=isolated,
                error=f"Invalid pytest report: {type(exc).__name__}",
            )

    status = "passed" if code == 0 else "failed" if (failed or errors) else "error"
    return RunTestsOutput(
        success=status == "passed",
        status=status,
        exit_code=code,
        collected=collected,
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        test_ids=test_ids,
        no_tests_collected=no_tests_collected,
        duration=duration,
        failures=failures,
        coverage_json=coverage_json,
        command=sanitized_cmd,
        output_tail=tail,
        outcomes=outcomes,
        network_isolated=isolated,
        error=None if status == "passed" else f"pytest exit code {code}",
    )


def run_tests(tool_input: RunTestsInput) -> RunTestsOutput:
    return run_tests_with_env(tool_input)
