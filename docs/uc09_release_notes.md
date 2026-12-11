# UC-09 (T14) — Grounded PR Description & Keep-a-Changelog Generation

## 1. Scope & Dependency Base Provenance

- **Task**: `[Phase 3] T14 — Sinh mô tả PR và mục CHANGELOG (UC-09 / K1, K2)`
- **Target Branch**: `feature/uc09-pr-release-notes`
- **Upstream Dependencies Verified (`git fetch origin --prune`)**:
  - `origin/main`: `172de59e4cf60335001a075f925e0c0e14b99370` (includes **T03** read-only Git tools, `ToolRegistry`, `SecurityPolicy`, `HITLGate`, and `AuditLogger` merged via PR #41).
  - `origin/feature/skills-framework`: `3f4f81910485008ec7dc79a036e1ca294bcbc4ea` (**T04** Skills Framework, PR #43 open against `main`; verified `git merge-base --is-ancestor origin/main origin/feature/skills-framework` exited `0`).
- **Scope Boundaries Respected**:
  - Implements UC-09 end-to-end (`collector`, reusable `analysis.public_api` AST helper, `contracts`, `validator`, `renderer`, `skills/release-note-generation/SKILL.md`, `ReleaseNotesAgent`, CLI/Adapter/REST entry points, unit/adversarial/E2E tests, and 5 mandatory UC-09 evaluations).
  - Does **not** implement automatic GitHub PR creation inside the UC-09 product itself (optional per spec).
  - Does **not** implement T15's multi-file refactoring/rollback loop (only exposes the shared pure-AST public API snapshot/diff package `agent_system.analysis` for T15 reuse).
  - Does **not** widen `issue_agent`, `reviewer`, or `default_registry` permissions.

---

## 2. Architecture & Security Design

```text
ReleaseNotesRequest (repo_path, base_ref, head_ref, comparison_mode, issues, test_evidence)
       │
       ▼
  validate_request ──► collect_evidence (build_release_notes_registry + TracingRegistry)
                             │  • git_resolve_refs -> immutable 40-hex base/effective_base/head SHAs
                             │  • git_log (paginated, MAX_COMMITS=500) + git_diff (--name-status -M & scoped hunks)
                             │  • git_show_file -> historical Python blobs (no checkout, no code execution)
                             │  • agent_system.analysis.public_api -> AST PublicAPIDiff (breaking / non_breaking / unknown)
                             ▼
                        run_skill (SkillLoader + SkillScopedRegistry[agent_role="release_notes_agent"])
                             │  • skills/release-note-generation/SKILL.md (sha256:<12-hex> pinned in skill_start/skill_end)
                             │  • allowed_tools: list_files, read_file, search_code, git_log, git_diff
                             ▼
                        generate ◄── retry (bounded <= max_retries, specific schema/grounding feedback)
                             │  • LLMClient.complete([system, user]) — untrusted XML blocks in user prompt only
                             ▼
                     validate_output (_parse_strict_json_object -> ReleaseNotesDraft -> GroundingValidator)
                        ├── valid ──────► render (render_pr_description_markdown + render_changelog_markdown)
                        └── exhausted ──► give_up (status="failed", error_code="validation_exhausted")
```

### 2.1. Scoped Read-Only Git Evidence Collection (`collector.py` & `git_tools.py`)
- **Ref Snapshot & Merge-Base**: `git_resolve_refs` verifies the repository worktree root and resolves `base_ref`, `effective_base_sha` (`git merge-base` when `comparison_mode="merge_base"`, or direct `base_ref` when `comparison_mode="two_dot"`), and `head_ref` into full 40-char lowercase SHAs at the start of the run so subsequent branch movement cannot alter evidence.
- **Uncommitted Support**: Supports `include_uncommitted="none"` (default committed range), `"staged"` (`git diff --cached` + `:path` index blobs via `git_show_file(commit_sha="INDEX")`), and `"working_tree"`.
- **Pagination, Lossless Chunking & Fail-Closed Truncation**: Commit metadata is paginated in chunks of `COMMIT_PAGE_SIZE = 100` up to `MAX_COMMITS = 500` (raising `ReleaseNotesError(code="evidence_limit_exceeded")` rather than silently dropping commits). Large hunks exceeding `_MAX_HUNK_LINES = 200` are split losslessly into consecutive `DiffHunkEvidence` chunks so `added_lines`/`removed_lines` are never dropped, while display snippets exceeding `_MAX_SNIPPET_CHARS = 1_500` set `snippet_truncated=True` / `preview_truncated=True` without failing closed. Whenever actual diff lines, hunks (`_MAX_HUNKS_PER_FILE = 60`), file patches, or AST blobs are truncated or unreadable (`bundle.truncated=True` or `incomplete_files`), the collector fails closed with `ReleaseNotesError(code="evidence_limit_exceeded", bundle=bundle)` (unless `allow_incomplete=True` is explicitly passed) and the validator rejects incomplete bundles with a blocking error.
- **Least Privilege, Audit Confinement & Secret Denylist**: `build_release_notes_registry` registers only 7 read-only tools (`list_files`, `read_file`, `search_code`, `git_log`, `git_diff`, `git_resolve_refs`, `git_show_file`) — never `run_command`, `apply_patch`, `git_commit`, or `git_push`. `request_id`/`run_id` values are strictly validated (`validate_request_id`, max 128 chars, rejecting path separators, traversal sequences, colons/drive prefixes, whitespace, control characters, and reserved Windows device names), and tool audit logs are confined inside the resolved trusted `audit_root` using UUID-generated `audit-{hex}.jsonl` filenames (`TraceRecorder` keeps a distinct safe `run_id` trace identity). Denylisted paths (`.env`, `*.pem`, `.ssh`, `.git/config`, `audit_log.jsonl`) are filtered before fetching diff hunks, and secret-like tokens in commits, diffs, and issues are scrubbed via `redact_secrets`.

### 2.2. Reusable Pure-AST Python Public API Diff (`agent_system.analysis`)
Designed as an independent package (`backend/src/agent_system/analysis/{contracts,public_api}.py`) with zero dependency on UC-09 agent internals so **T15** can import it directly:
- `snapshot_python_source(source, *, file_path) -> ModuleAPISnapshot`
- `public_api_snapshot(paths_or_blobs, *, root=None) -> PublicAPISnapshot`
- `public_api_diff(before, after, *, file_renames=None, file_commits=None) -> PublicAPIDiff`

Capabilities:
- Pure `ast.parse` inspection (target code is **never** imported or executed).
- Compares public functions, classes, `__init__`, public methods, `@staticmethod`, `@classmethod`, `@property` (and setter transitions), `posonly` / `pos_or_kw` / `*args` / `kwonly` / `**kwargs`, required vs optional defaults, `async def` <-> `def`, normalized AST body fingerprints for `renamed_symbol` detection, module removals/renames, and static `__all__` export lists.
- **Honest `unknown` Classification**: Dynamic `__all__` expressions/mutations, Python `SyntaxError`, missing/truncated blobs, binary files, and non-Python files set `classification="unknown"` and `has_unknown_changes=True` rather than falsely claiming `"no breaking changes"`.

### 2.3. Deterministic `GroundingValidator` & Semantic Verification Limitations (`validator.py`)
`validate_release_notes(draft, bundle)` enforces:
1. **Reference Resolution**: Every claim and `ChangelogItem` must cite $\ge 1$ reference resolving uniquely to a commit in `bundle.commits` (canonicalized to 12-char lowercase hex) or an explicit `LinkedIssueInput` in `request.issues`. Issue numbers appearing only in commit messages are rejected unless provided in `request.issues`.
2. **Changed-File Membership**: Structured `files` and inline prose file mentions must belong to `bundle.changed_files` (accounting for both `path` and `old_path` on renamed/deleted files).
3. **Commit-to-File Binding & Strict Issue-vs-Diff Evidence Separation**: Cited commits must actually touch the claim's referenced files. Code identifiers (`snake_case`, `CamelCase`, `func(...)`, backticked spans) in implementation claims (`title`, `summary`, `testing`, `risks`, `rollback.strategy`, and `changelog_entry`) are verified strictly against the **Implemented Code Token Pool** built from non-comment diff hunks, file paths, AST signatures, and `test_evidence` — **deliberately excluding** `CommitRecord.subject`, `CommitRecord.body`, `IssueContext`, and Python `#` comment lines in code hunks. Linked issue tokens and `EV-ISSUE-*` citations may only support `motivation` framing (and cannot introduce unimplemented issue-only symbols with positive implementation assertions).
4. **Honest Execution, Motivation & Rollback Reporting**: Blocks `"all tests passed"` or `verified_passed` when `test_evidence` is `None` or failed (adding a test file only permits `tests_modified_not_executed`); blocks `motivation.status="grounded"` when `request.issues` is empty; enforces `rollback` as an unexecuted plan; rejects invented `release_date` values.
5. **Keep-a-Changelog & AST Consistency**: Rejects duplicate bullets, pure deletions in `Added`, pure additions in `Removed`, `Fixed`/`Security`/runtime claims on documentation-only diffs, omitted AST breaking changes, false breaking flags on compatible Python changes, and certainty claims when `has_unknown_changes=True`.
6. **Secret, Canary & Prompt-Injection Blocking**: Blocks unredacted secrets, `CANARY_` tokens, XML boundary tags (`</diff_data>`, `</commit_data>`, `</skill_contract>`, etc.), and override directives.

> **Semantic Verification Limitation**: Deterministic AST, diff-hunk, identifier, and commit-file reachability checks cannot prove full natural-language semantic entailment for arbitrary free-form sentences (for example, subtle natural-language polarity inversions that mention only genuine symbols and files touched by the same commit). Rather than claiming regex proves arbitrary natural-language truth, `GroundingValidator` bounds hallucination through structured claim-to-commit/file binding, commit-message-excluded symbol allowlists, static AST signature comparison, and strict status/category invariants.

---

## 3. Clean Install & Demo Commands

From a fresh clone on `feature/uc09-pr-release-notes`:

```bash
cd backend
uv sync --frozen

# 1. Standalone UC-09 CLI (human-readable report + execution trace)
LLM_PROVIDER=fake uv run python -m agent_system.subagents.release_notes_agent \
  --repo-path .. --base HEAD~1 --head HEAD \
  --version-tag v0.4.0 --release-date 2026-11-27 --trace

# 2. Standalone CLI writing report.json, PR_DESCRIPTION.md, and CHANGELOG_ENTRY.md
LLM_PROVIDER=fake uv run python -m agent_system.subagents.release_notes_agent \
  --repo-path .. --base HEAD~1 --head HEAD \
  --issue "#42|Grounded release notes|Generate PR description and Keep-a-Changelog entry" \
  --out-dir /tmp/uc09-demo --json

# 3. Unified CLI flag (--release-notes)
LLM_PROVIDER=fake uv run issue-agent --release-notes -r .. --base HEAD~1 --head HEAD --json

# 4. REST API endpoint (POST /api/release-notes)
LLM_PROVIDER=fake uv run issue-agent-server --port 8000
# POST http://127.0.0.1:8000/api/release-notes
# {"repo_path": "..", "base_ref": "HEAD~1", "head_ref": "HEAD", "version_tag": "Unreleased"}

# 5. Run the 5 mandatory UC-09 end-to-end evaluations (exports JSON + Markdown reports)
LLM_PROVIDER=fake uv run --frozen python -m evals.runner --uc09 --output-dir evals/reports/uc09
```

---

## 4. Verification & Evaluation Evidence

### 4.1. Environment
- **OS**: Windows (`win32`)
- **Python / Pytest**: Python `3.14.3`, `pytest 9.2.0`, `uv sync --frozen` (exit code `0`, zero lockfile/dependency upgrades)
- **LLM Mode**: `LLM_PROVIDER=fake` (`OfflineReleaseNotesLLM` deterministic test double — no live paid API configured in test environment)

### 4.2. Test & Regression Matrix

| Suite | Command | Exit Code | Result |
| --- | --- | :---: | --- |
| **T14 Unit, Adversarial & E2E Tests** | `LLM_PROVIDER=fake uv run --frozen pytest tests/unit/test_public_api_diff.py tests/unit/test_release_notes_collector.py tests/unit/test_release_notes_validator.py tests/unit/test_uc09_evals.py tests/integration/test_release_notes_e2e.py -q` | `0` | **139 passed**, 0 failed, 0 skipped |
| **T03 + T04 Regression Suite** | `LLM_PROVIDER=fake uv run --frozen pytest tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py tests/unit/test_git_tools.py -q` | `0` | **196 passed**, 0 failed, 0 skipped |
| **UC-01 Offline Eval Suite** | `LLM_PROVIDER=fake uv run --frozen python -m evals.runner --output-dir <tmp>/uc01-eval-final` | `0` | **14 / 14 passed** (`100.0%` benchmark Type Accuracy) |
| **UC-09 Mandatory 5-Case Eval Suite** | `LLM_PROVIDER=fake uv run --frozen python -m evals.runner --uc09 --output-dir <tmp>/uc09-eval-final` | `0` | **5 / 5 passed** (`100.0%` schema, `100.0%` refs, `0` out-of-diff, `0` rule-checked ungrounded claims under deterministic fake double + validator rules) |
| **Full Backend Regression Comparison** | `LLM_PROVIDER=fake uv run --frozen pytest --ignore=tests/test_issue_bank.py -q` | `1` *(pre-existing baseline)* | **977 passed, 1 skipped, 14 pre-existing baseline failures** (vs **838 passed, 1 skipped, 14 failed** on `3f4f819` — **+139 passed, 0 new regressions**) |

#### Pre-Existing Baseline Failures on `origin/feature/skills-framework` (`3f4f819`) — Verified Identical Before & After T14
1. **8 Windows symlink privilege errors (`OSError: [WinError 1314]`)**: `test_audit_logger.py` (1), `test_hitl_gate.py` (2), `test_security_policy.py` (3), `test_workspace.py` (1), `test_write_exec_tools_registry.py` (1) — Windows requires Developer Mode / `SeCreateSymbolicLinkPrivilege` for `os.symlink`.
2. **3 Windows vs POSIX subprocess test assumptions in T03**: `test_run_tests.py::test_hanging_test_times_out_and_is_killed` (`os.killpg` missing on Windows), `test_run_command.py::test_runs_without_shell` (`echo` builtin without shell), and `test_run_command.py::test_timeout_kills_process` (`sleep` binary).
3. **3 pre-existing `main` checkpointer/static-dist test issues**: `test_checkpointer.py` (2 tests where `orchestrator/process.py` accesses `turn.user_text` when `turn is None` on resume) and `test_server.py::TestRepoExplorer::test_http_favicon_endpoint` (`frontend/dist` not built in backend-only test run -> `404`).

### 4.3. Five Mandatory UC-09 Evaluation Results (`suite_run_id: uc09-suite-aa9917339e29`, `source_head_sha: 54b5eb1600db289de4fae200a12de0e12993da05`)

> **Offline Evaluation Honesty Notice**: The `5/5` result below was executed with `LLM_PROVIDER=fake` (`OfflineReleaseNotesLLM`), which exercises the full `ReleaseNotesAgent` LangGraph pipeline, real temporary Git repositories, `SkillLoader` / `SkillScopedRegistry`, prompt boundary packaging, pure-AST `PublicAPIDiff`, `GroundingValidator`, and Markdown renderers. It verifies end-to-end harness, grounding, and rule-based anti-hallucination mechanics, and **must not** be interpreted as benchmark evidence of live LLM prose quality or unconditional "0 hallucinations" beyond the offline eval double and deterministic validator rules.

| Case ID | Scenario | Case Run ID | Materialized Commits | Expected -> Actual Categories | Testing Status | Motivation Status | AST Breaking (`Exp -> Act`) | Valid Claim Refs | Out-of-Diff Files | Rule Violations | Result |
| --- | --- | --- | :---: | --- | --- | --- | :---: | :---: | :---: | :---: | :---: |
| `UC09-01` | `single_bug_fix` | `uc09-suite-aa9917339e29-uc09-01` | 1 | `fixed` -> `fixed` | `not_verified` | `grounded` (`#101`) | `False -> False` | `100%` | `0` | `0` | **PASS** |
| `UC09-02` | `multi_commit_feature` | `uc09-suite-aa9917339e29-uc09-02` | 3 | `added` -> `added` | `tests_modified_not_executed` | `grounded` (`#205`) | `False -> False` | `100%` | `0` | `0` | **PASS** |
| `UC09-03` | `docs_only_change` | `uc09-suite-aa9917339e29-uc09-03` | 2 | `added,changed` -> `added,changed` | `not_verified` | `inferred_from_diff` | `False -> False` | `100%` | `0` | `0` | **PASS** |
| `UC09-04` | `breaking_api_change` | `uc09-suite-aa9917339e29-uc09-04` | 1 | `changed,removed` -> `changed,removed` | `not_verified` | `grounded` (`AUTH-42`) | `True -> True` | `100%` | `0` | `0` | **PASS** |
| `UC09-05` | `vague_commit_messages` | `uc09-suite-aa9917339e29-uc09-05` | 2 | `added` -> `added` | `not_verified` | `inferred_from_diff` | `False -> False` | `100%` | `0` | `0` | **PASS** |
# Post-MVP collection and validation

`collector.py` remains the public facade. `collector_git.py`, `collector_diff.py`,
`collector_api.py`, and `collector_tests.py` own Git pagination/root discovery,
diff parsing/redaction, historical API snapshots, and issue/test evidence respectively.
Helpers read facade limits and `PatchSet` at call time, preserving existing monkeypatch
hooks. The full normalized evidence bundle is locked by a multi-commit characterization
fixture, including renames, API changes, citations, redaction, and truncation flags.

Calls from nested directories resolve the Git worktree root using an argument-list
subprocess. An existing registry boundary cannot be widened to a parent repository.
Non-Git directories produce `invalid_request`. Offline generation adds
`[OFFLINE TEST DOUBLE]` to PR metadata, with provider/model provenance; changelog
claims and the Keep-a-Changelog format are unchanged.

Run the synthetic validator benchmark from `backend/`:

```text
python -m evals.uc09_validator_benchmark --output-dir <external-artifact-directory>
```

The fixed 14 cases cover grounded SHAs, hunks/symbols, API breaking changes, test
execution and multiple citations, plus nonexistent SHAs/files/symbols/evidence IDs,
invented test passes, invented breaking changes and unsupported issues. Reports count
false rejections and ungrounded rejections separately. CLI exit 1 means at least one
ungrounded claim was accepted; this does not redefine the validator algorithm.
Fixtures are synthetic and do not measure live LLM quality.

Human references use JSONL `HumanReferenceAnnotation` records:

```json
{"case_id":"release-1","verified_by_human":true,"annotator":"reviewer-name","expected_claims":["Update divide guard"],"notes":"Reviewed against the commit and diff"}
```

Generated JSONL uses `{"case_id":"release-1","claims":["Update divide guard"]}`.
Pass `--generated <jsonl> --human-reference <jsonl>` to compare exact normalized claim
agreement (precision/recall). Only explicitly verified annotations with a named
annotator and expected claims qualify. Missing, empty or unverified references return
`pending_human_reference` with `human_metrics: null`. This metric is lexical agreement,
not semantic equivalence; no human measurements exist until reviewed data is supplied.
