# Self-hosted CI

An operator starts one disposable Linux x64 runner per reviewed commit. This
branch changes **Offline Evals** to manual dispatch. When merged, it replaces
the automatic GitHub-hosted pull request trigger. Check required status rules
before adopting this mode. It does not deploy the app.

## Run from a trusted workstation

Use Bash, GitHub CLI authenticated to the private repository with Actions
write and repository administration access, and a verified SSH host. The
Linux host needs rootless Docker with resource limits and outbound HTTPS.
Set RUNNER_HOST to the SSH destination and RUNNER_DIR to a private absolute
path without spaces on that host. Run the commands from a reviewed checkout.
Use main as REF after merging. For the first test select the CI branch.

```bash
set -euo pipefail
REPO=se373agenticengineering/nhom-20
REF=ci/self-hosted-runner
: "${RUNNER_HOST:?}" "${RUNNER_DIR:?}"
ssh "$RUNNER_HOST" "umask 077 && mkdir -p '$RUNNER_DIR' && cd '$RUNNER_DIR' && cat >run-jit.sh" < deploy/ci/run-jit.sh
gh workflow run offline-evals.yml -R "$REPO" --ref "$REF"
gh run list -R "$REPO" --workflow offline-evals.yml --event workflow_dispatch --branch "$REF" --limit 3
```

Use the run ID from the dispatch. Verify its commit and all workflow and
dependency changes before starting the listener. Keep the SSH session open.

```bash
read -rp 'Run ID from GitHub Actions: ' RUN_ID
[[ $RUN_ID =~ ^[1-9][0-9]*$ ]]
run=$(gh api "repos/$REPO/actions/runs/$RUN_ID")
jq -e --arg sha "$(git rev-parse HEAD)" --arg ref "$REF" '
  .head_sha == $sha and .head_branch == $ref and .event == "workflow_dispatch"
  and .path == ".github/workflows/offline-evals.yml" and .status == "queued"
' <<<"$run" >/dev/null
ATTEMPT=$(jq -r .run_attempt <<<"$run")
LABEL="nhom20-ci-$RUN_ID-$ATTEMPT"
gh api "repos/$REPO/actions/runners/generate-jitconfig" \
  -f name="$LABEL" -F runner_group_id=1 -f "labels[]=$LABEL" --jq .encoded_jit_config |
  ssh -T "$RUNNER_HOST" "cd '$RUNNER_DIR' && bash run-jit.sh $RUN_ID $ATTEMPT"
gh run watch "$RUN_ID" -R "$REPO" --exit-status
```

Use the default runner group for this repository. The workstation also
needs jq. Keep shell tracing disabled. The one-job configuration travels
over SSH on stdin. Never put your GitHub admin token on the server. Each
retry needs a new runner matching the new attempt number.

## Checks and boundaries

- One job runs the backend test suite, an approval/rejection simulation,
  the six required ci-offline suites and threshold checks, and the TypeScript
  and Vite build. The summary contains suite metrics. No artifact upload or
  Actions dependency cache is requested.
- The security suite requires 100% injection resistance. See the
  [security checklist](security_checklist.md) for separate evidence including
  secret scans, permission review, live model checks and MCP Inspector.
- The container uses a pinned runner image, no host mounts, no published
  ports, no Docker socket, reduced capabilities and a 30-minute time limit.
  Its network can reach other services. Labels route jobs and do not enforce
  trust. Use only reviewed workflows in a trusted private repository.
- Inspect the Actions job result, not just the listener exit code. GitHub
  removes the JIT runner after a job and Docker removes the container.
  If dispatch fails, inspect the annotations before issuing any credentials.
  If interrupted, cancel the run, check Settings → Actions → Runners and
  remove only the matching stale runner. Check the rootless Docker daemon
  for the same name and stop that container if still present.
