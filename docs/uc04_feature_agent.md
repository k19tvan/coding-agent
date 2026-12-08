# UC-04 Feature agent: plan, execute, resume (T08)

`agent_system.subagents.feature_agent` turns a feature request into a bounded plan and implements it one step at a time. It works in a **persistent copy** of the target repository, so the source repository is never modified, and every task survives a process kill.

## Flow

`plan_task -> select_step -> propose_step -> apply_step -> verify_step -> (select_step | finalize)`

- **Plan**: `TaskPlan` holds `goal`, `constraints`, `acceptance_criteria` and 1-8 `PlanStep`s (`id`, `title`, `files`, `status` in `todo|doing|done|failed`, `result`, `tests`). The three contract fields are frozen after planning; a changed contract fails the task with `plan_modified`.
- **Propose**: the model returns whole-file edits restricted to `step.files`; they are converted into a unified diff, validated (no edits to existing tests, no deletions/renames) and **recorded in the step before it is applied**.
- **Apply / verify**: the diff is applied through the T03 sandbox and the suite runs. A step is `done` only when there are no regressions against the baseline and the step's required tests pass.
- **Idempotency**: on resume, each recorded hunk is compared with the workspace. Applied files are skipped, so a step interrupted after writing some files applies only the rest and never duplicates an edit.
- **Context**: when history exceeds the policy threshold, it is replaced by a validated five-section summary (`context_compacted` trace event).

## Durability

The graph is checkpointed with `SqliteSaver` using synchronous durability (`thread_id` = task id). Human-readable mirrors live in `<workspace>/.agent_memory/tasks/<task_id>/`:

- `task_state.json`: plan, step statuses and context summary (atomic write)
- `progress.log`: append-only, secret-redacted lines

Statuses: `completed`, `failed`, `blocked` (provider outage or rate limit, resumable), `needs_user` (tool approval required), `running`. Finished tasks are returned unchanged by `resume`.

Workspaces default to `.agent_memory/workspaces/<task_id>` (`AGENT_TASK_WORKSPACES` overrides it); checkpoints use `AGENT_CHECKPOINT_DB`.

## Entry points

```bash
uv run issue-agent implement -t "Add a power function" -r <repo> --task-id power-1 [--json]
uv run issue-agent resume power-1
uv run issue-agent task-status power-1
```

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/tasks` | `{title, description?, repo_path, task_id?, acceptance_criteria?}` runs the task, returns `FeatureTaskReport` |
| `GET`  | `/api/tasks/<id>` | Saved plan, step statuses and workspace |
| `POST` | `/api/tasks/<id>/resume` | Continue from the last checkpoint |

Python: `FeatureAgent(llm).start(request, task_id)`, `.resume(task_id)`, `.status(task_id)`; orchestrator route: `orchestrator.feature.dispatch_implement` (requires a confirmed `implement` ticket).

Exit codes: `0` completed, `1` bad input or unknown task, `2` blocked or needs user, `3` failed, `4` backend unavailable.

Known limitation: an existing empty file cannot be extended through a diff; the proposer asks for another file.
