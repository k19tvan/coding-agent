"""Issue one disposable runner at a time for this private repository."""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPO = "se373agenticengineering/nhom-20"
WORKFLOW = ".github/workflows/offline-evals.yml"
RUNS = "actions/workflows/offline-evals.yml/runs"
REFS = {"main", "ci/self-hosted-runner"}


def client(token):
    def request(path, payload=None, method=None):
        req = Request(
            f"https://api.github.com/repos/{REPO}/{path}",
            data=None if payload is None else json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                     "Content-Type": "application/json"}, method=method,
        )
        with urlopen(req, timeout=25) as response:
            return json.loads(response.read() or b"{}")
    return request


def internal(repo):
    return bool(repo and repo["full_name"] == REPO and repo["private"])


def eligible(api, run, trusted):
    """Require a current internal PR or a dispatch from a supported branch."""
    if (run["path"] != WORKFLOW or run["status"] != "queued"
            or not internal(run["repository"]) or not internal(run["head_repository"])):
        return False
    sha = run["head_sha"]
    branch = run["head_branch"]
    if not re.fullmatch("[0-9a-f]{40}", sha):
        return False
    if run["event"] == "pull_request":
        query = urlencode({"base": "main", "state": "open", "head": REPO.split("/")[0] + ":" + branch})
        if not any(internal(pr["head"]["repo"]) and pr["head"]["sha"] == sha
                   and pr["base"]["ref"] == "main" for pr in api("pulls?" + query)):
            return False
    elif run["event"] != "workflow_dispatch" or branch not in REFS:
        return False
    # The server keeps a reviewed copy outside any PR workspace.
    content = api(f"contents/{WORKFLOW}?ref={sha}")
    return base64.b64decode(content["content"]) == trusted


def provision(api, run, launch):
    run_id, attempt = int(run["id"]), int(run["run_attempt"])
    label = f"nhom20-ci-{run_id}-{attempt}"
    jobs = api(f"actions/runs/{run_id}/attempts/{attempt}/jobs")["jobs"]
    if (len(jobs) != 1 or jobs[0]["status"] != "queued"
            or jobs[0]["labels"] != [label]):
        return False
    if any(r["name"] == label for r in api("actions/runners")["runners"]):
        return False
    jit = api("actions/runners/generate-jitconfig", {
        "name": label, "labels": [label], "runner_group_id": 1,
    })
    print("Starting", label, flush=True)
    try:
        launch(run_id, attempt, jit["encoded_jit_config"])
    finally:
        # GitHub usually removes JIT runners. Clean up a failed registration only.
        for runner in api("actions/runners")["runners"]:
            if (runner["id"] == jit["runner"]["id"] and runner["name"] == label
                    and runner["status"] == "offline" and not runner["busy"]):
                api("actions/runners/" + str(runner["id"]), method="DELETE")
    print("Listener exited", label, flush=True)
    return True


def poll(api, trusted, launch):
    runs = api(RUNS + "?status=queued&per_page=100")["workflow_runs"]
    for run in reversed(runs):
        if eligible(api, run, trusted) and provision(api, run, launch):
            return True
    return False


def launch_local(run_id, attempt, config):
    subprocess.run(["bash", "run-jit.sh", str(run_id), str(attempt)],
                   input=config + "\n", text=True, check=True, timeout=1950)


def watch(api, trusted, launch, once=False):
    while True:
        try:
            started = poll(api, trusted, launch)
            if once:
                return started
            delay = 5 if started else 20
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            if once:
                raise
            print("Dispatch retry", type(exc).__name__,
                  exc.code if isinstance(exc, HTTPError) else "", flush=True)
            delay = 60
        time.sleep(delay)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    with open("dispatcher.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        token_file = Path("github.token")
        if token_file.is_symlink() or token_file.stat().st_mode & 0o077:
            raise SystemExit("Require private github.token with mode 600")
        api = client(token_file.read_text().strip())
        watch(api, Path("offline-evals.yml").read_bytes(), launch_local, args.once)


if __name__ == "__main__":
    main()
