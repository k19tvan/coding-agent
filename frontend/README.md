# Frontend

React + TypeScript + Vite web console. It talks to the backend only through `/api/*`.

## Develop

Requires Node 20+. Run the backend first, then the dev server:

```bash
# Terminal 1 — backend API (from backend/)
LLM_PROVIDER=fake uv run issue-agent-server  # http://127.0.0.1:8000

# Terminal 2 — Vite dev server with hot reload (proxies /api to :8000)
cd frontend
npm install
npm run dev                                    # http://localhost:5173
```

If the terminal shows `http proxy error ... ECONNREFUSED 127.0.0.1:8000`, the backend (terminal 1)
isn't running.

## Develop against a remote RAG backend

If the remote HTTP backend listens on port 8012, map it to the Vite proxy's default local port 8000:

```bash
# Terminal 1
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8000:127.0.0.1:8012 <user>@<host>

# Terminal 2, from the repository root
npm --prefix frontend ci
npm --prefix frontend run dev
```

Open `http://localhost:5173`. The dev server forwards `/api` through the tunnel, including the RAG request and the run event stream. The repository entered in the web app must be a path on the backend host. Keep the SSH session open while using the app.

If local port 8000 is occupied, map local port 18012 instead and start Vite with `VITE_API_BASE_URL=http://127.0.0.1:18012 npm --prefix frontend run dev`. The tunnel and dev server can run manually without a CI/CD workflow.

## Build

```bash
npm run build      # type-checks, then writes to dist/ (not committed)
```

When `frontend/dist` exists, the backend serves it at `/`, so a single process runs the whole app.

## Structure

```text
src/
├── main.tsx              entry point
├── App.tsx               app state: chat sessions, backend status, repo path
├── api.ts                typed fetch helpers for /api/*
├── types.ts              API response types
├── styles.css            styles + bundled Exo 2 font (SIL OFL)
├── fonts/                Exo 2 woff2 files
└── components/
    ├── ChatView.tsx      message thread, starter prompts, input box, repo path field
    ├── AgentTrace.tsx    collapsible, human-readable agent trace + live run progress
    ├── Markdown.tsx      lightweight Markdown renderer with clickable file citations
    ├── Sidebar.tsx       date-grouped session list, new/delete chat, backend status
    ├── TicketCard.tsx    issue ticket rendering
    └── ui.tsx            Badge
```
