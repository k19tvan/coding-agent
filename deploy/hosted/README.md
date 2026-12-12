# Hosted browser workspaces

A rootless Docker host runs the API, a private Qwen embedding service and an Nginx gateway. The broker maps a signed-in account to a dedicated Compose project and persistent volumes. Six isolated networks provide six slots. Up to two unused slots can stay warm. Signing out revokes this browser's session and keeps the account's history, projects and changes on the host.

## Accounts and existing workspaces

The hosted build requires an account. The local development build connects directly to the developer's backend and has no account gate. Never expose the local development server as the public API.

- Choose **Sign Up**, enter a display name, an email address and a password of 8 to 256 characters. Registration signs you in immediately. Email addresses are login identifiers. The service does not verify mailbox ownership or send password resets. Do not grant privileges based on an email address.
- On the first signup, **Keep this browser’s projects and chats** attaches the previous browser workspace when its legacy cookie is present. For the original owner's data, open the private restore link before signing up. Each workspace can be claimed once. Legacy secrets cannot open authenticated APIs.
- Use **Sign In** on another device to resume a conversation. The newest conversation reopens automatically. Select **Sign out** in the sidebar to end the session on this device. Other devices stay signed in. A session expires after 30 days.
- The broker keeps salted scrypt password hashes and SHA-256 session token digests in `private/accounts.sqlite`. The browser receives an opaque Secure, HttpOnly, SameSite=Strict cookie. Each workspace write must also carry the current account ID so stale tabs cannot write after an account change. Keep the gateway as the sole public entry point.
- Back up `private/accounts.sqlite`, `private/desks.sqlite`, `private/owner.sha256` and the project volumes together. Use SQLite's backup API for live databases. The host has a limit of 64 stored workspace entries including unassigned spares. Idle containers may stop after 30 minutes and retain their data. Monitor storage and remaining slots on a public signup site.

## Build

Use Linux with rootless Docker, BuildKit, Compose v2, user systemd, Python 3.11+, Node.js and an NVIDIA runtime with BF16 support on GPU 0. Run these commands from the repository root. Keep deployment credentials out of the checkout, build environment and browser bundle.

```sh
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
npm --prefix frontend ci
VITE_BROWSER_WORKSPACES=1 npm --prefix frontend run build
docker build -f deploy/hosted/app/Dockerfile -t se373-nhom20-app:repo-reader-v6 .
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

Run `python3 -B -m unittest discover -s deploy/hosted` to test the broker, storage and cookie flow without a Docker daemon. Check that `GET /api/auth/me` returns a null user and `GET /api/info` returns HTTP 401 before login. After signup, check HTTP 204 from `POST /api/workspace` and HTTP 200 from `GET /api/info`. Confirm that a second account has a separate session list and cannot access the first account's uploads. Verify `rag_dense_ranking` followed by `rag_retrieval` in a live chat trace. A `rag_dense_fallback` event means the reader continued without embedding results.
