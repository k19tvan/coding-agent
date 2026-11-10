# Backend

Python agent system: a LangGraph orchestrator that dispatches to subagents, plus a CLI and a small REST
API. The API uses only the standard library (`http.server`).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+. Run all commands from `backend/`.

```bash
uv sync          # creates .venv from pyproject.toml / uv.lock (includes the dev group)
```

Add or change dependencies with `uv add <pkg>` / `uv add --dev <pkg>`; commit `uv.lock` with the change.

## Run

```bash
uv run issue-agent-server            # API → http://127.0.0.1:8000  (--port 8080 to change)
uv run issue-agent --help            # CLI

LLM_PROVIDER=fake uv run pytest
LLM_PROVIDER=fake uv run python -m evals.runner --output-dir evals/reports
```

`LLM_PROVIDER=fake` uses an offline test double. For a real model, copy `.env.example` to `.env`, set
`LLM_API_KEY`, and run with `uv run --env-file .env ...`. The code does not read `.env` by itself.

The server also serves the web UI at `/` when `../frontend/dist` exists
(override the location with `FRONTEND_DIST`). See [frontend/README.md](../frontend/README.md).

## Architecture

```text
process_issue(request) / run_chat_turn(turn)
  └─ prepare_context ──► decide_route ──► conversation_agent ──► reply
                                     └─► issue_agent (triage graph) ──► IssueResult
                                          ▲                       │
                                          └── clarify_issue ◄─────┘ (chat needs input)
```

- The orchestrator prepares context, runs the selected subagent, and saves graph progress to SQLite.
  `process_issue` returns an `IssueResult` with `status="failed"` when execution raises an error.
- The issue agent gathers repository context, asks the LLM for a ticket, validates it, and picks a route.
  Its triage graph owns schema retries and inherits the orchestrator's checkpointer.

## Layout

```text
backend/
├── src/agent_system/
│   ├── orchestrator/
│   │   ├── process.py          public entry points and resume dispatch
│   │   ├── graph.py            context preparation, routing, and clarification
│   │   ├── checkpointer.py     SQLite saver and thread IDs
│   │   ├── compaction.py       token budget and five-section summary
│   │   └── memory.py           JSON repository conventions
│   ├── subagents/
│   │   ├── base.py             Subagent contract
│   │   └── issue_agent/
│   │       ├── graph.py        triage graph (IssueAgent)
│   │       ├── ticket_rules.py cross-field ticket rules and result messages
│   │       ├── tracing.py      traces every tool call
│   │       ├── prompts.py, offline_llm.py
│   │       ├── skills/         gather_context
│   │       ├── tools/          list_files, read_file, search_code, registry
│   │       └── validation/     schema, path/route guards, routing
│   ├── core/                   contracts, config, logging, trace, llm/ (OpenAI-compatible client)
│   └── interfaces/             adapter (single gateway), cli, server
├── evals/                      eval cases, scorer, runner  → evals/README.md
├── examples/                   sample repo, sample issues, demo scripts
└── tests/                      unit + integration tests
```

## REST API

| Method | Endpoint | Description |
|---|---|---|
| `GET`  | `/api/info` | Backend status and LLM metadata |
| `GET`  | `/api/sessions` | List chat sessions |
| `POST` | `/api/sessions` | Create a chat session `{repo_path?}` |
| `GET`  | `/api/sessions/<id>` | Session detail with messages |
| `DELETE` | `/api/sessions/<id>` | Delete a session |
| `POST` | `/api/sessions/<id>/messages` | Send `{content, repo_path?}`, get the orchestrator's reply |
| `POST` | `/api/issues` | Send `{title, description, repo_path, clarified_text}`, get `IssueResult` |
| `GET`  | `/`, `/assets/<file>` | Built frontend (`.js`, `.css`, `.woff2` only), if present |

## CLI

```bash
# Classify an issue and show the trace
uv run issue-agent -t "ZeroDivisionError in Calculator.divide" \
  -d "divide(10, 0) crashes" -r tests/fixtures/sample_repo --trace

# Plain JSON output (CI/CD)
uv run issue-agent --sample SAMPLE-01 --json

# Interactive mode when info is missing
uv run issue-agent -t "Calculation bug" -d "Something breaks" \
  -r tests/fixtures/sample_repo --interactive
```

### Checkpoints and context

Use a stable thread ID to recover an issue after the process exits. Run these commands from the backend directory.

```sh
uv run issue-agent --sample SAMPLE-01 --thread-id example-issue
uv run issue-agent --resume example-issue
```

The default database is `backend/.agent_memory/checkpoints.db` relative to the repository root. Set
`AGENT_CHECKPOINT_DB` to select a different file. A checkpoint records completed graph steps, including
the steps inside issue triage. Resuming a finished thread returns the saved result. A step interrupted
before its checkpoint can run again. Any future node that writes to an external system should make
its writes safe to retry.

For Python chat callers, pass the same `thread_id` to each `run_chat_turn` and supply the full,
append-only chat history with each new turn. If a turn is interrupted for clarification, the next
message on that thread supplies the answer. Call `run_chat_turn(thread_id=...)` with no new message
to recover an unfinished turn or read its saved result. Browser session listings are process-local.

The compactor uses an approximate token count and triggers above 60% of the configured
`AGENT_CONTEXT_WINDOW` (default 16,000 tokens). It keeps the active user message and replaces older
prompt history with **Goal**, **Constraints**, **Completed steps**, **Current state**, and
**Open risks & next steps**. Historical SQLite checkpoints still contain their original state.

`RepoMemory(repo_path).save({"test_command": "pytest -q", "naming": "snake_case"})` saves known
conventions to the target repository's `.agent_memory/repo_conventions.json`. Future runs load the
file as reference data for issue triage.

### Exit codes

| Code | Meaning |
|:---:|---|
| `0`   | Classified OK (`status == completed`) |
| `1`   | Bad input (empty title/description, missing repo_path) |
| `2`   | Needs more info (`status == needs_user`) |
| `3`   | Pipeline failed (`status == failed`) |
| `4`   | Backend `process_issue` not ready |
| `130` | Cancelled with Ctrl+C |

## When the backend isn't ready

- CLI returns exit code `4` with a hint.
- The API returns `503 Service Unavailable`; the server stays up.
- Neither one fakes a successful result.
