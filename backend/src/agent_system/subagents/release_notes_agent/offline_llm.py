"""Deterministic offline LLM double for UC-09 (`LLM_PROVIDER=fake`).

IMPORTANT:
- This class is an OFFLINE DETERMINISTIC TEST DOUBLE, not a live generative model.
- It executes through the exact same `ReleaseNotesAgent` LangGraph pipeline, `SkillLoader` /
  `SkillScopedRegistry`, prompt construction (`prompts.py`), `GroundingValidator`, and Markdown
  renderers as a live `LLMClient`.
- It inspects ONLY the sanitized XML blocks (`<commit_data>`, `<diff_data>`, `<api_diff_data>`,
  `<issue_data>`, `<test_evidence>`) inside the `user` prompt message. It never reads files from
  disk, never executes Git commands, and deliberately ignores untrusted commit subjects/bodies so
  vague (`wip`, `misc`) or misleading commit messages cannot corrupt release notes.
"""

from __future__ import annotations

from collections.abc import Sequence
import json
import re
from typing import Any

from agent_system.core.llm.client import LLMMessage, LLMResponse
from agent_system.subagents.release_notes_agent.prompts import (
    API_DIFF_TAG,
    COMMIT_TAG,
    DIFF_TAG,
    ISSUE_TAG,
    TEST_TAG,
)

__all__ = ["OfflineReleaseNotesLLM"]

_ISSUE_BUG_KEYWORDS_RE = re.compile(
    r"\b(?:bug|crash\w*|errors?|exceptions?|fail\w*|fix\w*|broken|wrong|incorrect|"
    r"zerodivision\w*|valueerror|typeerror|keyerror|indexerror|null|none|empty|overflow|"
    r"off-by-one|regress\w*|defect)\b",
    re.IGNORECASE,
)
_DIFF_GUARD_RE = re.compile(
    r"\b(?:raise\s+[A-Za-z_]\w*|try\s*:|except\b|if\s+not\b|is\s+None\b|==\s*0\b|<=\s*0\b|"
    r"len\([^)]+\)\s*==\s*0)\b"
)
_SAFE_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")


def _extract_json_tag(prompt: str, tag: str) -> dict[str, Any]:
    pattern = rf"<{re.escape(tag)}>\s*(.*?)\s*</{re.escape(tag)}>"
    match = re.search(pattern, prompt, re.DOTALL)
    if not match:
        return {}
    raw = match.group(1).strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _clean_symbol_list(raw_symbols: Any, *, limit: int = 4) -> list[str]:
    if not isinstance(raw_symbols, list):
        return []
    out: list[str] = []
    for item in raw_symbols:
        if not isinstance(item, str):
            continue
        sym = item.strip()
        if sym and _SAFE_IDENT_RE.fullmatch(sym) and sym not in out:
            out.append(sym)
        if len(out) >= limit:
            break
    return out


class OfflineReleaseNotesLLM:
    """Deterministic offline LLM double synthesizing grounded `ReleaseNotesDraft` JSON from prompt blocks."""

    name = "offline_release_notes"

    def __init__(self, model: str = "offline-release-notes-v1") -> None:
        self.model = model
        self.calls: list[list[LLMMessage]] = []

    @property
    def call_count(self) -> int:
        return len(self.calls)

    def complete(
        self,
        messages: Sequence[LLMMessage],
        response_schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.calls.append(list(messages))
        initial_user_msg = next((m.content for m in messages if m.role == "user"), "")

        commit_data = _extract_json_tag(initial_user_msg, COMMIT_TAG)
        diff_data = _extract_json_tag(initial_user_msg, DIFF_TAG)
        api_diff = _extract_json_tag(initial_user_msg, API_DIFF_TAG)
        issue_data = _extract_json_tag(initial_user_msg, ISSUE_TAG)
        test_data = _extract_json_tag(initial_user_msg, TEST_TAG)

        draft = _synthesize_draft(
            commit_data=commit_data,
            diff_data=diff_data,
            api_diff=api_diff,
            issue_data=issue_data,
            test_data=test_data,
        )
        return LLMResponse(text=json.dumps(draft, ensure_ascii=False, indent=2), model=self.model)


def _synthesize_draft(
    *,
    commit_data: dict[str, Any],
    diff_data: dict[str, Any],
    api_diff: dict[str, Any],
    issue_data: dict[str, Any],
    test_data: dict[str, Any],
) -> dict[str, Any]:
    commits: list[dict[str, Any]] = list(commit_data.get("commits") or [])
    changed_files: list[dict[str, Any]] = list(diff_data.get("changed_files") or [])
    issues: list[dict[str, Any]] = list(issue_data.get("issues") or [])

    version_tag = str(commit_data.get("version_tag") or "Unreleased").strip() or "Unreleased"
    raw_release_date = commit_data.get("release_date")
    release_date = str(raw_release_date).strip() if isinstance(raw_release_date, str) and raw_release_date.strip() else None

    all_commit_refs: list[str] = []
    for c in commits:
        sha_str = str(c.get("short_sha") or c.get("sha") or "").strip().lower()[:12]
        if sha_str and sha_str not in all_commit_refs:
            all_commit_refs.append(sha_str)

    if not all_commit_refs:
        head_sha = str(commit_data.get("resolved_head_sha") or "").strip().lower()[:12]
        if head_sha:
            all_commit_refs.append(head_sha)

    issue_ids: list[str] = [
        str(iss.get("issue_id")).strip()
        for iss in issues
        if isinstance(iss, dict) and str(iss.get("issue_id") or "").strip()
    ]

    file_by_path: dict[str, dict[str, Any]] = {}
    for rec in changed_files:
        p = str(rec.get("path") or "").strip()
        if p:
            file_by_path[p] = rec
        old_p = str(rec.get("old_path") or "").strip()
        if old_p and old_p not in file_by_path:
            file_by_path[old_p] = rec

    def _refs_for_files(paths: Sequence[str], *, include_issues: bool = False) -> list[str]:
        refs: list[str] = []
        norm_targets = {p.strip() for p in paths if p and p.strip()}
        for target in paths:
            rec = file_by_path.get(target.strip())
            if rec:
                for s in rec.get("commit_shas") or []:
                    short = str(s).strip().lower()[:12]
                    if short and short not in refs:
                        refs.append(short)
        if not refs and norm_targets:
            for c in commits:
                touched = {str(fp).strip() for fp in (c.get("files_touched") or [])}
                if not norm_targets.isdisjoint(touched):
                    short = str(c.get("short_sha") or c.get("sha") or "").strip().lower()[:12]
                    if short and short not in refs:
                        refs.append(short)
        if not refs and all_commit_refs:
            refs.append(all_commit_refs[0])
        if include_issues:
            for iid in issue_ids:
                if iid not in refs:
                    refs.append(iid)
        return refs

    breaking_api: list[dict[str, Any]] = list(api_diff.get("breaking_changes") or [])
    non_breaking_api: list[dict[str, Any]] = list(api_diff.get("non_breaking_changes") or [])
    unknown_api: list[dict[str, Any]] = list(api_diff.get("unknown_changes") or [])
    has_breaking = bool(api_diff.get("has_breaking_changes")) or bool(breaking_api)
    has_unknown = bool(api_diff.get("has_unknown_changes")) or bool(unknown_api)

    is_doc_only = bool(changed_files) and all(
        bool(f.get("is_doc")) and not bool(f.get("is_python"))
        for f in changed_files
    )
    has_test_files = any(bool(f.get("is_test")) for f in changed_files)

    # Detect whether issues or diff hunks indicate a bug fix on existing runtime code
    issue_text_combined = " ".join(
        f"{iss.get('title', '')} {iss.get('body', '')}" for iss in issues
    )
    issue_signals_bug = bool(_ISSUE_BUG_KEYWORDS_RE.search(issue_text_combined))

    added_api_by_file: dict[str, list[str]] = {}
    compat_api_by_file: dict[str, list[str]] = {}
    for item in non_breaking_api:
        fpath = str(item.get("file_path") or "").strip()
        sym = str(item.get("symbol") or "").strip()
        ctype = str(item.get("change_type") or "")
        if not fpath or not sym or not _SAFE_IDENT_RE.fullmatch(sym):
            continue
        if ctype in ("added_symbol", "export_added"):
            if sym not in added_api_by_file.setdefault(fpath, []):
                added_api_by_file[fpath].append(sym)
        elif ctype == "compatible_signature_change":
            if sym not in compat_api_by_file.setdefault(fpath, []):
                compat_api_by_file[fpath].append(sym)

    breaking_by_file: dict[str, list[dict[str, Any]]] = {}
    for b_item in breaking_api:
        fpath = str(b_item.get("file_path") or "").strip()
        if fpath:
            breaking_by_file.setdefault(fpath, []).append(b_item)

    def _file_hunks_look_like_bugfix(rec: dict[str, Any]) -> bool:
        if rec.get("status") != "modified" or rec.get("is_doc") or rec.get("is_test"):
            return False
        fpath = str(rec.get("path") or "")
        if fpath in added_api_by_file or fpath in breaking_by_file:
            return False
        added_text = "\n".join(
            line
            for h in (rec.get("hunks") or [])
            for line in (h.get("added_lines") or [])
            if isinstance(line, str)
        )
        if _DIFF_GUARD_RE.search(added_text):
            return True
        return issue_signals_bug and int(rec.get("lines_added") or 0) > 0

    # ------------------------------------------------------------------
    # Build Keep-a-Changelog items & PR summary claims
    # ------------------------------------------------------------------
    added_items: list[dict[str, Any]] = []
    changed_items: list[dict[str, Any]] = []
    fixed_items: list[dict[str, Any]] = []
    removed_items: list[dict[str, Any]] = []
    deprecated_items: list[dict[str, Any]] = []
    security_items: list[dict[str, Any]] = []
    summary_claims: list[dict[str, Any]] = []
    breaking_claims: list[dict[str, Any]] = []

    if is_doc_only:
        for rec in changed_files:
            path = str(rec.get("path") or "")
            status = str(rec.get("status") or "modified")
            la = int(rec.get("lines_added") or 0)
            lr = int(rec.get("lines_removed") or 0)
            f_refs = _refs_for_files([path], include_issues=bool(issue_ids))
            if status == "added":
                txt = f"Add documentation file `{path}` ({la} lines added)."
                added_items.append({"text": txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
            elif status == "deleted":
                txt = f"Remove documentation file `{path}`."
                removed_items.append({"text": txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
            else:
                txt = f"Update documentation in `{path}` ({la} lines added, {lr} lines removed)."
                changed_items.append({"text": txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
            summary_claims.append({"text": txt, "refs": f_refs, "files": [path], "evidence_ids": []})
    else:
        # 1. Surface every AST-detected breaking public API change first
        handled_breaking_files: set[str] = set()
        for bc in breaking_api:
            fpath = str(bc.get("file_path") or "").strip()
            old_fpath = str(bc.get("old_file_path") or "").strip()
            raw_sym = str(bc.get("symbol") or "").strip()
            ctype = str(bc.get("change_type") or "incompatible_signature_change").strip()
            before_sig = str(bc.get("before_signature") or "").strip()
            after_sig = str(bc.get("after_signature") or "").strip()

            files_list = [fpath] if fpath else []
            if old_fpath and old_fpath != fpath and old_fpath in file_by_path and fpath not in file_by_path:
                files_list = [old_fpath]
            b_refs = _refs_for_files(files_list or [fpath], include_issues=bool(issue_ids))

            if ctype in ("removed_symbol", "export_removed", "module_removed"):
                sig_note = f" (`{before_sig}`)" if before_sig else ""
                b_text = f"Remove public API `{raw_sym}`{sig_note} from `{fpath}` ({ctype})."
                removed_items.append(
                    {"text": b_text, "refs": b_refs, "files": files_list, "evidence_ids": [], "breaking": True}
                )
            elif ctype == "renamed_symbol" and "->" in raw_sym:
                old_s, new_s = [part.strip() for part in raw_sym.split("->", 1)]
                b_text = f"Rename public API `{old_s}` to `{new_s}` in `{fpath}` ({ctype})."
                changed_items.append(
                    {"text": b_text, "refs": b_refs, "files": files_list, "evidence_ids": [], "breaking": True}
                )
            else:
                sig_transition = ""
                if before_sig and after_sig:
                    sig_transition = f" from `{before_sig}` to `{after_sig}`"
                b_text = f"Change public API `{raw_sym}` in `{fpath}`{sig_transition} ({ctype})."
                changed_items.append(
                    {"text": b_text, "refs": b_refs, "files": files_list, "evidence_ids": [], "breaking": True}
                )

            breaking_claims.append(
                {"text": b_text, "refs": b_refs, "files": files_list, "evidence_ids": []}
            )
            summary_claims.append(
                {"text": b_text, "refs": b_refs, "files": files_list, "evidence_ids": []}
            )
            if fpath:
                handled_breaking_files.add(fpath)

        # 2. Process remaining non-test, non-breaking source & doc files (consolidating multi-commit work per file)
        test_files_changed: list[str] = []
        for rec in changed_files:
            path = str(rec.get("path") or "").strip()
            if not path:
                continue
            if bool(rec.get("is_test")):
                test_files_changed.append(path)
                continue

            status = str(rec.get("status") or "modified")
            f_refs = _refs_for_files([path], include_issues=bool(issue_ids))
            syms = _clean_symbol_list(rec.get("symbols_touched"))
            added_syms = added_api_by_file.get(path, [])
            compat_syms = compat_api_by_file.get(path, [])

            if path in handled_breaking_files and not added_syms:
                continue

            if bool(rec.get("is_doc")):
                if status == "added":
                    d_txt = f"Add documentation in `{path}`."
                    added_items.append({"text": d_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                elif status == "deleted":
                    d_txt = f"Remove documentation file `{path}`."
                    removed_items.append({"text": d_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                else:
                    d_txt = f"Update documentation in `{path}`."
                    changed_items.append({"text": d_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                summary_claims.append({"text": d_txt, "refs": f_refs, "files": [path], "evidence_ids": []})
                continue

            if status == "deleted":
                del_txt = f"Remove module `{path}`."
                removed_items.append({"text": del_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                summary_claims.append({"text": del_txt, "refs": f_refs, "files": [path], "evidence_ids": []})
            elif status == "added" or added_syms:
                sym_list = added_syms or syms
                if sym_list:
                    formatted_syms = ", ".join(f"`{s}`" for s in sym_list[:4])
                    add_txt = f"Add {formatted_syms} in `{path}`."
                else:
                    add_txt = f"Add module `{path}`."
                added_items.append({"text": add_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                summary_claims.append({"text": add_txt, "refs": f_refs, "files": [path], "evidence_ids": []})
            elif _file_hunks_look_like_bugfix(rec):
                if syms:
                    formatted_syms = ", ".join(f"`{s}`" for s in syms[:3])
                    fix_txt = f"Fix defect and input handling in {formatted_syms} within `{path}`."
                else:
                    fix_txt = f"Fix defect in `{path}`."
                fixed_items.append({"text": fix_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                summary_claims.append({"text": fix_txt, "refs": f_refs, "files": [path], "evidence_ids": []})
            else:
                target_syms = compat_syms or syms
                if compat_syms:
                    formatted_syms = ", ".join(f"`{s}`" for s in compat_syms[:3])
                    chg_txt = f"Update backward-compatible signature and logic of {formatted_syms} in `{path}`."
                elif target_syms:
                    formatted_syms = ", ".join(f"`{s}`" for s in target_syms[:3])
                    chg_txt = f"Update {formatted_syms} implementation in `{path}`."
                elif rec.get("old_path"):
                    chg_txt = f"Rename `{rec['old_path']}` to `{path}` and update contents."
                else:
                    chg_txt = f"Update `{path}`."
                changed_items.append({"text": chg_txt, "refs": f_refs, "files": [path], "evidence_ids": [], "breaking": False})
                summary_claims.append({"text": chg_txt, "refs": f_refs, "files": [path], "evidence_ids": []})

        # 3. Mention test file updates in summary (and changelog only if ONLY test files changed)
        if test_files_changed:
            t_refs = _refs_for_files(test_files_changed)
            formatted_tests = ", ".join(f"`{tp}`" for tp in test_files_changed[:3])
            t_summary = f"Add or update test definitions in {formatted_tests}."
            summary_claims.append(
                {"text": t_summary, "refs": t_refs, "files": list(test_files_changed[:5]), "evidence_ids": []}
            )
            if not (added_items or changed_items or fixed_items or removed_items):
                changed_items.append(
                    {
                        "text": t_summary,
                        "refs": t_refs,
                        "files": list(test_files_changed[:5]),
                        "evidence_ids": [],
                        "breaking": False,
                    }
                )

    # Fallback if changed_files had unusual statuses
    if not summary_claims and changed_files:
        first_p = str(changed_files[0].get("path") or "")
        f_refs = _refs_for_files([first_p] if first_p else [])
        fallback_txt = f"Update `{first_p}`." if first_p else "Update repository files in range."
        files_arg = [first_p] if first_p else []
        summary_claims.append({"text": fallback_txt, "refs": f_refs, "files": files_arg, "evidence_ids": []})
        changed_items.append(
            {"text": fallback_txt, "refs": f_refs, "files": files_arg, "evidence_ids": [], "breaking": False}
        )

    # ------------------------------------------------------------------
    # Title construction (grounded strictly in changed files / AST, never commit messages)
    # ------------------------------------------------------------------
    primary_non_test = [
        str(f.get("path"))
        for f in changed_files
        if f.get("path") and not f.get("is_test")
    ] or [str(f.get("path")) for f in changed_files if f.get("path")]
    lead_file = primary_non_test[0] if primary_non_test else "repository"

    if has_breaking:
        first_bc_sym = str(breaking_api[0].get("symbol") or "").split("->")[0].strip()
        if first_bc_sym and _SAFE_IDENT_RE.fullmatch(first_bc_sym):
            pr_title = f"Breaking public API update for `{first_bc_sym}` in `{lead_file}`"
        else:
            pr_title = f"Breaking public API changes in `{lead_file}`"
    elif is_doc_only:
        pr_title = (
            f"Update documentation in `{lead_file}`"
            if len(primary_non_test) == 1
            else f"Update documentation across {len(primary_non_test)} files"
        )
    elif fixed_items and not added_items:
        pr_title = f"Fix defect in `{lead_file}`"
    elif added_items and not fixed_items:
        pr_title = (
            f"Add capabilities in `{lead_file}`"
            if len(primary_non_test) == 1
            else f"Add capabilities across {len(primary_non_test)} modules"
        )
    else:
        pr_title = f"Update `{lead_file}`"

    # ------------------------------------------------------------------
    # Motivation section
    # ------------------------------------------------------------------
    all_non_test_paths = [str(f.get("path")) for f in changed_files if f.get("path") and not f.get("is_test")]
    if issues:
        mot_claims: list[dict[str, Any]] = []
        for iss in issues:
            iid = str(iss.get("issue_id") or "").strip()
            ititle = str(iss.get("title") or "").strip()
            m_refs = list(dict.fromkeys([iid, *all_commit_refs[:2]]))
            mot_claims.append(
                {
                    "text": f"Address issue {iid}: {ititle}.",
                    "refs": m_refs,
                    "files": all_non_test_paths[:4],
                    "evidence_ids": [],
                }
            )
        motivation_section: dict[str, Any] = {
            "status": "grounded",
            "claims": mot_claims,
            "note": None,
        }
    else:
        inferred_files = (all_non_test_paths or [str(f.get("path")) for f in changed_files if f.get("path")])[:4]
        m_refs = _refs_for_files(inferred_files)
        motivation_section = {
            "status": "inferred_from_diff",
            "claims": [
                {
                    "text": (
                        f"Inferred strictly from code diff across {', '.join(f'`{p}`' for p in inferred_files)}; "
                        "no external issue tracker context was provided."
                    ),
                    "refs": m_refs,
                    "files": inferred_files,
                    "evidence_ids": [],
                }
            ],
            "note": "External product motivation was not provided in request.issues.",
        }

    # ------------------------------------------------------------------
    # Testing section (strictly honest about execution evidence)
    # ------------------------------------------------------------------
    test_provided = bool(test_data.get("provided")) and isinstance(test_data.get("test_evidence"), dict)
    if test_provided:
        te = test_data["test_evidence"]
        te_status = str(te.get("status") or "error")
        te_passed = int(te.get("passed") or 0)
        te_failed = int(te.get("failed") or 0)
        te_cmd = str(te.get("command") or "pytest")
        if te_status == "passed" and te_failed == 0:
            testing_section: dict[str, Any] = {
                "status": "verified_passed",
                "claims": [
                    {
                        "text": f"Provided test evidence reported `{te_cmd}` completed with {te_passed} passed and 0 failed.",
                        "refs": all_commit_refs[:1],
                        "files": [],
                        "evidence_ids": [],
                    }
                ],
                "verification_note": (
                    f"Verified from caller test_evidence (`{te_cmd}`: status=passed, passed={te_passed}, failed=0)."
                ),
            }
        else:
            testing_section = {
                "status": "verified_failed",
                "claims": [
                    {
                        "text": f"Provided test evidence for `{te_cmd}` reported status `{te_status}` ({te_failed} failed).",
                        "refs": all_commit_refs[:1],
                        "files": [],
                        "evidence_ids": [],
                    }
                ],
                "verification_note": (
                    f"Caller test_evidence reported non-passing status `{te_status}` (passed={te_passed}, failed={te_failed})."
                ),
            }
    elif has_test_files:
        t_paths = [str(f.get("path")) for f in changed_files if f.get("is_test") and f.get("path")][:4]
        testing_section = {
            "status": "tests_modified_not_executed",
            "claims": [
                {
                    "text": (
                        f"Test file(s) {', '.join(f'`{p}`' for p in t_paths)} were modified in the diff, "
                        "but test execution was not run or verified."
                    ),
                    "refs": _refs_for_files(t_paths),
                    "files": t_paths,
                    "evidence_ids": [],
                }
            ],
            "verification_note": (
                "Test files changed in the commit range, but no test execution evidence was provided; "
                "test results remain unverified."
            ),
        }
    else:
        testing_section = {
            "status": "not_verified",
            "claims": [],
            "verification_note": (
                "No automated test execution output was provided in test_evidence; test status is not verified."
            ),
        }

    # ------------------------------------------------------------------
    # Risks & Breaking Changes section
    # ------------------------------------------------------------------
    if has_breaking:
        risks_section: dict[str, Any] = {
            "status": "identified",
            "claims": [],
            "breaking_changes": breaking_claims,
            "note": (
                "Static Python AST comparison identified backward-incompatible public API changes in this range."
            ),
        }
    elif has_unknown:
        unk_files = list(
            dict.fromkeys(
                str(u.get("file_path"))
                for u in unknown_api
                if u.get("file_path") and str(u.get("file_path")) in file_by_path
            )
        )[:4]
        unk_refs = _refs_for_files(unk_files)
        unk_claims = [
            {
                "text": (
                    "Static AST public API analysis reported indeterminate module changes; "
                    "backward compatibility could not be statically confirmed."
                ),
                "refs": unk_refs,
                "files": unk_files,
                "evidence_ids": [],
            }
        ]
        risks_section = {
            "status": "not_verified",
            "claims": unk_claims,
            "breaking_changes": [],
            "note": "Indeterminate AST conditions prevent guaranteeing the absence of breaking API changes.",
        }
    else:
        risks_section = {
            "status": "none_identified_in_diff",
            "claims": [],
            "breaking_changes": [],
            "note": "No backward-incompatible Python public API changes were identified in static AST diff.",
        }

    # ------------------------------------------------------------------
    # Rollback plan & top-level references
    # ------------------------------------------------------------------
    rollback_files = (all_non_test_paths or [str(f.get("path")) for f in changed_files if f.get("path")])[:3]
    files_clause = f" affecting {', '.join(f'`{p}`' for p in rollback_files)}" if rollback_files else ""
    rollback_section: dict[str, Any] = {
        "status": "not_executed_plan_only",
        "strategy": (
            f"Plan only (rollback has not been executed): revert commit(s) {', '.join(all_commit_refs[:4])}"
            f"{files_clause}."
        ),
        "refs": list(all_commit_refs[:6]),
    }

    references = list(dict.fromkeys([*all_commit_refs, *issue_ids]))

    return {
        "pr_description": {
            "title": pr_title,
            "summary": summary_claims,
            "motivation": motivation_section,
            "testing": testing_section,
            "risks": risks_section,
            "rollback": rollback_section,
            "references": references,
        },
        "changelog_entry": {
            "version": version_tag,
            "release_date": release_date,
            "added": added_items,
            "changed": changed_items,
            "fixed": fixed_items,
            "removed": removed_items,
            "deprecated": deprecated_items,
            "security": security_items,
        },
    }
