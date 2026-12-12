#!/usr/bin/env python3
"""Lightweight 1-command Local Bridge for connecting a local repo to a deployed opencubex server."""

from __future__ import annotations

import argparse
import json
import hashlib
from datetime import datetime, timezone
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
    ".next",
}
BINARY_EXTS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".woff", ".woff2", ".ttf", ".eot", ".pyc", ".exe", ".dll", ".so", ".dylib",
}


def _safe_resolve(root: Path, rel_path: str) -> Path:
    target = (root / rel_path.lstrip("/\\")).resolve()
    relative = target.relative_to(root)
    if not _permitted(relative) or (target.is_file() and target.stat().st_nlink > 1):
        raise ValueError("Protected bridge path")
    return target


def _permitted(relative: Path) -> bool:
    return not any(part.lower().startswith(".env") or
                   part.lower() in {".git", ".ssh", ".runtime", "audit_log.jsonl", ".bridge-audit.jsonl"} or
                   part.lower().endswith((".pem", ".key", ".p12", ".pfx"))
                   for part in relative.parts)


def _list_files(root: Path, params: dict[str, Any]) -> dict[str, Any]:
    subdir = str(params.get("subdirectory") or "").strip()
    extensions = params.get("extensions") or []
    max_results = int(params.get("max_results") or 100)
    base = _safe_resolve(root, subdir) if subdir else root
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            p = Path(dirpath) / fname
            if p.is_symlink() or not _permitted(p.relative_to(root)) or p.stat().st_nlink > 1:
                continue
            if p.suffix.lower() in BINARY_EXTS:
                continue
            if extensions and p.suffix.lower() not in extensions:
                continue
            rel = p.relative_to(root).as_posix()
            files.append(rel)
            if len(files) >= max_results:
                return {"files": files, "total_count": len(files), "truncated": True}
    return {"files": files, "total_count": len(files), "truncated": False}


def _search_code(root: Path, params: dict[str, Any]) -> dict[str, Any]:
    query = str(params.get("query") or "")
    if not query:
        return {"matches": [], "total_matches": 0}
    is_regex = bool(params.get("is_regex", False))
    case_sensitive = bool(params.get("case_sensitive", False))
    extensions = params.get("file_extensions") or []
    max_results = int(params.get("max_results") or 30)
    flags = 0 if case_sensitive else re.IGNORECASE
    pattern = re.compile(query if is_regex else re.escape(query), flags)
    matches: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        for fname in sorted(filenames):
            p = Path(dirpath) / fname
            if p.is_symlink() or not _permitted(p.relative_to(root)) or p.stat().st_nlink > 1:
                continue
            if p.suffix.lower() in BINARY_EXTS:
                continue
            if extensions and p.suffix.lower() not in extensions:
                continue
            try:
                lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            rel = p.relative_to(root).as_posix()
            for idx, line in enumerate(lines, start=1):
                if pattern.search(line):
                    matches.append({"file_path": rel, "line_number": idx, "line": line[:240]})
                    if len(matches) >= max_results:
                        return {"matches": matches, "total_matches": len(matches), "truncated": True}
    return {"matches": matches, "total_matches": len(matches), "truncated": False}


def _read_file(root: Path, params: dict[str, Any]) -> dict[str, Any]:
    rel = str(params.get("file_path") or params.get("path") or "").strip()
    target = _safe_resolve(root, rel)
    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    start_line = params.get("start_line")
    end_line = params.get("end_line")
    if start_line is not None or end_line is not None:
        s = max(1, int(start_line or 1))
        e = min(len(lines), int(end_line or len(lines)))
        content = "\n".join(lines[s - 1 : e])
    else:
        content = text
    return {
        "path": target.relative_to(root).as_posix(),
        "name": target.name,
        "content": content,
        "line_count": len(lines),
        "size": target.stat().st_size,
    }


def _file_tree(root: Path) -> dict[str, Any]:
    def walk(d: Path, rel_dir: str = "", depth: int = 0) -> list[dict[str, Any]]:
        if depth > 10:
            return []
        items: list[dict[str, Any]] = []
        for entry in sorted(d.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if entry.is_symlink() or not _permitted(entry.relative_to(root)):
                continue
            if entry.name.startswith(".") and entry.name not in (".gitignore", ".env.example"):
                continue
            if entry.is_dir() and entry.name in IGNORED_DIRS:
                continue
            rel = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
            if entry.is_dir():
                items.append({"name": entry.name, "path": rel, "type": "directory", "children": walk(entry, rel, depth + 1)})
            elif entry.is_file() and entry.suffix.lower() not in BINARY_EXTS:
                items.append({"name": entry.name, "path": rel, "type": "file", "size": entry.stat().st_size})
        return items

    return {"repo_path": f"bridge://{root.name}", "root_name": root.name, "tree": walk(root)}


def _write_file(root: Path, params: dict[str, Any]) -> dict[str, Any]:
    rel = str(params.get("file_path") or params.get("path") or "").strip()
    target = _safe_resolve(root, rel)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(str(params.get("content") or ""), encoding="utf-8")
    return {"ok": True, "path": target.relative_to(root).as_posix()}


def _run_tests(root: Path, params: dict[str, Any]) -> dict[str, Any]:
    selector = params.get("selector") or []
    cmd = [sys.executable, "-m", "pytest", "-q"]
    if isinstance(selector, list):
        cmd.extend(str(s) for s in selector if s)
    elif isinstance(selector, str) and selector.strip():
        cmd.append(selector.strip())
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=60)
    return {
        "returncode": proc.returncode,
        "stdout": proc.stdout[-8000:],
        "stderr": proc.stderr[-4000:],
    }


def _git_diff(root: Path) -> dict[str, Any]:
    proc = subprocess.run(["git", "diff"], cwd=root, capture_output=True, text=True, timeout=15)
    return {"diff": proc.stdout, "returncode": proc.returncode}


def _dispatch(root: Path, method: str, params: dict[str, Any]) -> Any:
    if method == "list_files":
        return _list_files(root, params)
    if method == "search_code":
        return _search_code(root, params)
    if method == "read_file" or method == "file_read":
        return _read_file(root, params)
    if method == "file_tree":
        return _file_tree(root)
    if method == "write_file":
        return _write_file(root, params)
    if method == "run_tests":
        return _run_tests(root, params)
    if method == "git_diff":
        return _git_diff(root)
    raise ValueError(f"Unsupported bridge method: {method}")


def _http_json(url: str, method: str = "GET", body: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _approved_call(root: Path, server: str, call: dict[str, Any], send) -> None:
    """Standalone download. Never let a server approve its own local operation."""
    method = call["method"]
    params = call.get("params") or {}
    actor = urllib.parse.urlsplit(server).hostname
    entry = {"run_id": call["call_id"], "requester": actor, "scope": str(root),
             "action_type": method, "parameters_sha256": hashlib.sha256(
                 json.dumps(params, sort_keys=True).encode()).hexdigest()}

    def log(status: str) -> None:
        journal = root / ".bridge-audit.jsonl"
        if journal.is_symlink() or (journal.exists() and journal.stat().st_nlink > 1):
            raise ValueError("Invalid bridge audit path")
        with journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(entry, timestamp=datetime.now(timezone.utc).isoformat(),
                                         executed_status=status)) + "\n")

    allowed = False
    if sys.stdin.isatty():
        print(f"Server {actor!r} requests {method!r} in {str(root)!r}: {params!r}")
        allowed = input("Allow this operation and send its result [yes/no]? ").strip() == "yes"
    entry.update(approver="terminal-operator" if allowed else None,
                 user_decision="approve" if allowed else "reject")
    if not allowed:
        log("denied")
        raise PermissionError("Local approval required")
    log("started")
    try:
        send(_dispatch(root, method, params))
    except Exception:
        log("failed")
        raise
    log("succeeded")


def main() -> None:
    parser = argparse.ArgumentParser(description="opencubex Local Bridge CLI")
    parser.add_argument("--server", required=True, help="Deployed server base URL (e.g. https://app.example.com)")
    parser.add_argument("--session", required=True, help="Session ID")
    parser.add_argument("--token", required=True, help="Bridge token from the web UI")
    parser.add_argument("--repo", default=".", help="Local repository folder path (default: current directory)")
    args = parser.parse_args()

    root = Path(args.repo).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: repo directory does not exist: {root}", file=sys.stderr)
        sys.exit(1)

    base = args.server.rstrip("/")
    qs = urllib.parse.urlencode({"token": args.token, "client_type": "local_bridge", "root_name": root.name})
    poll_url = f"{base}/api/sessions/{urllib.parse.quote(args.session)}/bridge/poll?{qs}"
    result_url = f"{base}/api/sessions/{urllib.parse.quote(args.session)}/bridge/result"

    print(f"opencubex Local Bridge connected -> {root} (session={args.session})")
    print("Press Ctrl+C to disconnect.")

    while True:
        try:
            payload = _http_json(poll_url, timeout=30.0)
            call = payload.get("call") if isinstance(payload, dict) else None
            if not call:
                continue
            call_id = call["call_id"]
            method = call["method"]
            try:
                def send(result):
                    _http_json(result_url, method="POST", body={
                        "token": args.token, "call_id": call_id, "ok": True, "result": result})
                _approved_call(root, base, call, send)
                print(f"[ok] {method}")
            except Exception as exc:
                _http_json(result_url, method="POST", body={"token": args.token, "call_id": call_id, "ok": False, "error": type(exc).__name__})
                print(f"[err] {method!r}: {type(exc).__name__}")
        except KeyboardInterrupt:
            print("\nBridge disconnected.")
            break
        except Exception as exc:
            print(f"[warn] poll error: {type(exc).__name__}, retrying in 2s...", file=sys.stderr)
            time.sleep(2)


if __name__ == "__main__":
    main()
