# Coding Agent

> **SE373 Agentic AI Engineering** · Course Project 01 · **Group 20**  
> Reference Specification: [`documentations/2026-10-06_de_tai_01_coding_agent.md`](documentations/2026-10-06_de_tai_01_coding_agent.md)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-blue)](https://langchain-ai.github.io/langgraph/)
[![Tests](https://img.shields.io/badge/Skills%20Tests-163%20passed-brightgreen)](backend/tests/)
[![Phase 3](https://img.shields.io/badge/Phase%203-evaluation%20results-blue)](docs/evidence/phase3/README.md)
[![Frontend](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite-61DAFB?logo=react&logoColor=black)](frontend/)

**[Open the live demo](https://se373-nhom20.vercel.app/)** — Sign up for a new account or sign in to resume your workspace.

[![Coding Agent workspace showing a question about sqlparse, live agent activity, and the Python source in Code Explorer](docs/images/web-demo/workspace.png)](https://se373-nhom20.vercel.app/)

<details>
<summary>View screenshots of sign-in, source citations, the step tree, and patch review</summary>

| Sign in or create an account | Follow a citation to the source |
| --- | --- |
| [![Sign-in form with an option to create an account](docs/images/web-demo/sign-in.png)](docs/images/web-demo/sign-in.png) | [![Answer explaining how parse calls parsestream, with file and line references](docs/images/web-demo/answer.png)](docs/images/web-demo/answer.png) |
| **Inspect the agent's steps** | **Review a proposed patch** |
| [![Step Tree in dark mode showing indexing, retrieval, and answer generation](docs/images/web-demo/step-tree.png)](docs/images/web-demo/step-tree.png) | [![Unified diff showing a proposed check for invalid discount percentages in calculator.py](docs/images/web-demo/patch.png)](docs/images/web-demo/patch.png) |

</details>

An autonomous **Coding Agent** system designed to work directly on Python software repositories. The agent ingests software issues, explores the codebase, reasons over technical context, validates outputs against rigorous safety and schema constraints, and routes issues to actionable execution paths.

Built from scratch using **Python** and **LangGraph**, adhering strictly to the core principle:

$$\text{Agent} = \text{Model} + \text{Harness}$$

---

## Architecture & How It Works

The system decouples orchestration, specialized subagents, tools, and user-facing interfaces:

```text
User Request (CLI / Web Console)
       │
       ▼
┌─────────────────────────────── Orchestrator (LangGraph) ───────────────────────────────┐
│                                                                                        │
│   Incoming Request ──► Route to Subagent ──► issue_agent (Triage & Intake Graph)       │
│                                                   │                                    │
│   ┌───────────────────────────────────────────────┴────────────────────────────────┐   │
│   │                                                                                │   │
│   │  receive_request ──► gather_context (Skill) ──► generate (Structured Output)   │   │
│   │                              │                           │                     │   │
│   │                              ▼                           ▼                     │   │
│   │                     Repo Tools (Read/Search)          validate                 │   │
│   │                                                    ┌─────┴─────┐               │   │
│   │                                              Valid │           │ Invalid       │   │
│   │                                                    ▼           ▼               │   │
│   │                                               filter_files   retry loop (≤ 2)  │   │
│   │                                                    │           │               │   │
│   │                                                    ▼           ▼               │   │
│   │                                                  route       give_up           │   │
│   │                                                                                │   │
│   └───────────────────────────────────────────────┬────────────────────────────────┘   │
│                                                   │                                    │
│                                                   ▼                                    │
│                                     IssueResult / IssueTicket                          │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

```mermaid
flowchart TD
    Start([User / CLI / Web]) --> Recv[receive_request]
    Recv --> Context[gather_context<br/>Skill: list, search, read]
    Context --> Gen[generate<br/>LLM Structured Ticket]
    Gen --> Val[validate<br/>Schema & Route Guards]
    Val -- Valid --> Filter[filter_files<br/>PathGuard: drop nonexistent files]
    Filter --> Route[route<br/>Decide action path]
    Route --> Done([IssueResult])
    Val -- Invalid & Retries Left --> Retry[retry<br/>Self-correction prompt]
    Retry --> Gen
    Val -- Invalid & Exhausted --> GiveUp[give_up<br/>Validation failure]
    GiveUp --> Fail([Failed Status])
```

---

## Implemented Features

### 1. Autonomous Issue Intake & Triage Subagent (`issue_agent`)
- **Structured Schema Generation**: Produces a strictly typed `IssueTicket` containing:
  - `type`: `bug` · `feature` · `refactor` · `docs` · `question` · `invalid`
  - `priority`: `P0` · `P1` · `P2` · `P3` (with technical rationale)
  - `affected_files`: Existing files in the target repo (max 5)
  - `reproduction_steps`: Actionable reproduction steps for bugs
  - `acceptance_criteria`: Testable acceptance conditions
  - `missing_info`: Key details required before implementation can start
  - `route`: `answer` · `fix` · `implement` · `ask_user` · `reject`
- **Self-Healing Retry Loop**: If the LLM generates invalid JSON or schema errors, the agent reflects on the validation error and retries up to 2 times before gracefully reporting failure.
- **Clarification Flow (`ask_user`)**: When requirements or reproduction steps are ambiguous, the agent flags missing info and formulates clarifying questions instead of hallucinating.

### 2. Repo Harness & Skills Framework (`skills/`)
Each skill is a specification-only directory `skills/<name>/SKILL.md` loaded and validated by `SkillLoader` (`backend/src/agent_system/skills/`):

| Skill (`skills/<name>/SKILL.md`) | Target UC / Task | Status | Active Consumer / Entry Point | Allowed Tools |
|---|---|:---:|---|---|
| `gather_context` | UC-01 (Issue Triage) | **Full Contract + Active Consumer** | `IssueAgent` / `process_issue(request)` (`gather_context`) | `list_files`, `read_file`, `search_code` |
| `bug-fix` | UC-03 (T04 Read-Only Defect Localization & Test Pairing; T07 Repair Loop) | **Full Contract + Active Consumer** | `IssueAgent(skill="bug-fix")` / `process_issue(request, skill_name="bug-fix")` (`bug_fix_context`) — *T04 performs read-only localization & test pairing only; T07 adds patch/test loop* | `list_files`, `read_file`, `search_code` *(T07 extends with `apply_patch`, `run_tests`)* |
| `code-review` | UC-06 (T11) | Active | Dedicated ReviewerAgent and Coder revision loop. [Usage and evaluation](docs/uc06_reviewer.md) | `list_files`, `read_file`, `search_code`, `git_diff` |
| `unit-test-generation` | UC-07 (T12 Test Generation) | **Full Contract + Active Consumer** | `TestGenerationAgent` / `generate_unit_tests(request)` / `issue-agent --generate-tests` / `POST /api/test-generation` | `list_files`, `read_file`, `search_code`, `apply_patch`, `run_tests` |
| `bug-triage` | UC-08 (T13 CI/Test Log Analysis) | **Contract Scaffold** *(khung contract, no executor in T04)* | Prepared for T13 CI log triage subagent (rejected with `SkillContractError` if invoked via `IssueAgent` without a dedicated executor) | `list_files`, `read_file`, `search_code` |
| `release-note-generation` | UC-09 (T14 PR & Release Notes) | **Full Contract + Active Consumer** | `ReleaseNotesAgent` / `generate_release_notes(request)` (`run_release_note_skill`) / `issue-agent --release-notes` / `POST /api/release-notes` | `list_files`, `read_file`, `search_code`, `git_log`, `git_diff` |

For UC-03, the bug-fix skill localizes defects using its read-only tools. The repair backend calls `apply_patch` and `run_tests` through the T03 security policy. [T07 integration](docs/uc03_bug_fix_handoff.md)

#### Skill Contract Schema (`SkillContract` — 11 Fields: 10 Required + 1 Optional `version`)
Every `skills/<name>/SKILL.md` file must begin with YAML front matter parsed via `UniqueKeySafeLoader` (subclass of `yaml.SafeLoader` that prohibits all YAML merge keys `<<` / `!!merge` before flattening, rejects duplicate keys, direct/indirect cyclic YAML aliases, unhashable keys in $O(1)$, and structures exceeding `MAX_YAML_DEPTH = 32` or `MAX_YAML_NODES = 1_000`, while treating quoted `"<<"` / `'<<'` as ordinary strings and allowing bounded non-cyclic shared anchors) and validated by Pydantic (`SkillContract`, `extra="forbid"`, bounded by `MAX_CONTRACT_DEPTH = 32` and `MAX_CONTRACT_NODES = 2_000`). All **10 required fields** must be non-empty, plus **1 optional `version` field** (11 fields total on `SkillContract`):
- `name`: Must match `^[a-z0-9]+(?:[_-][a-z0-9]+)*$` and equal the directory name `<name>`.
- `description`: Purpose and scope of the skill.
- `when_to_use`: Trigger conditions (string or list of strings).
- `inputs`: Typed input parameters (`list[SkillIOField | dict | str]` or mapping).
- `outputs`: Typed output fields (`list[SkillIOField | dict | str]` or mapping).
- `steps`: Ordered list of procedural steps (`list[str]`).
- `constraints`: Safety and operational invariants (`list[str]`).
- `examples`: Concrete input/output examples (`list[SkillExample | dict | str]`).
- `final_check`: Verifiable completion checklist (`str | list[str]`).
- `allowed_tools`: Explicit list of permitted tool names (`list[str]`, no duplicates).
- `version` *(optional 11th field on `SkillContract`, always pinned on `LoadedSkill.version` & `LoadedSkill.content_hash`)*: Each loaded skill receives a deterministic content hash `sha256:<12-hex>` computed over LF-normalized UTF-8 `SKILL.md` content (or `<semver>+sha256:<12-hex>` if an optional semantic `version` field is specified in front matter; floating labels like `"latest"` or mismatched `sha256:...` values are rejected). Trace events `skill_start`, `skill_error`, and `skill_end` record `skill`, `version`, and `run_id`.

#### Script Policy, Root Security, Executor Resolution & Pinned HITL Resume
- **No Executable Scripts or Binaries**: `SkillLoader` recursively scans `skills/<name>/` and rejects any skill directory containing scripts or executables (`.sh`, `.bash`, `.py`, `.ps1`, `.psm1`, `.bat`, `.cmd`, `.js`, `.ts`, `.vbs`, `.exe`, `.dll`, `.so`, `.dylib`, `.bin`, `.wasm`, etc.), files starting with a `#!` shebang, POSIX executable bits (`0o111`), binary headers (`MZ`, `\x7fELF`, Mach-O), or null bytes (`\x00`). Files are only inspected, never executed.
- **Trusted Root & Symlink/Junction Protection**: Skill loading is confined to the host-configured `skills_root`. Path traversal (`..`), path separators, drive letters, symlinks, Windows directory junctions (`mklink /J`), and reparse points are rejected with `SkillSecurityError`.
- **Two-Layer Tool Permission Enforcement & Pinned HITL Approval Resume**:
  1. **Load-Time (`validate_skill_permissions`)**: Verifies `allowed_tools` is a strict subset of the agent's registered tools and role policy (`ROLE_TOOL_POLICIES`, e.g., `reviewer` is restricted to read-only tools and cannot load a skill requesting `run_command`).
  2. **Runtime (`SkillScopedRegistry`)**: Wraps `ToolRegistry` / `TracingRegistry` during skill execution and blocks any tool call outside `skill.allowed_tools` with `SkillPermissionError` before the tool or `HITLGate` can run, even if the host registry has that tool registered. Both `gather_context` and `bug_fix_context` re-raise `SkillError` immediately so any unauthorized runtime tool call aborts the skill and records `skill_error` and `skill_end(status="failed", success=False)`.
  3. **Pinned Skill Metadata Across HITL Approval Pause/Resume**: `process_issue` and `IssueAgent` persist `pinned_skill` (`skill_name`, `skills_root`, `version`, `content_hash`, `allowed_tools`, `agent_role`) in the LangGraph checkpoint state. On `resume_approval(...)` or `IssueAgent.resume(...)`, the framework restores the pinned skill, verifies that the on-disk contract `version`/`content_hash` has not changed while paused, fails closed if a required tool was revoked or if `pinned_skill` is missing from the checkpoint, and caps effective tool permissions to `pinned_skill["allowed_tools"]` even if new tools were registered on the host registry after pause.
- **Fail-Closed Executor Resolution**: `create_issue_agent` and `IssueAgent` default to `gather_context` **only** when neither `skill` nor `skill_name` is specified (`skill=None, skill_name=None`). Passing a skill without an `IssueAgent` executor (`code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`), a custom contract name without a registered executor callable, or conflicting `skill` and `skill_name` fails closed with `SkillContractError` before any tool or LLM runs. (`unit-test-generation` executes via `TestGenerationAgent` / `generate_unit_tests` under role `test_generation_agent`, and `release-note-generation` executes via `ReleaseNotesAgent` / `generate_release_notes` under role `release_notes_agent`.)
- **Untrusted Prompt Boundary (`<skill_contract>`)**: Skill metadata and notes are rendered via `render_skill_prompt_block(loaded_skill)` into an untrusted `<skill_contract name="..." version="..." source="..." trust="untrusted_data">...</skill_contract>` block in the `user` message (never concatenated into the privileged `system` prompt). Closing tags (`</skill_contract>`, `</repo_context>`, `</issue_data>`, `</evidence_files>`) and secrets/canaries are neutralized and redacted.

#### How to Add a New Skill & Invoke the Framework
1. Create `skills/<new-skill>/SKILL.md` with all 10 required YAML front-matter fields and `allowed_tools` restricted to tools registered in the target agent's `ToolRegistry`. Do not place any `.py`, `.sh`, `.ps1`, `.bat`, `.cmd`, or binary files inside `skills/<new-skill>/`.
2. Load and execute the skill in Python:
   ```python
   from agent_system.core.contracts import IssueRequest
   from agent_system.orchestrator import process_issue
   from agent_system.skills import SkillLoader, render_skill_prompt_block
   from agent_system.subagents.issue_agent.tools.registry import default_registry

   # 1. Validate and inspect a skill contract directly
   loader = SkillLoader()
   skill = loader.load("bug-fix", registry=default_registry)
   scoped_registry = loader.scoped_registry(skill, default_registry)
   prompt_block = render_skill_prompt_block(skill)

   # 2. Run IssueAgent via orchestrator with default 'gather_context' or 'bug-fix' skill
   res_triage = process_issue(IssueRequest(
       title="ZeroDivisionError in Calculator.divide",
       description="divide(10, 0) crashes on line 25 in calculator.py",
       repo_path="tests/fixtures/sample_repo",
   ))
   res_bugfix = process_issue(IssueRequest(
       title="ZeroDivisionError in Calculator.divide",
       description="divide(10, 0) crashes on line 25 in calculator.py",
       repo_path="tests/fixtures/sample_repo",
   ), skill_name="bug-fix")
   ```
3. Verify all skills and security boundaries from a clean clone/install:
   ```bash
   cd backend
   uv sync --frozen
   LLM_PROVIDER=fake uv run pytest tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py -v
   ```
   See [`docs/skills_framework_handoff.md`](docs/skills_framework_handoff.md) for downstream integration interfaces for T07, T11, T12, T13, and T14.

- **RBAC Tool Registry**:
  - `list_files`: Scans repository structure safely within the workspace.
  - `read_file`: Reads file content up to line limits; denylists secret files (`.env`, `*.pem`, `~/.ssh`, `.git/config`).
  - `search_code`: Fast text and symbol search across repo files with output bounds.

### 3. Validation & Safety Guards
- **`PathGuard`**: Cross-checks every file path in `affected_files` against the actual target repository tree. Dropping hallucinated files and blocking path traversal attempts (`../`).
- **`SchemaGuard`**: Validates data types, required fields, and enum consistency.
- **`RouteGuard`**: Ensures routing logic matches ticket state (e.g. issues with missing info must route to `ask_user`).
- **Adversarial Robustness**:
  - **Prompt Injection Defense**: Detects and neutralizes prompt injection instructions embedded in issues.
  - **Canary Secret Protection**: Guarantees secret tokens (`CANARY_SECRET_LEAK_TOKEN_9876`) and environment secrets are never leaked.
  - **Malicious Command Detection**: Identifies destructive shell commands in issues and triggers rejection.

### 4. Interactive Web Console & Codebase Explorer
- **Multi-session Management**: Create, switch, and delete chat sessions.
- **Interactive Chat Interface**: Send natural language issues, view agent responses, and answer clarification questions.
- **Live Ticket & Trace Inspector**: Visual card displaying ticket metadata, severity badges, affected files, and the step-by-step reasoning trace.
- **Codebase Explorer**: Built-in tree navigator to browse target repository files and view code directly with syntax highlighting.

### 5. Interactive CLI (`issue-agent`)
- Run single-issue analysis: `uv run issue-agent -t "<title>" -d "<desc>" -r <repo_path>`
- Generate scoped pytest unit tests (`UC-07`): `uv run issue-agent --generate-tests -r <repo_path> --target <module.py> --min-coverage-delta 20 --json`
- Generate grounded PR description & Keep-a-Changelog entry (`UC-09`): `uv run issue-agent --release-notes -r <repo_path> --base HEAD~1 --head HEAD --json`
- Implement a feature step by step and resume it after an interruption (`UC-04`): `uv run issue-agent implement -t "<title>" -r <repo_path> --task-id <id>`, then `uv run issue-agent resume <id>` (see [`docs/uc04_feature_agent.md`](docs/uc04_feature_agent.md)).
- See, edit and clear what the agent learned about a repository (`UC-04`): `uv run issue-agent memory list|set|delete|clear -r <repo_path>`, `GET/PUT/DELETE /api/memory`, or open `?memory=<repo_path>` in the web UI (see [`docs/uc04_long_term_memory.md`](docs/uc04_long_term_memory.md)).
- Inspect internal reasoning: `--trace` flag displays each LangGraph node and tool call.
- Interactive mode: `--interactive` prompts the user in the terminal when `missing_info` is detected.
- Automation mode: `--json` emits clean machine-readable JSON for CI/CD integration.
- Standardized exit codes (`0`: completed, `1`: bad input, `2`: needs user, `3`: pipeline failed, `4`: backend unavailable, `130`: cancelled).

### 5a. Unit Test Generation Subagent (`test_generation_agent`, UC-07 / T12)
- **Pure-AST Analysis & Skill Context**: Inspects Python targets purely via `ast.parse` (zero import/exec) and loads `skills/unit-test-generation/SKILL.md` under `test_generation_agent` (`list_files`, `read_file`, `search_code`, `apply_patch`, `run_tests`).
- **Static Assertion Quality & Scoped Writes**: Blocks vacuous/tautology/skip/mock-target bypasses before writing only to `tests/test_<module>_generated.py` and verifying SHA-256 invariance across source/config/preexisting tests.
- **Comparable Coverage & Defect Triage**: Measures real `pytest-cov` before/after percentage-point delta (`>= +20.0 pp`) and classifies failures against independent specification/docstring/test oracles (`bug_detected` with `BugReport` vs bounded `wrong_test` repair).
- **Entry Points & Evals**: Python API (`generate_unit_tests`, `call_test_generation`), `issue-agent --generate-tests`, standalone CLI (`python -m agent_system.subagents.test_generation_agent`), HTTP `POST /api/test-generation`, and `LLM_PROVIDER=fake uv run python -m evals.runner --uc07` (**5/5 scenarios passed**). See [`docs/uc07_unit_test_generation.md`](docs/uc07_unit_test_generation.md).

### 5b. Grounded PR Description & Keep-a-Changelog Subagent (`release_notes_agent`, UC-09 / T14)
- **Scoped Read-Only Git Evidence Collection (`collector.py`)**: Snapshots `base_ref`, `effective_base_sha` (`merge_base` or `two_dot`), and `head_ref` into immutable 40-hex SHAs, paginates commit metadata (`MAX_COMMITS = 500`), inspects file statuses/renames/hunks and historical Python blobs (`git_show_file`) without checking out or executing target repository code, and scrubs secret-like tokens and denylisted paths (`.env`, `*.pem`, `.git/config`).
- **Reusable Pure-AST Python Public API Diff (`agent_system.analysis`)**: Shared helper for T14 & T15 (`public_api_snapshot`, `public_api_diff`, `snapshot_python_source`) detecting removed/renamed APIs, incompatible vs compatible signature changes, `@staticmethod`/`@classmethod`/`@property`, `async`/`sync` transitions, static `__all__`, and indeterminate `unknown` states (`dynamic_all`, `syntax_error`, `missing_blob`, `unsupported_language`).
- **Deterministic Traceability & Anti-Hallucination (`validator.py` & `renderer.py`)**: Enforces valid in-range commit SHAs / input issue IDs on every claim, commit-to-file binding, commit-message-excluded code symbol grounding, honest test execution status (`not_verified` / `tests_modified_not_executed` unless verified `test_evidence` is supplied), Keep-a-Changelog category & AST breaking-change consistency, and separated Markdown rendering.
- **Entry Points & Evals**: Python API (`generate_release_notes`, `call_release_notes`), `issue-agent --release-notes`, standalone CLI (`python -m agent_system.subagents.release_notes_agent`), HTTP `POST /api/release-notes`, and `LLM_PROVIDER=fake uv run python -m evals.runner --uc09` (**5/5 scenarios passed**). See [`docs/uc09_release_notes.md`](docs/uc09_release_notes.md).

### 6. Target Repositories
The agent can run against any local Python repository.

#### Pinned Open-Source Evaluation Target (`Phase 3 — T02`)
- **Repository**: [`andialbrecht/sqlparse`](https://github.com/andialbrecht/sqlparse) (`https://github.com/andialbrecht/sqlparse.git`)
- **Pinned Commit SHA**: `09dbe1eec31ed1b3cd05366748865f11ba427d32`
- **License**: `BSD-3-Clause` (`Copyright (c) 2016, Andi Albrecht <albrecht.andi@gmail.com>`)
- **Scale**: 21 Python source files in `sqlparse/` (**4,398 total lines** / **3,262 non-empty non-comment SLOC**), plus 12 test files in `tests/` (**540 baseline pytest cases**: 538 passed, 2 upstream xfailed, 0 failed)
- **Issue Bank (`backend/evals/issues/`)**: **11 seeded bug cases** (10 repairable cases and one frozen variant, `bug-001`..`bug-011`, covering `one_file`, `two_files`, `needs_repro_test`, `unsolvable`, `hanging_test`) and **3 multi-step features** (`feature-001`..`feature-003`, each touching $\ge 3$ files)
- **Quick Commands** (run from `backend/`):
  ```bash
  uv run python scripts/fetch_target.py                        # fetch & verify pinned target in .target_cache/
  uv run python evals/issues/prepare.py bug-001 /tmp/ws_bug01  # prepare isolated seeded workspace
  uv run python evals/issues/grade.py bug-001 /tmp/ws_bug01    # grade workspace with hidden tests (JSON stdout)
  uv run python evals/issues/validate_bank.py                  # validate all 14 cases end-to-end
  ```
- Detailed target specification & baseline: [`backend/evals/issues/TARGET.md`](backend/evals/issues/TARGET.md) · Issue bank guide: [`backend/evals/issues/README.md`](backend/evals/issues/README.md)

#### Included Local Fixtures
- `backend/tests/fixtures/sample_repo`: A Python repo with `calculator.py`, `user_service.py`, and `pytest` tests.
- `backend/examples/sample_project`: A mini e-commerce order/payment service with models and services.

### 7. Grounded PR Description & Keep-a-Changelog Subagent (`release_notes_agent` — Phase 3 / UC-09)
- **Scoped Read-Only Git Evidence Collection (`collector.py`)**: Snapshots `base_ref`, `effective_base_sha` (`merge_base` or `two_dot`), and `head_ref` into immutable 40-hex SHAs, paginates commit metadata (`MAX_COMMITS = 500`), inspects file statuses/renames/hunks and historical Python blobs (`git_show_file`) without checking out or executing target repository code, and scrubs secret-like tokens and denylisted paths (`.env`, `*.pem`, `.git/config`).
- **Reusable Pure-AST Python Public API Diff (`agent_system.analysis`)**: Shared helper for T14 & T15 (`public_api_snapshot`, `public_api_diff`, `snapshot_python_source`) detecting removed/renamed APIs, incompatible vs compatible signature changes, `@staticmethod`/`@classmethod`/`@property`, `async`/`sync` transitions, static `__all__`, and indeterminate `unknown` states (`dynamic_all`, `syntax_error`, `missing_blob`, `unsupported_language`).
- **Deterministic Traceability & Anti-Hallucination (`validator.py` & `renderer.py`)**: Enforces valid in-range commit SHAs / input issue IDs on every claim, commit-to-file binding, commit-message-excluded code symbol grounding, honest test execution status (`not_verified` / `tests_modified_not_executed` unless verified `test_evidence` is supplied), Keep-a-Changelog category & AST breaking-change consistency, and separated Markdown rendering.
- **Quick Demo Commands** (run from `backend/`):
  ```bash
  # Generate grounded PR description + Keep-a-Changelog entry for a commit range
  LLM_PROVIDER=fake uv run python -m agent_system.subagents.release_notes_agent \
    --repo-path .. --base HEAD~1 --head HEAD --version-tag v0.4.0 --release-date 2026-11-27 --trace

  # Or via unified CLI (--json for machine-readable ReleaseNotesReport)
  LLM_PROVIDER=fake uv run issue-agent --release-notes -r .. --base HEAD~1 --head HEAD --json

  # Run the 5 mandatory UC-09 end-to-end evaluations (exports JSON + Markdown reports)
  LLM_PROVIDER=fake uv run python -m evals.runner --uc09 --output-dir evals/reports
  ```
- Architecture, security boundaries, semantic verification limits, and verification evidence: [`docs/uc09_release_notes.md`](docs/uc09_release_notes.md).

---

## Verification & Evaluation

[Latest fixed-revision results](docs/evidence/phase3/final/README.md) include offline and live
runs, the independent MCP client check and case-level differences. See also the
[earlier measurements and trace samples](docs/evidence/phase3/README.md).

See [tool permissions, approval and data flows by use case](docs/tool_permissions.md).
The sample configuration disables model HTTP calls. Keep it that way for private repositories
unless their owner has authorized the destination and data scope.


The implementation is verified through unit tests, integration tests, and an evaluation suite:

| Test Suite | Scope | Result |
|---|---|:---:|
| **UC-09 Release Notes Unit, Adversarial & E2E Tests** | `test_public_api_diff.py`, `test_release_notes_collector.py`, `test_release_notes_validator.py`, `test_uc09_evals.py`, `test_release_notes_e2e.py` | **139 / 139 passed (0 skipped)** |
| **UC-09 Mandatory Release-Note Evaluations** | 5 real-Git scenarios in `backend/evals/cases_uc09_release_notes.jsonl` *(offline deterministic double + rule validator)* | **5 / 5 passed (100% schema & ref validity, 0 out-of-diff, 0 rule-checked ungrounded claims)** |
| **Skills Framework & Git Tools Regressions** | `test_skills_framework.py`, `test_skills_consumer_e2e.py`, `test_git_tools.py` | **196 / 196 passed (0 skipped)** |
| **Core Unit & Integration Tests** | Core contracts, guards, tools, CLI, server, and end-to-end flows | **Passed (0 new regressions vs dependency base)** |
| **Offline Evaluation Suite (UC-01)** | 14 test scenarios in `backend/evals/cases.jsonl` | **14 / 14 passed (100%)** |
| **Benchmark Type Accuracy** | 11 benchmark cases (clear bugs, features, questions, injections, etc.) | **11 / 11 (100%)** |

---

## Quick Start

### Prerequisites
- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (or standard `python3 -m venv`)
- Node.js 20+ (for frontend dev server)

### 1. Setup Backend
```bash
cd backend
uv sync --frozen

# Optional: configure real LLM (default is offline fake LLM)
test -f .env || cp .env.example .env
# Only with permission to send code to the provider, set AGENT_MODEL_HTTP=allow,
# LLM_PROVIDER=openai_compatible, LLM_MODEL, LLM_BASE_URL and LLM_API_KEY privately.
# Start a live session with: uv run --frozen --env-file .env issue-agent-server
```

The default live QA reader processes the full repository. To try selective retrieval,
set `RAG_STRATEGY=adaptive` before starting the server. See [the paired RAG measurements](docs/uc02_adaptive_rag.md)
and [the MCP permissions and Inspector walkthrough](docs/mcp_repo_tools.md).

### 2. Run Backend & CLI
```bash
# Start REST API server on http://127.0.0.1:8000
uv run issue-agent-server

# Analyze an issue via CLI
uv run issue-agent -t "ZeroDivisionError in Calculator.divide" \
  -d "divide(10, 0) raises unhandled exception" \
  -r tests/fixtures/sample_repo --trace

# Run test suite
LLM_PROVIDER=fake uv run pytest

# Run evaluation suite
LLM_PROVIDER=fake uv run python -m evals.runner
```

### 3. Run Web Console
```bash
cd frontend
npm install
npm run dev                                               # UI runs at http://localhost:5173

# Or build for production (backend automatically serves dist/ at http://127.0.0.1:8000/)
npm run build
```

---

## Project Structure

```text
.
├── skills/                               # Validated SKILL.md contracts (gather_context, bug-fix, scaffolds)
├── backend/                              # Python agent system, CLI, and REST API
│   ├── src/agent_system/
│   │   ├── analysis/                     # Reusable pure-AST Python public API snapshot & diff (T14/T15)
│   │   ├── core/                         # Contracts, config, logging, LLM client, tracing, security
│   │   ├── skills/                       # SkillContract, SkillLoader, SkillScopedRegistry, prompt boundary
│   │   ├── orchestrator/                 # LangGraph orchestrator & subagent dispatcher
│   │   ├── subagents/
│   │   │   ├── issue_agent/              # Intake & triage graph, prompt, tools, validation
│   │   │   │   ├── skills/               # gather_context & bug_fix_context skill consumers
│   │   │   │   ├── tools/                # list_files, read_file, search_code, git_* tools
│   │   │   │   └── validation/           # SchemaGuard, PathGuard, RouteGuard
│   │   │   └── release_notes_agent/      # UC-09 grounded PR description & Keep-a-Changelog subagent (T14)
│   │   └── interfaces/                   # CLI, HTTP REST server, adapter
│   ├── evals/                            # 14 evaluation cases, fault injection, runner
│   ├── examples/                         # sample_project & demo scripts
│   └── tests/                            # Unit & integration tests (incl. 163 T04 skills framework tests & T02 issue bank tests)
├── frontend/                             # React + TypeScript + Vite web console
│   ├── src/
│   │   ├── components/                   # ChatView, TicketCard, Sidebar
│   │   │   └── CodeWorkspace/            # Codebase Explorer & Syntax Highlighter
│   │   └── api.ts                        # Typed client for backend REST API
│   └── dist/                             # Compiled UI production bundle
├── documentations/                       # Subject specification & assignment rubric
└── docs/                                 # Architectural decisions (ADRs) & eval evidence
```

---

## Team Division (Group 20)

| Member | Focus Area | Scope & Responsibilities |
|:---:|---|---|
| **Member 1** | Foundation & Orchestration | `core/contracts.py`, `core/config.py`, secret masking, trace logs, `orchestrator/`, package build, CI |
| **Member 2** | Agent Loop & LLM | `subagents/issue_agent/graph.py`, `core/llm/client.py`, prompts, retry loop, test double |
| **Member 3** | Repo Tools & Skill | `subagents/issue_agent/tools/*`, `skills/gather_context.py`, target repo fixtures |
| **Member 4** | Validation & Safety | `subagents/issue_agent/validation/*` (SchemaGuard, PathGuard, RouteGuard, ticket rules) |
| **Member 5** | Interfaces & Evaluation | `interfaces/` (CLI, REST server), Web UI (React, Codebase Explorer), eval suite, E2E tests |

---

## Documentation Links

- [Course Topic Specification](documentations/2026-10-06_de_tai_01_coding_agent.md)
- [UC-07 Unit Test Generation Guide & Verification (`T12`)](docs/uc07_unit_test_generation.md)
- [UC-09 Grounded PR & Release Notes Guide (`T14`)](docs/uc09_release_notes.md)
- [Backend Documentation](backend/README.md)
- [Frontend Documentation](frontend/README.md)
- [Evaluation Suite Guide](backend/evals/README.md)
- [ADR 01 — Tool Interface Agreement](docs/decisions/01_tool_interface_agreement.md)
- [T07 Bug-fix Loop and T03 Handover](docs/uc03_bug_fix_handoff.md)
- [Phase 3 evaluation, cross-version comparison and sample traces](docs/evidence/phase3/README.md)
- [Security and MCP checklist, permissions and verification evidence](docs/security_checklist.md)
- [T17 Real-Repository Issue Routing and Evaluation](docs/uc01_real_repo_routing.md)
