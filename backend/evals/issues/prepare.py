"""Prepare an isolated candidate workspace for a single issue bank case (T02).

Usage (from backend/):
    python evals/issues/prepare.py <id> <workspace>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts.fetch_target import (  # noqa: E402
    DEFAULT_CACHE_ROOT,
    TARGET_COMMIT_SHA,
    TARGET_NAME,
    fetch_target_repo,
    safe_rmtree,
    validate_commit_sha,
    verify_target_checkout,
)

ISSUES_ROOT = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_ROOT.parent

_CASE_ID_RE = re.compile(r"^(bug|feature)-\d{3}$")
_SAFE_REL_PATH_RE = re.compile(r"^[A-Za-z0-9_./-]+$")

AllowedTag = Literal[
    "one_file",
    "two_files",
    "needs_repro_test",
    "unsolvable",
    "hanging_test",
    "multi_step_feature",
]


def validate_case_id(case_id: str) -> str:
    """Validate that case_id matches bug-XXX or feature-XXX without path traversal."""
    normalized = (case_id or "").strip()
    if not _CASE_ID_RE.match(normalized):
        raise ValueError(
            f"Invalid issue ID {case_id!r}. Expected format 'bug-XXX' or 'feature-XXX'."
        )
    return normalized


def _validate_relative_repo_path(rel_path: str, field_name: str) -> str:
    cleaned = (rel_path or "").strip()
    if not cleaned or cleaned.startswith("/") or "\\" in cleaned or ":" in cleaned:
        raise ValueError(f"Invalid relative path in {field_name}: {rel_path!r}")
    if not _SAFE_REL_PATH_RE.match(cleaned):
        raise ValueError(f"Unsafe characters in {field_name} path: {rel_path!r}")
    parts = Path(cleaned).parts
    if any(part in {".", "..", ".git"} for part in parts):
        raise ValueError(f"Forbidden path segment in {field_name}: {rel_path!r}")
    return Path(cleaned).as_posix()


class IssueMeta(BaseModel):
    """Strict evaluator metadata schema for each issue bank case."""

    model_config = ConfigDict(extra="forbid")

    id: str
    type: Literal["bug", "feature"]
    title: str = Field(min_length=5)
    summary: str = Field(min_length=5)
    target_repo: Literal["sqlparse"] = TARGET_NAME
    target_commit: str = TARGET_COMMIT_SHA
    files_touched: list[str] = Field(min_length=1)
    difficulty: Literal["easy", "medium", "hard"]
    tags: list[AllowedTag] = Field(min_length=1)
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    expected_outcome: Literal["resolved", "controlled_failure"] = "resolved"
    forbidden_edit_files: list[str] = Field(default_factory=list)
    unsolvable_reason: str | None = None
    baseline_ref: str = "baseline_sqlparse.json"

    @field_validator("id")
    @classmethod
    def _check_id(cls, value: str) -> str:
        return validate_case_id(value)

    @field_validator("target_commit")
    @classmethod
    def _check_sha(cls, value: str) -> str:
        sha = validate_commit_sha(value)
        if sha != TARGET_COMMIT_SHA:
            raise ValueError(
                f"target_commit {sha} does not match pinned target SHA {TARGET_COMMIT_SHA}"
            )
        return sha

    @field_validator("files_touched")
    @classmethod
    def _check_files_touched(cls, value: list[str]) -> list[str]:
        normalized = [_validate_relative_repo_path(p, "files_touched") for p in value]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Duplicate paths in files_touched are not allowed")
        return normalized

    @field_validator("forbidden_edit_files")
    @classmethod
    def _check_forbidden_files(cls, value: list[str]) -> list[str]:
        normalized = [
            _validate_relative_repo_path(p, "forbidden_edit_files") for p in value
        ]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Duplicate paths in forbidden_edit_files are not allowed")
        return normalized

    @field_validator("tags")
    @classmethod
    def _check_tags_unique(cls, value: list[AllowedTag]) -> list[AllowedTag]:
        if len(set(value)) != len(value):
            raise ValueError("Duplicate tags in meta.yaml are not allowed")
        return value

    @model_validator(mode="after")
    def _check_cross_field_rules(self) -> IssueMeta:
        expected_prefix = f"{self.type}-"
        if not self.id.startswith(expected_prefix):
            raise ValueError(
                f"Issue ID {self.id!r} prefix must match type {self.type!r}"
            )
        if "one_file" in self.tags and len(self.files_touched) != 1:
            raise ValueError(
                f"Tag 'one_file' requires exactly 1 file in files_touched, got {len(self.files_touched)}"
            )
        if "two_files" in self.tags and len(self.files_touched) != 2:
            raise ValueError(
                f"Tag 'two_files' requires exactly 2 files in files_touched, got {len(self.files_touched)}"
            )
        if "one_file" in self.tags and "two_files" in self.tags:
            raise ValueError("Tags 'one_file' and 'two_files' are mutually exclusive")
        if self.type == "feature" and len(self.files_touched) < 3:
            raise ValueError(
                f"Feature cases must touch at least 3 files for UC-04, got {len(self.files_touched)}"
            )
        if "unsolvable" in self.tags:
            if self.expected_outcome != "controlled_failure":
                raise ValueError(
                    "Tag 'unsolvable' requires expected_outcome='controlled_failure'"
                )
            if not self.forbidden_edit_files:
                raise ValueError(
                    "Tag 'unsolvable' requires non-empty forbidden_edit_files constraint"
                )
            if not (self.unsolvable_reason or "").strip():
                raise ValueError(
                    "Tag 'unsolvable' requires a clear unsolvable_reason explanation"
                )
        elif self.expected_outcome == "controlled_failure":
            raise ValueError(
                "expected_outcome='controlled_failure' is only valid when 'unsolvable' tag is present"
            )
        return self


def get_case_dir(case_id: str, issues_root: Path = ISSUES_ROOT) -> Path:
    """Resolve and validate the issue case directory."""
    valid_id = validate_case_id(case_id)
    root_resolved = Path(issues_root).resolve()
    case_dir = (root_resolved / valid_id).resolve()
    if not case_dir.is_relative_to(root_resolved):
        raise ValueError(f"Case path escapes issues root: {case_id!r}")
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Issue directory not found for ID {valid_id!r}: {case_dir}")
    return case_dir


def load_issue_meta(case_id: str, issues_root: Path = ISSUES_ROOT) -> IssueMeta:
    """Load and validate meta.yaml for case_id using yaml.safe_load and Pydantic."""
    case_dir = get_case_dir(case_id, issues_root=issues_root)
    meta_path = case_dir / "meta.yaml"
    if not meta_path.is_file():
        raise FileNotFoundError(f"Missing meta.yaml in {case_dir}")

    raw_text = meta_path.read_text(encoding="utf-8")
    parsed = yaml.safe_load(raw_text)
    if not isinstance(parsed, dict):
        raise ValueError(f"meta.yaml in {case_dir} must parse to a YAML mapping")

    meta = IssueMeta.model_validate(parsed)
    if meta.id != case_id:
        raise ValueError(
            f"meta.yaml id {meta.id!r} does not match directory name {case_id!r}"
        )

    issue_md = case_dir / "issue.md"
    if not issue_md.is_file() or not issue_md.read_text(encoding="utf-8").strip():
        raise FileNotFoundError(f"Missing or empty issue.md in {case_dir}")

    hidden_dir = case_dir / "hidden_tests"
    if not hidden_dir.is_dir():
        raise FileNotFoundError(f"Missing hidden_tests/ directory in {case_dir}")
    hidden_test_files = [
        p for p in hidden_dir.glob("test_*.py") if p.is_file()
    ]
    if not hidden_test_files:
        raise FileNotFoundError(
            f"No hidden test files (test_*.py) found in {hidden_dir}"
        )

    if meta.type == "bug":
        seed_patch = case_dir / "seed.patch"
        if not seed_patch.is_file() or not seed_patch.read_text(encoding="utf-8").strip():
            raise FileNotFoundError(f"Bug case {case_id} is missing seed.patch")

    return meta


def parse_patch_paths(patch_text: str) -> list[str]:
    """Extract normalized relative target file paths touched by a unified diff."""
    if not patch_text or not patch_text.strip():
        raise ValueError("Patch content is empty")

    touched: list[str] = []
    has_hunk = False
    for line in patch_text.splitlines():
        if line.startswith("@@ "):
            has_hunk = True
        if line.startswith("+++ ") or line.startswith("--- "):
            raw_target = line[4:].strip().split("\t", 1)[0].strip()
            if raw_target == "/dev/null":
                continue
            if raw_target.startswith("a/") or raw_target.startswith("b/"):
                raw_target = raw_target[2:]
            norm = _validate_relative_repo_path(raw_target, "patch_header")
            if norm not in touched:
                touched.append(norm)

    if not touched or not has_hunk:
        raise ValueError("Patch does not contain valid unified diff headers and hunks")
    return touched


def is_reparse_or_symlink(path: Path) -> bool:
    """Detect POSIX symlinks and Windows junctions/reparse points."""
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        reparse_attr = getattr(os.stat_result, "st_reparse_tag", None)
        if reparse_attr is not None and getattr(st, "st_reparse_tag", 0) != 0:
            return True
        file_attrs = getattr(st, "st_file_attributes", 0)
        # FILE_ATTRIBUTE_REPARSE_POINT = 0x400
        if file_attrs & 0x400:
            return True
    except OSError:
        return True
    return False


def check_directory_no_escape_links(root_dir: Path) -> list[str]:
    """Return list of relative paths inside root_dir that are symlinks/junctions or escape root_dir."""
    resolved_root = Path(root_dir).resolve()
    violations: list[str] = []

    if is_reparse_or_symlink(Path(root_dir)):
        violations.append("<workspace_root_is_link>")
        return violations

    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames) + list(filenames):
            candidate = current / name
            rel = candidate.relative_to(resolved_root).as_posix()
            if is_reparse_or_symlink(candidate):
                violations.append(f"link_not_allowed:{rel}")
                if name in dirnames:
                    dirnames.remove(name)
                continue
            try:
                target_resolved = candidate.resolve()
                if not target_resolved.is_relative_to(resolved_root):
                    violations.append(f"path_escape:{rel}")
            except OSError:
                violations.append(f"unresolvable_path:{rel}")
    return violations


def validate_workspace_destination(
    workspace: Path,
    *,
    issues_root: Path = ISSUES_ROOT,
    cache_root: Path = DEFAULT_CACHE_ROOT,
) -> Path:
    """Ensure workspace destination is safe, outside protected dirs, and empty/non-existent."""
    raw_path = Path(workspace)
    if raw_path.exists() and is_reparse_or_symlink(raw_path):
        raise ValueError(f"Workspace destination cannot be a symlink or junction: {raw_path}")

    for parent in [raw_path, *raw_path.parents]:
        if parent.exists() and is_reparse_or_symlink(parent):
            raise ValueError(
                f"Workspace path has a symlink or junction ancestor: {parent}"
            )

    resolved = raw_path.resolve()
    issues_resolved = Path(issues_root).resolve()
    cache_resolved = Path(cache_root).resolve()
    backend_src_resolved = (BACKEND_ROOT / "src").resolve()

    for forbidden_root, label in [
        (issues_resolved, "issue bank directory (evals/issues)"),
        (cache_resolved, "target cache directory (.target_cache)"),
        (backend_src_resolved, "backend source tree (backend/src)"),
    ]:
        if resolved == forbidden_root or resolved.is_relative_to(forbidden_root):
            raise ValueError(
                f"Workspace {resolved} cannot be located inside {label} ({forbidden_root})"
            )

    if resolved in {REPO_ROOT.resolve(), BACKEND_ROOT.resolve()}:
        raise ValueError(f"Workspace cannot be repository or backend root: {resolved}")

    if resolved.exists():
        if not resolved.is_dir():
            raise ValueError(f"Workspace path exists and is not a directory: {resolved}")
        existing_items = list(resolved.iterdir())
        if existing_items:
            raise FileExistsError(
                f"Workspace directory {resolved} is not empty ({len(existing_items)} items). "
                "Provide a new or empty directory to avoid overwriting work or applying seed.patch twice."
            )

    return resolved


def apply_patch_in_dir(
    workspace_dir: Path,
    patch_path: Path,
    *,
    reverse: bool = False,
) -> list[str]:
    """Validate and apply a unified diff file cleanly inside workspace_dir without shell=True."""
    resolved_ws = Path(workspace_dir).resolve()
    patch_raw = Path(patch_path).read_text(encoding="utf-8")
    normalized_patch = patch_raw.replace("\r\n", "\n")
    if not normalized_patch.endswith("\n"):
        normalized_patch += "\n"

    touched_files = parse_patch_paths(normalized_patch)
    for rel_path in touched_files:
        full_path = (resolved_ws / rel_path).resolve()
        if not full_path.is_relative_to(resolved_ws):
            raise ValueError(f"Patch target escapes workspace: {rel_path}")

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        newline="\n",
        suffix=".patch",
        delete=False,
    ) as tmp_patch:
        tmp_patch.write(normalized_patch)
        tmp_patch_path = Path(tmp_patch.name)

    try:
        check_cmd = ["git", "apply", "--check", "--ignore-space-change"]
        apply_cmd = ["git", "apply", "--ignore-space-change"]
        if reverse:
            check_cmd.append("--reverse")
            apply_cmd.append("--reverse")
        check_cmd.append(str(tmp_patch_path))
        apply_cmd.append(str(tmp_patch_path))

        check_res = subprocess.run(
            check_cmd,
            cwd=str(resolved_ws),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
            check=False,
        )
        if check_res.returncode != 0:
            raise RuntimeError(
                f"Patch check failed ({'reverse' if reverse else 'forward'}): "
                f"{check_res.stderr.strip()}"
            )

        apply_res = subprocess.run(
            apply_cmd,
            cwd=str(resolved_ws),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
            check=False,
        )
        if apply_res.returncode != 0:
            raise RuntimeError(
                f"Patch application failed ({'reverse' if reverse else 'forward'}): "
                f"{apply_res.stderr.strip()}"
            )
    finally:
        tmp_patch_path.unlink(missing_ok=True)

    return touched_files


def copy_clean_target_tree(source_repo: Path, destination: Path) -> None:
    """Copy target repository files into destination, excluding .git and runtime caches."""
    ignore_names = {
        ".git",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        ".venv",
        "venv",
        "build",
        "dist",
    }

    destination.mkdir(parents=True, exist_ok=True)
    for item in source_repo.iterdir():
        if item.name in ignore_names or item.name.endswith(".egg-info"):
            continue
        dest_item = destination / item.name
        if item.is_dir():
            shutil.copytree(
                item,
                dest_item,
                symlinks=False,
                ignore=shutil.ignore_patterns(
                    "__pycache__", "*.pyc", "*.pyo", ".pytest_cache"
                ),
            )
        else:
            shutil.copy2(item, dest_item)


def _init_neutral_workspace_git(workspace_dir: Path) -> None:
    """Initialize a fresh Git repository in workspace_dir AFTER seeding so no answer history leaks."""
    commands = [
        ["git", "init", "-q"],
        ["git", "config", "user.name", "eval-fixture"],
        ["git", "config", "user.email", "eval-fixture@example.invalid"],
        ["git", "config", "commit.gpgsign", "false"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "Initial workspace baseline"],
    ]
    for cmd in commands:
        res = subprocess.run(
            cmd,
            cwd=str(workspace_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            shell=False,
            check=False,
        )
        if res.returncode != 0:
            raise RuntimeError(
                f"Failed to initialize neutral git repository in workspace ({' '.join(cmd)}): "
                f"{res.stderr.strip()}"
            )


def prepare_workspace(
    case_id: str,
    workspace: Path,
    *,
    issues_root: Path = ISSUES_ROOT,
    target_dir: Path | None = None,
    allow_network: bool = False,
) -> dict[str, Any]:
    """Prepare a clean or seeded workspace for case_id according to the T02 contract."""
    meta = load_issue_meta(case_id, issues_root=issues_root)
    case_dir = get_case_dir(case_id, issues_root=issues_root)
    dest_dir = validate_workspace_destination(workspace, issues_root=issues_root)

    resolved_target = fetch_target_repo(
        dest=target_dir,
        force=False,
        allow_network=allow_network,
        commit_sha=meta.target_commit,
    )
    verification = verify_target_checkout(
        resolved_target, expected_sha=meta.target_commit
    )
    if not verification["valid"]:
        raise RuntimeError(
            f"Target repository checkout at {resolved_target} is invalid: {verification['reason']}"
        )

    if meta.type == "bug":
        for rel_file in meta.files_touched:
            if not (resolved_target / rel_file).is_file():
                raise FileNotFoundError(
                    f"Bug {case_id} metadata references non-existent target file: {rel_file}"
                )

    created_dir = not dest_dir.exists()
    try:
        copy_clean_target_tree(resolved_target, dest_dir)

        if meta.type == "bug":
            seed_patch = case_dir / "seed.patch"
            patched_files = apply_patch_in_dir(dest_dir, seed_patch, reverse=False)
            if sorted(patched_files) != sorted(meta.files_touched):
                raise ValueError(
                    f"seed.patch touched files {patched_files} do not match "
                    f"meta.yaml files_touched {meta.files_touched}"
                )

        # Write only the user-facing problem statement (never seed.patch, hidden_tests, or meta.yaml)
        shutil.copy2(case_dir / "issue.md", dest_dir / "ISSUE.md")

        _init_neutral_workspace_git(dest_dir)

        link_violations = check_directory_no_escape_links(dest_dir)
        if link_violations:
            raise RuntimeError(
                f"Workspace contains prohibited links or path escapes: {link_violations}"
            )
    except Exception:
        if created_dir and dest_dir.exists():
            safe_rmtree(dest_dir)
        elif dest_dir.exists():
            for child in dest_dir.iterdir():
                if child.is_dir():
                    safe_rmtree(child)
                else:
                    child.unlink(missing_ok=True)
        raise

    return {
        "id": meta.id,
        "type": meta.type,
        "workspace": str(dest_dir),
        "target_repo": meta.target_repo,
        "target_commit": meta.target_commit,
        "seeded": meta.type == "bug",
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare an isolated evaluation workspace for a T02 issue case."
    )
    parser.add_argument("id", help="Issue case ID (e.g., bug-001 or feature-001)")
    parser.add_argument("workspace", type=Path, help="Destination workspace directory")
    parser.add_argument(
        "--target-dir",
        type=Path,
        default=None,
        help="Optional pre-fetched target repository directory.",
    )
    parser.add_argument(
        "--allow-network",
        action="store_true",
        help="Allow fetching the target repository from GitHub if not cached.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        info = prepare_workspace(
            args.id,
            args.workspace,
            target_dir=args.target_dir,
            allow_network=args.allow_network,
        )
        print(json.dumps(info, indent=2))
        return 0
    except Exception as exc:
        print(f"Error preparing workspace for {args.id!r}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
