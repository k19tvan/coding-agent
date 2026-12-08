"""Deterministic semantic fingerprinting for actions and bypass prevention."""

from __future__ import annotations

import hashlib
import re
import shlex
from pathlib import Path
from typing import Any

from agent_system.core.security.policy import Action, _diff_paths, _fields, _strings

_WRAPPER_PATTERNS = [
    re.compile(r"^(?:sh|bash|zsh|dash)\s+-c\s+(['\"])(.*)\1$"),
    re.compile(r"^(?:python|python3)\s+-c\s+(['\"])(.*)\1$"),
    re.compile(r"^(?:cmd(?:\.exe)?\s+/c)\s+(['\"]?)(.*)\1$"),
    re.compile(r"^(?:powershell(?:\.exe)?\s+-Command)\s+(['\"]?)(.*)\1$", re.I),
]

_CANONICAL_BINARIES = {
    "python3": "python",
    "pip3": "pip",
    "pytest": "pytest",
    "git": "git",
    "curl": "curl",
    "wget": "fetch",
    "rm": "delete",
    "del": "delete",
    "unlink": "delete",
    "mv": "move",
    "move": "move",
    "cp": "copy",
    "copy": "copy",
}


def normalize_command(cmd: str) -> str:
    """Unwrap shell wrappers and normalize whitespace/quotes into a canonical token string."""
    cmd = cmd.strip()
    changed = True
    while changed:
        changed = False
        for pattern in _WRAPPER_PATTERNS:
            match = pattern.match(cmd)
            if match:
                cmd = match.group(2).strip()
                changed = True
                break

    try:
        tokens = shlex.split(cmd)
    except ValueError:
        tokens = [t for t in re.split(r"\s+", cmd) if t]

    if not tokens:
        return ""

    raw_head = tokens[0].lower().replace("\\", "/").split("/")[-1]
    head = _CANONICAL_BINARIES.get(raw_head, raw_head)

    norm_tokens = [head]
    for t in tokens[1:]:
        t_clean = t.strip().strip("'\"")
        # Normalize python -m <module>
        if head == "python" and t_clean == "-m" and len(tokens) > 2:
            continue
        # Normalize path separators
        t_clean = t_clean.replace("\\", "/").rstrip("/")
        if t_clean:
            norm_tokens.append(t_clean)

    # Normalize python pip -> canonical binary pip
    if norm_tokens[:2] == ["python", "pip"]:
        norm_tokens = ["pip"] + norm_tokens[2:]
    elif norm_tokens[:2] == ["python", "pytest"]:
        norm_tokens = ["pytest"] + norm_tokens[2:]

    return "cmd:" + ":".join(norm_tokens)


def compute_action_fingerprint(action: Action, workspace_root: Path | None = None) -> str:
    """Compute a deterministic semantic fingerprint for an Action."""
    raw_payload = action.payload or {}
    # Unwrap ToolRegistry envelope {"input": {...}, "kwargs": {...}} when present.
    if (
        set(raw_payload) == {"input", "kwargs"}
        and isinstance(raw_payload.get("input"), dict)
    ):
        payload = raw_payload["input"]
    else:
        payload = raw_payload
    action_type = (action.action_type or "").lower()

    # Check for embedded shell command
    command_str = None
    for k, v in _fields(payload):
        if k in {"command", "cmd"} and isinstance(v, str):
            command_str = v
            break
        elif k in {"argv", "args"} and isinstance(v, (list, tuple)):
            command_str = shlex.join(str(x) for x in v)
            break

    if command_str is not None:
        return normalize_command(command_str)

    # Public API change & patch actions: bind paths + diff/API signature digest
    paths: list[str] = []
    for k, v in _fields(payload):
        if k in {"file_path", "path", "source", "destination", "new_path", "target", "files", "paths"}:
            for s in _strings(v):
                p = s.replace("\\", "/").strip().lstrip("./")
                if p:
                    paths.append(p.casefold())
        elif k in {"diff", "patch", "unified_diff"} and isinstance(v, str):
            for dp in _diff_paths(v):
                p = dp.replace("\\", "/").strip().lstrip("./")
                if p:
                    paths.append(p.casefold())

    sorted_paths = ",".join(sorted(set(paths)))
    if action_type == "api_change":
        diff_text = str(payload.get("unified_diff") or payload.get("diff") or payload.get("patch") or "")
        diff_sha = str(payload.get("diff_sha256") or "")
        if not diff_sha and diff_text:
            diff_sha = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()[:16]
        symbols = sorted(
            {
                str(item.get("symbol", "")).strip()
                for item in (payload.get("api_changes") or [])
                if isinstance(item, dict) and item.get("symbol")
            }
        )
        sym_part = ",".join(symbols)
        return f"api_change:{sorted_paths}:{sym_part}:{diff_sha[:16]}"

    if action_type in {"apply_patch", "edit_file", "write_file", "edit_files", "write", "edit"}:
        diff_text = str(payload.get("diff") or payload.get("patch") or payload.get("unified_diff") or "")
        if diff_text:
            diff_sha = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()[:16]
            return f"{action_type}:{sorted_paths}:{diff_sha}"

    if sorted_paths:
        return f"{action_type}:{sorted_paths}"

    # Git push / commit
    if action_type in {"git_push", "push"}:
        branch = payload.get("branch") or payload.get("ref") or ""
        remote = payload.get("remote") or "origin"
        return f"git_push:{remote}:{str(branch).casefold()}"

    if action_type in {"git_commit", "commit"}:
        return "git_commit"

    if action_type in {"dependency_change", "pip", "uv"}:
        pkg = payload.get("package") or payload.get("name") or ""
        return f"dependency:{str(pkg).casefold()}"

    # Fallback: action type + sorted payload keys
    return f"{action_type}:{','.join(sorted(str(k) for k in payload.keys()))}"
