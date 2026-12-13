#!/usr/bin/env bash
# Run interactively in the private directory on the Linux server.
set -euo pipefail
set +x
umask 077
cd -- "$(dirname -- "$0")"
export HOME="$PWD" TMPDIR="$PWD" DOCKER_CONFIG="$PWD/.docker"
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
unit=nhom20-ci-dispatcher.service
[[ $(stat -c %u .) == "$UID" && $(stat -c %a .) == 700 ]] || {
    echo 'Require an operator-owned directory with mode 700.' >&2
    exit 1
}
if systemctl --user is-active --quiet "$unit"; then
    echo "Already active. Stop $unit before rotating credentials." >&2
    exit 1
fi
docker info --format '{{json .SecurityOptions}}' | grep -q '"name=rootless"'
bash -n run-jit.sh
python3 -B -m unittest discover -q
if [[ ! -f github.token || ${1:-} == --rotate ]]; then
    read -rsp 'Fine-grained GitHub token (hidden): ' token
    echo
    [[ "$token" == github_pat_* && ${#token} -gt 40 ]] || exit 1
    temp=$(mktemp "$PWD/.token.XXXXXXXX")
    trap 'rm -f -- "$temp"' EXIT
    printf '%s' "$token" > "$temp"
    unset token
    mv -T -- "$temp" github.token
    trap - EXIT
fi
# Test the API before leaving a background service. This does not issue a runner.
python3 -B - <<'PY'
from pathlib import Path
from dispatcher import client, RUNS, WORKFLOW
p = Path("github.token")
if p.is_symlink() or p.stat().st_mode & 0o077:
    raise SystemExit("Unsafe token permissions")
api = client(p.read_text().strip())
for path in (RUNS + "?per_page=1", "actions/runners", "pulls?per_page=1",
             "contents/" + WORKFLOW + "?ref=main"):
    api(path)
PY
systemd-run --user --collect --unit="$unit" --working-directory="$PWD" \
    --property=Restart=on-failure --property=RestartSec=20s --property=UMask=0077 \
    --property="StandardOutput=append:$PWD/dispatcher.log" \
    --property="StandardError=append:$PWD/dispatcher.log" \
    --setenv="HOME=$PWD" --setenv="TMPDIR=$PWD" \
    /usr/bin/python3 -Bu dispatcher.py
systemctl --user is-active "$unit"
