# Hosted browser workspaces

A rootless Docker host runs the API, a private Qwen embedding service and an Nginx gateway. The workspace broker maps a browser cookie to a dedicated Compose project and persistent volumes. Six isolated networks provide six guest slots. Up to two unused slots can stay warm. Only a fresh workspace can become a new visitor's workspace.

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
  deploy/hosted/nginx.conf deploy/hosted/workspaces.py "$run/"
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

Check that the browser receives HTTP 204 from `POST /api/workspace` and HTTP 200 from `GET /api/info` after initialization. A clean browser must have its own session list. Verify `rag_dense_ranking` followed by `rag_retrieval` in a live chat trace. A `rag_dense_fallback` event means the reader continued without embedding results.
