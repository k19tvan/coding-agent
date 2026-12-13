#!/usr/bin/env bash
# Run in the private operator directory. Read the short-lived registration token on stdin.
set -euo pipefail
set +x
umask 077
cd "$(dirname "$0")"
export HOME="$PWD" TMPDIR="$PWD" DOCKER_CONFIG="$PWD/.docker"
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
docker info --format '{{json .SecurityOptions}}' | grep -q '"name=rootless"'
name=nhom20-ci-152
image=ghcr.io/actions/actions-runner@sha256:4037925f16bd0626196684aff1853dabd242675c82efe08f0a2d376694738d19
test -f clean.sh
if docker container inspect "$name" >/dev/null 2>&1; then
    echo "Existing runner found. Refusing to overwrite it." >&2
    exit 1
fi
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
docker create --name "$name" --init --restart unless-stopped --user 1001:1001 \
    --log-driver local --log-opt max-size=5m --log-opt max-file=2 \
    --memory 6g --memory-swap 6g --cpus 3 --pids-limit 512 \
    --cap-drop ALL --security-opt no-new-privileges \
    -e ACTIONS_RUNNER_HOOK_JOB_STARTED=/opt/clean.sh \
    -e ACTIONS_RUNNER_HOOK_JOB_COMPLETED=/opt/clean.sh \
    --entrypoint bash "$image" -ec '
        unset ACTIONS_RUNNER_PRINT_LOG_TO_STDOUT
        until test -f .configured; do sleep 1; done
        exec ./run.sh
    '
chmod 755 clean.sh
docker cp clean.sh "$name:/opt/clean.sh"
docker start "$name"
# Never pass a registration token in process arguments or Docker metadata.
docker exec -i "$name" bash -ec '
    unset ACTIONS_RUNNER_PRINT_LOG_TO_STDOUT
    IFS= read -r ACTIONS_RUNNER_INPUT_TOKEN
    test -n "$ACTIONS_RUNNER_INPUT_TOKEN"
    export ACTIONS_RUNNER_INPUT_TOKEN
    ./config.sh --unattended --url https://github.com/se373agenticengineering/nhom-20 \
        --name nhom20-ci-152 --no-default-labels --labels nhom20-ci-152 --work _work
    touch .configured
'
