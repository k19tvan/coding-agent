#!/usr/bin/env bash
# Run before and after jobs, including the first job after an interrupted build.
set -euo pipefail
cd /home/runner
[[ ! -L _work && ! -L _work/nhom-20 && ! -L _work/nhom-20/nhom-20 ]]
workspace=_work/nhom-20/nhom-20
if [[ -d $workspace ]]; then
    timeout 90 find "$workspace" -mindepth 1 -delete
fi
# Retain the runner's tool installations, discard job-writable package caches.
timeout 60 rm -rf -- .npm .cache/uv
