# T07 — Bug-fix loop: implementation and T03 handover

Owner: Duy. Branch: feature/uc03-bug-fix-loop. PR target: main.

## Status

This increment implements the T07 logic that can be developed with T02 and T04.
It is **not a completed end-to-end UC-03 submission**: feature/write-exec-tools
was not available on origin at implementation time.

The branch incorporates T04 commit 14a0cc2 and main/T02 commit c4fb5c2.
Merge the T04 dependency first when preparing the final T07 PR.

| Requirement | Implemented here | Remaining acceptance evidence |
| --- | --- | --- |
| LangGraph reproduce → locate → hypothesize → patch → test → decide | Yes, via typed backend port | Run against T03 tools |
| Source-backed context, search + RAG | T04 guarded tools; RAG indexes only guarded read results | Target-repo repair evaluation |
| New-file reproduction test | Validated proposal and backend call; no edits to old tests | Real pytest reproduction |
| Maximum 5 rounds, time/token limits, patch retry | Mechanism tests | Real provider/tool latency |
| BugFixReport, failed attempts, rejected hypotheses, next steps | Yes | Successful live trace |
| Large diff justification (>3 files or >100 changed lines) | Proposed and final aggregate diffs checked | Real multi-file patches |
| UC-01 fix dispatch | Explicit opt-in Python entry point | HTTP/UI integration and broader T17 routes |
| ≥40% seeded bugs resolved, 0 regression | T02 runner wired; no fabricated score | T03 adapter + live model + hidden grades |
| Tool sandbox, network isolation, test-integrity guard, HITL resume | Execution intentionally not implemented here | T03 (and T10 as applicable) |

## Modules

- backend/src/agent_system/subagents/bugfix_agent/contracts.py:
  request, configuration, hypothesis, iteration, test evidence, report.
- agent.py: bounded graph and report finalization.
- context.py: real T04 localization, guarded reads and existing hybrid RAG.
- patches.py: unified diff validation; never applies a patch or invokes a shell.
- ports.py: the boundary to the future T03 adapter.
- prompts.py: structured requests, untrusted context boundary and redaction.
- backend/src/agent_system/orchestrator/bugfix.py: opt-in routing.
- backend/evals/uc03.py: T02 preparation/hidden grading and JSON/CSV reporting.

The shared IssueTicket schema and existing chat/HTTP behavior are unchanged.
No API key or .env file is needed for mechanism tests.

## API

~~~python
from agent_system.core.contracts import IssueRequest
from agent_system.subagents.bugfix_agent import (
    BugFixAgent, BugFixConfig, BugFixRequest,
)

# workspace must already be an isolated T03 workspace, not the developer's checkout.
request = BugFixRequest(
    issue=IssueRequest(
        title="Incorrect result",
        description="Describe symptoms and expected behavior.",
        repo_path=str(workspace),
    ),
    selector=["tests/test_module.py::test_regression"],  # optional, host supplied
)
agent = BugFixAgent(llm, backend=verified_t03_adapter, config=BugFixConfig())
report = agent.run(request)
~~~

Omitting backend produces status=blocked, stop_reason=missing_t03 before an LLM,
patch or test call. It never silently installs an unsafe executor.

For routing, call process_issue_and_fix(..., confirmed=True, backend=adapter)
from agent_system.orchestrator.bugfix, or dispatch_fix(...) with an already
validated UC-01 result. Only a completed ticket with route=fix can dispatch.
Confirmation permits the workflow; it is not approval for every subsequent tool.
The dispatcher retains the run ID and records route_dispatch to bugfix_agent.

## Contract to agree with An (T03)

These are **T07 port types**, not a claim that T03 already exposes these exact
Python models. Put schema translation in a dedicated adapter after inspecting T03.

| Port | Required behavior |
| --- | --- |
| workspace_root | Absolute host-selected isolated workspace; matches request.issue.repo_path |
| run_tests(TestCommand) → TestRun | selector is a list of relative Python paths/node IDs, not a shell string; empty means full suite; respect timeout |
| apply_patch(PatchCommand) → PatchResult | Unified diff; atomic apply/rollback; timeout; policy, HITL and test-integrity guard |
| get_diff(timeout=...) → str | Whole diff since this run's starting snapshot, including newly created reproduction tests and source files |

TestRun.outcomes must use consistent **per-test IDs** and statuses passed, failed,
error, skipped or xfailed. Counts alone cannot detect a passing test that disappears.
The adapter must normalize pytest/JUnit IDs consistently across runs. T02's
grader independently verifies the pristine target baseline and hidden tests.

For a new run get_diff must be empty. A seeded T02 workspace is the run's starting
state; do not include the seed patch or original upstream differences in get_diff.
Never reset or clean a developer checkout to satisfy this precondition.

Keep all tool calls in ToolRegistry → SecurityPolicy → HITLGate. Do not supply
direct subprocess/shell callbacks as the production adapter. T03 must own:

- Path/symlink boundaries and isolated workspace lifetime.
- Atomic patch application and protection of existing tests.
- Network-disabled pytest subprocesses and timeout process-tree cleanup.
- Correct trusted approvals, audit entries and checkpoint-based resume.

Standalone ApprovalRequired currently returns needs_user and stops. It does not
auto-approve or restart a write operation. LangGraph interrupts propagate to the
host. Persisted repair resume is **pending integration**, not claimed as complete.

The shared skills/bug-fix contract remains read-only so T04's IssueAgent consumer
does not gain write permissions. T07 invokes that localization consumer during
locate; writes/tests belong to the host-injected repair backend. Extending skill
permissions for production execution requires an explicit T03 integration change.

## Stopping, evidence and reporting

- Full-suite baseline is collected before repair. A trusted host may also supply
  known baseline outcomes. Previously passing tests must remain passing; missing
  and skipped tests count as regressions.
- Existing target tests must fail before repair. Otherwise the model proposes a
  NEW tests/test_*.py file that must fail before source editing.
- Every iteration gathers fresh evidence, proposes an evidence-backed hypothesis,
  validates/applies a patch, and runs target tests and the full suite.
- Success requires target pass, original reproduced failures passing in the full
  suite, no baseline regression and a nonempty actual workspace diff.
- Unsupported/deleting/renaming patches are rejected in this increment. Existing
  test files are not editable by T07, a stricter rule than weakening assertions.
- max_iterations is configurable only within 1–5; max_patch_retries counts retries
  after the first failed patch attempt. Retry gathers fresh context.
- Token and wall-clock budgets are checked before/after operations. Each test
  timeout is capped to the remaining wall-clock budget. The LLM/client and T03
  adapter MUST enforce their own in-flight timeouts: T07 does not kill Python
  threads or claim a hard timeout for an arbitrary blocking callback.
- Provider usage is used where available; missing usage is explicitly estimated
  and is not presented as billed tokens. Cost stays null unless prices and full
  usage are available. No model prices are guessed.
- Failure leaves changes in the isolated workspace for review/discard. There is
  no implicit commit, push, PR creation or destructive workspace reset.
- Reproduction timeout/tool failure returns a controlled report. A read-only,
  separately bounded final diff retrieval is permitted after a budget stop.

## Verification

Run from backend/:

~~~bash
uv sync --frozen
LLM_PROVIDER=fake uv run --frozen pytest tests/unit/test_bugfix_agent.py tests/integration/test_bugfix_integration.py
LLM_PROVIDER=fake uv run --frozen pytest tests/unit/test_skills_framework.py tests/integration/test_skills_consumer_e2e.py
uv run --frozen python -m evals.uc03 --list
uv run --frozen python -m evals.uc03 --out /tmp/uc03-blocked.json
~~~

The last command intentionally exits 2 without an adapter. JSON/CSV show blocked
cases and null resolved_rate; this is not evidence of the ≥40% criterion.
Mechanism tests use explicit fakes, not production executors or benchmark oracles.

After T03 arrives, download the pinned T02 target using scripts/fetch_target.py,
implement/test the adapter and configure the real LLM through local environment
variables. Then:

~~~bash
uv run --frozen python -m evals.uc03 \
  --adapter your_module:create_backend \
  --out evals/reports/uc03_live.json
~~~

The trusted factory receives (workspace_path, run_id). Every bug gets a fresh
workspace. Only issue.md reaches the agent: no seed.patch, hidden_tests, metadata
answer paths or expected outcomes. grade_workspace runs after the agent returns,
in T02's separate grading directory. Reports include each agent trace and hidden
grade, resolved/regression rates, iterations, tokens and costs.

This runner's exit 0 means all selected cases were graded, not that ≥40% succeeded.
Inspect the metrics and distinguish a subset run from the full ten-bug benchmark.
T18 can reuse these metrics when its unified runner is available.

## Known pre-existing baseline failures

Before T07, the T04 + main checkout already failed two checkpoint-resume tests
because run_chat_turn dereferences turn.user_text when turn=None. A clean checkout
without a built frontend also fails the favicon endpoint test. These are tracked
separately from T07 and were not silently changed by this increment.
