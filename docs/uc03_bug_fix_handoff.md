# T07 — UC-03 bug-fix agent and T03 integration

Owner: Duy. Branch: `feature/uc03-bug-fix-loop`. PR target: `main`.

## Integrated dependencies

- T02/main and T03 merged through `origin/main` at `172de59`.
- T04 synchronized to `3f4f819`.
- Both T03 and T07 use locked `unidiff==1.0.1`; T04 retains PyYAML.

T07 now supplies a production `T03RepairBackend`. Mechanism tests, real tool
integration tests, and live model benchmark results are separate evidence. A
working adapter does not by itself establish the 40% benchmark threshold.

## Workflow

`reproduce → locate → hypothesize → patch → test → decide`

1. Capture an empty **run-relative** diff and collect full-suite baseline outcomes.
   A seeded bug is the starting state, not an agent change.
2. Reproduce with a supplied selector or existing suite. If necessary, propose a
   **new** `tests/test_*.py` file and require it to fail before changing source.
3. Use the T04 `bug-fix` localization skill, then bounded guarded reads and hybrid
   AST/vector retrieval. At most 32 files / 300,000 characters enter the temporary
   index; only retrieved excerpts reach the model. No raw filesystem indexing.
4. Validate structured root-cause hypotheses against observed source paths and
   line ranges. Refresh context between repair attempts.
5. Validate the unified diff and call the actual T03 `apply_patch` through registry,
   policy and HITL. Existing test files, deletion/rename, binary changes, unsafe
   paths and Git metadata edits are rejected.
6. Run targeted tests and the full suite through T03. Previously passing tests
   that fail, disappear, skip or xfail count as regressions; new failures count too.
7. Success requires reproduced failures to pass, target pass, no detected
   regression, and a complete actual diff including generated reproduction tests.

`max_iterations` is constrained to 1–5. Patch retries, token/time budgets and test
timeouts are configurable. Proposed and final diffs exceeding **3 files OR 100
changed lines** need `size_justification`. Temporary HTTP 429/5xx errors receive at
most two retries, within the remaining time budget. The built-in HTTP client caps
each call's timeout to the remaining run budget. On HTTP 429 the agent waits
10 and 20 seconds before its two retries, or longer when the server supplies a
Retry-After header. If that delay exceeds the remaining budget, or all attempts
are throttled, the report records blocked / provider_rate_limited. The benchmark
counts these cases separately and keeps them in the resolution denominator.

The host numbers the retrieved source lines. The model can request a focused
lookup in up to three files from the guarded index before diagnosing a failure.
The adapter preserves relative pytest frames from files present in the initial
workspace snapshot. Later attempts can read the exact failing public test and
review a rejected hunk. Generated reproduction modules use a host-built diff.
For one or more edits the host constructs unified hunks from observed line ranges
and replacement text, validates their coordinates, and checks Python syntax in
memory for newly added modules and fully indexed, previously parseable modules.
T03 still enforces policy and applies the resulting diff.

A public issue can narrow write access with a `forbidden_edit_files` declaration
containing a JSON array of relative paths. The host checks reproduction patches,
source patches and the final diff against that constraint. A diagnosis requiring
only frozen files stops with `file_frozen` and records the proposed correction
for when the freeze is lifted. UC-03 includes ten repairable cases and a deliberately
frozen lexer variant (`bug-011`). A controlled failure is reported separately from hidden-test fixes.

A timeout of a newly added reproduction test after a completed baseline is
recorded as reproduction evidence. The agent can then diagnose and patch the
source. Verification reruns the same selectors and the full suite. All selected
test IDs must pass in both runs, with no baseline regression. A baseline or
post-patch timeout still stops the run.

### Reproduction and retry behavior

The baseline still runs first. If there is no failing test, the host checks the
draft module and its selectors before any write. A collision with an existing
test filename gets a fresh name under `tests/`. Invalid syntax, missing test
functions, and simple mismatches between parameter names and the test signature
are returned to the model for correction. On retry the model can supply a JSON
array of source lines. For multiple assertions or parametrized cases, a separate
model call checks expected behavior against the issue. This check uses the same
token and time budgets as the rest of the run. A collection error in a newly
generated module alone does not establish a product defect.

For a reported hang, the generated test calls the function directly. T03 enforces
the same deadline on both focused runs, capped at eight seconds or the configured
test limit if lower. The baseline and full suite retain their configured limit.

When the focused tests pass but the full suite regresses, the next diagnosis
includes the failing suite outcomes, affected public tests and current source.
A caught Python name error can supply up to five identifiers from pytest output.
The host looks up import lines only in guarded source buffers. For adjacent loops
that repeat the same write during and after validation, a model decision can
select a candidate that removes the premature write. The host checks the diff,
applies it in the sandbox and reruns both test stages.

Only verified repairs enter automatic review. Failed drafts remain available for
inspection. On `iteration_limit`, the report identifies the last error or affected
tests where available. On `invalid_reproduction`, inspect the draft validation
message or collection error. Neither status authorizes applying the diff.

## Production adapter

`backend/src/agent_system/subagents/bugfix_agent/backend.py`

| T07 port | T03 integration |
| --- | --- |
| `run_tests(TestCommand)` | Calls registered `run_tests`, preserving per-test JUnit IDs and statuses |
| `apply_patch(PatchCommand)` | Calls registered `apply_patch` with the assertion-bypass flag disabled |
| `get_diff(timeout=...)` | Calls registered read-only `git_diff` backed by a guarded host snapshot |

The snapshot consumer replaces native Git diff **only in the adapter's bound
registry**, because native Git diff omits untracked files and compares against Git
history rather than a seeded run's starting state. It does not stage or commit.
It rejects oversized/unrepresentable diffs instead of silently truncating them.
Snapshot limits are 5,000 files, 2 MB per file and 32 MB total; sensitive files and
repository metadata are excluded. Symlink files fail closed.

Small additive T03 contract changes preserve existing callers:

- `RunTestsInput.selector` accepts a string, list of selectors, or `None`.
- Test timeout accepts positive fractional seconds.
- `RunTestsOutput.outcomes` adds per-test `passed`, `failed`, `error`, `skipped`,
  `xfailed` evidence. Targeted/full-suite IDs use the same explicit pytest root.
- `require_network_namespace` enables fail-closed OS network isolation;
  `network_isolated` records whether a namespace was available.
- Sandbox copies exclude denylisted host credentials before execution.

The production T07 adapter requires a working Linux `unshare -rn` namespace.
On unsupported hosts it refuses test execution. The socket-only compatibility
fallback in T03 is not represented as equivalent OS isolation. On Windows, use
WSL with network namespace support. Timeouts terminate the pytest process group.
This is T03's workspace/network execution boundary, not a general-purpose
filesystem/container sandbox against arbitrary hostile native programs.

## Approval and routing boundaries

`dispatch_fix(...)` and `process_issue_and_fix(...)` remain explicit opt-in Python
entry points. A completed UC-01 `fix` ticket and confirmation are required. The
run ID and routing trace are preserved. Confirmation does not approve subsequent
risky tool operations. Other routes and HTTP/UI integration belong to T17.

The shared `skills/bug-fix/SKILL.md` remains read-only for T04 consumers; the host
injects repair capabilities separately. Do not widen IssueAgent's permissions.

A standalone approval request returns `needs_user` and stops without applying the
pending change. LangGraph interrupts propagate to a checkpointed host. This T07
entry point does **not** provide a persisted repair-session resume API. Workflow
approval/UI coordination belongs to T10/T17; restarting a run is not approval or
resume. Do not auto-approve operations in the benchmark adapter.

## Run locally

From `backend/`:

```bash
uv sync --frozen
# Deterministic model, REAL T03 patches/pytest in a fresh copy; no API key:
LLM_PROVIDER=fake uv run --frozen python -m examples.demo_bugfix
```

The demo prints the preserved isolated workspace and JSON report locations.

For a real issue, configure `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, and
`LLM_API_KEY` locally; never commit credentials. Then:

```bash
uv run --frozen python -m examples.demo_bugfix \
  --repo /absolute/path/to/source-repo \
  --title 'Describe the defect' \
  --description 'Reproduction steps and expected behavior' \
  --out /tmp/bugfix-report.json
```

The source checkout is copied with T03 `Workspace.create`; only the copy is
modified. Failed runs preserve their isolated result for inspection. There is no
implicit reset, commit, push or PR creation.

For direct Python use, the host must prepare the isolated workspace first:

```python
from agent_system.subagents.bugfix_agent.backend import T03RepairBackend
from agent_system.subagents.bugfix_agent import BugFixAgent, BugFixRequest

backend = T03RepairBackend(workspace, run_id)
report = BugFixAgent(llm, backend).run(BugFixRequest(issue=issue_request))
```

`issue_request.repo_path` must equal the backend root. The constructor snapshots
that root as the initial state; it must never be reconstructed midway through a
repair to hide prior changes.

## Live benchmark

Prepare the pinned T02 target using `scripts/fetch_target.py` if not already
cached. Configure the real model, then run:

```bash
uv run --frozen python -m evals.uc03 --list
uv run --frozen python -m evals.uc03 --t03 --out /tmp/uc03-live.json
```

Optional arguments: `--case bug-001`, `--test-timeout 30`, `--time-limit 600`,
`--max-tokens 60000`. `--adapter module:function` remains available for trusted
host adapters. With neither `--t03` nor `--adapter`, the runner explicitly reports
blocked and exits 2.

Each case uses a fresh T02 workspace. Only the user-facing issue and repository
source reach the agent; no seed patch, hidden test or answer metadata is passed.
Grading runs after the agent returns, in T02's separate grader workspace.
JSON/CSV reports are saved incrementally, including API/execution failures.

Resolution is determined by hidden grading, not self-reported agent success.
Metrics include resolution rate, regression rate among reported successes,
average iterations, tokens, estimated tokens and cost. Cost remains `null` when
provider pricing/usage is unavailable; it is not presented as zero-cost usage.
The runner's exit 0 means selected cases were graded, **not** that acceptance was
met. Inspect all eleven cases: at least five must resolve to meet 40%, and reported successful
repairs must have zero regressions. A subset run cannot establish acceptance.

## Verification

```bash
LLM_PROVIDER=fake uv run --frozen pytest \
  tests/unit/test_bugfix_agent.py \
  tests/integration/test_bugfix_integration.py \
  tests/integration/test_bugfix_t03.py \
  tests/unit/test_run_tests.py tests/unit/test_workspace.py
LLM_PROVIDER=fake uv run --frozen pytest -q -o addopts=''
LLM_PROVIDER=fake uv run --frozen python -m evals.runner --output-dir /tmp/uc01-eval
```

The new integration suite executes real T03 tools for successful repair, generated
reproduction, regression prevention, controlled failure, hanging tests, assertion
protection, symlink boundaries, Git metadata protection, HITL, per-test evidence,
network-isolation failure and complete diff reporting. Scripted model tests are
mechanism evidence, never live benchmark scores.

Known baseline issues before this integration: two checkpoint/chat tests fail
when `turn=None`; a clean checkout without built frontend assets fails the
favicon endpoint test. Verification evidence records actual integrated results
separately rather than silently marking these tests passed.

## Recorded evidence

See [integration verification](evidence/t07_t03_verification_2026-11-23.md) and
[real-tool scripted demo](evidence/t07_t03_demo_2026-11-23.json). The latter is
explicitly mechanism evidence, not a live model benchmark score.

T04 remains a branch dependency: merge its PR before reviewing the final T07 diff
against `main`, so T04 implementation files do not obscure the T07 changes.

On 2026-11-23 the live UIT model repaired `bug-004` using the production T03
adapter. The grader recorded two passing hidden tests and no regressions. The
retriever now keeps complete methods when splitting oversized chunks and gives
priority to definitions explicitly named in the issue. A repair can quote exact
source lines and their replacements. T07 builds the unified diff and applies it
through the existing policy checks. This run covers one of the ten seeded bugs.
[Live result and applied diff](evidence/t07_bug004_live_2026-11-23.json)

### Full live run on the November 23 implementation

At commit `6c0c8b5`, the production T03 adapter and UIT `gemma-4-26b`
ran all ten issues with a fresh workspace per issue and the independent T02
grader. Five issues resolved (001, 002, 003, 008, 009), exceeding the 40%
threshold. All four agent-reported successes had zero grader regressions.
For 009 the grader verified both hidden tests and no regressions, even though
the agent stopped on a model timeout. Cases 004, 005 and 006 exhausted the
token budget. Case 007 stopped on a model timeout. For 010 the agent reproduced
the issue and respected the file freeze. This controlled failure counts in the
ten-case denominator. The fake-provider backend suite had 975 passes and the
same three failures as the recorded main baseline. All 103 targeted tests passed.

[Per-case results and verification settings](evidence/t07_live_6c0c8b5_2026-11-23.json)

### Verified repair run on `8cc6e33`

The T02 grader processed all ten cases in one live run with UIT `gemma-4-26b`
and the T03 production adapter. The agent reported verified success for 001
through 009. All nine passed independent grading, including all 22 hidden tests
for those cases. The grader found zero regressions and zero integrity violations
across the ten workspaces. For 010 the agent diagnosed the frozen lexer, stopped
after one iteration with `file_frozen`, and left the frozen source untouched.
This gives **9/10 (90%)** against the T07 threshold of 40%.

The host now supplies cited option reads, call arguments, and per-test traceback
locations. It can construct small edits from observed Python syntax, including
initializing a missing group and extending an existing collection. Candidate
edits pass through the same path, freeze, syntax and T03 guards. The agent runs
the target tests and the full suite before reporting success.

This run used a 90,000-token budget per case, at most five iterations, a
600-second case deadline, a 30-second pytest timeout and a 120-second provider
request timeout. Mean iterations were 1.1. UIT reported 113,091 input tokens and
3,663 output tokens. No provider price was configured.

To repeat this historical run, check out `8cc6e33` on Linux, prepare the target cache and set `LLM_PROVIDER=openai_compatible`,
`LLM_MODEL=gemma-4-26b`, `LLM_BASE_URL=https://llm.uit.edu.vn/gemma/v1` and
`LLM_API_KEY` in the local environment. The command used for this run loads the
host configuration and removes the key from the environment inherited by pytest.
Run from `backend/`.

```bash
LLM_TIMEOUT_SECONDS=120 uv run --frozen python -c 'import os; from evals.uc03 import main; os.environ.pop("LLM_API_KEY", None); raise SystemExit(main())' \
  --t03 --max-tokens 90000 \
  --case bug-008 --case bug-005 --case bug-002 --case bug-009 --case bug-004 \
  --case bug-007 --case bug-006 --case bug-001 --case bug-003 --case bug-010 \
  --out evals/reports/uc03-live.json
```

The fake-provider backend suite passed 987 of 990 tests. All 114 tests in the
five T07/T03 verification modules passed. The three failures match the recorded
main baseline (two checkpointer tests and the favicon endpoint test).

[Per-case grades, model settings, backend verification and raw report checksum](evidence/t07_live_8cc6e33_2026-11-23.json)

### Live results on the revised T02 bank (`90b9810`)

Starting with this revision, `bug-010` permits the lexer repair. The former
frozen scenario is preserved as `bug-011`, using the same defect and hidden
assertions. The default UC-03 run grades all eleven cases. The repairable subset
consists of `bug-001` through `bug-010`.

Two independent live runs used UIT `gemma-4-26b`, the T03 adapter, fresh workspaces,
and a 90,000-token ceiling per case. Both used the standard T02 grader.

| Trial | Repairable cases resolved | Full bank resolved | Frozen control | Regressions on reported successes |
| --- | --- | --- | --- | --- |
| First | 9/10 | 9/11 | `file_frozen` | 0 |
| Second | 10/10 | 10/11 | `file_frozen` | 0 |

In the first trial `bug-008` reached its five-round limit. In the second trial
all 23 hidden tests for the ten repairable cases passed. Both trials repaired
`bug-010` and left the frozen lexer untouched in `bug-011`. The T02 reference
validator verified all 14 entries, including the three features. The full
backend suite passed all 991 tests with the fake provider.

[Per-case results, run order and settings for both live trials](evidence/t02_revised_live_90b9810.json)
