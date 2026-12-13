# Self-hosted pull request CI

The workflow runs automatically for internal pull requests targeting `main`
when they open, reopen, receive commits or become ready for review. A new
run cancels older work for that PR. Fork jobs are skipped. The operator can
also dispatch from `ci/self-hosted-runner` or `main` once the workflow is on
that branch. No team member needs SSH for routine PRs. This workflow does
not deploy the web app or change branch protection.

## What runs

The dispatcher polls GitHub about every 20 seconds when idle. It checks
the private repository, event, open PR and current head, reviewed workflow
bytes and unique job label. It serves one run at a time, oldest first.
For each accepted run it requests a [one-job registration](https://docs.github.com/en/rest/actions/self-hosted-runners#create-configuration-for-a-just-in-time-runner-for-a-repository)
and sends the configuration to Docker over stdin. The runner label includes
both the run ID and attempt. GitHub removes the registration after the job.
Docker removes the container on exit. Seeing no runners when idle is normal.

The job tests dispatcher policy, installs locked Python dependencies, runs
backend tests, checks an approval/rejection simulation, runs the six
`ci-offline` suites, enforces thresholds, type-checks and builds the frontend.
Check the Actions summary for suite metrics and the test log for skips.
The sqlparse issue bank requires a pinned checkout and two reviewer tests
require nested isolation. The container does not relax privileges for these.
The security suite requires 100% injection resistance. Manual evidence,
secret scanning and MCP Inspector are covered separately in the
[security checklist](security_checklist.md). No artifact upload or Actions
dependency cache is requested.

## Operator setup

Use a trusted dedicated Linux x64 account with Python 3.11+, user systemd
with lingering, rootless Docker with cgroup controls, and outbound HTTPS.
The directory and its ancestors must be protected from untrusted writers.
Use a trusted private repository only. Contributors can run code in the job.
Labels are routing hints. The container has network access, including potential
access to internal services. Do not admit untrusted collaborators or forks.
See [GitHub's runner security guidance](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners).

From a reviewed checkout, set RUNNER_HOST and RUNNER_DIR to the SSH
destination and private absolute directory. Verify the host key first.

```bash
set -euo pipefail
: "${RUNNER_HOST:?}" "${RUNNER_DIR:?}"
python3 -B -m unittest discover -s deploy/ci -v
tar -cf - -C deploy/ci activate.sh dispatcher.py test_dispatcher.py run-jit.sh \
    -C ../../.github/workflows offline-evals.yml |
  ssh "$RUNNER_HOST" "umask 077 && mkdir -p '$RUNNER_DIR' && cd '$RUNNER_DIR' && tar -xf -"
ssh -t "$RUNNER_HOST" "cd '$RUNNER_DIR' && bash activate.sh --rotate"
```

Enter a short-lived fine-grained PAT restricted to this repository, with
Administration read/write for registration and cleanup and read access to
Actions, Contents and Pull requests. Wait for organization approval if
required. The host stores it in `github.token` with mode 600. Anyone with the
same Unix identity, server admin access or equivalent NAS access can read
it. Never copy the token into a checkout, container, command line or logs.
Use a separate operator account or GitHub App if sharing the account.

## Operations

Run these commands from the private directory on the server.

```bash
systemctl --user is-active nhom20-ci-dispatcher.service
tail -n 40 dispatcher.log
DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock" docker ps --filter name=nhom20-ci
```

- During verification, dispatch the workflow from the CI branch. Check
  that the job label matches the runner and the job result is green. Test
  the PR trigger with an internal PR containing the new workflow.
- The transient user service survives SSH logout and restarts on failure.
  Run `bash activate.sh` after a server reboot. No system unit is installed.
- To rotate the PAT, wait for idle, stop the service with
  `systemctl --user stop nhom20-ci-dispatcher.service`, then run
  `bash activate.sh --rotate`. Revoke the old token on GitHub.
- If a job stays queued, check for HTTP errors, token expiry, duplicate
  runner names and branch or workflow changes. A changed workflow is
  intentionally refused. Cancel the stale job, review the change, update
  the operator copy of offline-evals.yml and rerun. Never deploy scripts
  automatically from the PR workspace.
- The runner has a 30-minute lifetime and a 25-minute job limit. It has
  no host mount, Docker socket, privileged mode or published port. If a
  listener is interrupted, check the job and remove only its stale offline
  registration in Settings → Actions → Runners.
