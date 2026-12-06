# Coding Agent

> **SE373 Agentic AI Engineering** · Course Project 01 · **Group 20**  
> Reference Specification: [`documentations/2026-10-06_de_tai_01_coding_agent.md`](documentations/2026-10-06_de_tai_01_coding_agent.md)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-blue)](https://langchain-ai.github.io/langgraph/)
[![Tests](https://img.shields.io/badge/Skills%20Tests-163%20passed-brightgreen)](backend/tests/)
[![Eval Suite](https://img.shields.io/badge/Eval-14%2F14%20passed%20(100%25)-brightgreen)](backend/evals/)
[![Type Accuracy](https://img.shields.io/badge/Type%20Accuracy-100%25-success)](backend/evals/)
[![Frontend](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript%20%2B%20Vite-61DAFB?logo=react&logoColor=black)](frontend/)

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
| `release-note-generation` | UC-09 (T14 PR & Release Notes) | **Contract Scaffold** *(khung contract, no executor in T04)* | Prepared for T14 release notes subagent (rejected with `SkillContractError` if invoked via `IssueAgent` without a dedicated executor) | `list_files`, `read_file`, `search_code` *(T14 extends with `git_log`, `git_diff`)* |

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
- **Fail-Closed Executor Resolution**: `create_issue_agent` and `IssueAgent` default to `gather_context` **only** when neither `skill` nor `skill_name` is specified (`skill=None, skill_name=None`). Passing a skill without an IssueAgent executor (`code-review`, `unit-test-generation`, `bug-triage`, `release-note-generation`), a custom contract name without a registered executor callable, or conflicting `skill` and `skill_name` fails closed with `SkillContractError` before any tool or LLM runs. (`unit-test-generation` executes via `TestGenerationAgent` / `generate_unit_tests` under role `test_generation_agent`.)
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
- Generate scoped pytest unit tests (`UC-07`): `uv run issue-agent --generate-tests -r <repo_path> --target-file <module.py> --min-coverage-delta 20 --json`
- Inspect internal reasoning: `--trace` flag displays each LangGraph node and tool call.
- Interactive mode: `--interactive` prompts the user in the terminal when `missing_info` is detected.
- Automation mode: `--json` emits clean machine-readable JSON for CI/CD integration.
- Standardized exit codes (`0`: completed, `1`: bad input, `2`: needs user, `3`: pipeline failed, `4`: backend unavailable, `130`: cancelled).

### 5a. Unit Test Generation Subagent (`test_generation_agent`, UC-07 / T12)
- **Pure-AST Analysis & Skill Context**: Inspects Python targets purely via `ast.parse` (zero import/exec) and loads `skills/unit-test-generation/SKILL.md` under `test_generation_agent` (`list_files`, `read_file`, `search_code`, `apply_patch`, `run_tests`).
- **Static Assertion Quality & Scoped Writes**: Blocks vacuous/tautology/skip/mock-target bypasses before writing only to `tests/test_<module>_generated.py` and verifying SHA-256 invariance across source/config/preexisting tests.
- **Comparable Coverage & Defect Triage**: Measures real `pytest-cov` before/after percentage-point delta (`>= +20.0 pp`) and classifies failures against independent specification/docstring/test oracles (`bug_detected` with `BugReport` vs bounded `wrong_test` repair).
- **Entry Points & Evals**: Python API (`generate_unit_tests`, `call_test_generation`), `issue-agent --generate-tests`, standalone CLI (`python -m agent_system.subagents.test_generation_agent`), HTTP `POST /api/test-generation`, and `LLM_PROVIDER=fake uv run python -m evals.runner --uc07` (**5/5 scenarios passed**). See [`docs/uc07_unit_test_generation.md`](docs/uc07_unit_test_generation.md).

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

---

## Verification & Evaluation

The implementation is verified through unit tests, integration tests, and an evaluation suite:

| Test Suite | Scope | Result |
|---|---|:---:|
| **Skills Framework Unit & E2E Tests** | `tests/unit/test_skills_framework.py` & `tests/integration/test_skills_consumer_e2e.py` | **163 / 163 passed (0 skipped)** |
| **Core Unit & Integration Tests** | Core contracts, guards, tools, CLI, server, and end-to-end flows | **Passed (0 new regressions vs `origin/main`)** |
| **Offline Evaluation Suite** | 14 test scenarios in `backend/evals/cases.jsonl` | **14 / 14 passed (100%)** |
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
uv sync                                                   # install virtualenv and dependencies

# Optional: configure real LLM (default is offline fake LLM)
cp .env.example .env                                      # set LLM_API_KEY / LLM_BASE_URL
```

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
│   │   ├── core/                         # Contracts, config, logging, LLM client, tracing
│   │   ├── skills/                       # SkillContract, SkillLoader, SkillScopedRegistry, prompt boundary
│   │   ├── orchestrator/                 # LangGraph orchestrator & subagent dispatcher
│   │   ├── subagents/
│   │   │   └── issue_agent/              # Intake & triage graph, prompt, tools, validation
│   │   │       ├── skills/               # gather_context & bug_fix_context skill consumers
│   │   │       ├── tools/                # list_files, read_file, search_code
│   │   │       └── validation/           # SchemaGuard, PathGuard, RouteGuard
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
- [Backend Documentation](backend/README.md)
- [Frontend Documentation](frontend/README.md)
- [Evaluation Suite Guide](backend/evals/README.md)
- [ADR 01 — Tool Interface Agreement](docs/decisions/01_tool_interface_agreement.md)
- [T07 Bug-fix Loop and T03 Handover](docs/uc03_bug_fix_handoff.md)
