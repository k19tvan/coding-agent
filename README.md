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

### 2. Repo Harness & Skills
- **`gather_context` Skill**: An automated context gathering workflow that:
  - Discovers repository layout via `list_files`.
  - Searches for keywords and error signatures across files via `search_code`.
  - Reads relevant source code files via `read_file`.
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
The agent can run against any local Python repository.

#### Pinned Open-Source Evaluation Target (`Phase 3 — T02`)
- **Repository**: [`andialbrecht/sqlparse`](https://github.com/andialbrecht/sqlparse) (`https://github.com/andialbrecht/sqlparse.git`)
- **Pinned Commit SHA**: `09dbe1eec31ed1b3cd05366748865f11ba427d32`
- **License**: `BSD-3-Clause` (`Copyright (c) 2016, Andi Albrecht <albrecht.andi@gmail.com>`)
- **Scale**: 21 Python source files in `sqlparse/` (**4,398 total lines** / **3,262 non-empty non-comment SLOC**), plus 12 test files in `tests/` (**540 baseline pytest cases**: 538 passed, 2 upstream xfailed, 0 failed)
- **Issue Bank (`backend/evals/issues/`)**: **10 verified seeded bugs** (`bug-001`..`bug-010`, covering `one_file`, `two_files`, `needs_repro_test`, `unsolvable`, `hanging_test`) and **3 multi-step features** (`feature-001`..`feature-003`, each touching $\ge 3$ files)
- **Quick Commands** (run from `backend/`):
  ```bash
  uv run python scripts/fetch_target.py                        # fetch & verify pinned target in .target_cache/
  uv run python evals/issues/prepare.py bug-001 /tmp/ws_bug01  # prepare isolated seeded workspace
  uv run python evals/issues/grade.py bug-001 /tmp/ws_bug01    # grade workspace with hidden tests (JSON stdout)
  uv run python evals/issues/validate_bank.py                  # validate all 13 cases end-to-end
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
├── backend/                              # Python agent system, CLI, and REST API
│   ├── src/agent_system/
│   │   ├── core/                         # Contracts, config, logging, LLM client, tracing
│   │   ├── orchestrator/                 # LangGraph orchestrator & subagent dispatcher
│   │   ├── subagents/
│   │   │   └── issue_agent/              # Intake & triage graph, prompt, tools, validation
│   │   │       ├── skills/               # gather_context skill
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
