# T18 and T22 handoff

T18 runs the submission scope UC-01 through UC-07 and the shared T19 security checks. UC-01 uses both the T17 routing benchmark on pinned `sqlparse` and the 14 issue-triage fixtures. UC-04 includes the T08 checkpoint cases, six T09 memory cases, and the three feature-bank cases. The grader sees each completed workspace only after the feature or repair agent returns.

T22 reads completed report files, displays per-use-case metrics and changes between runs, and lists pending approvals across sessions. It sends the decision to the existing approval endpoint with the request's session and run IDs. The history uses verified audit metadata.

## Run and compare

From `backend/`:

```sh
uv sync --frozen
uv run python -m scripts.fetch_target
RAG_EMBEDDER=hash uv run python -m evals.run --all --offline --note "Baseline · hash"
RAG_EMBEDDER=hash uv run python -m evals.run --suite uc01 --offline
uv run python -m evals.compare evals/reports/report_<baseline>.json evals/reports/report_<current>.json --out evals/reports/comparison
```

Replace `<baseline>` and `<current>` with the printed run IDs before executing the comparison. Use `--out <directory>` to choose a different report directory, and point the server's `EVAL_REPORT_DIR` at the same directory. The runner exports JSON, CSV and Markdown. It exits with code 1 when any selected suite fails or is blocked. The comparator reports passed cases that regressed or disappeared, deltas for measured metrics, and provider or target changes.

For the live bank runs, set `LLM_PROVIDER`, `LLM_MODEL`, `LLM_BASE_URL`, and `LLM_API_KEY` in the shell or private environment configuration, then run:

```sh
uv run python -m evals.run --all --live --note "Live model and hidden-test grading"
```

T03 needs Linux network namespaces for its write/test workflow. Validate the host with `unshare -rn true`. Offline reports grade deterministic workflow and retrieval cases and mark model-dependent edits to the issue bank blocked. Missing token or price measurements are stored as JSON null. Treat latency deltas across different machines as descriptive.

## Start the dashboard

```sh
# From the worktree root
npm --prefix frontend ci
npm --prefix frontend run build
cd backend
LLM_PROVIDER=fake uv run python -m agent_system.interfaces.server
```

Use `/eval` and `/approvals` from chat. Direct routes are `/?workspace=evaluations` and `/?workspace=approvals`. The server reads `backend/evals/reports/` and the default audit log in its working directory. Set `AGENT_AUDIT_LOG` to use a dedicated shared journal for the default audit writers and dashboard.

| Task | Main files |
|---|---|
| T17 integration | `backend/evals/uc01_routing.py`, `backend/evals/datasets/uc01_sqlparse.jsonl`, `backend/src/agent_system/orchestrator/issue_routes.py` |
| T18 | `backend/evals/run.py`, `compare.py`, `uc04_tasks.py`, `usage.py` |
| T22 | `backend/src/agent_system/interfaces/dashboard.py`, `server.py`, `frontend/src/components/Dashboard.tsx`, `main.tsx`, `api.ts`, `styles.css` |

```sh
uv run pytest tests/integration/test_uc01_routing.py tests/integration/test_eval_dashboard.py tests/unit/test_submission_evals.py tests/unit/test_server.py tests/unit/test_audit_logger.py
```

## Recorded comparison

See [the three T18 evidence reports](evidence/t18/README.md) for the hash baseline, Qwen candidate, and expanded checkpoint checks. The dashboard can load those reports directly after copying them to `backend/evals/reports/`.
