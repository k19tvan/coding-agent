"""UC-09 api collection helpers.

Facade policy and compatibility hooks are read at call time.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


from agent_system.analysis.contracts import PublicAPIDiff
from agent_system.analysis.public_api import public_api_diff, public_api_snapshot
from agent_system.core.contracts import GitShowFileInput, GitShowFileOutput, ReadFileInput
from agent_system.subagents.release_notes_agent.contracts import ChangedFileRecord


from . import collector as _facade


def _collect_python_api_diff(
    registry: Any,
    *,
    repo_root: Path,
    repo_str: str,
    effective_base_sha: str,
    resolved_head_sha: str,
    include_uncommitted: str,
    changed_files: list[ChangedFileRecord],
    truncation_notes: list[str],
    warnings: list[str],
) -> tuple[PublicAPIDiff, bool]:
    """Read historical Python blobs via `git_show_file` and compute AST-based `PublicAPIDiff`."""
    before_blobs: dict[str, str | None] = {}
    after_blobs: dict[str, str | None] = {}
    file_renames: dict[str, str] = {}
    file_commits: dict[str, list[str]] = {}
    any_blob_truncated = False

    py_candidates = [f for f in changed_files if f.is_python and not f.is_test]
    non_py_code_candidates = [
        f
        for f in changed_files
        if not f.is_python
        and not f.is_test
        and not f.is_doc
        and not f.is_binary
        and Path(f.path).suffix.lower() in _facade._NON_PYTHON_CODE_EXTENSIONS
    ]
    if not py_candidates and not non_py_code_candidates:
        return PublicAPIDiff(summary="No non-test Python files modified."), False

    for rec in non_py_code_candidates:
        file_commits[rec.path] = list(rec.commit_shas)
        if rec.old_path:
            file_commits[rec.old_path] = list(rec.commit_shas)
        if rec.status == "renamed" and rec.old_path:
            file_renames[rec.path] = rec.old_path
        if rec.status not in {"added", "copied"}:
            before_path = rec.old_path if (rec.status == "renamed" and rec.old_path) else rec.path
            before_blobs[before_path] = ""
        if rec.status != "deleted":
            after_blobs[rec.path] = ""

    for rec in py_candidates:
        file_commits[rec.path] = list(rec.commit_shas)
        if rec.old_path:
            file_commits[rec.old_path] = list(rec.commit_shas)

        if rec.status == "renamed" and rec.old_path:
            file_renames[rec.path] = rec.old_path

        # Read `before` blob at effective_base_sha (except newly added or copied files)
        if rec.status not in {"added", "copied"}:
            before_path = rec.old_path if (rec.status == "renamed" and rec.old_path) else rec.path
            b_out: GitShowFileOutput = registry.call(
                "git_show_file",
                GitShowFileInput(
                    repo_path=repo_str,
                    commit_sha=effective_base_sha,
                    file_path=before_path,
                    max_bytes=_facade.MAX_BLOB_BYTES,
                ),
            )
            if not b_out.success:
                before_blobs[before_path] = None
                any_blob_truncated = True
                rec.truncated |= True
                msg = f"Could not read base blob '{effective_base_sha[:7]}:{before_path}': {b_out.error}"
                warnings.append(msg)
                truncation_notes.append(msg)
            elif b_out.too_large:
                before_blobs[before_path] = None
                any_blob_truncated = True
                rec.truncated |= True
                truncation_notes.append(
                    f"Base blob '{effective_base_sha[:7]}:{before_path}' ({b_out.size_bytes} bytes) "
                    f"exceeded {_facade.MAX_BLOB_BYTES} bytes."
                )
            elif b_out.is_binary:
                before_blobs[before_path] = "\x00"
            elif b_out.exists:
                before_blobs[before_path] = b_out.content

        # Read `after` blob at resolved_head_sha, staged index, or working tree
        if rec.status != "deleted":
            if include_uncommitted == "working_tree" and (repo_root / rec.path).is_file():
                max_read_chars = min(_facade.MAX_BLOB_BYTES, 100_000)
                disk_file = repo_root / rec.path
                try:
                    disk_size = disk_file.stat().st_size
                except OSError:
                    disk_size = max_read_chars + 1

                if disk_size > max_read_chars:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    truncation_notes.append(
                        f"Working-tree file '{rec.path}' ({disk_size} bytes) exceeded {max_read_chars} bytes."
                    )
                else:
                    rf_out = registry.call(
                        "read_file",
                        ReadFileInput(
                            repo_path=repo_str,
                            file_path=rec.path,
                            max_chars=max_read_chars,
                        ),
                    )
                    if not rf_out.success or rf_out.truncated:
                        after_blobs[rec.path] = None
                        any_blob_truncated = True
                        rec.truncated |= True
                        if rf_out.truncated:
                            truncation_notes.append(
                                f"Working-tree file '{rec.path}' exceeded {max_read_chars} characters."
                            )
                        else:
                            msg = f"Could not read working-tree file '{rec.path}': {rf_out.error}"
                            warnings.append(msg)
                            truncation_notes.append(msg)
                    else:
                        after_blobs[rec.path] = rf_out.content
            else:
                target_blob_rev = "INDEX" if include_uncommitted == "staged" else resolved_head_sha
                a_out: GitShowFileOutput = registry.call(
                    "git_show_file",
                    GitShowFileInput(
                        repo_path=repo_str,
                        commit_sha=target_blob_rev,
                        file_path=rec.path,
                        max_bytes=_facade.MAX_BLOB_BYTES,
                    ),
                )
                if not a_out.success:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    msg = f"Could not read head blob '{resolved_head_sha[:7]}:{rec.path}': {a_out.error}"
                    warnings.append(msg)
                    truncation_notes.append(msg)
                elif a_out.too_large:
                    after_blobs[rec.path] = None
                    any_blob_truncated = True
                    rec.truncated |= True
                    truncation_notes.append(
                        f"Head blob '{resolved_head_sha[:7]}:{rec.path}' ({a_out.size_bytes} bytes) "
                        f"exceeded {_facade.MAX_BLOB_BYTES} bytes."
                    )
                elif a_out.is_binary:
                    after_blobs[rec.path] = "\x00"
                elif a_out.exists:
                    after_blobs[rec.path] = a_out.content
                else:
                    after_blobs[rec.path] = None

    before_snap = public_api_snapshot(before_blobs)
    after_snap = public_api_snapshot(after_blobs)
    for w in (*before_snap.warnings, *after_snap.warnings):
        if w not in warnings:
            warnings.append(w)

    diff = public_api_diff(
        before_snap,
        after_snap,
        file_renames=file_renames,
        file_commits=file_commits,
    )
    return diff, any_blob_truncated


def _merge_api_symbols_into_files(
    changed_files: list[ChangedFileRecord],
    api_diff: PublicAPIDiff,
) -> None:
    by_path: dict[str, ChangedFileRecord] = {}
    for rec in changed_files:
        by_path[rec.path] = rec
        if rec.old_path and rec.old_path not in by_path:
            by_path[rec.old_path] = rec

    all_api_items = (
        *api_diff.breaking_changes,
        *api_diff.non_breaking_changes,
        *api_diff.unknown_changes,
    )
    for item in all_api_items:
        rec = by_path.get(item.file_path) or (
            by_path.get(item.old_file_path) if item.old_file_path else None
        )
        if rec is None:
            continue
        candidates = [item.symbol]
        if " -> " in item.symbol:
            candidates.extend(part.strip() for part in item.symbol.split(" -> "))
        for raw_sym in list(candidates):
            if "." in raw_sym and " -> " not in raw_sym:
                candidates.extend(seg for seg in raw_sym.split(".") if seg)
        for cand in candidates:
            if cand and cand not in rec.symbols_touched:
                rec.symbols_touched.append(cand)
