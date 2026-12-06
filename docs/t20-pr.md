## Overview

Implements T20 for Phase 3. The web app displays trace events as the agent runs. Reloading the page reconnects to the same run, and the CLI can print progress as events arrive.

Closes #63.

## Changes

- Add asynchronous jobs and a replayable SSE journal with event IDs and heartbeat messages. Use polling when SSE disconnects.
- Render the latest real agent step and recent activity in chat. Preserve the T05 trace ID, saved trace, and token counters.
- Add CLI progress and an operator-run UC-03 monitor at `/?run=<id>`. Document the Vite and SSH setup for a local web app using a remote RAG backend.

## Verification

- All 158 focused backend tests passed and the frontend production build succeeded.
- Browser testing confirmed RAG citations after a mid-run reload and after an SSE disconnect activated polling.
- On server 152, the actual UC-03 graph emitted its `locate` event with scripted provider and tools. The browser rendered it in 356 ms and recovered the result after reload.
- Vite at `localhost:5173` proxied `/ask` to the Qwen embedding backend on server 152 through an SSH tunnel. The API returned HTTP 200 with a citation to `sqlparse/__init__.py`.

## Cross-PR integration check

Based on main at `40ff83d`. The new jobs reuse the trace subscription layer and route the existing confirmed web repair through the same sandbox handler. The HTTP test verified that an unconfirmed repair still returns an approval request. UC-03 streaming used a scripted tool boundary because the test host could not create the network namespace required by T03. UC-04 streaming acceptance remains pending T08.
