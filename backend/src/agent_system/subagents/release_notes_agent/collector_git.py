"""UC-09 git collection helpers.

Facade policy and compatibility hooks are read at call time.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any


from agent_system.core.contracts import GitReadInput
from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.release_notes_agent.contracts import CommitRecord, ReleaseNotesError


from . import collector as _facade


def resolve_git_worktree_root(
    repo_path: str | Path, *, boundary_root: Path | None = None,
) -> Path:
    """Resolve a Git worktree without widening a preconfigured workspace boundary."""
    try:
        candidate = Path(repo_path).expanduser().resolve()
        if not candidate.is_dir():
            raise ValueError("Repository path is not an existing directory.")
        proc = subprocess.run(
            ["git", "-C", str(candidate), "-c", "core.hooksPath=/dev/null",
             "--no-pager", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=15, check=False, shell=False,
        )
        if proc.returncode or not proc.stdout.strip():
            raise ValueError("Repository path is not inside a Git worktree.")
        git_root = Path(proc.stdout.strip()).resolve()
        if candidate != git_root and git_root not in candidate.parents:
            raise ValueError("Resolved Git root does not contain repository path.")
        if boundary_root is not None and not git_root.is_relative_to(boundary_root.resolve()):
            raise ValueError("Resolved Git root escapes configured workspace boundary.")
        return git_root
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        raise ReleaseNotesError(str(exc), code="invalid_request") from exc


def _parse_structured_git_log(
    raw_output: str,
    *,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[CommitRecord]:
    """Parse `%x1e%H%x1f%h%x1f%an%x1f%aI%x1f%s%x1f%b%x1d` + `--name-only` records."""
    if not raw_output.strip():
        return []

    records: list[CommitRecord] = []
    chunks = raw_output.split("\x1e")
    for chunk in chunks:
        if not chunk.strip():
            continue
        meta_part, sep, files_part = chunk.partition("\x1d")
        if not sep:
            continue
        fields = meta_part.split("\x1f", 5)
        if len(fields) < 6:
            continue
        sha_raw, short_raw, author_raw, date_raw, subject_raw, body_raw = fields
        # Git versions emit either Z or +00:00 for the same UTC timestamp.
        authored = date_raw.strip()
        if authored.endswith("+00:00"):
            authored = authored[:-6] + "Z"
        sha = sha_raw.strip().lower()
        short_sha = short_raw.strip().lower()
        if len(sha) != 40 or len(short_sha) < 7:
            continue

        touched: list[str] = []
        for raw_line in files_part.splitlines():
            if not raw_line.strip():
                continue
            norm_file = _facade._unquote_git_path(raw_line)
            if not norm_file:
                continue
            if reason := (denied_path_reason(norm_file) or policy.check_path(norm_file)):
                warn_msg = f"Excluded security-sensitive path '{norm_file}' from commit {short_sha}: {reason}"
                if warn_msg not in warnings:
                    warnings.append(warn_msg)
                continue
            if norm_file not in touched:
                touched.append(norm_file)

        records.append(
            CommitRecord(
                sha=sha,
                short_sha=short_sha,
                subject=_facade._redact_evidence_text(subject_raw.strip()),
                body=_facade._redact_evidence_text(body_raw.strip()),
                author_name=author_raw.strip(),
                authored_date=authored,
                files_touched=touched,
            )
        )
    return records


def _paginate_commits(
    registry: Any,
    *,
    repo_str: str,
    commit_range: str,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[CommitRecord]:
    """Paginate `git_log` in structured mode up to `MAX_COMMITS`, failing explicitly on overflow."""
    commits: list[CommitRecord] = []
    seen_shas: set[str] = set()
    skip = 0
    page_size = _facade.COMMIT_PAGE_SIZE

    while True:
        log_out = registry.call(
            "git_log",
            GitReadInput(
                repo_path=repo_str,
                ref=commit_range,
                format="structured",
                max_count=page_size,
                skip=skip,
                max_chars=_facade.MAX_LOG_CHARS,
            ),
        )
        if not log_out.success:
            raise ReleaseNotesError(
                log_out.error or f"Failed to read commit log for range '{commit_range}'.",
                code="invalid_git_ref",
            )

        if log_out.truncated:
            if page_size > 1:
                page_size = max(1, page_size // 10)
                continue
            raise ReleaseNotesError(
                f"Single commit log entry at offset {skip} exceeded {_facade.MAX_LOG_CHARS} characters.",
                code="evidence_limit_exceeded",
            )

        page_records = _facade._parse_structured_git_log(
            log_out.output,
            policy=policy,
            warnings=warnings,
        )
        if not page_records:
            break

        for rec in page_records:
            if rec.sha not in seen_shas:
                seen_shas.add(rec.sha)
                commits.append(rec)

        if len(commits) > _facade.MAX_COMMITS:
            raise ReleaseNotesError(
                f"Commit range '{commit_range}' contains more than {_facade.MAX_COMMITS} commits; "
                "narrow base_ref..head_ref before generating release notes.",
                code="evidence_limit_exceeded",
            )

        if len(page_records) < page_size:
            break

        skip += len(page_records)
        if page_size < _facade.COMMIT_PAGE_SIZE:
            page_size = _facade.COMMIT_PAGE_SIZE

    return commits
