# Persistent self-hosted CI

GitHub Actions queues one job on the repository runner `nhom20-ci-152` for
each internal pull request into `main` when opened, reopened, updated or
marked ready. New commits cancel older runs on the same PR. A maintainer
can also dispatch **Self-hosted CI** on the CI branch or, after merge,
on main. Contributors need no SSH session. The workflow does not deploy
the app or change branch protection.

## Checks

- A pinned Gitleaks 8.30.1 binary verified by SHA-256 scans the checked-out
  tree before dependency installation. It scans the current tree only.
  The 14 reviewed [SEC-04 fixture matches](evidence/security/secret-scan.md)
  are limited by path, rule, line digest and occurrence count in
  `deploy/ci/fixtures.json`. The separate `deploy/ci/review_fixtures.json`
  groups 727 reviewed matches in 229 historical evidence files by identical
  line digests. These are 635 initial file checksums, 90 phase source
  checksums and two copies of a redaction test from
  `backend/tests/unit/test_redaction.py` in phase 2 and 3 diffs.
  Each listed line is accepted once per exact path for `generic-api-key`
  only. A changed value, duplicate line or copy elsewhere still fails.
  Review changes to both manifests and the workflow carefully. Never commit raw scanner output. Revoke exposed credentials.
- The backend runs frozen dependencies on Python 3.12, pytest and an
  approval/rejection simulation. Check skips in the log. The pinned
  sqlparse checkout and nested T03 isolation are not preinstalled.
- The summary contains the six required ci-offline suites. Injection
  resistance must reach 100%. See [security checklist](security_checklist.md)
  for manual evidence including Inspector and historical scans.
- Node 24 runs npm ci, TypeScript and Vite. No model key, GPU, GitHub
  dependency cache or artifact upload is needed.

## One-time installation

Use a trusted Linux x64 host with Bash, a dedicated rootless Docker daemon
with cgroup limits, outbound HTTPS and a verified SSH host key. Enable the
user daemon at boot. Only trusted writers should have access to this private
repository. The runner label routes jobs, it does not authorize them.
Any workflow written to a branch may target the runner. The container can
reach internal services. Keep untrusted code, forks and sensitive credentials
out of this runner. See [GitHub guidance](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners).

From a reviewed checkout, set RUNNER_HOST and RUNNER_DIR to an SSH destination
and private absolute directory. Use a workstation with GitHub CLI signed in
as repository admin. The registration token passes through stdin once.

```bash
set -euo pipefail
set +x
: "${RUNNER_HOST:?}" "${RUNNER_DIR:?}"
tar -cf - -C deploy/ci clean.sh install.sh |
  ssh "$RUNNER_HOST" "umask 077 && mkdir -p '$RUNNER_DIR' && cd '$RUNNER_DIR' && tar -xf -"
gh api -X POST repos/se373agenticengineering/nhom-20/actions/runners/registration-token --jq .token |
  ssh -T "$RUNNER_HOST" "cd '$RUNNER_DIR' && bash install.sh"
```

The listener keeps its own registration in the persistent container. There
is no administrative PAT or dispatcher. Docker restarts it after a crash
or daemon restart unless it was explicitly stopped. A stale GitHub session
can briefly delay reconnection. Check for **Idle** under Settings → Actions
→ Runners before dispatch. Do not start a second copy with the same name.

## Operations

Run these commands on the host from the private runner directory.

```bash
export HOME="$PWD" DOCKER_CONFIG="$PWD/.docker"
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
docker ps --filter name=nhom20-ci-152
docker logs --tail 15 nhom20-ci-152
docker inspect nhom20-ci-152 --format '{{.RestartCount}} {{json .Mounts}}'
```

The runner is non-root, with no bind mount, no Docker socket, no published
port, all capabilities dropped, 3 CPUs, 6 GiB memory and 512 PIDs. Start
and finish hooks clear the fixed checkout and npm and uv caches. Runner
tools, credentials, diagnostics and other container state can persist.
Cleaning is not a security boundary. For suspected compromise, stop the
container, revoke the runner in GitHub, rotate affected secrets and rebuild
from a trusted checkout. For ordinary maintenance, first wait for idle.
Use `docker stop nhom20-ci-152` and `docker start nhom20-ci-152` to pause and
resume. Reinstall when changing the bundled host hook. Keep the runner
image and action pins current.

Run `python3 -B -m unittest discover -s deploy/ci -v` with Gitleaks 8.30.1
on PATH to exercise accepted, duplicated and modified fixtures.
