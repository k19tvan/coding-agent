"""UC-09 diff collection helpers.

Facade policy and compatibility hooks are read at call time.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path


from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.core.security.policy import SecurityPolicy, denied_path_reason
from agent_system.subagents.release_notes_agent.contracts import ChangedFileRecord, ChangedFileStatus, DiffHunkEvidence, strip_python_comment


from . import collector as _facade


def _redact_evidence_text(text: str) -> str:
    if not text:
        return ""
    scrubbed = _facade._PRIVATE_KEY_RE.sub(REDACTED, text)
    scrubbed = _facade._AUTH_HEADER_RE.sub(REDACTED, scrubbed)
    scrubbed = _facade._CANARY_RE.sub(REDACTED, scrubbed)
    return redact_secrets(scrubbed)


def _unquote_git_path(raw: str) -> str:
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned.startswith('"') and cleaned.endswith('"'):
        inner = cleaned[1:-1]
        try:
            cleaned = bytes(inner, "utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")
        except UnicodeError:
            cleaned = inner.replace('\\"', '"').replace("\\\\", "\\")
    cleaned = cleaned.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.strip("/")


def _is_python_path(posix_path: str) -> bool:
    return posix_path.lower().endswith((".py", ".pyi"))


def _is_test_path(posix_path: str) -> bool:
    parts = [p for p in posix_path.lower().split("/") if p]
    if not parts:
        return False
    name = parts[-1]
    if any(seg in _facade._TEST_DIRS for seg in parts[:-1]):
        return True
    if name == "conftest.py":
        return True
    if name.endswith((".py", ".pyi")) and (
        name.startswith("test_") or name.endswith(("_test.py", "_test.pyi"))
    ):
        return True
    return False


def _is_doc_path(posix_path: str) -> bool:
    parts = [p for p in posix_path.split("/") if p]
    if not parts:
        return False
    lower_parts = [p.lower() for p in parts]
    name_lower = lower_parts[-1]
    if name_lower.startswith("requirements") or name_lower in {"cmakelists.txt", "constraints.txt"}:
        return False
    if any(seg in _facade._DOC_DIRS for seg in lower_parts[:-1]):
        return True
    stem_upper = Path(parts[-1]).stem.upper()
    if stem_upper.startswith(_facade._DOC_STEM_PREFIXES):
        return True
    suffix = Path(name_lower).suffix
    return suffix in {".md", ".rst", ".txt", ".adoc"}


def _map_status_code(raw_code: str) -> ChangedFileStatus:
    code = raw_code.strip().upper()
    if code.startswith("A"):
        return "added"
    if code.startswith("M"):
        return "modified"
    if code.startswith("D"):
        return "deleted"
    if code.startswith("R"):
        return "renamed"
    if code.startswith("C"):
        return "copied"
    if code.startswith("T"):
        return "type_changed"
    return "unparseable"


def _parse_name_status_output(
    raw_output: str,
    *,
    policy: SecurityPolicy,
    warnings: list[str],
) -> list[ChangedFileRecord]:
    changed: list[ChangedFileRecord] = []
    seen_paths: set[str] = set()

    for line in raw_output.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = _facade._map_status_code(parts[0])
        if status in {"renamed", "copied"} and len(parts) >= 3:
            old_path: str | None = _facade._unquote_git_path(parts[1])
            new_path = _facade._unquote_git_path(parts[2])
        else:
            old_path = None
            new_path = _facade._unquote_git_path(parts[1])

        if not new_path:
            continue

        deny_new = denied_path_reason(new_path) or policy.check_path(new_path)
        deny_old = (denied_path_reason(old_path) or policy.check_path(old_path)) if old_path else None
        if deny_new or deny_old:
            reason = deny_new or deny_old
            warn_msg = f"Excluded security-sensitive path '{new_path}' from diff evidence: {reason}"
            if warn_msg not in warnings:
                warnings.append(warn_msg)
            continue

        if new_path in seen_paths:
            continue
        seen_paths.add(new_path)

        changed.append(
            ChangedFileRecord(
                path=new_path,
                old_path=old_path if old_path and old_path != new_path else None,
                status=status,
                is_doc=_facade._is_doc_path(new_path),
                is_test=_facade._is_test_path(new_path),
                is_python=_facade._is_python_path(new_path),
            )
        )
    return changed


def _extract_python_context_from_raw_hunk(
    *,
    section_header: str,
    ordered_lines: list[tuple[str, str]],
) -> list[str]:
    """Extract enclosing Python `def`/`class` context headers before snippet truncation."""
    symbols: list[str] = []

    def _add(sym: str) -> None:
        cleaned = _facade._redact_evidence_text(sym).strip()
        if cleaned and cleaned not in symbols:
            symbols.append(cleaned)

    redacted_header = strip_python_comment(_facade._redact_evidence_text(section_header))
    for match in _facade._PY_DEF_OR_CLASS_RE.finditer(redacted_header):
        _add(match.group(1))

    last_change_idx = -1
    for idx, (kind, _) in enumerate(ordered_lines):
        if kind in {"+", "-"}:
            last_change_idx = idx

    if last_change_idx >= 0:
        for kind, text in ordered_lines[: last_change_idx + 1]:
            if kind == " ":
                redacted_line = strip_python_comment(_facade._redact_evidence_text(text))
                if m_ctx := _facade._PY_LINE_DEF_RE.match(redacted_line):
                    _add(m_ctx.group(1))

    return symbols


def _build_chunked_hunks(
    *,
    section_header: str,
    old_start: int,
    new_start: int,
    ordered_lines: list[tuple[str, str]],
) -> list[DiffHunkEvidence]:
    """Split a hunk into lossless chunks of at most `_MAX_HUNK_LINES` added/removed lines."""
    clean_old_start = max(0, int(old_start))
    clean_new_start = max(0, int(new_start))
    sec_clean = section_header.strip() if section_header else ""
    sec = f" {sec_clean}" if sec_clean else ""

    if not ordered_lines:
        return [
            DiffHunkEvidence(
                header=_facade._redact_evidence_text(f"@@ -{clean_old_start},0 +{clean_new_start},0 @@{sec}"),
                old_start=clean_old_start,
                old_count=0,
                new_start=clean_new_start,
                new_count=0,
            )
        ]

    raw_chunks: list[tuple[int, int, int, int, list[tuple[str, str]]]] = []
    cur_old_start = clean_old_start
    cur_new_start = clean_new_start
    chunk_lines: list[tuple[str, str]] = []
    chunk_added = 0
    chunk_removed = 0
    chunk_old_count = 0
    chunk_new_count = 0

    def _flush() -> None:
        nonlocal cur_old_start, cur_new_start, chunk_lines
        nonlocal chunk_added, chunk_removed, chunk_old_count, chunk_new_count
        if not chunk_lines:
            return
        raw_chunks.append(
            (cur_old_start, chunk_old_count, cur_new_start, chunk_new_count, chunk_lines)
        )
        cur_old_start += chunk_old_count
        cur_new_start += chunk_new_count
        chunk_lines = []
        chunk_added = 0
        chunk_removed = 0
        chunk_old_count = 0
        chunk_new_count = 0

    for kind, text in ordered_lines:
        if kind == "+" and chunk_added >= _facade._MAX_HUNK_LINES:
            _flush()
        elif kind == "-" and chunk_removed >= _facade._MAX_HUNK_LINES:
            _flush()

        chunk_lines.append((kind, text))
        if kind == "+":
            chunk_added += 1
            chunk_new_count += 1
        elif kind == "-":
            chunk_removed += 1
            chunk_old_count += 1
        elif kind == " ":
            chunk_old_count += 1
            chunk_new_count += 1

    _flush()

    total_chunks = len(raw_chunks)
    built: list[DiffHunkEvidence] = []
    for idx, (os_, oc_, ns_, nc_, c_lines) in enumerate(raw_chunks, start=1):
        chunk_suffix = f" [chunk {idx}/{total_chunks}]" if total_chunks > 1 else ""
        header = _facade._redact_evidence_text(f"@@ -{os_},{oc_} +{ns_},{nc_} @@{sec}{chunk_suffix}")
        added_lines = [_facade._redact_evidence_text(text) for kind, text in c_lines if kind == "+"]
        removed_lines = [_facade._redact_evidence_text(text) for kind, text in c_lines if kind == "-"]
        raw_snippet = "\n".join(f"{kind}{text}" for kind, text in c_lines)
        redacted_snippet = _facade._redact_evidence_text(raw_snippet)
        snippet_truncated = (
            len(raw_snippet) > _facade._MAX_SNIPPET_CHARS
            or len(redacted_snippet) > _facade._MAX_SNIPPET_CHARS
        )
        snippet = redacted_snippet[:_facade._MAX_SNIPPET_CHARS].rstrip("\r\n")
        built.append(
            DiffHunkEvidence(
                header=header,
                old_start=os_,
                old_count=oc_,
                new_start=ns_,
                new_count=nc_,
                added_lines=added_lines,
                removed_lines=removed_lines,
                snippet=snippet,
                snippet_truncated=snippet_truncated,
            )
        )
    return built


def _apply_hunk_chunks_to_record(
    rec: ChangedFileRecord,
    all_chunks: list[DiffHunkEvidence],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Attach chunked hunks to `rec`, enforcing `_MAX_HUNKS_PER_FILE` and preview-truncation notes."""
    truncated = False
    if len(all_chunks) > _facade._MAX_HUNKS_PER_FILE:
        rec.hunks = all_chunks[:_facade._MAX_HUNKS_PER_FILE]
        rec.truncated |= True
        truncated = True
        dropped_count = len(all_chunks) - _facade._MAX_HUNKS_PER_FILE
        truncation_notes.append(
            f"Diff for '{rec.path}' produced {len(all_chunks)} hunk chunks, exceeding "
            f"limit of {_facade._MAX_HUNKS_PER_FILE} ({dropped_count} chunk(s) dropped)."
        )
    else:
        rec.hunks = all_chunks

    has_preview_truncation = any(c.snippet_truncated for c in rec.hunks)
    rec.preview_truncated = rec.preview_truncated or has_preview_truncation
    if has_preview_truncation:
        truncated_count = sum(1 for c in rec.hunks if c.snippet_truncated)
        note = (
            f"Preview snippet(s) for '{rec.path}' ({truncated_count}/{len(rec.hunks)} chunk(s)) "
            f"exceeded {_facade._MAX_SNIPPET_CHARS} characters and were truncated; full added/removed lines preserved."
        )
        if note not in preview_truncation_notes:
            preview_truncation_notes.append(note)
    return truncated


def _extract_symbols_from_hunks(rec: ChangedFileRecord) -> list[str]:
    symbols: list[str] = []

    def _add(sym: str) -> None:
        cleaned = sym.strip()
        if cleaned and cleaned not in symbols:
            symbols.append(cleaned)

    for existing in rec.symbols_touched:
        _add(existing)

    for hunk in rec.hunks:
        if rec.is_python:
            for match in _facade._PY_DEF_OR_CLASS_RE.finditer(strip_python_comment(hunk.header)):
                _add(match.group(1))
            # Also inspect enclosing `def`/`class` context lines preceding or between +/- edits
            snip_lines = hunk.snippet.splitlines()
            last_change_idx = -1
            for idx, raw_ln in enumerate(snip_lines):
                if raw_ln.startswith(("+", "-")) and not raw_ln.startswith(("+++", "---")):
                    last_change_idx = idx
            for raw_ln in snip_lines[: last_change_idx + 1] if last_change_idx >= 0 else ():
                if raw_ln.startswith(" ") and (m_ctx := _facade._PY_LINE_DEF_RE.match(strip_python_comment(raw_ln[1:]))):
                    _add(m_ctx.group(1))
            for line in (*hunk.added_lines, *hunk.removed_lines):
                code_line = strip_python_comment(line)
                if m_def := _facade._PY_LINE_DEF_RE.match(code_line):
                    _add(m_def.group(1))
                elif m_const := _facade._PY_CONST_ASSIGN_RE.match(code_line):
                    _add(m_const.group(1))
        elif rec.is_doc:
            for line in (*hunk.added_lines, *hunk.removed_lines):
                if m_head := _facade._MD_HEADING_RE.match(line):
                    heading = m_head.group(1).strip()[:80]
                    if heading:
                        _add(heading)
    return symbols


def _populate_from_patch_text(
    patch_text: str,
    records_by_path: dict[str, ChangedFileRecord],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Populate diff line stats and lossless hunk chunks using `unidiff.PatchSet`, with fail-closed fallback."""
    if not patch_text.strip():
        return False

    try:
        patch_set = _facade.PatchSet(patch_text)
    except Exception:
        return _facade._populate_from_patch_fallback(
            patch_text,
            records_by_path,
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        )

    any_truncated = False
    for pf in patch_set:
        norm_target = _facade._unquote_git_path(pf.path)
        rec = records_by_path.get(norm_target)
        if rec is None and pf.source_file:
            src_clean = pf.source_file[2:] if pf.source_file.startswith("a/") else pf.source_file
            rec = records_by_path.get(_facade._unquote_git_path(src_clean))
        if rec is None:
            continue

        rec.is_binary = bool(pf.is_binary_file)
        rec.lines_added = max(0, int(pf.added))
        rec.lines_removed = max(0, int(pf.removed))

        all_chunks: list[DiffHunkEvidence] = []
        for hunk in pf:
            ordered_lines: list[tuple[str, str]] = []
            for line in hunk:
                val = line.value.rstrip("\r\n")
                if line.is_added:
                    ordered_lines.append(("+", val))
                elif line.is_removed:
                    ordered_lines.append(("-", val))
                elif line.is_context:
                    ordered_lines.append((" ", val))

            sec_header = hunk.section_header or ""
            if rec.is_python:
                for sym in _facade._extract_python_context_from_raw_hunk(
                    section_header=sec_header,
                    ordered_lines=ordered_lines,
                ):
                    if sym not in rec.symbols_touched:
                        rec.symbols_touched.append(sym)

            all_chunks.extend(
                _facade._build_chunked_hunks(
                    section_header=sec_header,
                    old_start=hunk.source_start,
                    new_start=hunk.target_start,
                    ordered_lines=ordered_lines,
                )
            )

        if _facade._apply_hunk_chunks_to_record(
            rec,
            all_chunks,
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        ):
            any_truncated = True

        if not rec.is_binary and not rec.truncated:
            kept_added = sum(len(c.added_lines) for c in rec.hunks)
            kept_removed = sum(len(c.removed_lines) for c in rec.hunks)
            if kept_added != rec.lines_added or kept_removed != rec.lines_removed:
                rec.truncated |= True
                any_truncated = True
                truncation_notes.append(
                    f"Parsed hunk lines for '{rec.path}' (+{kept_added}/-{kept_removed}) "
                    f"did not match diff stats (+{rec.lines_added}/-{rec.lines_removed})."
                )
    return any_truncated


def _populate_from_patch_fallback(
    patch_text: str,
    records_by_path: dict[str, ChangedFileRecord],
    *,
    truncation_notes: list[str],
    preview_truncation_notes: list[str],
) -> bool:
    """Line-by-line fallback parser for malformed or mid-hunk truncated patches (always marks incomplete)."""
    if not patch_text.strip():
        return False

    current_rec: ChangedFileRecord | None = None
    affected_records: list[ChangedFileRecord] = []
    chunks_by_path: dict[str, list[DiffHunkEvidence]] = defaultdict(list)

    in_hunk = False
    cur_old_start = 0
    cur_new_start = 0
    cur_section_header = ""
    cur_ordered_lines: list[tuple[str, str]] = []

    def _mark_affected(rec: ChangedFileRecord) -> None:
        if rec not in affected_records:
            affected_records.append(rec)

    def _flush_hunk() -> None:
        nonlocal in_hunk, cur_old_start, cur_new_start, cur_section_header, cur_ordered_lines
        if current_rec is not None and in_hunk:
            if current_rec.is_python:
                for sym in _facade._extract_python_context_from_raw_hunk(
                    section_header=cur_section_header,
                    ordered_lines=cur_ordered_lines,
                ):
                    if sym not in current_rec.symbols_touched:
                        current_rec.symbols_touched.append(sym)
            chunks_by_path[current_rec.path].extend(
                _facade._build_chunked_hunks(
                    section_header=cur_section_header,
                    old_start=cur_old_start,
                    new_start=cur_new_start,
                    ordered_lines=cur_ordered_lines,
                )
            )
        in_hunk = False
        cur_old_start = 0
        cur_new_start = 0
        cur_section_header = ""
        cur_ordered_lines = []

    for raw_line in patch_text.splitlines():
        if raw_line.startswith("diff --git "):
            _flush_hunk()
            current_rec = None
            parts = raw_line.split(" ")
            if len(parts) >= 4:
                b_raw = parts[-1]
                cand = b_raw[2:] if b_raw.startswith("b/") else b_raw
                current_rec = records_by_path.get(_facade._unquote_git_path(cand))
                if current_rec is not None:
                    _mark_affected(current_rec)
        elif raw_line.startswith("Binary files ") and current_rec is not None:
            current_rec.is_binary = True
            _mark_affected(current_rec)
        elif raw_line.startswith("+++ ") and current_rec is None:
            cand_raw = raw_line[4:].split("\t", 1)[0].strip()
            if cand_raw != "/dev/null":
                cand = cand_raw[2:] if cand_raw.startswith("b/") else cand_raw
                current_rec = records_by_path.get(_facade._unquote_git_path(cand))
                if current_rec is not None:
                    _mark_affected(current_rec)
        elif raw_line.startswith("@@ ") and current_rec is not None:
            _flush_hunk()
            m = _facade._HUNK_HEADER_RE.match(raw_line)
            if m:
                cur_old_start = int(m.group(1))
                cur_new_start = int(m.group(3))
                cur_section_header = (m.group(5) or "").strip()
            else:
                cur_old_start = 0
                cur_new_start = 0
                cur_section_header = ""
            in_hunk = True
            cur_ordered_lines = []
        elif in_hunk and current_rec is not None:
            if raw_line.startswith("+") and not raw_line.startswith("+++"):
                current_rec.lines_added += 1
                cur_ordered_lines.append(("+", raw_line[1:]))
            elif raw_line.startswith("-") and not raw_line.startswith("---"):
                current_rec.lines_removed += 1
                cur_ordered_lines.append(("-", raw_line[1:]))
            elif raw_line.startswith(" "):
                cur_ordered_lines.append((" ", raw_line[1:]))

    _flush_hunk()

    for rec in affected_records:
        rec.truncated |= True
        _facade._apply_hunk_chunks_to_record(
            rec,
            chunks_by_path.get(rec.path, []),
            truncation_notes=truncation_notes,
            preview_truncation_notes=preview_truncation_notes,
        )

    affected_desc = ", ".join(r.path for r in affected_records[:5])
    if len(affected_records) > 5:
        affected_desc += f", ... ({len(affected_records)} file(s) total)"
    suffix = f" (affected: {affected_desc})" if affected_desc else ""
    truncation_notes.append(
        f"Fallback parser was used for a malformed or partial unified patch{suffix}; "
        "diff evidence completeness cannot be guaranteed."
    )
    return True
