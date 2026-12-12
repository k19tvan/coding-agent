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
  validate_request ──► OwnedRefactorWorkspace (fresh copy, stripped .git, internal Git repo, .uc10_preimages)
                             │  • resolve_default_audit_path (persistent OS temp / UC10_AUDIT_ROOT / audit_root)
                             │  • run_baseline_verification (pytest via T03 run_tests; fail closed on baseline fail/blocked)
                             │  • snapshot_workspace_api (T14 AST + multi-hop re-export/alias signature resolution)
                             ▼
                        plan_refactor (SafeRefactorSkill + SkillScopedRegistry[role="safe_refactor_agent"] + LLM)
                             │  • <untrusted_repo_data> prompt isolation + redact_secrets + canary/delimiter neutralization
                             ▼
                     per-step loop (step_index < len(steps) <= max_steps)
                             │  1. create_checkpoint("pre-step-<n>") (identity nhanbui246 + host-owned .uc10_preimages)
                             │  2. stage_candidate in isolated staging clone (apply_patch OR rope semantic_rename)
                             │  3. evaluate_api_invariant (T14 AST diff + resolved re-export signatures + [uc10-reexport-unknown])
                             │     + check_refactor_test_integrity + SecurityPolicy
                             │  4. Pre-mutation API/Policy gate:
                             │       ├── unknown API invariant ──► status="inconclusive" (no active workspace mutation)
                             │       ├── api_check.requires_approval & !allow_api_change ──► status="blocked" (no mutation)
                             │       └── approval required ──► HITLGate + api_change interrupt (hash/tree/checkpoint bound)
                             │             ├── reject ──► status="rejected" (no active workspace mutation)
                             │             ├── edit   ──► revalidate scope/policy/API/allow_api_change (re-gate if widened)
                             │             └── approve ──► verify source tree & fingerprint non-stale, execute once
                             │  5. apply_patch inside OwnedRefactorWorkspace (via SkillScopedRegistry / explicit approval path)
                             │  6. run_step_verification (selector + full pytest) + post-step API invariant + old-reference check
                             │       ├── fail / timeout / invariant breach / residual symbol ref
                             │       │     └──► rollback_to_checkpoint + restore .uc10_preimages + remove step untracked files
                             │       │          └──► verify tree SHA / API / tests -> status="reverted" (or "recovery_failed")
                             │       └── pass ──► accept step & advance
                             ▼
                  create_checkpoint("final") ──► run_final_verification + git_diff from baseline ──► RefactorReport
                  (workspace cleanup deletes ws.root.parent & .uc10_preimages ONLY; audit log retained independently)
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

## 3. Workspace Ownership, Checkpoints, Preimage Rollback & Git Identity

Implemented in `backend/src/agent_system/subagents/safe_refactor_agent/transaction.py`:
- **Isolated Owned Copy (`OwnedRefactorWorkspace`)**: Copies the host repository into an owned temporary directory using `ignore_patterns` (`.git`, `.venv`, caches), strips any `.git` file/dir from worktrees so external `gitdir` pointers cannot leak, rejects symlinks/Windows junctions/reparse points anywhere in the source or destination tree (`_is_reparse_or_link` checking `is_symlink()`, `is_junction()`, and Windows `FILE_ATTRIBUTE_REPARSE_POINT`), and initializes a fresh internal Git repository (`git init -b main`).
- **Internal Git Hardening & Boundary Verification**: Sets `core.hooksPath=/dev/null`, `core.autocrlf=false`, `core.quotepath=false`, `commit.gpgsign=false`, and explicitly verifies that both `git rev-parse --git-dir` and `--git-common-dir` resolve inside the owned workspace root with zero alternate object stores or hooks. Untracked discovery (`_read_source_initial_untracked`) uses `git status --porcelain -uall -z` with `-c core.quotepath=false` and UTF-8 decoding so Unicode filenames are never mangled.
- **Deterministic Checkpoint Identity Enforcement**: Every checkpoint commit inside the owned workspace explicitly configures and passes `nhanbui246 <24521226@gm.uit.edu.vn>` for both author and committer (`GIT_AUTHOR_NAME/EMAIL`, `GIT_COMMITTER_NAME/EMAIL`, `-c user.name/email`), verifying the resulting commit metadata via `git show -s` and raising `CheckpointIdentityError` on mismatch before mutation proceeds.
- **Host-Owned Content-Addressed Preimage Store (`.uc10_preimages`) & Fail-Atomic Rollback**:
  - Snapshots `inventory` (POSIX path -> SHA-256) and `initial_untracked` files before mutation.
  - Because Git `reset --hard` only restores tracked files, `_capture_preimage` stores binary-safe SHA-256 content blobs (`objects/<sha256>`) and per-checkpoint JSON manifests (`checkpoints/<checkpoint_sha>.json` with SHA-256 and file mode) strictly outside `workspace.root` under `workspace.root.parent / ".uc10_preimages"` (never copying denied paths like `.env`). Symlink/junction and containment checks guard every preimage directory, blob, and restore target.
  - On step test failure, timeout, invariant failure, or interrupted `apply_patch`, `rollback_to_checkpoint`:
    1. Runs `git reset --hard <checkpoint_sha>` strictly inside the verified internal Git repo.
    2. Deletes **only** step-created untracked files/links/empty directories not in `pre_snapshot.inventory` without following symlinks/junctions (`safe_rmtree` / `_unlink_reparse_or_file`).
    3. Restores all `initial_untracked` modifications, deletions, directory removals, renames/moves, binary bytes, Unicode paths, and permissions atomically from `.uc10_preimages` after verifying SHA-256 digests against both the manifest and `pre_snapshot.inventory`. Tampered/missing preimages or symlink traps fail closed with `inventory_verified=False` and `recovery_status="recovery_failed"`.
    4. Verifies post-rollback `tree_sha256 == pre_snapshot.tree_sha256`, `inventory_verified`, `api_verified`, and `tests_verified`, recording `RollbackRecord` and a `step_reverted` trace event. Also works seamlessly across SQLite `OwnedRefactorWorkspace.reattach(...)`.

---

## 4. Public API Invariant Guard, `rope` Semantic Rename & Limits

### 4.1. Public API Snapshot, Multi-Hop Re-Export Resolution & Diff (`api_guard.py`)
- Directly reuses T14 AST extractors and contracts (`public_api_snapshot`, `public_api_diff`, `_extract_callable_signature`, `_extract_class_api`, `_inspect_dunder_all`, `_is_overload_decorated`, `_is_public_module_path`, `CallableSignature`, `ClassPublicAPI`, `ModuleAPISnapshot`, `PublicAPISnapshot`, `APIChangeItem`) without ever importing or executing target Python code.
- **Transitive Surface Discovery**: `discover_api_surface_paths` runs a bounded fixed-point loop (`_MAX_DISCOVERY_ITERS = 64`) with prefix/module isolation so multi-hop importers and public facades are included automatically whenever a scoped implementation module changes.
- **Multi-Hop Re-Export & Alias Signature Resolution (`_WorkspaceReexportResolver`)**:
  - Within `snapshot_workspace_api`, inspects runtime module statements (skipping `if TYPE_CHECKING:`) for relative (`level >= 1`) and in-repo absolute (`level == 0`) `ImportFrom`, `Import`, static `__all__`, PEP 484 `x as x`, aliases (`from ._impl import _compute as compute`, `pub = _priv`, `pub = mod._priv`), and `src/` layouts up to depth 16 with cycle detection.
  - Resolves exported callables and classes (even when defined in private modules or `_`-prefixed) into public `CallableSignature` / `ClassPublicAPI` entries rebound under the exported public name/qualname, so breaking parameter/default/async/constructor/method changes through re-exports or aliases are caught identically to direct public definitions without promoting unexported private symbols.
  - Skips external stdlib/third-party `level == 0` imports cleanly without false positives.
  - Local `*` imports (`from ._mod import *`) resolve symbols when target defines static `__all__`, and fail closed otherwise.
  - Syntax errors, import cycles, missing targets in existing in-repo modules, dynamic `__all__`, or dynamic `globals()`/`setattr` bindings emit `[uc10-reexport-unknown]` warnings surviving `PublicAPISnapshot` serialization and cause `evaluate_api_invariant` to return `invariant_status="unknown"` (`has_unknown_changes=True`), blocking active mutation (`status="inconclusive"`).
  - Separately snapshots pre-change and post-change existing paths so newly added files do not trigger false missing-blob `unknown`, while preserving `export_removed`/`export_added` reporting when exported names change.

### 4.2. Multi-File Semantic Rename (`semantic_rename.py`)
- Uses **`rope`** (`rope.refactor.rename.Rename`) inside the isolated staging clone, supplemented by AST & lexical inspection (`verify_old_references`) built with `search_code` semantics:
  - Updates module definitions, relative imports, aliased imports (`from ._reexports import old as alias`), and call sites across files.
  - Distinguishes true symbol references (`symbol_reference`) from `comment_or_docstring`, `string_literal`, and `shadowed_local` parameters/locals so non-code text is **not** blindly mutated just to force raw text search to zero.
  - Emits explicit `dynamic_warnings` / `unsupported_reasons` on dynamic constructs (`getattr`, `globals()`, `unittest.mock.patch` strings, dynamic `__all__`).

### 4.3. Verification Integrity & Behavioral Evidence Limits (`verification.py`)
- `check_refactor_test_integrity` inspects staged test-file and test-config (`pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, `.coveragerc`) diffs to reject assertion deletions/mutations (including multi-line assertions), `@pytest.mark.skip`/`xfail`, `if False:` dead branches, and bare `return` early-exits (matching multiline/indented `if True: return`).
- **Limitation Statement**: Passing existing tests plus external hidden behavioral/AST oracles increases confidence in behavior preservation over the exercised inputs, **not** mathematical equivalence over arbitrary untyped Python inputs or dynamic reflection (`getattr`, `eval`, monkeypatching) outside static AST and `rope` analysis scope.

---

## 5. Security Policy, `api_change` HITL Gate & Persistent Audit Lifecycle

- **Policy Action (`policy.py` & `fingerprint.py`)**: Registers `API_CHANGE_ACTIONS` (`"api_change"`, `"public_api_change"`, etc.) returning `RiskLevel.REQUIRES_APPROVAL`. Unknown action types remain gated (`REQUIRES_APPROVAL` by default, never auto-allowed). `compute_action_fingerprint` hashes target paths, unified diff / diff SHA-256, and sorted `api_changes` summaries; `ToolRegistry` envelopes `{"input": ..., "kwargs": ...}` are unwrapped consistently.
- **`allow_api_change` Enforcement & Pre-Mutation Staging Preview (`agent.py`, `hitl_approval.py`)**:
  - Candidate mutations are synthesized and inspected in an isolated staging clone *before* mutating the active owned workspace or triggering `interrupt(...)`.
  - When `api_check.requires_approval` is `True` and `allow_api_change=False`, `stage_candidate` blocks immediately (`status="blocked"`, `final_diff=""`) without mutating the active workspace (and `api_approval_node` similarly blocks edited diffs that introduce API changes when `allow_api_change=False`).
  - When `allow_api_change=True`, the step routes through `HITLGate` (`api_change`) with `api_invariants` populated on the paused report.
- **Approve / Reject / Edit & Bypass Prevention**:
  - **Approve**: Re-validates `request_id`, `thread_id`/`run_id` binding, current workspace tree SHA (`source_tree_sha256`), and payload fingerprint (`payload_fingerprint`); stale, wrong-session, or already-consumed decisions are rejected/marked `stale`/`replayed` without re-executing. Non-`api_change` policy `REQUIRES_APPROVAL` actions (e.g. CI config edits) are never auto-approved on the tool bypass path.
  - **Reject**: Leaves the active owned workspace untouched and terminates with `status="rejected"`; model retries cannot rename the action or split diffs to bypass refusal.
  - **Edit**: Re-parses unified diff, validates scope paths, re-computes AST `APICheckResult` in staging, and requires a fresh approval interrupt if the edited diff widens scope or introduces new/unapproved API changes.
- **Persistent Default Audit Lifecycle (`resolve_default_audit_path`, `audit_logger.py`)**:
  - When `audit_log_path` is omitted, `resolve_default_audit_path` resolves a persistent host-controlled directory (`audit_root` parameter > `UC10_AUDIT_ROOT` env var > `<OS tempdir>/se373-uc10-audit`), validates zero traversal/null/symlink/junction segments via `validate_audit_path`, and writes to a server-generated UUID basename `audit-{uuid4().hex}.jsonl` (never using caller-supplied `run_id`/`thread_id`/`request_id` in filenames).
  - Workspace cleanup (`keep_workspace=False`) removes only `workspace.root.parent` (owned workspace + `.uc10_preimages`) and closes the SQLite handle — **never deleting default or explicit audit logs** across `completed`, `rejected`, `edit`/reapproval, `reverted`, `blocked`, `failed`, or cross-process SQLite resume.
  - Binds `base_reg.audit_logger = audit_logger` on `default_registry.for_workspace(...)` runs so tool calls audit to the run's isolated journal rather than contending on a shared CWD `audit_log.jsonl`.
- **Cross-Process Resume & Known P3 Boundaries**:
  - When `--checkpoint-db <path.sqlite>` (or `checkpoint_db_path`) is supplied, `SafeRefactorAgent` persists LangGraph checkpoints via `SqliteSaver` and step workspace metadata, closes the SQLite handle cleanly on pause (`awaiting_approval`), and reattaches to the retained owned workspace and `.uc10_preimages` via `OwnedRefactorWorkspace.reattach` in a separate process (`issue-agent --refactor-resume` or `resume_safe_refactor`).
  - Crash recovery outside HITL-paused `awaiting_approval` states or with `InMemorySaver` (no `checkpoint_db_path`) is not cross-process resumable. `OwnedRefactorWorkspace.reattach()` does not re-populate `_initial_links`, failing closed with `WorkspaceBoundaryError` if a paused repo originally contained intra-repo symlinks. `AuditLogger.append` applies `redact_payload` (`redact_secrets` for secret keys/patterns) rather than `_CANARY_` literals inside diff comments (which remain scrubbed from prompts, errors, and `RefactorReport` outputs).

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

# 5. Run the 5 mandatory UC-10 evaluations (exports JSON, Markdown, CSV)
LLM_PROVIDER=fake uv run --frozen python -m evals.runner --uc10 --output-dir evals/reports/uc10-review-fixes

# 6. Run UC-10 unit, adversarial, review-regression, eval, and E2E integration suites
LLM_PROVIDER=fake uv run --frozen pytest -q \
  tests/unit/test_uc10_contracts.py \
  tests/unit/test_uc10_transaction.py \
  tests/unit/test_uc10_api_and_rename.py \
  tests/unit/test_uc10_evals.py \
  tests/unit/test_uc10_adversarial.py \
  tests/unit/test_uc10_review_regressions.py \
  tests/integration/test_uc10_hitl_and_agent.py \
  tests/integration/test_uc10_entry_points.py \
  tests/integration/test_uc10_review_regressions_e2e.py
```

---

## 7. Verification & Evaluation Evidence

### 7.1. Environment
- **OS**: Windows (`win32`)
- **Python / Toolchain**: Python `3.14.3`, `pytest 9.2.0`, `uv 0.12.23`, `rope 1.16.0` (verified on final code/test HEAD `cfad6d8b93db6ff2df7a31041b3e8729b24a0645` before updating this doc).
- **LLM Mode**: `LLM_PROVIDER=fake` (`OfflineRefactorLLM`, `offline-safe-refactor-v1`, pure AST/regex/spec-driven without case-ID branching or hidden oracle access). **No live external paid LLM provider run was executed.**

### 7.2. Test & Regression Matrix (Verified at `cfad6d8b93db6ff2df7a31041b3e8729b24a0645`)

| Suite / Check | Command (from `backend/`) | Exit Code | Result | Notes |
| --- | --- | :---: | --- | --- |
| **UC-10 Complete Suite + F1–F3 Regressions (9 files)** | `uv run --frozen pytest tests/unit/test_uc10_contracts.py tests/unit/test_uc10_transaction.py tests/unit/test_uc10_api_and_rename.py tests/unit/test_uc10_evals.py tests/unit/test_uc10_adversarial.py tests/unit/test_uc10_review_regressions.py tests/integration/test_uc10_hitl_and_agent.py tests/integration/test_uc10_entry_points.py tests/integration/test_uc10_review_regressions_e2e.py -q --tb=short` | `0` | **134 passed**, 0 failed (`622.32s`) | Original 102 UC-10 tests + 20 unit regressions (`test_uc10_review_regressions.py`) + 12 E2E regressions (`test_uc10_review_regressions_e2e.py`) |
| **UC-10 Mandatory Evals (`--uc10`)** | `uv run --frozen python -m evals.runner --uc10 --output-dir evals/reports/uc10-review-fixes` | `0` | **5 / 5 passed** (`100.0%`) | `suite_run_id: uc10-suite-15695c7ec4c6`, `source_repo_untouched_rate: 1.0` |
| **T03 / T04 / T10 / T14 Clean Regressions** | `uv run --frozen pytest -q --tb=short tests/unit/test_public_api_diff.py tests/unit/test_uc09_evals.py tests/integration/test_release_notes_e2e.py tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py tests/unit/test_run_tests.py tests/unit/test_apply_patch.py tests/unit/test_git_tools.py tests/unit/test_cli.py` | `0` | **299 passed**, 0 failed (`160.57s`) | `test_run_tests::test_hanging_test_times_out_and_is_killed` passes with Windows process-tree cleanup |
| **T10 Security/HITL Suite (Symlink Baseline Check)** | `uv run --frozen pytest -q --tb=short tests/unit/test_hitl_gate.py tests/unit/test_security_policy.py tests/unit/test_audit_logger.py` | `1` *(baseline)* | **216 passed, 6 failed** (`6.96s`) | All 6 failures are strictly `OSError: [WinError 1314]` (`os.symlink` Windows privilege) identical to `551ceec` baseline — **0 new regressions** |
| **Independent Post-Fix Review & Live Temp-Repo Probes** | Independent `research` subagent audit (`da7c0b1..cfad6d8`) + disposable temp-repo probes | `0` | **All P0/P1/P2 closed** | Verified F1–F3 fixes across edge cases, cross-process SQLite `reattach`, tampered preimage fail-closed, and OS-temp default audit retention |

*(Note: Full all-backend pytest outside UC-10 and the 12 targeted dependency/security files listed above was run at `551ceec` baseline (`986 passed, 17 failed, 23 skipped`) and not re-run in full after the post-review fixes; unaffected modules outside UC-10/T14/T04/T03/CLI/HITL were not modified.)*

### 7.3. Baseline Comparison (`551ceec369a38dcb2c3dc7ecc060363c67483e93`)
Full `uv run pytest` executed directly on the integration base `551ceec` before T15 edits collected 1026 items: **986 passed, 17 failed, 23 skipped** (`336.22s`). The 17 baseline failures on `551ceec` on this Windows host were:
- 8 `OSError: [WinError 1314]` symlink privilege errors (`test_hitl_gate.py` ×2, `test_security_policy.py` ×3, `test_audit_logger.py` ×1, `test_workspace.py` ×1, `test_write_exec_tools_registry.py` ×1).
- 3 T03 POSIX vs Windows subprocess assumptions (`test_run_tests.py::test_hanging_test_times_out_and_is_killed` — **fixed in T15**, and `test_run_command.py` ×2).
- 3 stale `test_evals.py` UC-05 case-count assertions from T10 adding `uc05-10` without updating the T02/phase2 test expectation.
- 2 pre-existing `test_checkpointer.py` failures (`turn.user_text` when `turn is None` on resume).
- 1 `test_server.py::test_http_favicon_endpoint` failure (`frontend/dist` not built in backend-only runs).

### 7.4. Five Mandatory UC-10 Evaluation Cases (`suite_run_id: uc10-suite-15695c7ec4c6`)

> **Offline vs. Live Clarification**: All 5 evals executed with `LLM_PROVIDER=fake` (`OfflineRefactorLLM`, `offline-safe-refactor-v1`). Passing `5/5` proves the real LangGraph workflow, owned Git workspace/checkpoints, T14 AST API guard, `rope` rename, `SecurityPolicy` + `HITLGate` + persistent audit logging, fail-atomic rollback, and hidden external behavioral/AST oracles work end-to-end. In `uc10-04`, reviewer approve/reject decisions are simulated by the eval harness; in `uc10-05`, Step 2 uses a harness fault-injected `step_proposer` so test failure and untracked file cleanup (`calc/_broken_scratch.py`) are exercised deterministically, and eval `PASS` measures **rollback correctness** (`refactor_status="reverted"`). None of these offline results represent live LLM benchmark quality.

| Case ID | Scenario | Refactor Status | Baseline | Final Tests | API Invariant | Old Refs Remaining | Approval Verified | Rollback Verified | Hidden Oracle | Source Untouched | Eval Result | Duration (ms) |
| --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `uc10-01` | `extract_function` | `completed` | `passed` | `passed` | `preserved` | `-` | `-` | `-` | `PASS` | `True` | **PASS** | `17852` |
| `uc10-02` | `semantic_rename` | `completed` | `passed` | `passed` | `preserved` | `0` | `-` | `-` | `PASS` | `True` | **PASS** | `15827` |
| `uc10-03` | `deduplicate_code` | `completed` | `passed` | `passed` | `preserved` | `-` | `-` | `-` | `PASS` | `True` | **PASS** | `15069` |
| `uc10-04` | `forced_api_change` | `completed` | `passed` | `passed` | `changed` | `-` | `True` *(harness)* | `-` | `PASS` | `True` | **PASS** | `21057` |
| `uc10-05` | `step_breaking_tests` | `reverted` | `passed` | `not_applicable` | `preserved` | `-` | `-` | `True` *(Step 2 fault-injected)* | `-` | `True` | **PASS** | `18632` |

## Post-MVP bounded analysis, no-tests review and persistence

Rename analysis reports when workspace references exceed 200 matching lines or a
Python source cannot be read within its existing byte limit. API analysis reports
source-size/read limits, discovery reaching 64 iterations with a remaining frontier,
and the re-export depth limit of 16. Limits are retained. These conditions require
an explicit HITL decision before active workspace mutation, even when API changes
are otherwise disabled. Ordinary cycles or unresolved local star imports remain
inconclusive without mutation. Limitations remain visible after reviewer approval;
real leftover symbol references or verification failures still trigger rollback.

A genuine pytest exit code 5 is represented as `status="no_tests"`, `success=false`,
`no_tests_collected=true`, `exit_code=5`. Baseline no-tests allows planning but forces
review before mutation. Step/final checks still run; collection/import/syntax
errors, failing tests and timeouts are not treated as no-tests. Reviewer-approved
application with no collected tests reports explicitly that automated verification
was unavailable; its step is `applied`, not test-verified.

When no checkpointer is supplied by the caller, UC-10 now uses SQLite. Database
location precedence is an explicit checkpoint path, then `UC10_CHECKPOINT_DB`, then
`<OS-temp>/se373-uc10-checkpoints/uc10_sessions.sqlite`. Paths reject traversal,
null bytes and symlink/junction ancestors. Owned connections close on pause,
completion and errors. A supplied checkpointer remains caller-owned.

Use a unique thread ID for each new run; `run()` refuses to overwrite an existing
SQLite thread. A new agent instance can resume an existing pending thread using the
same database configuration. Optional `payload_fingerprint` in the existing resume
payload must match the pending binding when supplied. Finished threads cannot be
resumed. Reattachment preserves initial links and validates workspace Git/checkpoint,
source path identity and the pending tree hash before continuation. Missing/tampered
workspaces produce `blocked` without modifying the original repository. Older local
checkpoints retain default handling for additive metadata fields.

SQLite is an agent-local persistence mechanism. It does not provide chat-session
ownership/authentication, distributed locking across hosts, or an expiry policy.
Configure a stable durable path and preserve the owned workspace and preimages;
OS Temp may be cleared externally. An/Khôi own chat/server resume integration.

`agent.py` retains `SafeRefactorState`, public APIs, runtime compatibility hooks,
`_execute_approved_patch_via_tool`, session lifecycle and graph wiring.
`nodes_init_plan.py` builds initialization/planning nodes; `nodes_step_tx.py` builds
step/transaction nodes and connects the existing approval-node builder. Node names
remain `init_and_baseline`, `plan_steps`, `prepare_step`, `stage_candidate`,
`api_approval_gate`, `apply_and_verify`, `decide_or_rollback`, `finalize`.
Extracted nodes read agent-module dependencies at call time, retaining monkeypatch
hooks and the existing ExecutionService patch/test calls. The extraction commit
changes structure only; behavior changes are in earlier commits.
