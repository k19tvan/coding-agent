"""Rebuild only the authenticated worker's Sim2Real starter from its read-only seed."""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Callable

from agent_system.core.security.approval import audited_action
from . import repo_upload
from .adapter import BackendMissingError, NotFoundError

SEED = Path("/opt/demo2")
# Same split as the hosted launcher's two initial commits.
DEMO_FILES = {
    "motion_metrics.py", "tests/test_motion_metrics.py", "tests/test_sim_config.py",
    "examples/repro_calibration.py", "DEMO.prompt",
}


def _starter(desk: str) -> Path:
    uploads = repo_upload.upload_root()
    if not desk or not uploads or not os.getenv("AGENT_UPLOAD_ROOT"):
        raise NotFoundError("Workspace này không có demo-2.")
    key = hashlib.sha256(("sim2real-demo-2:" + desk).encode()).hexdigest()[:32]
    repo = uploads / key / "demo-2"
    marker = repo.parent / ".initialized"
    if not repo_upload.is_uploaded_repo(repo) or marker.is_symlink() or not marker.is_file():
        raise NotFoundError("Không tìm thấy bản demo-2 của tài khoản này.")
    return repo


def _build(work: Path, timestamp: int) -> int:
    project = SEED / "project"
    manifest = SEED / "manifest.json"
    if project.is_symlink() or manifest.is_symlink():
        raise ValueError("Invalid starter root")
    files = json.loads(manifest.read_bytes())
    if not isinstance(files, dict) or len(files) != 22 or not DEMO_FILES.issubset(files):
        raise ValueError("Incomplete starter manifest")
    for name, digest in files.items():
        repo_upload._check_path(name)
        source = project / name
        if source.resolve() != source or any(part.startswith(".") for part in Path(name).parts):
            raise ValueError("Unsafe starter path")
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest or repo_upload._excluded(name, data):
            raise ValueError("Invalid starter file")
        dest = work / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    # Never execute Git in the modified repository or inherit its hooks / object store.
    stamp = f"@{timestamp} +0000"

    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=SE373 Demo", "-c", "user.email=demo@localhost",
             "-c", "core.hooksPath=/dev/null", *args],
            cwd=work, check=True, timeout=12, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={"PATH": os.defpath, "HOME": str(work), "GIT_CONFIG_NOSYSTEM": "1",
                 "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp},
        )

    git("init", "-q", "-b", "main")
    git("add", "--", *sorted(set(files) - DEMO_FILES))
    git("commit", "-qm", "Import TonyPi Sim2Real source and calibration data")
    git("add", "--", *sorted(DEMO_FILES))
    git("commit", "-qm", "Add step speed calculation, calibration checks and demo guide")
    return len(files)


def _exchange(first: Path, second: Path) -> None:
    """Atomically exchange sibling directories on the Linux worker. Fail closed elsewhere."""
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError("Atomic directory exchange unavailable")
    # AT_FDCWD, RENAME_EXCHANGE. Neither tree is missing even if the process stops here.
    if rename(-100, os.fsencode(first), -100, os.fsencode(second), 2) != 0:
        raise OSError(ctypes.get_errno(), "Cannot exchange starter trees")


def reset(desk: str, invalidate_undo: Callable[[str], None]) -> int:
    repo = _starter(desk)
    if not shutil.rmtree.avoids_symlink_attacks:
        raise BackendMissingError("Máy chủ chưa hỗ trợ khôi phục an toàn.")
    work = Path(tempfile.mkdtemp(prefix=".reset-", dir=repo.parent))
    cleanup = True
    try:
        try:
            count = _build(work, int((repo.parent / ".initialized").stat().st_mtime))
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise BackendMissingError("Không thể tạo bản mẫu. Các tệp hiện tại vẫn được giữ nguyên.") from exc
        with audited_action("reset_demo", requester="web-session", approver="web-user",
                            scope="demo-2", payload={"file_count": count}):
            _exchange(work, repo)
            try:
                invalidate_undo(str(repo))
            except BaseException:
                # If the filesystem cannot swap back, keep the original for recovery.
                cleanup = False
                _exchange(work, repo)
                cleanup = True
                raise
        return count
    finally:
        # A temporary sibling is never an addressable uploaded repository.
        try:
            if cleanup:
                shutil.rmtree(work)
        except OSError:
            logging.getLogger(__name__).warning("Could not clean up a private demo staging directory")
