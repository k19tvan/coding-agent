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

Open `http://localhost:5173`. The dev server forwards `/api` through the tunnel, including the RAG request and the run event stream. A typed repository path refers to a directory on the backend host. To use a folder on the browser machine, upload a copy as described below. Keep the SSH session open while using the app.

If local port 8000 is occupied, map local port 18012 instead and start Vite with `VITE_API_BASE_URL=http://127.0.0.1:18012 npm --prefix frontend run dev`. The tunnel and dev server can run manually without a CI/CD workflow.

## Working on a local folder through a hosted backend

1. Open the folder menu by the composer. Select **Chọn thư mục từ máy** or drop one folder into the dialog. Review the file list before sending it. Only use repositories you trust and are allowed to share with the server and its configured model provider.
2. Select **Tải lên và mở chat**. The app creates a separate copy and starts a new chat. Ask a project question in chat, use `/ask` to select codebase QA explicitly, or describe a reproducible bug and the expected result. For a repair, approve the sandbox run, review the diff, then approve the patch if it is correct.
3. Use **ZIP** in Code Workspace to download the current source files. Copy the changes you want back into your working tree. The original local folder is untouched. The download omits filtered files and Git history.

To start another conversation in the same workspace, click **+** beside its name in **Chats**. Each conversation has its own messages and approvals. They share the same files, so an approved change is visible from the other conversations in that workspace. The browser may ask you to reconnect a Browser Folder after a reload.

### Editing an existing file

In **Code Workspace**, select a file in **Explorer** and choose **Edit** beside the filename. Use **Save** or **Ctrl+S** (**⌘S** on macOS). Editing and saving do not call the model or approve any pending agent action. **Cancel** asks before discarding a changed draft. A draft is held in memory until you save or close the editor.

| How you opened the project | Where Save writes |
| --- | --- |
| Upload or drop a folder | The uploaded copy shared by chats in that workspace. Download **ZIP** to bring the changes back to your computer. |
| Browser Folder | The actual file in the directory you granted to this tab. Reopen it after a reload. |
| Server path | The actual file under the configured workspace. On an unrestricted local server, select a Git project root or configure `DEFAULT_REPO_PATH`. |
| Local Bridge CLI | Read-only in the manual editor. Use Browser Folder or upload a copy for manual editing. |

Editing supports existing UTF-8 text files up to 512 KiB. It preserves a UTF-8 BOM and consistent LF or CRLF line endings. Binary files, mixed line endings and files flagged by the sensitive-data filter stay read-only. Saving checks the opened revision. If someone else changed the file, copy your draft before choosing **Reload file**, then reconcile the changes. Refresh other open tabs to see the saved version.

### What the model reads

A live project question sends eligible source, configuration and documentation text to the configured model on each turn. The reader checks the current file contents, divides large repositories into batches and combines the model's observations. Each source identifier refers to a specific range of lines in the current batch. The answer includes file and line references checked against the repository. These checks establish where a passage came from. They cannot establish that every inference is correct.

Up to six recent messages from the same session and repository help resolve follow-up questions. The run trace records the number of files and batches under `rag_retrieval` with `fusion=whole_repository`. Large repositories take more model requests. `RAG_BATCH_BYTES` controls source bytes per request (default 40,000, range 8,192 to 128,000). Choose a size within the provider's context window. The offline test provider keeps deterministic retrieval for evaluation.

To enable hybrid ranking before full reading, set `RAG_LIVE_DENSE=1` and configure a local or API embedder. The hosted configuration uses `Qwen/Qwen3-Embedding-0.6B` with 1,024 dimensions on a private embeddings service. SQLite caches vectors for unchanged chunks. Look for `rag_dense_ranking` in the trace. A zero value for `embedded_chunks` on a repeat query means the corpus embeddings were reused. If embedding fails, `rag_dense_fallback` records the error type and the live reader still processes the eligible files.

### Limits and privacy

The upload accepts up to 3,000 UTF-8 text files, 2,000,000 bytes per file and 32,000,000 bytes total. Both the browser and server filter common secrets, binary files and dependency directories. Filtering is heuristic. Review the list and remove confidential data before uploading. Projects that require omitted files or extra dependencies may need a local setup to run their tests.

The public demo enables `VITE_BROWSER_WORKSPACES=1` at build time. This requires a same-origin gateway implementing `POST /api/workspace`, which sets an HttpOnly browser cookie and returns HTTP 204 before the app mounts. Each visitor receives an isolated backend and persistent volumes. A new browser or cleared cookie creates a separate workspace. Leave the flag unset for a normal development build.

On a server with `AGENT_ALLOWED_REPO_ROOT`, set `AGENT_UPLOAD_ROOT` to a separate writable, persistent directory to enable uploads. Restrict access to trusted collaborators. Sessions and uploaded copies are shared by everyone with access to that instance. Each upload consumes one of 64 slots until an administrator removes it. Deleting a chat does not delete its uploaded files. On an unrestricted local backend the default upload directory is `~/.local/share/nhom20/uploads`.

Allow a 35,000,000-byte multipart request on `POST /api/repo/upload` in the reverse proxy. Keep the smaller JSON request limit on other routes. Only an exact published upload root can be exported with `GET /api/repo/download?repo_path=...`.

## Build

```bash
npm run build      # type-checks, then writes to dist/ (not committed)
```

When `frontend/dist` exists, the backend serves it at `/`, so a single process runs the whole app.

## Inspect session context

Open a chat session and select **Context** in its header. The dialog shows the selected repository,
estimated history tokens and compaction threshold, the saved context list (including its summary),
and execution-memory request/outcome pairs grouped by task ID. Expand a message to inspect the
assignment, expected outcome, result and full payload. The token estimate describes saved history
for the next turn, not the complete model prompt. Use **Làm mới** to reload; while a chat request
is pending the dialog refreshes automatically. Switching sessions does not reuse the previous
session's context. Context inspection is read-only and does not call the LLM.

`deploy/browser-context.cjs` exercises the built dialog with isolated API fixtures. It requires
Playwright available to Node; set `DEMO_URL` for a different preview server and, if needed,
`CHROMIUM_EXECUTABLE` for an existing Chromium binary.

## Inspect an issue ticket

An IssueAgent response displays a **Phiếu issue — UC-01** card with type, priority and its reason,
route, affected files, reproduction steps, acceptance criteria, missing information and clarification
questions. Empty lists are shown explicitly; absent fields in older saved tickets are marked as
unavailable rather than inferred. A ticket's `fix` route is a recommendation, not evidence of a patch.
Repository Q&A keeps its normal answer display; sandbox patch reports remain separate.

After a completed IssueAgent ticket, choose **Có, thực hiện** or **Bỏ qua**. Approval dispatches
BugFixAgent (`fix`), FeatureAgent (`implement`), QAAgent (`answer`) or SafeRefactorAgent (refactor
tickets) with the original request and the saved ticket. No specialist runs before that choice.
Skipping is saved and does not call the model. Reloading does not repeat an approved/skipped action.
`/issue` and `/triage` force intake-only routing; an explicit `/ask` or `/qa` remains a direct Q&A request.
Applying a sandbox patch still requires a separate approval.

`deploy/browser-issue-ticket.cjs` checks the built UI using isolated API fixtures with the same
Playwright, `DEMO_URL` and `CHROMIUM_EXECUTABLE` setup as the context check.
`deploy/browser-issue-confirmation.cjs` checks approval/skip, reload persistence and failure handling.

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
