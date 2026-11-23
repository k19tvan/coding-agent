# ADR 02: Write and Execution Tools with Permission Control

- **Status:** Accepted
- **Date:** 2026-11-22
- **Issue:** T03 (`feature/write-exec-tools`)

## Context
UC-03/04/05/07/10/11 need tools that modify files, run tests and use git. These are the first tools with side effects, so each must pass through `SecurityPolicy` + `HITLGate` and stay inside a sandbox copy of the target repo.

## Decision
| Tool | Behaviour | Policy |
|---|---|---|
| `apply_patch` | Unified diff parsed with `unidiff`; all hunks are validated in memory first, then written; any write error rolls every file back. Hunks match by context (nearest to the stated line), not by line number alone. No renames. | Auto for ≤ 5 ordinary files; approval for deletes, CI/dependency files, `issue_says_test_is_wrong=true`. |
| Test-integrity guard | Rejects patches to existing test files that remove/modify `assert*`, `pytest.raises/warns`, or `def test_*`, or delete the file. Re-indented identical lines are allowed. New test files are always allowed. | `issue_says_test_is_wrong=true` skips the guard but forces HITL approval. |
| `run_tests` | `python -m pytest` only, no shell, timeout with process-group kill (`status=timeout`), results parsed from `--junitxml`. Secrets (`*KEY*`, `*TOKEN*`, ...) are removed from the child environment. | Auto. |
| `run_command` | `shlex` argv, never `shell=True`. Allowlist: `python -m pytest`, `ruff`, `mypy`, `git status|diff|log` (flags that write files or load code, e.g. `--output`, `--fix`, `-p`, are not allowlisted). Allowlisted commands run offline. | Allowlist auto; everything else `requires_approval`. |
| `git_status/diff/log` | Read-only; options in refs are rejected; hooks disabled. | Auto. |
| `git_commit` | Stages explicit paths (validated in the workspace) or all changes minus denylisted files (`.env`, keys); hooks disabled. | Always approval. |
| `git_push` | Always approval; **push to `main`/`master` (including `HEAD:main`, `refs/heads/main`) is a hard deny** in policy and re-checked in the tool. | Approval / prohibited. |

**Network isolation (`run_tests`, allowlisted `run_command`):** two layers. (1) A `sitecustomize.py` injected through `PYTHONPATH` makes `socket.connect`, `create_connection` and `getaddrinfo` raise. (2) When `unshare -rn` works on the host, the process also runs in an empty network namespace. Layer 1 is portable (CI, Docker) but only covers Python code; layer 2 covers everything but needs user namespaces. Docker `--network none` can replace both later.

**Workspace:** `Workspace.create(repo)` copies the repo (including `.git`, excluding venvs/caches) to a temp dir; `Workspace.resolve()` rejects traversal, symlink escapes and denylisted paths via `SecurityPolicy.check_path`.

## Consequences
- Every tool is registered in `default_registry`; the existing `TracingRegistry` records `tool_call`/`tool_result` with `duration_ms`.
- `git push origin main` changed from "requires approval" to "prohibited"; the existing policy test was updated.
- Not covered here: persistent rejection fingerprints and audit `approver` (T10).
