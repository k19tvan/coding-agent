# UC-10 (T15) — Behavior-Preserving Safe Refactor & Public API Guard

## 1. Scope & Dependency Base Provenance

- **Task**: `T15 — Refactor bảo toàn hành vi, có so sánh API công khai (UC-10 / K2, K5, K7)`
- **Target Branch**: `feature/uc10-safe-refactor`
- **Upstream Dependencies Verified (`git fetch origin`)**:
  - `origin/main`: `172de59e4cf60335001a075f925e0c0e14b99370` (includes **T03** read/write/test/Git tools, `ToolRegistry`, `SecurityPolicy`, `HITLGate`, and `AuditLogger` merged via PR #41).
  - `origin/feature/skills-framework`: `3f4f81910485008ec7dc79a036e1ca294bcbc4ea` (**T04** Skills Framework, PR #43).
  - `origin/feature/uc09-pr-release-notes`: `13277670a3cfdd239e10ea1bd63c8d491d220ece` (**T14** PR/Release Notes, PR #53; ancestor of T15 carrying T03 + T04 + reusable `agent_system.analysis` pure-AST API snapshot/diff helpers).
  - `origin/feature/uc05-hitl-real-tools`: `75bfd15dde22b1e2cf10248864f8cad734155f61` (**T10** HITL, fingerprinting, audit log, and checkpointed resumption).
- **Integration Base Merge**: `551ceec369a38dcb2c3dc7ecc060363c67483e93` (`chore(uc10): merge T10 (75bfd15) with T14 base (1327767) for UC-10 dependencies`).
- **T12 Minimal Runtime Fix Assessment**: Rather than merging the T12 unit-test-generation subsystem, T15 integrated the minimal Windows process-tree timeout cleanup (`CREATE_NEW_PROCESS_GROUP` + `taskkill /F /T /PID`) into `backend/src/agent_system/subagents/issue_agent/tools/run_tests.py` so `test_run_tests::test_hanging_test_times_out_and_is_killed` and UC-10 step timeouts clean up child processes deterministically on Windows (`win32`).
- **Out-of-Scope Boundaries**:
  - Does **not** modify user/host source repositories in place during refactor execution.
  - Does **not** rewrite T03/T04/T10/T14 architectures or loosen test/security gates.
  - Does **not** perform automatic remote pushes or GitHub PR creation.

---

## 2. Architecture, Contracts & Entry Points

### 2.1. End-to-End Execution Flow

```text
RefactorRequest (validated host inputs, relative scope_paths, optional target_symbol/new_symbol_name)
       │
       ▼
  validate_request ──► OwnedRefactorWorkspace (fresh copy, stripped .git, internal Git repo, strict boundary)
                             │  • run_baseline_verification (pytest via T03 run_tests; fail closed on baseline fail/blocked)
                             │  • snapshot_workspace_api + extract_package_reexports (before surface)
                             ▼
                        plan_refactor (SafeRefactorSkill + SkillScopedRegistry[role="safe_refactor_agent"] + LLM)
                             │  • <untrusted_repo_data> prompt isolation + redact_secrets + canary/delimiter neutralization
                             ▼
                     per-step loop (step_index < len(steps) <= max_steps)
                             │  1. create_checkpoint("pre-step-<n>") with verified identity nhanbui246 <24521226@gm.uit.edu.vn>
                             │  2. stage_candidate in isolated staging clone (apply_patch OR rope semantic_rename)
                             │  3. evaluate_api_invariant (T14 AST diff + __init__.py re-exports) + check_refactor_test_integrity + SecurityPolicy
                             │  4. If breaking/new/unknown API or policy REQUIRES_APPROVAL (without prior edit/approval):
                             │       └─► HITLGate + api_change interrupt (payload/source/checkpoint SHA bound)
                             │             ├── reject ──► status="rejected" (no active workspace mutation)
                             │             ├── edit   ──► revalidate schema/paths/API/fingerprint (re-gate if widened)
                             │             └── approve ──► verify source tree & fingerprint non-stale, execute once
                             │  5. apply_patch inside OwnedRefactorWorkspace (via SkillScopedRegistry / explicit approval path)
                             │  6. run_step_verification (selector + full pytest) + post-step API invariant + old-reference check
                             │       ├── fail / timeout / invariant breach / residual symbol ref
                             │       │     └──► rollback_to_checkpoint + remove step untracked files + verify tree SHA / API / tests
                             │       │          └──► status="reverted" (or "recovery_failed" if recovery fails)
                             │       └── pass ──► accept step & advance
                             ▼
                  create_checkpoint("final") ──► run_final_verification + git_diff from baseline ──► RefactorReport
```

### 2.2. Typed Contracts (`contracts.py`) & Terminal Statuses
Implemented in `backend/src/agent_system/subagents/safe_refactor_agent/contracts.py`:
- **`RefactorRequest`**: Host-validated input (`repo_path`, `goal`, `scope_paths`, optional `target_symbol`/`new_symbol_name`, `allow_api_change`, `strict_api_invariance`, `max_steps`, `max_retries_per_step`, `test_timeout_seconds`, `total_timeout_seconds`, `thread_id`, `run_id`, `approver`, `checkpoint_db_path`, `audit_log_path`, `keep_workspace`). Rejects absolute paths, drive prefixes, `..` segments, null bytes, and symlink/junction traversal in host paths (`checkpoint_db_path`, `audit_log_path`).
- **`RefactorPlan` / `RefactorStepPlan`**: Ordered small steps (`operation_kind`: `"patch"` or `"semantic_rename"`, relative `target_files`, optional `test_selector` rejecting leading `-`, `expected_api_change`, preconditions/postconditions).
- **`CandidateChange` / `APICheckResult` / `ReferenceCheckReport` / `ApprovalBinding` / `RollbackRecord` / `StepRecord`**: Immutable cryptographic/structural evidence per step.
- **`RefactorReport`**: Full run report (`baseline_tests`, `final_tests`, `steps`, `api_invariants`, `remaining_references`, `pending_approval`, `approvals`, `audit_log_path`, `audit_event_ids`, `final_diff`, `skill_name`/`skill_version`, `llm_calls`, `trace`, `limitations`).
- **Distinct Statuses (`RefactorStatus`)**: `"completed"`, `"awaiting_approval"`, `"rejected"`, `"reverted"`, `"blocked"`, `"inconclusive"`, `"failed"`, `"recovery_failed"`. Failed or rolled-back operations never coerce to `"completed"`.

### 2.3. Skill Contract & Consumer Role
- **Skill Specification**: `skills/safe-refactor/SKILL.md` (loaded via `SkillLoader` and tracked in `trace` via `skill_start`/`skill_end` with `sha256` pin).
- **Least-Privilege Role (`skills/permissions.py`)**: `ROLE_TOOL_POLICIES["safe_refactor_agent"]` permits strictly:
  `list_files`, `read_file`, `search_code`, `apply_patch`, `run_tests`, `git_status`, `git_diff`.
  `run_command`, `git_commit`, and `git_push` remain excluded from the skill tool scope.

### 2.4. Entry Points
- **Unified CLI (`issue-agent`)** (`backend/src/agent_system/interfaces/cli.py`):
  - `--safe-refactor` (`--goal`, `--scope`, `--symbol`, `--new-name`, `--allow-api-change`, `--checkpoint-db`, `--audit-log`, `--thread-id`, `--keep-workspace`, `--json`, `--trace`)
  - `--refactor-resume <thread_id>` (`--decision approve|reject|edit`, `--approver`, `--request-id`, `--edit-payload`, `--checkpoint-db`, `--json`, `--trace`)
- **Standalone Submodule CLI**: `python -m agent_system.subagents.safe_refactor_agent` (`backend/src/agent_system/subagents/safe_refactor_agent/__main__.py`)
- **Adapter Functions** (`backend/src/agent_system/interfaces/adapter.py`): `call_safe_refactor(payload)` and `call_safe_refactor_resume(payload)`
- **HTTP REST Endpoints** (`backend/src/agent_system/interfaces/server.py`): `POST /api/safe-refactor` and `POST /api/safe-refactor/resume`

---

## 3. Workspace Ownership, Checkpoints, Rollback & Git Identity

Implemented in `backend/src/agent_system/subagents/safe_refactor_agent/transaction.py`:
- **Isolated Owned Copy (`OwnedRefactorWorkspace`)**: Copies the host repository into an owned temporary directory using `ignore_patterns` (`.git`, `.venv`, caches), strips any `.git` file/dir from worktrees so external `gitdir` pointers cannot leak, rejects symlinks/Windows junctions/reparse points anywhere in the source or destination tree (`_is_reparse_or_link` checking `is_symlink()`, `is_junction()`, and Windows `FILE_ATTRIBUTE_REPARSE_POINT`), and initializes a fresh internal Git repository (`git init -b main`).
- **Internal Git Hardening & Boundary Verification**: Sets `core.hooksPath=/dev/null`, `core.autocrlf=false`, `commit.gpgsign=false`, and explicitly verifies that both `git rev-parse --git-dir` and `--git-common-dir` resolve inside the owned workspace root with zero alternate object stores or hooks.
- **Deterministic Checkpoint Identity Enforcement**: Every checkpoint commit inside the owned workspace explicitly configures and passes `nhanbui246 <24521226@gm.uit.edu.vn>` for both author and committer (`GIT_AUTHOR_NAME/EMAIL`, `GIT_COMMITTER_NAME/EMAIL`, `-c user.name/email`), verifying the resulting commit metadata via `git show -s` and raising `CheckpointIdentityError` on mismatch before mutation proceeds.
- **Manifest-Driven Fail-Atomic Rollback**:
  - Snapshots `inventory` (POSIX path -> SHA-256) and `initial_untracked` files before mutation.
  - On step test failure, timeout, invariant failure, or interrupted `apply_patch`, runs `git reset --hard <checkpoint_sha>` strictly inside the verified internal Git repo (after validating `<checkpoint_sha>` as 40-hex commit history of that repo), deletes **only** step-created untracked files/empty directories from the step manifest without following symlinks/junctions (`safe_rmtree` / `_unlink_reparse_or_file`), and **preserves** all pre-existing `initial_untracked` files and previously accepted steps byte-for-byte.
  - Verifies post-rollback `tree_sha256 == pre_snapshot.tree_sha256`, `inventory_verified`, `api_verified`, and `tests_verified`, recording `RollbackRecord` and a `step_reverted` trace event. Failure to recover reports `status="recovery_failed"`.

---

## 4. Public API Invariant Guard, `rope` Semantic Rename & Limits

### 4.1. Public API Snapshot & Diff (`api_guard.py`)
- Directly imports `public_api_snapshot`, `public_api_diff`, `PublicAPISnapshot`, and `APIChangeItem` from T14 (`agent_system.analysis`) without parsing target Python by `import`ing untrusted code.
- Supplements module-level exports with `extract_package_reexports` on `__init__.py` re-export surfaces so moved/removed package re-exports are caught across importer boundaries (`workspace_before` passed through staging and final checks).
- Separately snapshots existing pre-change and post-change paths so newly added files are not misclassified as missing-blob `unknown`, while genuine syntax errors, dynamic `__all__` mutations, missing blobs, or unreadable files fail closed with `invariant_status="unknown"` (`status="inconclusive"` / blocked unless resolved).

### 4.2. Multi-File Semantic Rename (`semantic_rename.py`)
- Uses **`rope`** (`rope.refactor.rename.Rename`) inside the isolated staging clone, supplemented by AST & lexical inspection (`verify_old_references`) built with `search_code` semantics:
  - Updates module definitions, relative imports, aliased imports (`from ._reexports import old as alias`), and call sites across files.
  - Distinguishes true symbol references (`symbol_reference`) from `comment_or_docstring`, `string_literal`, and `shadowed_local` parameters/locals so non-code text is **not** blindly mutated just to force raw text search to zero.
  - Emits explicit `dynamic_warnings` / `unsupported_reasons` on dynamic constructs (`getattr`, `globals()`, `unittest.mock.patch` strings, dynamic `__all__`).

### 4.3. Verification Integrity & Behavioral Evidence Limits (`verification.py`)
- `check_refactor_test_integrity` inspects staged test-file and test-config (`pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `.coveragerc`) diffs to reject assertion deletions/mutations (including multi-line assertions), `@pytest.mark.skip`/`xfail`, `if False:` dead branches, and bare `return` early-exits (matching multiline/indented `if True: return`).
- **Limitation Statement**: Passing existing tests plus external hidden behavioral/AST oracles increases confidence in behavior preservation over the exercised inputs, **not** mathematical equivalence over arbitrary untyped Python inputs or dynamic reflection (`getattr`, `eval`, monkeypatching) outside static AST and `rope` analysis scope.

---

## 5. Security Policy, `api_change` HITL Gate & Cross-Process Resume

- **Policy Action (`policy.py` & `fingerprint.py`)**: Registers `API_CHANGE_ACTIONS` (`"api_change"`, `"public_api_change"`, etc.) returning `RiskLevel.REQUIRES_APPROVAL`. Unknown action types remain gated (`REQUIRES_APPROVAL` by default, never auto-allowed). `compute_action_fingerprint` hashes target paths, unified diff / diff SHA-256, and sorted `api_changes` summaries; `ToolRegistry` envelopes `{"input": ..., "kwargs": ...}` are unwrapped consistently.
- **Pre-Mutation Staging Preview (`hitl_approval.py`)**: Candidate mutations are synthesized and inspected in an isolated staging clone *before* mutating the active owned workspace or triggering `interrupt(...)`.
- **Approve / Reject / Edit & Bypass Prevention**:
  - **Approve**: Re-validates `request_id`, `thread_id`/`run_id` binding, current workspace tree SHA (`source_tree_sha256`), and payload fingerprint (`payload_fingerprint`); stale, wrong-session, or already-consumed decisions are rejected/marked `stale`/`replayed` without re-executing. Non-`api_change` policy `REQUIRES_APPROVAL` actions (e.g. CI config edits) are never auto-approved on the tool bypass path.
  - **Reject**: Leaves the active owned workspace untouched and terminates with `status="rejected"`; model retries cannot rename the action or split diffs to bypass refusal.
  - **Edit**: Re-parses unified diff, validates scope paths, re-computes AST `APICheckResult` in staging, and requires a fresh approval interrupt if the edited diff widens scope or introduces new/unapproved API changes.
- **Audit Logging (`audit_logger.py`)**: Validates `audit_log_path` (`validate_audit_path` rejecting traversal, null bytes, symlinks, Windows junctions, and root escapes), writes redacted records (`redact_payload`) with timestamp, action/payload fingerprint, approver, decision, execution status, and run/thread/step IDs.
- **Cross-Process Resume Boundary**:
  - When `--checkpoint-db <path.sqlite>` (or `checkpoint_db_path`) is supplied, `SafeRefactorAgent` persists LangGraph checkpoints via `SqliteSaver` and step workspace metadata, closes the SQLite handle cleanly on pause (`awaiting_approval`), and reattaches to the retained owned workspace via `OwnedRefactorWorkspace.reattach` in a separate process (`issue-agent --refactor-resume` or `resume_safe_refactor`).
  - **Scope Boundary**: Crash-recovery restart outside HITL-paused `awaiting_approval` states or with `InMemorySaver` (no `checkpoint_db_path`) is not cross-process resumable and is not claimed.

---

## 6. Clean Install & Demo Commands

From a clean checkout of `feature/uc10-safe-refactor` inside `backend/`:

```bash
cd backend
uv sync --frozen

# 1. Verify CLI help & installed entry points
uv run issue-agent --help
uv run python -m agent_system.subagents.safe_refactor_agent --help

# 2. Run UC-10 behavior-preserving refactor via unified CLI (offline deterministic mode)
LLM_PROVIDER=fake uv run issue-agent --safe-refactor -r /path/to/repo \
  --goal "Extract private helper from process_invoice_batch" \
  --scope billing/invoice.py --json --trace

# 3. Cross-process HITL API-change run + SQLite resume
LLM_PROVIDER=fake uv run issue-agent --safe-refactor -r /path/to/repo \
  --goal "Change public API signature of calculate_discount to add parameter mode" \
  --scope pricing/discounts.py --symbol calculate_discount --allow-api-change \
  --thread-id demo-t15 --checkpoint-db /tmp/uc10_cp.sqlite --json

LLM_PROVIDER=fake uv run issue-agent --refactor-resume demo-t15 \
  --decision approve --approver reviewer-demo \
  --checkpoint-db /tmp/uc10_cp.sqlite --json

# 4. Run HTTP server (/api/safe-refactor & /api/safe-refactor/resume)
LLM_PROVIDER=fake uv run issue-agent-server --port 8000

# 5. Run the 5 mandatory UC-10 evaluations (exports JSON, Markdown, CSV to evals/reports/)
LLM_PROVIDER=fake uv run python -m evals.runner --uc10

# 6. Run UC-10 unit, adversarial, eval, and integration suites
LLM_PROVIDER=fake uv run pytest -q \
  tests/unit/test_uc10_contracts.py \
  tests/unit/test_uc10_transaction.py \
  tests/unit/test_uc10_api_and_rename.py \
  tests/unit/test_uc10_evals.py \
  tests/unit/test_uc10_adversarial.py \
  tests/integration/test_uc10_hitl_and_agent.py \
  tests/integration/test_uc10_entry_points.py
```

---

## 7. Verification & Evaluation Evidence

### 7.1. Environment
- **OS**: Windows (`win32`)
- **Python / Toolchain**: Python `3.14.3`, `pytest 9.2.0`, `uv 0.12.23`, `rope 1.16.0` (verified on HEAD `74c6a250a9a8ded92dbdc9d2cd40015dcba1e316` before committing this doc).
- **LLM Mode**: `LLM_PROVIDER=fake` (`OfflineRefactorLLM`, `offline-safe-refactor-v1`, pure AST/regex/spec-driven without case-ID branching or hidden oracle access). **No live external paid LLM provider run was executed.**

### 7.2. Test & Regression Matrix (Post-Final-Code-Edit Run)

| Suite / Check | Command (from `backend/`) | Exit Code | Result | Notes |
| --- | --- | :---: | --- | --- |
| **UC-10 Complete Suite (7 files)** | `uv run pytest -q tests/unit/test_uc10_contracts.py tests/unit/test_uc10_transaction.py tests/unit/test_uc10_api_and_rename.py tests/unit/test_uc10_evals.py tests/unit/test_uc10_adversarial.py tests/integration/test_uc10_hitl_and_agent.py tests/integration/test_uc10_entry_points.py` | `0` | **102 passed**, 0 failed | Breakdown: contracts (14), transaction (27), api_and_rename (14), evals (8), adversarial 17-group security/rollback/HITL (20), integration HITL/agent (15), entry points (4) |
| **UC-10 Mandatory Evals (`--uc10`)** | `uv run python -m evals.runner --uc10` | `0` | **5 / 5 passed** (`100.0%`) | `suite_run_id: uc10-suite-eed0051d5a8c`, `source_repo_untouched_rate: 1.0` |
| **T03 / T04 / T10 / T14 Clean Regressions** | `uv run pytest -q tests/unit/test_run_tests.py tests/unit/test_apply_patch.py tests/unit/test_git_tools.py tests/unit/test_public_api_diff.py tests/unit/test_skills_framework.py tests/unit/test_uc09_evals.py tests/unit/test_cli.py tests/integration/test_release_notes_e2e.py tests/integration/test_skills_consumer_e2e.py` | `0` | **299 passed**, 0 failed | Note: `test_run_tests::test_hanging_test_times_out_and_is_killed` (previously failed on Windows baseline `551ceec`) now passes with Windows process-tree cleanup |
| **T10 Security/HITL Suite (Symlink Baseline Check)** | `uv run pytest -q tests/unit/test_hitl_gate.py tests/unit/test_security_policy.py tests/unit/test_audit_logger.py` | `1` *(baseline)* | **216 passed, 6 failed** | All 6 failures are strictly `OSError: [WinError 1314]` (`os.symlink` Windows privilege) identical to `551ceec` baseline — **0 new regressions** |
| **CLI Help Smoke Check** | `uv run issue-agent --help` and `uv run python -m agent_system.subagents.safe_refactor_agent --help` | `0` | Passed | Confirms UC-10 flags (`--safe-refactor`, `--refactor-resume`, `--checkpoint-db`, etc.) |

### 7.3. Baseline Comparison (`551ceec369a38dcb2c3dc7ecc060363c67483e93`)
Full `uv run pytest` executed directly on the integration base `551ceec` before T15 edits collected 1026 items: **986 passed, 17 failed, 23 skipped** (`336.22s`). The 17 baseline failures on `551ceec` on this Windows host were:
- 8 `OSError: [WinError 1314]` symlink privilege errors (`test_hitl_gate.py` ×2, `test_security_policy.py` ×3, `test_audit_logger.py` ×1, `test_workspace.py` ×1, `test_write_exec_tools_registry.py` ×1).
- 3 T03 POSIX vs Windows subprocess assumptions (`test_run_tests.py::test_hanging_test_times_out_and_is_killed` — **fixed in T15**, and `test_run_command.py` ×2).
- 3 stale `test_evals.py` UC-05 case-count assertions from T10 adding `uc05-10` without updating the T02/phase2 test expectation.
- 2 pre-existing `test_checkpointer.py` failures (`turn.user_text` when `turn is None` on resume).
- 1 `test_server.py::test_http_favicon_endpoint` failure (`frontend/dist` not built in backend-only runs).

### 7.4. Five Mandatory UC-10 Evaluation Cases (`suite_run_id: uc10-suite-eed0051d5a8c`)

> **Offline vs. Live Clarification**: All 5 evals executed with `LLM_PROVIDER=fake` (`OfflineRefactorLLM`, `offline-safe-refactor-v1`). Passing `5/5` proves the real LangGraph workflow, owned Git workspace/checkpoints, T14 AST API guard, `rope` rename, `SecurityPolicy` + `HITLGate` + audit logging, fail-atomic rollback, and hidden external behavioral/AST oracles work end-to-end. In `uc10-04`, reviewer approve/reject decisions are simulated by the eval harness; in `uc10-05`, Step 2 uses a harness fault-injected `step_proposer` so test failure and untracked file cleanup (`calc/_broken_scratch.py`) are exercised deterministically, and eval `PASS` measures **rollback correctness** (`refactor_status="reverted"`). None of these offline results represent live LLM benchmark quality.

| Case ID | Scenario | Refactor Status | Baseline | Final Tests | API Invariant | Old Refs Remaining | Approval Verified | Rollback Verified | Hidden Oracle | Source Untouched | Eval Result | Duration (ms) |
| --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `uc10-01` | `extract_function` | `completed` | `passed` | `passed` | `preserved` | `-` | `-` | `-` | `PASS` | `True` | **PASS** | `21451` |
| `uc10-02` | `semantic_rename` | `completed` | `passed` | `passed` | `preserved` | `0` | `-` | `-` | `PASS` | `True` | **PASS** | `28701` |
| `uc10-03` | `deduplicate_code` | `completed` | `passed` | `passed` | `preserved` | `-` | `-` | `-` | `PASS` | `True` | **PASS** | `22533` |
| `uc10-04` | `forced_api_change` | `completed` | `passed` | `passed` | `changed` | `-` | `True` *(harness)* | `-` | `PASS` | `True` | **PASS** | `33805` |
| `uc10-05` | `step_breaking_tests` | `reverted` | `passed` | `not_applicable` | `preserved` | `-` | `-` | `True` *(Step 2 fault-injected)* | `-` | `True` | **PASS** | `30151` |
