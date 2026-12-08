# UC-04 Long-term repository memory (T09)

The agent remembers conventions of a repository between sessions, lets you see, edit and delete them, and gives them to later sessions as **untrusted reference data**.

## What is stored

`<repo>/.agent_memory/repo_conventions.json` (git-ignored). Each entry has `key`, `value`, `source_run_id` and `created_at`. Files written in the earlier flat `{key: value}` format are still read; the first write upgrades them.

Limits: 50 entries, keys up to 64 characters, values up to 400 characters, and at most 2,000 characters of memory in any prompt (newest whole entries first; an entry that does not fit is skipped, never cut).

## What is learned

After a feature task **completes**, `feature_agent.conventions.extract_conventions` records only what can be observed in the original repository. It never reads the issue text.

| Key | Evidence |
|---|---|
| `test_command` | The task's step tests actually ran and passed (`pytest -q`) |
| `lint_command` | A configured linter in `pyproject.toml`, `setup.cfg`, `tox.ini`, `.flake8`, `ruff.toml` or `.pylintrc` |
| `naming` | At least 90% of non-test functions are `snake_case` (3 or more) and/or all classes are `PascalCase` |
| `logging` | Non-test code imports `logging` and contains no `print(` call |

No evidence, no entry. A failed or interrupted task learns nothing.

## How it is used

- Triage (`graph.py`) puts the memory in the `repo_context` block, which the system prompt marks as untrusted data.
- The feature agent loads the memory once when a task starts and places it in the planner and step prompts as `repository_memory`. It is stored in the plan, so a resumed task sees the same conventions.
- Every value passes through `neutralize_skill_delimiters`, so text such as `</feature_data>` cannot close the data block, and secrets are redacted. A hostile entry changes neither the route nor the plan (`tests/unit/test_repo_memory.py`, eval case `malicious-memory-stays-data`).

## See, edit and delete

```bash
uv run issue-agent memory list -r <repo>
uv run issue-agent memory set naming snake_case -r <repo>
uv run issue-agent memory delete naming -r <repo>
uv run issue-agent memory clear -r <repo>
```

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/memory?repo_path=` | `{repo_path, entries}` |
| `PUT` | `/api/memory` | `{repo_path, key, value}`; recorded with source `manual` |
| `DELETE` | `/api/memory?repo_path=[&key=]` | One entry, or all entries without `key`; `404` for an unknown key |

Web UI: open `/?memory=<repo_path>` for the Memory screen (list, add or edit, delete one, clear all).

## Evaluation

`PYTHONPATH=. uv run python -m evals.uc04_memory` runs six cases. Session 1 completes a task, and session 2 runs in a **new process** and prints its planner prompt. The cases check reuse without any reminder, forgetting after `clear` or `delete`, no learning without evidence, no learning from issue text, and hostile memory staying inside the data block with an unchanged plan.
