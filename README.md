# Coding Agent

> **SE373 Agentic AI Engineering** · Course Project 01 · **Group 20**  
> Reference Specification: [`documentations/2026-10-06_de_tai_01_coding_agent.md`](documentations/2026-10-06_de_tai_01_coding_agent.md)

[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/Orchestration-LangGraph-blue)](https://langchain-ai.github.io/langgraph/)
[![Tests](https://img.shields.io/badge/Tests-349%20passed-brightgreen)](backend/tests/)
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

| Skill (`skills/<name>/SKILL.md`) | Target UC / Task | Status in T04 | Active Consumer / Entry Point | Allowed Tools (T04) |
|---|---|:---:|---|---|
| `gather_context` | UC-01 (Issue Triage) | **Full Contract + Active Consumer** | `IssueAgent` / `process_issue(request)` (`gather_context`) | `list_files`, `read_file`, `search_code` |
| `bug-fix` | UC-03 (T04 Localization & T07 Repair) | **Full Contract + Active Consumer** | `IssueAgent(skill="bug-fix")` / `process_issue(request, skill_name="bug-fix")` (`bug_fix_context`) | `list_files`, `read_file`, `search_code` *(T07 extends with `apply_patch`, `run_tests`)* |
| `code-review` | UC-06 (T11 Reviewer Agent) | **Contract Scaffold** *(khung contract)* | Prepared for T11 `reviewer_agent` (strictly read-only) | `list_files`, `read_file`, `search_code` |
| `unit-test-generation` | UC-07 (T12 Test Generation) | **Contract Scaffold** *(khung contract)* | Prepared for T12 test generator | `list_files`, `read_file`, `search_code` *(T12 extends with `apply_patch`, `run_tests`)* |
| `bug-triage` | UC-08 (T13 CI/Test Log Analysis) | **Contract Scaffold** *(khung contract)* | Prepared for T13 CI log triage subagent | `list_files`, `read_file`, `search_code` |
| `release-note-generation` | UC-09 (T14 PR & Release Notes) | **Contract Scaffold** *(khung contract)* | Prepared for T14 release notes subagent | `list_files`, `read_file`, `search_code` *(T14 extends with `git_log`, `git_diff`)* |

#### Skill Contract Schema (`SkillContract`)
Every `skills/<name>/SKILL.md` file must begin with YAML front matter parsed via `UniqueKeySafeLoader` (subclass of `yaml.SafeLoader` that rejects duplicate keys) and validated by Pydantic (`extra="forbid"`). All 10 required fields must be non-empty:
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
- **Versioning**: Each loaded skill receives a deterministic content hash `sha256:<12-hex>` computed over LF-normalized UTF-8 `SKILL.md` content (or `<semver>+sha256:<12-hex>` if an optional `version` field is specified; floating versions like `"latest"` are rejected). Trace events `skill_start`, `skill_error`, and `skill_end` record `skill`, `version`, and `run_id`.

#### Script Policy, Root Security & Tool Permissions
- **No Executable Scripts or Binaries**: `SkillLoader` recursively scans `skills/<name>/` and rejects any skill directory containing scripts or executables (`.sh`, `.bash`, `.py`, `.ps1`, `.psm1`, `.bat`, `.cmd`, `.js`, `.ts`, `.vbs`, `.exe`, `.dll`, `.so`, `.dylib`, `.bin`, `.wasm`, etc.), files starting with a `#!` shebang, POSIX executable bits (`0o111`), binary headers (`MZ`, `\x7fELF`, Mach-O), or null bytes (`\x00`). Files are only inspected, never executed.
- **Trusted Root & Symlink/Junction Protection**: Skill loading is confined to the host-configured `skills_root`. Path traversal (`..`), path separators, drive letters, symlinks, Windows directory junctions (`mklink /J`), and reparse points are rejected with `SkillSecurityError`.
- **Two-Layer Tool Permission Enforcement**:
  1. **Load-Time (`validate_skill_permissions`)**: Verifies `allowed_tools` is a strict subset of the agent's registered tools and role policy (`ROLE_TOOL_POLICIES`, e.g., `reviewer` is restricted to read-only tools and cannot load a skill requesting `run_command`).
  2. **Runtime (`SkillScopedRegistry`)**: Wraps `ToolRegistry` / `TracingRegistry` during skill execution and blocks any tool call outside `skill.allowed_tools` with `SkillPermissionError` before the tool or `HITLGate` can run, even if the host registry has that tool registered. Permitted calls still pass through `SecurityPolicy`, `HITLGate`, and `AuditLogger`.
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
- Inspect internal reasoning: `--trace` flag displays each LangGraph node and tool call.
- Interactive mode: `--interactive` prompts the user in the terminal when `missing_info` is detected.
- Automation mode: `--json` emits clean machine-readable JSON for CI/CD integration.
- Standardized exit codes (`0`: completed, `1`: bad input, `2`: needs user, `3`: pipeline failed, `4`: backend unavailable, `130`: cancelled).

### 6. Target Repositories
The agent can run against any local Python repository. Included target fixtures:
- `backend/tests/fixtures/sample_repo`: A Python repo with `calculator.py`, `user_service.py`, and `pytest` tests.
- `backend/examples/sample_project`: A mini e-commerce order/payment service with models and services.

---

## Verification & Evaluation

The implementation is verified through unit tests, integration tests, and an evaluation suite:

| Test Suite | Scope | Result |
|---|---|:---:|
| **Unit & Integration Tests** | Core contracts, guards, tools, CLI, server, and end-to-end flows | **349 / 349 passed** |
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
│   └── tests/                            # 349 unit & integration tests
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
- [Backend Documentation](backend/README.md)
- [Frontend Documentation](frontend/README.md)
- [Evaluation Suite Guide](backend/evals/README.md)
- [ADR 01 — Tool Interface Agreement](docs/decisions/01_tool_interface_agreement.md)
