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
`LLM_PROVIDER=openai_compatible`, `LLM_MODEL`, `LLM_BASE_URL` and `LLM_API_KEY`, and run with `uv run --env-file .env ...`.
The code does not read `.env` by itself. The sample sets `AGENT_MODEL_HTTP=deny`.
Use `review` on a private interactive terminal to approve each chat or embedding request
after inspecting its HTTPS destination and full JSON body. A missing terminal, a rejected
prompt or an unavailable audit journal prevents the transfer. No credentials are shown.
Use `allow` only for workspaces already cleared for transmission to the configured providers.
Existing deployments without the variable retain their previous behavior. Empty or unknown
values block both clients. Set `AGENT_REVIEW_EDITS=1` to require approval even for small
edits at the shared policy gate. See [scope and limitations](../docs/tool_permissions.md).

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
│   ├── analysis/               pure-AST Python public API snapshot & diff (shared by T14 & T15)
│   ├── orchestrator/
│   │   ├── process.py          public entry points and resume dispatch
│   │   ├── graph.py            context preparation, routing, and clarification
│   │   ├── checkpointer.py     SQLite saver and thread IDs
│   │   ├── compaction.py       token budget and five-section summary
│   │   └── memory.py           JSON repository conventions
│   ├── skills/                 SkillContract, SkillLoader, SkillScopedRegistry, prompt_boundary
│   ├── subagents/
│   │   ├── base.py             Subagent contract
│   │   ├── issue_agent/
│   │   │   ├── graph.py        triage graph (IssueAgent)
│   │   │   ├── ticket_rules.py cross-field ticket rules and result messages
│   │   │   ├── tracing.py      traces every tool call
│   │   │   ├── prompts.py, offline_llm.py
│   │   │   ├── skills/         gather_context, bug_fix (backed by ../skills/*/SKILL.md)
│   │   │   ├── tools/          list_files, read_file, search_code, git_tools, registry
│   │   │   └── validation/     schema, path/route guards, routing
│   │   └── release_notes_agent/
│   │       ├── agent.py        UC-09 LangGraph subagent (ReleaseNotesAgent, generate_release_notes)
│   │       ├── collector.py    scoped read-only Git & AST evidence collector
│   │       ├── validator.py    deterministic GroundingValidator & anti-hallucination rules
│   │       ├── renderer.py     pure PR & Keep-a-Changelog Markdown renderers
│   │       └── skill_executor.py, prompts.py, offline_llm.py, __main__.py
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
| `GET`  | `/api/runs/<run_id>/trace` | Saved trace steps of a run `{run_id, trace}` (404 if unknown) |
| `POST` | `/api/issues` | Send `{title, description, repo_path, clarified_text}`, get `IssueResult` |
| `POST` | `/api/release-notes` | Send `{repo_path, base_ref?, head_ref?, issues?, version_tag?, release_date?, test_evidence?}`, get `ReleaseNotesReport` (UC-09) |
| `POST` | `/api/tasks` | Send `{title, description?, repo_path, task_id?, acceptance_criteria?}`, plan and implement a feature step by step, get `FeatureTaskReport` (UC-04) |
| `GET`  | `/api/tasks/<id>` | Saved plan, step statuses and workspace of a feature task |
| `POST` | `/api/tasks/<id>/resume` | Continue a feature task from its last checkpoint |
| `GET`  | `/api/memory?repo_path=` | Conventions learned for a repository, with `source_run_id` and `created_at` (UC-04) |
| `PUT`  | `/api/memory` | Send `{repo_path, key, value}` to add or edit one convention |
| `DELETE` | `/api/memory?repo_path=[&key=]` | Delete one convention, or all of them when `key` is omitted |
| `GET`  | `/`, `/assets/<file>` | Built frontend (`.js`, `.css`, `.woff2` only), if present |

## Observability: tokens, cost and trace files

Every LLM call adds an `llm_call` trace step (model, prompt/completion tokens as reported by the
provider, estimated USD cost). Each run ends with a `run_summary` step (total tokens, cost, duration,
tool/LLM call counts, status) and is written, with secrets redacted, to
`traces/<date>/<run_id>.jsonl` (override the root with `TRACE_DIR`). Prices are USD per 1M tokens
(`LLM_PRICING` extends the defaults in `core/config.py`); unknown models cost 0. The AgentTrace UI shows
the totals, and `GET /api/runs/<run_id>/trace` returns the saved steps. Sample traces live in
`traces/samples/`; regenerate them offline with `python scripts/generate_sample_traces.py`
(token counts there are estimates, since the offline LLM reports no usage).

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

# UC-09: Generate grounded PR description & Keep-a-Changelog entry
LLM_PROVIDER=fake uv run python -m agent_system.subagents.release_notes_agent \
  --repo-path .. --base HEAD~1 --head HEAD --version-tag v0.4.0 --release-date 2026-11-27 --trace

# UC-09: Run the 5 mandatory release-note evaluations (JSON + Markdown reports)
LLM_PROVIDER=fake uv run python -m evals.runner --uc09 --output-dir evals/reports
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

Tool approvals use the same SQLite checkpoint. To approve a pending tool action from the CLI, use
`uv run issue-agent --resume example-issue --decision approve`. Python callers can use
`resume_approval(thread_id, decision)` from `agent_system.orchestrator`.

For Python chat callers, pass the same `thread_id` to each `run_chat_turn` and supply the full,
append-only chat history with each new turn. If a turn is interrupted for clarification, the next
message on that thread supplies the answer. Call `run_chat_turn(thread_id=...)` with no new message
to recover an unfinished turn or read its saved result.

The compactor uses an approximate token count and triggers above 60% of the configured
`AGENT_CONTEXT_WINDOW` (default 16,000 tokens). It keeps the active user message and replaces older
prompt history with **Goal**, **Constraints**, **Completed steps**, **Current state**, and
**Open risks & next steps**. Historical SQLite checkpoints still contain their original state.

`RepoMemory(repo_path).save({"test_command": "pytest -q", "naming": "snake_case"})` saves known
conventions to the target repository's `.agent_memory/repo_conventions.json`. Future runs load the
file as reference data for issue triage.

### Context preparation and subagent handoff

The graph runs `prepare_context -> decide_route -> dispatch_subagent -> selected agent ->
record_execution`. Issue clarification can interrupt after recording a `needs_user` outcome;
resuming it creates a new assignment before retrying triage.

`orchestrator/context.py` defines the per-agent contracts. Every `SubagentTask` contains a
task ID, destination agent, current user request, repository, required action, expected outcome,
bounded recent context and repository conventions. Conversation receives no repository memory
and can use 20 context messages; the other agents use up to six, preserving a summary when present.
Source evidence and tools remain the responsibility of the selected agent; the assignment never
grants additional tool permissions. HTTP model clients keep the assignment across deadline/token
caps without modifying a client shared by other requests.

| Agent | Required action and outcome |
| --- | --- |
| Issue | Gather evidence, classify; return a ticket or clarification questions |
| Conversation | Answer directly without repository tools or execution claims |
| RAG | Read current source; return a grounded answer with verified citations |
| Bug fix | Reproduce and repair in isolation; return a verified diff and tests, not an unapproved apply |
| Feature | Plan and implement in isolation; return steps, diff and verification |
| Reviewer | Review read-only; return a verdict and grounded findings |
| Release notes | Collect Git evidence; return a PR description and changelog |
| Test generation | Generate and verify tests in isolation; return a test diff or request the missing target |
| Safe refactor | Preserve behavior within scope; return a checked diff or approval requirement |
| CI | Diagnose log evidence and error memory; return cause and next action |

Each call records two internal messages: `orchestrator` for its assignment and
`subagent_<name>` for its result. They share a task ID and include the repository and explicit
`completed`, `failed` or `needs_user` status. Trace bodies are not copied into result messages.
The graph checkpoints these messages; the UI also persists receipts before invocation and after
completion in its SQLite session store. Exceptions and approval pauses are recorded rather than
represented as success. The CI shortcut and issue-to-QA follow-up also record assignments/results.

Web issue intake stops after producing the ticket, including `route=answer`. Its response adds
`issue_followup` with the proposed agent and a `pending` decision. To approve or skip, send a chat
message with `issue_action: {"message_id": "<ticket assistant message id>", "decision": "approve"}`
(or `"skip"`) to `POST /api/sessions/<id>/messages`, or through a `chat` run. The server accepts only
the current completed ticket from the same session/repository and saves the choice before dispatch.
It derives the specialist from the saved ticket, bypasses the LLM router and passes the original
request plus the complete ticket as reference context. Repeated/stale decisions are rejected.
Skip never invokes the model. `triage_only: true` forces specialist-looking requests through intake;
direct Q&A requests and non-web callers retain their explicit routing behavior.

The UI keeps a separate, per-repository context list containing human/assistant turns and execution
messages. Compaction replaces older context with one `summary` message; the current user request
stays separate. A later UI request reuses that compacted list instead of rebuilding the entire
original transcript. Execution receipts remain in `execution_messages` on session detail for audit,
even after context compaction. Unconsumed receipts from an interrupted turn are included on the next
request. Changing repositories does not mix their context; clearing a chat clears its active context
and execution receipts. Existing databases without these fields still load their original chat history.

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

## Security and human approval

Every `ToolRegistry.call()` passes through `core/security/policy.py` and the LangGraph
workflow in `core/security/hitl_gate.py`. The host binds the workspace and run ID with
`registry.for_workspace(repo_path, run_id=run_id)` before giving the registry to an agent.
The issue agent binds its registry from the user request and trace. Standalone calls to
the original three repository tools still accept a host-supplied `repo_path`.

| Classification | Behavior |
|---|---|
| `safe` | Read/list/search within the workspace; edits to at most 5 ordinary files per action; exact allowlisted shell commands |
| `requires_approval` | Other shell commands; pip/uv dependency actions; deletion/rename; edits to more than 5 files; CI/dependency configuration; Git commit/push; unknown tools |
| `prohibited` | Paths outside the pinned workspace, escaping symlinks/hard links, `.env`/`.env.*`/`.env_*` (except `.env_example`), private keys/certificates including `.pem`, `.ssh`, `.git/config`, or the reserved audit journal |

The shell allowlist consists of `pwd`, `git status`, `git status --short`,
`git status --porcelain`, `git diff --stat`, and `git diff --name-only`. Matching is by
complete parsed command, never by prefix. Composition, redirection, substitution and
extra options require review; explicit forbidden paths are denied before review.
Patch targets are extracted from diff headers rather than trusting a supplied file count;
glob edit targets are expanded before counting files. Registered input schemas are
validated before policy checks, including defaults and aliases. User edits go through
the same validation. A target that becomes risky before execution returns to approval.
List/search filter both sensitive paths and symlink aliases before reading any contents.
The tracked template is `.env.example`. All `.env.*` paths remain excluded from agent reads.
The legacy policy exception for `.env_example` does not apply to the new template.

### Checkpointed tool workflow

`IssueAgent.run(request, trace)` now keeps a checkpoint under `trace.run_id`. If a tool
interrupts, it returns `IssueResult(status="needs_user", approval_requests=[...])` before
calling the LLM. The host displays those requests and sends the human response to
`agent.resume(run_id, decision)`. Check `approval_requests` to distinguish tool approval
from the existing ticket-clarification flow. A completed or already-started run cannot
be restarted under the same ID, and a run with no pending interrupt cannot be resumed.

```python
from agent_system.core.trace import TraceRecorder
from agent_system.subagents.issue_agent import create_issue_agent

# llm, registry, skill and request come from the host; keep this agent for resume.
agent = create_issue_agent(llm, registry=registry, skill=skill)
result = agent.run(request, TraceRecorder("host-generated-run-id"))
if result.approval_requests:
    approval = result.approval_requests[0]
    # Invoke only after the user has actually approved this request.
    result = agent.resume(result.run_id, {
        "decision": "approve", "request_id": approval["request_id"],
    })
```

Trace snapshots are JSON data saved at node boundaries. Inject the same checkpointer
when reconstructing an `IssueAgent` to resume its saved run. These are backend Python
APIs; HTTP/UI approval controls are a separate integration from the existing read-only
triage endpoints.

The existing triage tools are read-only. To integrate another tool, register its callable
and its trusted `action_type` (`shell`, `write_file`, `edit_files`, `apply_patch`,
`delete_file`, `rename_file`, `dependency_change`, `git_commit`, or `git_push`). Unknown
types require approval. Only host code may declare a custom tool `read_only`; this is
not an input parameter that the model can set.

```python
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from agent_system.subagents.issue_agent.tools.registry import ToolRegistry

# workspace_root, run_id and rename_file are supplied by the host application.
registry = ToolRegistry(workspace_root, run_id=run_id)
registry.register("rename_file", rename_file)
graph = registry.build_tool_graph("rename_file", checkpointer=InMemorySaver())
config = {"configurable": {"thread_id": run_id}}
action = registry.action("rename_file", {"source": "old.py", "destination": "new.py"})
paused = graph.invoke({"action": action.model_dump(mode="json"), "run_id": run_id}, config)
request = paused["__interrupt__"][0].value  # JSON-serializable ApprovalRequest

# Send only a genuine human decision to this resume boundary.
done = graph.invoke(Command(resume={
    "decision": "approve", "request_id": request["request_id"],
}), config)
```

Use the same graph/checkpointer and `thread_id` when resuming. The decision protocol is:

- `{"decision": "approve"}` executes the reviewed action.
- `{"decision": "reject"}` skips the action and returns `safe_alternative="continue_read_only"`.
  All subsequent mutations/unknown commands in the same `run_id` are suppressed, including
  equivalent commands wrapped in another shell. Safe reads remain available. The journal
  preserves this restriction across registry recreation. A fresh user task uses a new run ID;
  an agent must never create one to evade a rejection.
- `{"decision": "edit", "payload": {"input": {...}, "kwargs": {}}}` replaces the complete
  tool payload. For shell tools edit `input.command`; for patch tools edit `input.diff`.
  The registered tool identity and action type cannot be changed. Edited paths and paths
  on resume are checked again; approval cannot override the hard denylist.

Include `request_id` to correlate the reply; a mismatched ID or malformed decision fails
closed. `prepare`, `approval`, and `execute` are separate graph nodes. A completed tool
call in a parent node is also retained by subgraph checkpointing when a later call pauses.
Graph control-flow exceptions propagate through the registry, trace and context skill.
A risky standalone call without a resumable parent raises `ApprovalRequired`; use the
checkpointed workflow above to handle it. The approval boundary belongs to trusted host
code, not to generated model text.

`InMemorySaver` is suitable for demos and tests in one process. For restart recovery,
provide a persistent LangGraph checkpointer. Arbitrary shell/Python execution still
requires an executor sandbox: this policy inspects declared commands and paths, not all
possible effects of dynamically generated programs. Executors must respect the pinned
root and use idempotency for recovery from crashes after external side effects.
See the [LangGraph interrupt contract](https://docs.langchain.com/oss/python/langgraph/interrupts)
for checkpoint/replay behavior.

### Audit and verification

`audit_log.jsonl` is created in the backend process's working directory by default.
`AuditLogger(path)` lets the host select a private location. Every event includes
`timestamp` (UTC), `run_id`, `action_type`, `payload`, `user_decision`,
`user_modifications`, and `executed_status`; `event_id`, `previous_hash`, and `hash`
provide replay deduplication and integrity checks. Events record pending requests,
decisions, execution start, completion/failure, hard denies and suppressed retries.

The logger uses append mode, process/thread locking, flush/fsync, and secret redaction;
it never updates earlier records. If logging or integrity verification fails, the action
does not start. The local hash chain detects inconsistent edits, not an administrator
replacing an entire journal; production retention requires protected external storage.
The runtime journal is ignored by Git and hidden from repository tools.

Run the offline demo for each decision (only temporary files are renamed):

```bash
uv run --frozen python examples/demo_security.py --decision approve
uv run --frozen python examples/demo_security.py --decision reject
uv run --frozen python examples/demo_security.py --decision edit
LLM_PROVIDER=fake uv run --frozen pytest tests/unit/test_security_policy.py tests/unit/test_hitl_gate.py tests/unit/test_audit_logger.py
```

The risky evaluation matrix in `test_security_policy.py` is also run through actual
LangGraph interrupts in `test_hitl_gate.py`. Regression tests cover forbidden access,
symlinks, edited payloads, invalid replies, rejection persistence, state preservation,
tool errors, journal tampering and concurrent appends.

### Task acceptance mapping

| Task requirement | Implementation and verification |
|---|---|
| All risky evaluation actions interrupt before running | `policy.py` plus the shared `RISKY_ACTIONS` matrix, executed through real checkpointed graphs in `test_hitl_gate.py` |
| Prohibited file access errors without prompting | Shared path checks used by all repository tools; tests cover reads/writes, shell paths, schema defaults, edits, globs, symlinks and hard links |
| Reject without bypass/retry | Persistent read-only latch in the audit journal; repeated, wrapped and alternative mutation attempts are suppressed |
| Approve without resetting workflow | Separate approval/execution nodes; tests cover `IssueAgent.run/resume`, parent node state, completed tools, instance recreation and sequential approvals |
| Apply the user's edited command/diff | Validated replacement payload is checked again and passed to the original registered executor; edits cannot change tool identity or override deny rules |
| Record all approval events and decisions | Append-only `audit_log.jsonl` with all seven required fields, replay deduplication, redaction, locking and hash-chain verification |

The module-level immutability guarantee is append-only logging with integrity detection.
OS-level WORM retention and sandboxing arbitrary executable programs are deployment
boundaries, not properties that a local Python classifier or JSONL file can guarantee.

See the [security checklist](../docs/security_checklist.md) for protected workspaces, model approval and audit examples.
