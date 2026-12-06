# T07 / T03 integration verification — 2026-11-23

## Delivery status

T03 is integrated and real patch/test execution is available. **T07 live
acceptance is not complete.** The full live trial resolved 0/10 cases; nine runs
ended on provider HTTP 429 and one on the intended hanging-test timeout. The
final-code retry of bug-001 also ended on HTTP 429. This is not evidence that the
required >=40% resolution or zero-regression benchmark criteria have been met.

Dependencies: `origin/main` / T03 at `172de59`, T04 at `3f4f819`.

## Automated verification

Environment: Linux/WSL, Python 3.13.16, pytest 9.2.0, `uv sync --frozen`,
`LLM_PROVIDER=fake`. The full run used a Linux source snapshot whose 162 tracked
backend Python/dependency and skill files were checked against the delivery.
See [machine-readable summary](t07_test_summary_2026-11-23.json) for the source
fingerprint, failure names and UC-01 metrics.

| Check | Result |
| --- | --- |
| T07 unit + integration suites | **71 passed** (47 unit, 11 existing integration, 13 real T03 integration) |
| T07 + run_tests + workspace groups | **82 passed** |
| Full backend suite | **954 passed, 3 failed, 0 skipped** / 957 total |
| UC-01 offline evaluation | **14/14 passed**, type accuracy **11/11** |
| Real T03 demo with scripted model | **success / verified**, actual source diff and passing pytest |
| Frozen dependency installation | Passed |
| Delivery whitespace / supplied-credential checks | Passed |

Commands from `backend/`:

```bash
uv sync --frozen
LLM_PROVIDER=fake uv run --frozen pytest -q -o addopts='' --tb=short
LLM_PROVIDER=fake uv run --frozen python -m evals.runner --output-dir /tmp/uc01-eval
LLM_PROVIDER=fake uv run --frozen python -m examples.demo_bugfix
```

### Existing baseline failures

All three failures were separately reproduced against `origin/main` at `172de59`:

- `test_chat_checkpoints_every_node_and_isolates_threads`
- `test_issue_clarification_resumes_saved_interrupt`
  - Both dereference `turn.user_text` when `turn=None`.
- `TestRepoExplorer.test_http_favicon_endpoint`
  - Clean checkout lacks the built frontend favicon asset (404 instead of 200).

No additional full-suite failures were observed. These baseline failures remain
unfixed; this document does not describe the full suite as entirely passing.

## Real-tool evidence

The [scripted-model demo report](t07_t03_demo_2026-11-23.json) contains an actual
`calc.py` patch, baseline/repaired pytest results, source citations and trace.
The model is explicitly **FakeLLM**; patches and pytest use real T03 tools.

The integration suite also covers new reproduction tests, regression prevention,
controlled unsolved runs, real timeouts, existing-test protection, symlink escape,
Git metadata protection, HITL approval, stable per-test IDs, unavailable network
namespaces and refusal to truncate a diff. A regression test preserves the names
of newly created reproduction tests even when their execution times out.

## Live model attempts

Provider: UIT OpenAI-compatible endpoint. Model: `gemma-4-26b`.

The [10-case trial CSV](t07_live_attempt_2026-11-23.csv) records actual hidden
grades, stop reasons, iterations, tokens and durations. It was collected during
integration, before the final citation-format and timeout-report refinements.
The [final-code probe](t07_final_live_probe_2026-11-23.json) separately records the
subsequent bug-001 retry. Do not combine these trials into a claimed successful
final-code benchmark.

Full trial metrics:

- Attempted/graded: 10/10.
- Resolved: **0/10**.
- Nine terminal provider HTTP 429 errors (concurrency limit).
- One controlled `test_timeout` on bug-009.
- Mean iterations: 1.0.
- Prompt/completion tokens: 30,905 / 1,674.
- Regression rate among reported successes: **unavailable**, because no repair
  was reported successful.
- Cost: **unavailable**; no provider price was configured.

The trial includes some successful model responses, but API interruptions
prevented completion of repair workflows. It does not establish repair accuracy.

## Acceptance remaining

Re-run the full benchmark with an available endpoint and the final code:

```bash
uv run --frozen python -m evals.uc03 --t03 --out /tmp/uc03-live.json
```

- [ ] At least 4/10 seeded bugs resolve under hidden grading.
- [ ] Repairs reported successful have zero regressions under hidden grading.
- [ ] Attach final-code live reports/traces demonstrating those criteria.

A subset probe or scripted model cannot close these items. Keep credentials in
local environment variables; no real API key or `.env` file is part of delivery.
