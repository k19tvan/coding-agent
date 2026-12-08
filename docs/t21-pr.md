## Overview

Implements T21 for Phase 3, rounds 3–4. The web app shows repair diffs and read-only review findings at their cited lines. The UC-04 task view shows the saved plan and resumes a checkpoint. Repository Memory shows the conventions learned by completed runs.

Closes #70. Supersedes #71.

## Changes

- Connect `/review` and Review patch to the T11 reviewer through the T20 job API. Store the verdict and a redacted diff in the chat history. Show inline findings in unified and split mode and open their source lines in Code Workspace.
- Add `/plan [task ID]` to start or open a feature task. Show the goal, constraints, acceptance criteria, step progress, conventions, and diff. Use T08 checkpoints across reload and guard concurrent HTTP writes to the same task.
- Connect `/memory` to the T09 view. Display the convention's source run and timestamp and refresh the list after saving or deleting entries.

## Verification

- The frontend production build passed. Chromium on server 152 verified T11 findings in both diff modes, source highlighting at `series.py:10`, memory save and deletion, and the plan at a 390 px viewport.
- The browser scenario used the actual T08 graph and SQLite checkpoints with a scripted planner, proposer, and test backend. It reloaded a task blocked at step two, resumed from the checkpoint, and verified that each step changed the workspace once. The next task loaded a convention learned by the completed run and displayed in Memory with its source run.
- From `backend/`, run `uv sync --frozen` and `LLM_PROVIDER=fake RAG_EMBEDDER=hash uv run pytest tests/integration/test_t21.py tests/integration/test_khoi_http.py tests/integration/test_bugfix_t03.py tests/unit/test_feature_agent.py tests/unit/test_feature_interfaces.py tests/unit/test_feature_plan.py tests/unit/test_repo_memory.py tests/unit/test_reviewer_agent.py tests/unit/test_server.py`. From `frontend/`, run `npm ci` and `npm run build`.
- Run the browser fixture with `deploy/browser-t21-server.py` and `deploy/browser-t21.cjs` using the built frontend. Set `T21_FIXTURE_ROOT` to an isolated runtime folder for checkpoints and workspaces. The browser script uses `DEMO_RUNTIME` for Playwright, its Chromium cache, test repositories, and screenshots.

## Cross-PR integration check

Integrated with [main at `9ab2d9a`](https://github.com/se373agenticengineering/nhom-20/commit/9ab2d9a5d6f20ba1421cdefddf5ca4523f1b2cf7). T09 [#73](https://github.com/se373agenticengineering/nhom-20/pull/73) entered main through T08 [#72](https://github.com/se373agenticengineering/nhom-20/pull/72). Resolved the conflicts in the shared server and stylesheet and kept the merged task and memory APIs. The review and repair flows use the merged T07, T11, and T20 contracts.
