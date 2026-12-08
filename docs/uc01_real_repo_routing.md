# T17 · UC-01 on the pinned sqlparse repository

The issue agent returns its existing `IssueTicket`. To run the selected branch, call `dispatch_ticket(request, triage, llm=client, confirmed=True)` or use the issue-agent CLI. The default CLI invocation returns triage only. From `backend/`, prepare the locked environment and target checkout:

```sh
uv sync --frozen
uv run python -m scripts.fetch_target
```

For interactive confirmation, replace `/path/to/sqlparse` with the checkout path printed by the fetch command:

```sh
uv run issue-agent -t "How does sqlparse.split work?" -d "Explain how it separates statements." --repo /path/to/sqlparse --confirm-route --json
```

Use `--dispatch` to approve the route in advance. An outstanding triage tool approval takes precedence. Blank input or EOF at the route prompt leaves execution pending.

| Ticket route | Result |
| --- | --- |
| `answer` | Calls T06 on the selected checkout. The outcome includes its answer and validated source citations when available. |
| `fix` | Calls T07 with the T03 backend in a disposable copy. The outcome carries its repair report, stop reason, and any proposed diff. |
| `implement` | After confirmation, delegates to T08 through `dispatch_implement`. The `task` field contains the durable task ID, plan, status, proposed diff, and any approval requests. Inspect with `issue-agent task-status <task_id>` or continue with `issue-agent resume <task_id>`. |
| `ask_user` | Returns the outstanding clarification questions. |
| `reject` | Returns the ticket summary and records rejection. |

## Reproduce the acceptance run

From `backend/`, run the six annotated cases in `evals/datasets/uc01_sqlparse.jsonl`. The runner checks the target revision and working tree before triage. For live mode, supply `LLM_API_KEY` locally in the process environment.

```sh
LLM_PROVIDER=fake uv run python -m evals.uc01_routing
LLM_PROVIDER=openai_compatible LLM_BASE_URL=https://llm.uit.edu.vn/gemma/v1 LLM_MODEL=gemma-4-26b RAG_EMBEDDER=hash uv run python -m evals.uc01_routing --live
LLM_PROVIDER=fake uv run pytest tests/integration/test_uc01_routing.py
```

The hash embedder performs local retrieval with the locked dependencies. Live triage and answer generation use the configured chat provider. The CSV records type, route, schema, path checks, downstream status and repair stop reason per case. The gate requires at least 80% type accuracy and valid schema, paths and routing for every case. For `fix`, a T07 start event and repair report establish dispatch. The supplied crash report exercises routing on the clean target. The separate integration test exercises a reproducible defect, checks the resulting patch and verifies that the source checkout is intact.

For `implement`, the gate checks both the parent handoff and entry into the actual child planning node. The CSV reports downstream status separately. A routed task may still be blocked, require approval, or fail during execution. The parent trace identifies the child run, and the exported feature sample lists the nodes it reached.

The [T08 integration live CSV](evidence/live_eval_2026-12-08.csv) and [sample traces](../traces/samples/uc01/2026-12-08/) share run IDs. The [earlier run](evidence/live_eval_2026-12-07.csv) tested the pre-T08 fallback. The samples retain event names and routing metadata. Use `--out` and `--traces` to keep independent evaluation runs in separate locations.

On 2026-12-08, UIT Gemma classified and routed all six cases correctly. For the formatter issue, T08 created a three-step plan and stopped at the first step with `patch_conflict`. The stack-trace issue reached T07 and ended with `not_reproduced`. The dedicated integration suite also exercises a completed feature, its persisted diff, and recovery of the task ID after a provider outage.
