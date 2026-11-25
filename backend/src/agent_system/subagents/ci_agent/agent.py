"""CI Failure Diagnosis Agent (UC-08 / T13).

Analyzes raw test/CI logs, reduces token overhead, identifies failing frames
and exceptions, classifies root causes into (code_bug, wrong_test, flaky, env_dependency),
and queries historical error memory.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent_system.subagents.ci_agent.contracts import FailureCategory, LogDiagnosis
from agent_system.subagents.ci_agent.error_memory import CIErrorMemory
from agent_system.subagents.ci_agent.log_reducer import LogReducer

_TEST_ID_RE = re.compile(r"([a-zA-Z0-9_\-\/\\]+\.py::[a-zA-Z0-9_\[\]\-]+)")
_FRAME_FILE_RE = re.compile(r'File "([^"]+\.py)", line (\d+)')
_PYTEST_FRAME_RE = re.compile(r"^([a-zA-Z0-9_\-\/\\]+\.py):(\d+):", re.MULTILINE)
_EXCEPTION_LINE_RE = re.compile(r"^(?:E\s+)?([A-Za-z0-9_]*(?:Error|Exception|Failed)):?\s*(.*)$")

_FLAKY_KEYWORDS = (
    "timeout",
    "timed out",
    "intermittent",
    "flaky",
    "connection reset",
    "deadlock",
    "race condition",
    "temporary failure",
    "retry",
    "socket.timeout",
    "asyncio.exceptions.timeouterror",
)
_ENV_KEYWORDS = (
    "modulenotfounderror",
    "importerror: cannot import name",
    "nosuchfileorexception",
    "command not found",
    "pkg_resources.distributionnotfound",
    "pip install",
    "environmenterror",
    "missing required dependency",
    "externally-managed-environment",
)
_WRONG_TEST_KEYWORDS = (
    "assert false",
    "expected 200 but got 404",
    "fixture 'test_double' not found",
    "signature mismatch in test assertion",
    "test outdated",
    "deprecated test fixture",
)


class CIAgent:
    def __init__(
        self,
        memory: CIErrorMemory | None = None,
        reducer: LogReducer | None = None,
    ) -> None:
        self.memory = memory or CIErrorMemory()
        self.reducer = reducer or LogReducer()

    def diagnose(
        self,
        failure_log: str,
        repo_path: str | Path | None = None,
    ) -> LogDiagnosis:
        """Analyze a failure log and return a structured LogDiagnosis."""
        reduced = self.reducer.reduce(failure_log)
        clean_text = self.reducer.strip_ansi(failure_log)
        lowered = clean_text.lower()

        # 1. Extract test ID
        test_id_match = _TEST_ID_RE.search(clean_text)
        test_id = test_id_match.group(1) if test_id_match else None

        # 2. Extract exception and traceback frames
        exception_type = "UnknownException"
        last_frame_loc = "unknown:0"
        evidence_lines: list[str] = []

        for line in reduced.preserved_error_lines:
            exc_match = _EXCEPTION_LINE_RE.match(line.strip())
            if exc_match:
                exception_type = exc_match.group(1)
                evidence_lines.append(line.strip())
                break

        # Fallback search in clean text if not matched in preserved lines
        if exception_type == "UnknownException":
            for line in clean_text.splitlines():
                if any(k in line for k in ("Error:", "Exception:", "FAILED", "assert ")):
                    exc_match = _EXCEPTION_LINE_RE.match(line.strip())
                    if exc_match:
                        exception_type = exc_match.group(1)
                        evidence_lines.append(line.strip())
                        break

        # Extract file locations from frames
        frame_files: list[str] = []
        for m in _FRAME_FILE_RE.finditer(clean_text):
            frame_files.append(m.group(1))
            last_frame_loc = f"{m.group(1)}:{m.group(2)}"
        for m in _PYTEST_FRAME_RE.finditer(clean_text):
            frame_files.append(m.group(1))
            last_frame_loc = f"{m.group(1)}:{m.group(2)}"

        if test_id and not frame_files:
            file_part = test_id.split("::")[0]
            frame_files.append(file_part)
            last_frame_loc = file_part

        # 3. Validate suspect files against repo_path if available
        suspect_files: list[str] = []
        workspace = Path(repo_path).resolve() if repo_path else None
        for f in frame_files:
            norm_name = Path(f).name
            candidate_rel = f.replace("\\", "/")
            if workspace and (workspace / candidate_rel).exists():
                if candidate_rel not in suspect_files:
                    suspect_files.append(candidate_rel)
            elif workspace and (workspace / norm_name).exists():
                if norm_name not in suspect_files:
                    suspect_files.append(norm_name)
            elif not workspace:
                if candidate_rel not in suspect_files:
                    suspect_files.append(candidate_rel)

        # 4. Classify root cause category
        category: FailureCategory = "code_bug"
        fix_suggestion = ""
        rerun_recommended = False
        confidence = 0.85

        if any(kw in lowered for kw in _ENV_KEYWORDS) or "modulenotfound" in lowered or "no module named" in lowered:
            category = "env_dependency"
            fix_suggestion = "Missing required package or environment configuration. Run `uv add <dependency>` or update pyproject.toml."
            confidence = 0.95
        elif any(kw in lowered for kw in _FLAKY_KEYWORDS) or "timeouterror" in lowered:
            category = "flaky"
            fix_suggestion = (
                "Intermittent failure or timeout detected. Recommend executing a controlled rerun via "
                "`pytest --count=5` or `pytest -p rerunfailures --reruns 3` instead of altering business code."
            )
            rerun_recommended = True
            confidence = 0.90
        elif (
            "assertionerror" in lowered
            and any(kw in lowered for kw in _WRONG_TEST_KEYWORDS)
            or ("expected" in lowered and "actual" in lowered and "tests/" in last_frame_loc and "wrong_test" in lowered)
        ):
            category = "wrong_test"
            fix_suggestion = "Assertion mismatch due to outdated or invalid test specification. Update test assertions to reflect current contract."
            confidence = 0.88
        elif "assertionerror" in lowered:
            # Check if assertion is inside test file checking business code
            category = "code_bug"
            fix_suggestion = f"Fix implementation logic in {suspect_files[0] if suspect_files else 'codebase'} to satisfy test assertion."
        else:
            category = "code_bug"
            fix_suggestion = f"Address {exception_type} exception in {last_frame_loc}."

        # 5. Check Error Memory
        signature = self.memory.compute_signature(exception_type, last_frame_loc, test_id)
        past_failures = self.memory.lookup(signature)

        # Record this run into memory
        self.memory.record_failure(
            signature=signature,
            category=category,
            fix_suggestion=fix_suggestion,
            evidence_summary="; ".join(evidence_lines[:3]),
            test_id=test_id,
        )

        return LogDiagnosis(
            category=category,
            evidence_lines=evidence_lines or [clean_text.splitlines()[-1] if clean_text.splitlines() else "Unknown failure"],
            suspect_files=suspect_files,
            fix_suggestion=fix_suggestion,
            similar_past_failures=past_failures,
            error_signature=signature,
            test_id=test_id,
            exception_type=exception_type,
            confidence=confidence,
            rerun_recommended=rerun_recommended,
        )


def diagnose_ci_log(
    failure_log: str,
    repo_path: str | Path | None = None,
    memory: CIErrorMemory | None = None,
) -> LogDiagnosis:
    """Convenience function to run CIAgent diagnosis."""
    agent = CIAgent(memory=memory)
    return agent.diagnose(failure_log, repo_path=repo_path)
