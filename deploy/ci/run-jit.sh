#!/usr/bin/env bash
# Run on the Linux host. Only a one-job configuration may arrive on stdin.
set -euo pipefail
umask 077
if [[ $# != 2 || ! $1 =~ ^[1-9][0-9]*$ || ! $2 =~ ^[1-9][0-9]*$ ]]; then
    echo 'Usage: run-jit.sh RUN_ID ATTEMPT < one-job-configuration' >&2
    exit 2
fi
name="nhom20-ci-$1-$2"
export HOME="$PWD" TMPDIR="$PWD" DOCKER_CONFIG="$PWD/.docker"
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
# Require rootless Docker and refuse a host-wide daemon.
docker info --format '{{json .SecurityOptions}}' | grep -q '"name=rootless"'
# Official Linux x64 runner 2.338.2. No bind mounts, Docker socket or published ports.
image=ghcr.io/actions/actions-runner@sha256:4037925f16bd0626196684aff1853dabd242675c82efe08f0a2d376694738d19
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
# Limit the listener's idle lifetime as well as the job's runtime.
exec docker run --rm -i --init --name "$name" --user 1001:1001 \
    --log-driver none --memory 6g --memory-swap 6g --cpus 3 --pids-limit 512 \
    --cap-drop ALL --security-opt no-new-privileges --entrypoint bash "$image" -ec '
        set +x
        IFS= read -r ACTIONS_RUNNER_INPUT_JITCONFIG
        test -n "$ACTIONS_RUNNER_INPUT_JITCONFIG"
        export ACTIONS_RUNNER_INPUT_JITCONFIG
        unset ACTIONS_RUNNER_PRINT_LOG_TO_STDOUT
        exec timeout -k 20s 30m ./bin/Runner.Listener run
    '
