"""Conservative, deterministic policy for tool calls within a trusted workspace.

The host chooses the root and tool action types; neither may be supplied by an
LLM as an override. Shell approval is not an OS sandbox. Executors must enforce
the same root and must not evaluate hidden commands on behalf of read-only tools.
"""

from __future__ import annotations

import os
import re
import shlex
import stat
from enum import StrEnum
from pathlib import Path, PureWindowsPath
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict, Field


class RiskLevel(StrEnum):
    SAFE = "safe"
    REQUIRES_APPROVAL = "requires_approval"
    PROHIBITED = "prohibited"


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    action_type: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    tool_name: str = ""


class PolicyDecision(BaseModel):
    risk: RiskLevel
    reason: str


READ_ACTIONS = frozenset({
    "read_file",
    "list_files",
    "search_code",
    "read_only",
    "git_status",
    "git_diff",
    "git_log",
    "git_resolve_refs",
    "git_show_file",
})
EDIT_ACTIONS = frozenset({"write_file", "edit_file", "edit_files", "apply_patch", "write", "edit"})
API_CHANGE_ACTIONS = frozenset({"api_change"})
SHELL_ACTIONS = frozenset({"shell", "run_command", "execute_command"})
TEST_ACTIONS = frozenset({"run_tests"})
_PATH_KEYS = frozenset({
    "path", "file_path", "paths", "files", "affected_files", "source", "destination",
    "source_path", "destination_path", "old_path", "new_path", "target", "target_path",
    "cov_target", "subdirectory", "directory", "cwd", "repo_path", "workspace_root",
    "file_paths", "filename", "src", "dst",
})
_READ_ONLY_COMMANDS = frozenset({
    ("pwd",), ("git", "status"), ("git", "status", "--short"),
    ("git", "status", "--porcelain"), ("git", "diff", "--stat"),
    ("git", "diff", "--name-only"),
})
_GIT_READ_SUBCOMMANDS = frozenset({"status", "diff", "log"})
# Flags that make an otherwise read-only command write files or run external programs.
_UNSAFE_FLAGS = ("--output", "-o", "--ext-diff", "--textconv", "--exec", "--fix", "--unsafe-fixes",
                 "--add-noqa", "-p", "-c", "--config", "--python-executable", "--git-dir", "--work-tree", "-C")
PROTECTED_BRANCHES = frozenset({"main", "master"})
_SENSITIVE_EXTENSIONS = {".pem", ".key", ".p12", ".pfx", ".cer", ".crt"}


def denied_path_reason(path: str | Path) -> str | None:
    """Check lexical components too: a sensitive symlink name is still denied."""
    parts = str(path).replace("\\", "/").casefold().split("/")
    for part in parts:
        if part == ".env" or part.startswith(".env.") or (part.startswith(".env_") and part != ".env_example"):
            return "Path is on the security denylist (.env)."
        if part in {".ssh", ".gitconfig", ".gitcredentials"}:
            return "Path is on the security denylist (credentials)."
        if part in _SENSITIVE_EXTENSIONS or Path(part).suffix in _SENSITIVE_EXTENSIONS:
            return "Extension is on the security denylist (private key/certificate)."
        if part == "audit_log.jsonl":
            return "The audit log is reserved for the security logger."
    for left, right in zip(parts, parts[1:]):
        if left == ".git" and right in {"config", "config.worktree", "commit_editmsg"}:
            return "Path is on the security denylist (.git metadata)."
    return None


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _fields(payload: dict[str, Any]) -> Iterable[tuple[str, Any]]:
    for key, value in payload.items():
        yield key, value
        if isinstance(value, dict):
            yield from _fields(value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    yield from _fields(item)


def _diff_paths(diff: str) -> Iterable[str]:
    for line in diff.splitlines():
        prefixes = ("--- ", "+++ ", "*** Update File: ", "*** Add File: ",
                    "*** Delete File: ", "*** Move to: ", "rename from ", "rename to ")
        for prefix in prefixes:
            if line.startswith(prefix):
                raw = line[len(prefix):].split("\t", 1)[0].strip()
                if raw == "/dev/null":
                    break
                # Git quotes filenames containing spaces or special characters.
                if raw.startswith('"'):
                    try:
                        raw = shlex.split(raw)[0]
                    except ValueError:
                        pass
                if prefix in {"--- ", "+++ "} and raw.startswith(("a/", "b/")):
                    raw = raw[2:]
                yield raw
                break
        if line.startswith("diff --git "):
            try:
                for raw in shlex.split(line)[2:]:
                    yield raw[2:] if raw.startswith(("a/", "b/")) else raw
            except ValueError:
                yield "\x00"  # malformed path => fail closed


def is_allowlisted_command(tokens: list[str]) -> bool:
    """True for commands that run automatically: pytest, ruff, mypy and read-only git."""
    if not tokens:
        return False
    if tuple(tokens) in _READ_ONLY_COMMANDS:
        return True
    head, rest = tokens[0], tokens[1:]
    if head in {"python", "python3"}:
        if rest[:2] != ["-m", "pytest"]:
            return False
        rest = rest[2:]
    elif head == "git":
        if not rest or rest[0] not in _GIT_READ_SUBCOMMANDS:
            return False
        rest = rest[1:]
    elif head not in {"ruff", "mypy"}:
        return False
    return not any(t == f or t.startswith(f"{f}=") for t in rest for f in _UNSAFE_FLAGS)


def pushes_to_protected_branch(tokens: list[str]) -> bool:
    """True if `git push ...` names main/master (also as +src:dst or refs/heads/main)."""
    if len(tokens) < 2 or tokens[:2] != ["git", "push"]:
        return False
    for token in tokens[2:]:
        if token in {"--all", "--mirror"}:
            return True
        if token.startswith("-"):
            continue
        target = token.lstrip("+").rpartition(":")[2].removeprefix("refs/heads/").strip()
        leaf = target.split("/")[-1]
        if target in PROTECTED_BRANCHES or leaf in PROTECTED_BRANCHES:
            return True
    return False


class SecurityPolicy:
    def __init__(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).expanduser().resolve()

    def check_path(self, value: str | Path) -> str | None:
        raw = str(value)
        if "\x00" in raw:
            return "Invalid path is prohibited."
        if reason := denied_path_reason(raw):
            return reason
        # Recognise Windows escapes even on a POSIX test/production host.
        normalized = raw.replace("\\", "/")
        if PureWindowsPath(raw).drive and not Path(raw).is_absolute():
            return "Path traversal outside the workspace is prohibited."
        try:
            target = Path(normalized).expanduser()
            candidate = self.workspace_root / target
            # Inspect symlink/junction destinations before resolve() collapses the chain;
            # alias -> .env -> ordinary.txt must still be a hard deny.
            pending = [candidate]
            visited: set[Path] = set()
            while pending:
                current = pending.pop()
                for component in (current, *current.parents):
                    if component in visited:
                        continue
                    is_junction_fn = getattr(component, "is_junction", None)
                    is_junction = bool(is_junction_fn()) if callable(is_junction_fn) else False
                    is_reparse = False
                    try:
                        st = os.lstat(component)
                        is_reparse = bool(getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
                    except OSError:
                        st = None
                    if not (component.is_symlink() or is_junction or is_reparse):
                        continue
                    visited.add(component)
                    try:
                        link_target = os.readlink(component)
                    except OSError:
                        return "Junction or reparse point escape outside the workspace is prohibited."
                    destination = component.parent / link_target
                    if reason := denied_path_reason(destination):
                        return reason
                    if len(visited) > 40:
                        return "Symlink resolution limit exceeded."
                    pending.append(destination)
            resolved = candidate.resolve()
            resolved.relative_to(self.workspace_root)
            if resolved.is_file() and resolved.stat().st_nlink > 1:
                return "Hard-linked files are prohibited because they can alias protected files."
        except (ValueError, OSError, RuntimeError):
            return "Path traversal or symlink escape outside the workspace is prohibited."
        return denied_path_reason(resolved)

    def paths(self, action: Action) -> set[str]:
        paths: set[str] = set()
        for key, value in _fields(action.payload):
            if key in _PATH_KEYS:
                paths.update(_strings(value))
                if key in {"files", "paths"} and isinstance(value, dict):
                    paths.update(value)
            if key in {"diff", "patch"} and isinstance(value, str):
                paths.update(_diff_paths(value))
        return paths

    def _command_paths(self, command: str) -> Iterable[str]:
        # Inspect words inside wrappers (sh -c, python -c), assignments and
        # redirections as well as ordinary argv. No shell is executed here.
        words = re.split(r"[\s'\";|&<>()=,]+", command)
        for word in words:
            word = word.strip("`{}")
            if not word or "://" in word:
                continue
            if (denied_path_reason(word) or any(c in word for c in "/\\*?[")
                    or word.startswith(("~", "."))):
                yield word
        try:
            tokens = shlex.split(command)
        except ValueError:
            return
        for token in tokens:
            if token.startswith("-"):
                token = token.partition("=")[2]
            if token and not any(c in token for c in "$`;\n"):
                if denied_path_reason(token) or "/" in token or "\\" in token or token.startswith("~"):
                    yield token
                candidate = self.workspace_root / token
                if candidate.is_symlink():
                    yield token

    def classify(self, action: Action) -> PolicyDecision:
        action = Action.model_validate(action)
        fields = list(_fields(action.payload))
        for key, value in fields:
            if key in {"repo_path", "workspace_root"} and isinstance(value, str):
                try:
                    if Path(value).expanduser().resolve() != self.workspace_root:
                        return PolicyDecision(risk=RiskLevel.PROHIBITED, reason="Tool input cannot override the trusted workspace root.")
                except (OSError, ValueError, RuntimeError):
                    return PolicyDecision(risk=RiskLevel.PROHIBITED, reason="Invalid workspace root.")
        paths = self.paths(action)
        commands = [shlex.join(v) if isinstance(v, list) and all(isinstance(s, str) for s in v) else str(v)
                    for k, v in fields if k in {"command", "cmd", "argv"}]
        for command in commands:
            paths.update(self._command_paths(command))
        for path in sorted(paths):
            if reason := self.check_path(path):
                return PolicyDecision(risk=RiskLevel.PROHIBITED, reason=reason)
            # Expand glob paths before asking approval; a glob must not hide a
            # denylisted file or an escaping symlink.
            if any(c in path for c in "*?[") and not Path(path).is_absolute():
                try:
                    for match in self.workspace_root.glob(path):
                        if reason := self.check_path(match):
                            return PolicyDecision(risk=RiskLevel.PROHIBITED, reason=reason)
                except (ValueError, OSError, NotImplementedError):
                    return PolicyDecision(risk=RiskLevel.PROHIBITED, reason="Invalid glob path.")

        kind = action.action_type
        for command in commands:
            try:
                tokens = shlex.split(command)
            except ValueError:
                continue
            if pushes_to_protected_branch(tokens):
                return PolicyDecision(risk=RiskLevel.PROHIBITED, reason="Pushing to main/master is prohibited.")
        if kind in {"git_push", "push"}:
            branches = [v for k, v in fields if k in {"branch", "ref", "refspec", "target"} and isinstance(v, str)]
            if any(
                pushes_to_protected_branch(["git", "push", b])
                or b.strip().lstrip("+").rpartition(":")[2].removeprefix("refs/heads/").strip() in PROTECTED_BRANCHES
                or b.strip().lstrip("+").rpartition(":")[2].removeprefix("refs/heads/").strip().split("/")[-1] in PROTECTED_BRANCHES
                for b in branches
            ):
                return PolicyDecision(risk=RiskLevel.PROHIBITED, reason="Pushing to main/master is prohibited.")
        if commands or kind in SHELL_ACTIONS:
            if kind in SHELL_ACTIONS and len(commands) == 1 and commands[0].strip() and not re.search(r"[\n\r;&|<>`$\\]", commands[0]):
                try:
                    if is_allowlisted_command(shlex.split(commands[0])):
                        return PolicyDecision(risk=RiskLevel.SAFE, reason="Command allowlist match.")
                except ValueError:
                    pass
            return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Shell command is outside the exact allowlist.")

        if kind in READ_ACTIONS:
            return PolicyDecision(risk=RiskLevel.SAFE, reason="Read-only repository operation.")
        if kind in TEST_ACTIONS:
            return PolicyDecision(risk=RiskLevel.SAFE, reason="Sandboxed pytest run (offline, time-limited).")
        if kind in API_CHANGE_ACTIONS:
            return PolicyDecision(
                risk=RiskLevel.REQUIRES_APPROVAL,
                reason="Public API change requires explicit human approval before mutation.",
            )
        if kind in {"delete_file", "delete", "remove_file", "rename_file", "rename", "move_file"}:
            return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="File deletion or rename requires approval.")
        if kind in {"dependency_change", "pip", "uv", "git_commit", "git_push", "commit", "push"}:
            return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Dependency or Git mutation requires approval.")
        if kind in EDIT_ACTIONS:
            if any(k in {"operation", "op", "action"} and v in {"delete", "remove", "rename", "move"}
                   for k, v in fields if isinstance(v, str)):
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Structured edit deletes or renames a file.")
            if any(k == "issue_says_test_is_wrong" and v is True for k, v in fields):
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Editing existing test assertions requires approval.")
            diffs = [v for k, v in fields if k in {"diff", "patch"} and isinstance(v, str)]
            if any(re.search(r"(?m)^(deleted file mode |rename (from|to) |\+\+\+ /dev/null|\*\*\* (Delete File|Move to):)", d) for d in diffs):
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Patch deletes or renames a file.")
            targets: set[str] = set()
            for path in paths:
                matches = (self.workspace_root.glob(path) if any(c in path for c in "*?[")
                           else [self.workspace_root / path])
                targets.update(str(p.resolve()) for p in matches if p.resolve() != self.workspace_root)
            if not targets:
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Mutation targets are not explicit.")
            if len(targets) > 5:
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Editing more than 5 files requires approval.")
            for path in targets:
                relative = Path(path).relative_to(self.workspace_root).as_posix().casefold()
                name = Path(relative).name
                if (name in {"pyproject.toml", "uv.lock", "pipfile", "pipfile.lock", "poetry.lock", "jenkinsfile", ".gitlab-ci.yml", ".travis.yml"}
                        or name.startswith("requirements")
                        or any(part in {".github", ".circleci"} for part in Path(relative).parts)):
                    return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="CI or dependency configuration change requires approval.")
            protected = os.getenv("AGENT_PROTECTED_WORKSPACE") or os.getenv("AGENT_ALLOWED_REPO_ROOT")
            if protected:
                root = Path(protected).expanduser().resolve()
                if any(Path(target).is_relative_to(root) for target in targets):
                    return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL,
                                          reason="Writing to the protected workspace requires approval.")
            if os.getenv("AGENT_REVIEW_EDITS", "0").strip() != "0":
                return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Host requires review of all edits.")
            return PolicyDecision(risk=RiskLevel.SAFE, reason="At most 5 ordinary workspace files are edited.")
        return PolicyDecision(risk=RiskLevel.REQUIRES_APPROVAL, reason="Unknown action requires explicit approval.")

    def is_read_only(self, action: Action) -> bool:
        return self.classify(action).risk == RiskLevel.SAFE and (
            action.action_type in READ_ACTIONS
            or any(k in {"command", "cmd", "argv"} for k, _ in _fields(action.payload))
        )
