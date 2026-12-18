# Hosted browser workspaces

The gateway and account broker are shared. A fresh account can sign in and load application information without starting a worker. On the first operation that needs private data, the broker starts a worker on one of six isolated Docker networks. Returning accounts reuse their original storage. The original owner keeps the main application container. The embedding service runs separately and shares the model across workers.

### Account isolation and lifecycle

- The session cookie identifies the account. Every workspace request, including downloads and streaming reads, must also carry the matching account ID in `X-Workspace-Account`. The broker checks the session again after Docker startup. The gateway clears client routing headers and sets `X-Assigned-Desk` from the broker response. A hosted worker refuses a missing or mismatched destination. Only an authenticated, fixed-path GET of `/api/info` uses the shared metadata route.
- The server assigns an opaque project ID. Each project has its own repo and state volumes for uploads, chats, checkpoints, approvals, traces, audit and retrieval data. A released network slot can be reassigned. A project's volumes stay with that project. The broker never reassigns another account's old workspace or removes named volumes.
- An empty account receives `X-Workspace-Empty: 1` during initialization. No spare workers run in the background. After at least 30 minutes without a workspace request, the broker reserves the slot and checks worker activity over container loopback. Active requests, jobs, live bridges and pending approvals prevent shutdown. If the check fails, the worker stays running. A returning account may wait for a cold start.
- Keep the broker and gateway configuration in sync with the hosted UI. Deploy the account-aware client before enforcing the new headers. During an upgrade, wait for jobs and pending approvals to finish, preserve the previous image and back up the private databases and volume contents. Pending approval payloads are held in memory. Never recreate workers while those approvals are outstanding.

## Accounts and existing workspaces

The hosted build requires an account. The local development build connects directly to the developer's backend and has no account gate. Never expose the local development server as the public API.

- Choose **Sign Up**, enter a display name, an email address and a password of 8 to 256 characters. Registration signs you in immediately. Email addresses are login identifiers. The service does not verify mailbox ownership or send password resets. Do not grant privileges based on an email address.
- On the first signup, **Keep this browser’s projects and chats** attaches the previous browser workspace when its legacy cookie is present. For the original owner's data, open the private restore link before signing up. Each workspace can be claimed once. Legacy secrets cannot open authenticated APIs.
- Use **Sign In** on another device to resume a conversation. The newest conversation reopens automatically. Select **Sign out** in the sidebar to end the session on this device. Other devices stay signed in. A session expires after 30 days.
- The broker keeps salted scrypt password hashes and SHA-256 session token digests in `private/accounts.sqlite`. The browser receives an opaque Secure, HttpOnly, SameSite=Strict cookie. Each workspace request must also carry the current account ID so stale tabs cannot write after an account change. Keep the gateway as the sole public entry point.
- Back up `private/accounts.sqlite`, `private/desks.sqlite`, `private/owner.sha256` and the project volumes together. Use SQLite's backup API for live databases. The host has a limit of 64 stored workspace entries including unassigned spares. Idle containers may stop after 30 minutes and retain their data. Monitor storage and remaining slots on a public signup site.

## Build

Use Linux with rootless Docker, BuildKit, Compose v2, user systemd, Python 3.11+, Node.js and an NVIDIA runtime with BF16 support on GPU 0. Run these commands from the repository root. Keep deployment credentials out of the checkout, build environment and browser bundle.

```sh
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
npm --prefix frontend ci
VITE_BROWSER_WORKSPACES=1 npm --prefix frontend run build
docker build -f deploy/hosted/app/Dockerfile -t se373-nhom20-app:isolated-v7 .
docker build -t se373-nhom20-embeddings:qwen06-gpu deploy/hosted/embeddings

run="$HOME/.local/share/se373-hosted"
install -d -m 700 "$run" "$run/private"
install -d -m 755 "$run/control"
install -m 600 deploy/hosted/compose.yaml deploy/hosted/guest.yaml \
  deploy/hosted/nginx.conf deploy/hosted/workspaces.py deploy/hosted/accounts.py "$run/"
```

The Dockerfile-specific ignore list restricts the root build context. Copy the runtime files above on upgrades and preserve the broker database and volumes.

## Required files on the host

Provision these paths inside the private runtime directory. Keep private files mode 600. Do not commit runtime files, local environment settings, tokens, model weights or restore links.

- `unshare-test.json` must be the reviewed seccomp profile for the project's sandbox and Docker version. Both API images require it. Keep namespace isolation and the seccomp profile enabled.
- `model/qwen/` holds the complete local snapshot of `Qwen/Qwen3-Embedding-0.6B` at revision `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`. Allow the read-only container user to read it. The embedding service runs offline.
- `private/endpoint.conf` provides the gateway's Nginx upstream hostname in `$upstream` and HTTPS `proxy_pass` to the configured chat completions route. `private/uit.conf` sets the upstream Authorization header. Keep TLS verification enabled.
- `private/owner.sha256` stores the lowercase SHA-256 hex digest of the owner's random 64-character hex token. Hash the ASCII token without a newline. Store the original token separately. The broker keeps its SQLite state in this same private directory.
- `control/` carries the broker's Unix socket. Only the gateway needs this mount. The broker runs as the rootless Docker user and keeps the Docker socket outside the containers.

## Start and verify

Run `docker compose -f "$run/compose.yaml" up -d --no-build --pull never --wait`. Keep project name `se373-nhom20` so the broker can select the correct desk networks. Install this user unit at `~/.config/systemd/user/se373-workspaces.service`.

```ini
[Unit]
After=docker.service
Wants=docker.service

[Service]
WorkingDirectory=%h/.local/share/se373-hosted
ExecStart=/usr/bin/python3 -I %h/.local/share/se373-hosted/workspaces.py
Restart=always
RestartSec=4
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=default.target
```

Run `systemctl --user daemon-reload` and `systemctl --user enable --now se373-workspaces.service`. Enable lingering for the service user if it must remain active after logout.

Serve `frontend/dist` on Vercel with a same-origin rewrite for `/api/:path*` to the gateway's HTTPS ingress, preserving the path, cookies and streaming responses. Forward only the gateway's loopback port 18773. Disable API caching. Keep the model, Docker and embedding endpoints internal.

Run `uv run --project backend --frozen python -B -m unittest discover -s deploy/hosted` from the repository root to exercise the broker and two isolated local API processes without a Docker daemon. The stdlib-only test run skips the two-process integration test. Run `uv run --project backend --frozen pytest backend/tests/integration/test_hosted_workspace.py` to check routing and idle decisions. Run `deploy/browser-account-isolation.cjs` with Node, `DEMO_RUNTIME` and `DEMO_URL` against a local hosted frontend build to test account changes between tabs.

Check that `GET /api/auth/me` returns a null user and `GET /api/info` returns HTTP 401 before login. After signup, provide the account ID and session cookie and check HTTP 204 from `POST /api/workspace` and HTTP 200 from `GET /api/info`. Confirm that a second account has a separate session list and cannot access the first account's uploads. Verify `rag_dense_ranking` followed by `rag_retrieval` in a live chat trace. A `rag_dense_fallback` event means the reader continued without embedding results.

### Reset the optional Sim2Real starter

The hosted **Reset** button appears beside the workspace advertised by the account
broker. It requires the operator's read-only `/opt/demo2` mount, its 22-file
manifest, and a starter provisioned by the launcher. The private template stays
outside this repository. The Linux worker must support atomic directory exchange.

After explicit confirmation, the worker rebuilds the starter and its two commits
in a private staging directory, then exchanges the trees. This removes edits,
added files, local Git commits and workspace-local memory in that copy. Export a
ZIP before resetting if you need the edited source. Chat messages stay available,
and obsolete patch undo handles for this copy expire. Start a new chat with **+**
for a fresh conversation. Jobs and pending approvals must finish first.
