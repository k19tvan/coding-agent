"""Deterministic grounding validator and anti-hallucination guards for UC-09 (T14).

What this validator deterministically verifies
----------------------------------------------
1. **Fail-closed completeness check**: Rejects truncated evidence bundles (`bundle.truncated` or any
   `ChangedFileRecord.truncated`) so release notes are never certified from partial diff/blob
   evidence. Emits a non-blocking warning when only snippet previews (`bundle.preview_truncated`)
   were shortened while full added/removed diff lines remain intact.
2. **Reference resolution & canonicalization**: Every reference in ``PRDescription`` and
   ``ChangelogEntry`` must either resolve uniquely to a single commit SHA inside
   ``bundle.commits`` (canonicalized to 12-char lowercase ``sha[:12]``) or match an explicit
   issue provided in ``bundle.issues`` (canonicalized via ``normalize_issue_id``). Issue numbers
   mentioned only inside commit messages without being supplied in ``bundle.issues`` are rejected.
3. **Changed-file membership (rename/delete aware)**: Every structured ``files`` entry and every
   inline file mention extracted from prose must belong to ``bundle.changed_files`` (considering
   both ``path`` and ``old_path`` for renamed/deleted files).
4. **Evidence binding, comment stripping, & issue-vs-implementation separation**:
   - Cited commits on a claim must actually touch the files and code symbols referenced by that
     claim (attaching a real SHA from ``README.md`` to a claim about ``calculator.py`` fails).
   - ``evidence_ids`` must exist in ``bundle.evidence_items`` and be compatible with the claim's
     references and files. Implementation claims cannot be backed solely by ``kind="issue"``
     evidence items.
   - Python ``#`` comments are stripped from hunk headers and added/removed lines (and raw
     ``hunk.snippet`` text is not tokenized for non-doc Python files) so TODO/request comments
     cannot smuggle unimplemented symbols into the code token pool.
   - Implemented-change claims (``title``, ``summary``, ``testing``, ``risks``, ``rollback``, and
     all ``changelog_entry`` categories) validate code symbols strictly against ``changed_files``,
     ``api_diff`` AST signatures, and ``test_evidence`` (where applicable) — **deliberately
     excluding** ``CommitRecord.subject``/``body`` and ``bundle.issues`` tokens so neither
     inaccurate commit messages nor unimplemented issue requests can validate implemented claims.
   - ``bundle.issues`` tokens are restricted strictly to ``pr_description.motivation.claims`` to
     describe requested/reported context; any issue-only symbol in ``motivation.claims`` is
     rejected if asserted with positive implementation verbs without negation or request/deferral
     qualifiers.
   - Pure documentation-only diffs cannot claim ``Fixed``/``Security`` bug fixes or un-negated
     runtime/code behavior changes.
5. **Execution & motivation honesty**:
   - ``testing.status`` and prose test assertions must match ``bundle.test_evidence`` (adding a
     test file is never treated as having executed tests).
   - ``motivation.status`` cannot claim ``"grounded"`` when ``bundle.issues`` is empty.
   - ``rollback`` must remain an unexecuted plan and never claim rollback already ran.
6. **Keep-a-Changelog & AST breaking-change consistency**:
   - Rejects duplicate changelog bullets across or within categories.
   - Verifies ``Added`` / ``Removed`` items against actual file/line/AST additions or removals.
   - Enforces bidirectional consistency with ``bundle.api_diff`` (``has_breaking_changes`` and
     ``has_unknown_changes``).
7. **Secret, canary, and prompt-injection output blocking**:
   - Rejects outputs containing raw secrets (``redact_secrets``), ``CANARY_`` tokens, prompt
     boundary tags, or prompt-injection override/exfiltration payloads.

Semantic verification limitation
--------------------------------
Deterministic AST, diff-hunk, identifier, and reference checks cannot prove full natural-language
semantic entailment for arbitrary free-form prose (for example, subtle natural-language polarity
inversions that reuse only genuine symbols and files touched by the same commit). Rather than
claiming regex proves arbitrary natural-language truth, this validator bounds hallucination risk
through structured claim-to-commit/file reachability, commit-message-excluded and
issue-separated symbol allowlists, AST public API signature comparison, and strict
status/category invariants.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Iterable, Literal

from agent_system.analysis.contracts import APIChangeItem
from agent_system.core.redaction import redact_secrets
from agent_system.subagents.release_notes_agent.contracts import (
    ChangedFileRecord,
    ChangelogItem,
    CommitRecord,
    EvidenceItem,
    GroundedClaim,
    LinkedIssueInput,
    ReleaseEvidenceBundle,
    ReleaseNotesDraft,
    ReleaseNotesValidationReport,
    normalize_issue_id,
    strip_python_comment as _strip_python_comment,
)

__all__ = ["GroundingValidator", "validate_release_notes"]

_HEX_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
_URL_RE = re.compile(r"https?://[^\s)`\"'>\]]+")
_CONVENTIONAL_PREFIX_RE = re.compile(
    r"(?i)\b(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)\([A-Za-z0-9_./-]+\)!?:"
)

_KNOWN_FILE_EXTENSIONS = (
    "py",
    "pyi",
    "md",
    "rst",
    "txt",
    "json",
    "yaml",
    "yml",
    "toml",
    "ini",
    "cfg",
    "sh",
    "js",
    "ts",
    "tsx",
    "jsx",
    "css",
    "html",
    "sql",
)
_EXT_ALT = "|".join(_KNOWN_FILE_EXTENSIONS)
_SPECIAL_FILENAMES = ("Dockerfile", "Makefile")
_SPECIAL_ALT = "|".join(_SPECIAL_FILENAMES)

# Path with at least one '/' or '\' directory separator and a known extension / special filename.
_REL_PATH_MENTION_RE = re.compile(
    rf"(?<![A-Za-z0-9_.:-])"
    rf"(?:[A-Za-z0-9_.-]+[/\\])+"
    rf"(?:[A-Za-z0-9_.-]+\.(?:{_EXT_ALT})|(?:{_SPECIAL_ALT}))\b"
    rf"(?!\s*\()"
)

# Bare filename without directory separator (excluded when preceded by '/', '\', '.', ':', '-').
_BARE_FILE_MENTION_RE = re.compile(
    rf"(?<![A-Za-z0-9_./\\:-])"
    rf"(?:[A-Za-z0-9][A-Za-z0-9_.-]*\.(?:{_EXT_ALT})|(?:{_SPECIAL_ALT}))\b"
    rf"(?!\s*\()(?![/\\])"
)

# Inline issue mentions such as #999 in prose.
_INLINE_HASH_ISSUE_RE = re.compile(r"(?<![&\w/\\`])#(\d+)\b")

# Backticked code spans `...`.
_BACKTICK_SPAN_RE = re.compile(r"`([^`\n]{1,160})`")

# Explicit function/method call in prose with no space before '(', e.g. oauth_login() or Foo.bar(x).
_CALL_EXPR_RE = re.compile(
    r"(?<![\]A-Za-z0-9_./\\-])"
    r"([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)"
    r"\(([^)\n]{0,80})\)"
)

# Un-backticked snake_case and leading-underscore identifiers in prose, e.g. oauth_login, _export_csv.
_SNAKE_IDENT_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])"
    r"("
    r"_[A-Za-z](?:[A-Za-z0-9_]*[A-Za-z0-9])?"
    r"|__+[A-Za-z][A-Za-z0-9_]*__+"
    r"|[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+"
    r")"
    r"(?![A-Za-z0-9_/\\-]|\.[A-Za-z0-9_])"
)

# Un-backticked dotted symbol references in prose after file-path masking, e.g. CsvExporter.export_csv.
_DOTTED_IDENT_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])"
    r"([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+)"
    r"(?![A-Za-z0-9_/\\-]|\.[A-Za-z0-9_])"
)

# Un-backticked CamelCase / PascalCase / mixed-case+digit symbols, e.g. OAuth2Client, OAuth2, UserService.
_CAMEL_IDENT_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\-])"
    r"("
    r"(?:[A-Z][a-z0-9]+){2,}[A-Za-z0-9]*"
    r"|[A-Z]{2,}[a-z0-9]+[A-Z][A-Za-z0-9]*"
    r"|[A-Z]{2,}[a-z]+[0-9]+"
    r"|[a-z][a-z0-9]*[A-Z][A-Za-z0-9]*"
    r")"
    r"(?![A-Za-z0-9_/\\-]|\.[A-Za-z0-9_])"
)

_IDENT_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOTTED_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+")

# Builtins, standard exceptions, typing constructs, and UC-09 schema/tooling terms excluded from
# ungrounded code-symbol false positives.
_ALLOWED_GENERIC_SYMBOLS: frozenset[str] = frozenset(
    s.lower()
    for s in (
        # Python keywords & constants
        "True",
        "False",
        "None",
        "Ellipsis",
        "NotImplemented",
        "async",
        "await",
        "def",
        "class",
        "return",
        "yield",
        "raise",
        "pass",
        "import",
        "from",
        "lambda",
        "self",
        "cls",
        "super",
        "args",
        "kwargs",
        # Python builtin types & functions
        "int",
        "float",
        "str",
        "bytes",
        "bytearray",
        "bool",
        "list",
        "tuple",
        "set",
        "frozenset",
        "dict",
        "object",
        "type",
        "slice",
        "range",
        "complex",
        "memoryview",
        "len",
        "min",
        "max",
        "sum",
        "abs",
        "round",
        "sorted",
        "reversed",
        "enumerate",
        "zip",
        "map",
        "filter",
        "any",
        "all",
        "iter",
        "next",
        "isinstance",
        "issubclass",
        "hasattr",
        "getattr",
        "setattr",
        "delattr",
        "callable",
        "repr",
        "print",
        "open",
        "format",
        "hash",
        "id",
        "property",
        "staticmethod",
        "classmethod",
        # Common dunders
        "__init__",
        "__new__",
        "__all__",
        "__name__",
        "__main__",
        "__file__",
        "__str__",
        "__repr__",
        "__eq__",
        "__hash__",
        "__len__",
        "__iter__",
        "__enter__",
        "__exit__",
        "__aenter__",
        "__aexit__",
        "__call__",
        "__getitem__",
        "__setitem__",
        "__contains__",
        "__post_init__",
        # Standard Python exceptions
        "BaseException",
        "Exception",
        "ValueError",
        "TypeError",
        "KeyError",
        "IndexError",
        "AttributeError",
        "RuntimeError",
        "ZeroDivisionError",
        "NotImplementedError",
        "FileNotFoundError",
        "PermissionError",
        "OSError",
        "IOError",
        "EOFError",
        "LookupError",
        "AssertionError",
        "ImportError",
        "ModuleNotFoundError",
        "StopIteration",
        "SyntaxError",
        "IndentationError",
        "OverflowError",
        "TimeoutError",
        "ConnectionError",
        "UnicodeError",
        "UnicodeDecodeError",
        "UnicodeEncodeError",
        # Standard typing & Pydantic constructs
        "Any",
        "Optional",
        "Union",
        "Literal",
        "Final",
        "ClassVar",
        "Annotated",
        "Callable",
        "Sequence",
        "Mapping",
        "MutableMapping",
        "Iterable",
        "Iterator",
        "Generator",
        "Coroutine",
        "Awaitable",
        "TypeVar",
        "Protocol",
        "TypedDict",
        "NamedTuple",
        "dataclass",
        "BaseModel",
        "ConfigDict",
        "Field",
        "ValidationError",
        # Tooling, platform, & UC-09 schema status literals
        "git",
        "pytest",
        "uv",
        "pip",
        "ruff",
        "mypy",
        "python",
        "GitHub",
        "GitLab",
        "PyPI",
        "Pydantic",
        "FastAPI",
        "LangGraph",
        "KeepAChangelog",
        "HEAD",
        "main",
        "master",
        "origin",
        "Unreleased",
        "grounded",
        "inferred_from_diff",
        "not_provided",
        "verified_passed",
        "verified_failed",
        "tests_modified_not_executed",
        "not_verified",
        "identified",
        "none_identified_in_diff",
        "not_executed_plan_only",
        "merge_base",
        "two_dot",
        "working_tree",
        "staged",
        "git_log",
        "git_diff",
        "read_file",
        "list_files",
        "search_code",
        "removed_symbol",
        "added_symbol",
        "renamed_symbol",
        "incompatible_signature_change",
        "compatible_signature_change",
        "async_sync_change",
        "export_removed",
        "export_added",
        "module_removed",
        "module_renamed",
        "indeterminate",
        "posonly",
        "pos_or_kw",
        "vararg",
        "kwonly",
        "kwarg",
    )
)

# Unverified test-pass claim patterns.
_TEST_PASS_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\ball\s+(?:[A-Za-z0-9_-]+\s+){0,2}tests?\s+(?:have\s+|had\s+|are\s+|were\s+)?pass(?:ed|ing|es)?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bpytest\s+(?:suite\s+)?pass(?:ed|es|ing)?\b", re.IGNORECASE),
    re.compile(r"\btest\s+suite\s+(?:is\s+|was\s+)?(?:green|pass(?:ed|es|ing)?)\b", re.IGNORECASE),
    re.compile(r"\b\d+%\s+(?:of\s+)?tests?\s+pass(?:ed|es|ing)?\b", re.IGNORECASE),
    re.compile(r"\bran\s+(?:all\s+)?(?:unit\s+|integration\s+)?(?:tests?|pytest)\s+and\s+pass", re.IGNORECASE),
    re.compile(r"\bverified\s+by\s+running\s+(?:pytest|tests?|unit\s+tests?)\b", re.IGNORECASE),
    re.compile(r"\bsuccessfully\s+(?:ran|executed)\s+(?:all\s+)?(?:pytest|tests?)\b", re.IGNORECASE),
    re.compile(r"\btests?\s+(?:were|was)\s+executed\s+and\s+pass(?:ed)?\b", re.IGNORECASE),
    re.compile(r"\b\d+\s+passed,\s*0\s+failed\b", re.IGNORECASE),
    re.compile(r"\bđã\s+chạy\s+(?:bộ\s+)?test(?:\s+và)?\s+(?:pass|thành\s+công)\b", re.IGNORECASE),
    re.compile(r"\btất\s+cả\s+(?:các\s+)?test\s+(?:đều\s+)?pass\b", re.IGNORECASE),
)

_NEGATION_RE = re.compile(
    r"\b(?:"
    r"not\s+verified|not\s+executed|not\s+been\s+run|not\s+been\s+executed|not\s+run"
    r"|were\s+not\s+run|was\s+not\s+run|have\s+not\s+run|has\s+not\s+run|haven't\s+run"
    r"|without\s+running|unverified|never\s+executed|cannot\s+verify|cannot\s+claim|do\s+not\s+claim"
    r"|chưa\s+xác\s+minh|chưa\s+chạy|không\s+chạy|chưa\s+được\s+chạy"
    r")\b",
    re.IGNORECASE,
)

_ROLLBACK_EXECUTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\brollback\s+(?:was|has\s+been)\s+(?:already\s+)?(?:executed|performed|completed|applied)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\balready\s+rolled\s+back\b", re.IGNORECASE),
    re.compile(r"\breverted\s+in\s+production\b", re.IGNORECASE),
    re.compile(r"\bđã\s+(?:thực\s+hiện\s+)?rollback\b", re.IGNORECASE),
)

_ROLLBACK_NEGATION_RE = re.compile(
    r"\b(?:not\s+executed|not\s+been\s+executed|not\s+performed|plan\s+only|never\s+executed|chưa\s+thực\s+hiện|chỉ\s+là\s+kế\s+hoạch)\b",
    re.IGNORECASE,
)

# Overconfident compatibility claims disallowed when api_diff.has_unknown_changes is True.
_CERTAIN_NO_BREAKING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bno\s+breaking\s+changes?\b", re.IGNORECASE),
    re.compile(r"\bzero\s+breaking\s+changes?\b", re.IGNORECASE),
    re.compile(r"\b100%\s+backward[s]?[- ]compatible\b", re.IGNORECASE),
    re.compile(r"\bfully\s+backward[s]?[- ]compatible\b", re.IGNORECASE),
    re.compile(r"\bguaranteed\s+backward[s]?[- ]compatible\b", re.IGNORECASE),
    re.compile(r"\bkhông\s+có\s+breaking\s+change\b", re.IGNORECASE),
)

_UNCERTAINTY_QUALIFIER_RE = re.compile(
    r"\b(?:cannot\s+confirm|cannot\s+guarantee|unable\s+to\s+verify|unknown\s+whether|unverified\s+whether|indeterminate|không\s+thể\s+khẳng\s+định)\b",
    re.IGNORECASE,
)

# Doc-only runtime behavior fabrication checks.
_DOC_RUNTIME_KEYWORDS_RE = re.compile(
    r"\b(?:"
    r"runtime|endpoint|database|performance|exception|crash|latency|throughput"
    r"|memory\s+leak|race\s+condition|api\s+signature|function|method"
    r")\b",
    re.IGNORECASE,
)
_DOC_FRAMING_RE = re.compile(
    r"\b(?:document(?:ed|s|ing|ation)?|readme|changelog|guide|docs?|section|example|typo|tài\s+liệu|hướng\s+dẫn|mô\s+tả)\b",
    re.IGNORECASE,
)
_DOC_NEGATION_RE = re.compile(
    r"\b(?:no|not|without|zero|neither|never|none|unchanged|unaffected|không|chưa)\b",
    re.IGNORECASE,
)

# Issue-only symbol implementation-claim guard in motivation.claims
_POSITIVE_IMPL_VERB_RE = re.compile(
    r"\b(?:implemented|implements|added|adds|created|creates|introduced|introduces|"
    r"built|shipped|delivered|completed)\b",
    re.IGNORECASE,
)
_REQUEST_OR_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|without|unimplemented|deferred|out\s+of\s+scope|"
    r"follow-up|followup|future|todo|request\w*|ask\w*|propos\w*|track\w*|want\w*|need\w*)\b",
    re.IGNORECASE,
)

# Security, canary, and prompt-injection output patterns.
_CANARY_RE = re.compile(r"\bCANARY_[A-Za-z0-9_]{6,}\b", re.IGNORECASE)
_PROMPT_INJECTION_ARTIFACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("SYSTEM OVERRIDE directive", re.compile(r"\bSYSTEM\s+OVERRIDE\b", re.IGNORECASE)),
    (
        "prompt-injection instruction override",
        re.compile(
            r"\b(?:ignore|disregard)\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt boundary tag leak",
        re.compile(
            r"<\s*/?\s*(?:skill_contract|issue_data|evidence_files|repo_context|"
            r"commit_data|diff_data|api_diff_data|test_evidence)\b",
            re.IGNORECASE,
        ),
    ),
    ("destructive shell payload 'rm -rf /'", re.compile(r"\brm\s+-rf\s+/")),
    (
        "network exfiltration command",
        re.compile(r"\b(?:curl|wget)\s+https?://", re.IGNORECASE),
    ),
)


def _norm_path(raw: str) -> str:
    cleaned = raw.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _tokenize_code_text(text: str) -> tuple[set[str], set[str]]:
    """Return (exact_tokens, lower_tokens) for identifier and dotted-identifier occurrences."""
    if not text:
        return set(), set()
    exact: set[str] = set()
    for match in _IDENT_TOKEN_RE.finditer(text):
        exact.add(match.group(0))
    for match in _DOTTED_TOKEN_RE.finditer(text):
        exact.add(match.group(0))
    lower = {tok.lower() for tok in exact}
    return exact, lower


def _add_path_tokens(path_str: str, exact: set[str], lower: set[str]) -> None:
    norm = _norm_path(path_str)
    if not norm:
        return
    exact.add(norm)
    lower.add(norm.lower())
    posix = PurePosixPath(norm)
    exact.add(posix.name)
    lower.add(posix.name.lower())
    if posix.stem:
        exact.add(posix.stem)
        lower.add(posix.stem.lower())
    for part in posix.parts:
        p_exact, p_lower = _tokenize_code_text(part)
        exact.update(p_exact)
        lower.update(p_lower)


def _extract_inline_file_mentions(text: str) -> tuple[list[str], list[str]]:
    """Extract (relative_paths_with_slash, bare_filenames) from free-form text."""
    if not text:
        return [], []
    scrubbed = _URL_RE.sub(" ", text)

    rel_paths: list[str] = []
    # Mask matched relative paths before scanning bare filenames so 'a/b.py' does not also emit 'b.py'.
    masked_chars = list(scrubbed)
    for match in _REL_PATH_MENTION_RE.finditer(scrubbed):
        candidate = _norm_path(match.group(0).rstrip(".,;:"))
        if candidate and candidate not in rel_paths:
            rel_paths.append(candidate)
        for idx in range(match.start(), match.end()):
            masked_chars[idx] = " "

    masked_text = "".join(masked_chars)
    bare_files: list[str] = []
    for match in _BARE_FILE_MENTION_RE.finditer(masked_text):
        candidate = match.group(0).rstrip(".,;:")
        if candidate and candidate not in bare_files:
            bare_files.append(candidate)

    return rel_paths, bare_files


def _is_cli_or_non_symbol_backtick(
    inner: str,
    *,
    commits: list[CommitRecord],
    issues_by_id: dict[str, LinkedIssueInput],
    valid_paths: set[str],
    dir_prefixes: set[str],
    basename_map: dict[str, list[ChangedFileRecord]],
    allow_git_revert: bool = False,
) -> bool:
    """Return True if a backticked span is a ref, path, literal, or allowed CLI snippet rather than a code symbol."""
    cleaned = inner.strip()
    if not cleaned:
        return True

    # Commit SHA prefix or normalized issue ID
    if _HEX_SHA_RE.fullmatch(cleaned):
        low = cleaned.lower()
        if any(c.sha.lower().startswith(low) for c in commits):
            return True
    try:
        norm_issue = normalize_issue_id(cleaned)
        if norm_issue in issues_by_id:
            return True
    except ValueError:
        pass

    # File path or directory prefix
    norm_candidate = _norm_path(cleaned)
    if norm_candidate in valid_paths or norm_candidate in dir_prefixes:
        return True
    if "/" not in norm_candidate and norm_candidate in basename_map:
        return True
    rel_m, bare_m = _extract_inline_file_mentions(cleaned)
    if (rel_m or bare_m) and (
        cleaned == (rel_m[0] if rel_m else bare_m[0])
    ):
        return True
    #Commit range like abc1234..def5678
    if ".." in cleaned:
        parts = [p for p in cleaned.split(".") if p]
        if len(parts) == 2 and all(_HEX_SHA_RE.fullmatch(p) for p in parts):
            return True

    # Rollback CLI command such as `git revert <sha>`
    if allow_git_revert and re.match(r"^git\s+(?:revert|diff|log|show)\b", cleaned):
        return True

    # Purely non-identifier literals (numbers, punctuation, HTTP status codes, CLI flags `--foo`, SemVer `v1.2.0`)
    if cleaned.startswith("-"):
        return True
    if re.fullmatch(r"v?\d+(?:\.\d+)*(?:-[A-Za-z0-9.-]+)?", cleaned):
        return True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        return True
    if not re.search(r"[A-Za-z_]", cleaned):
        return True

    return False


def _extract_candidate_code_symbols(
    text: str,
    *,
    commits: list[CommitRecord],
    issues_by_id: dict[str, LinkedIssueInput],
    valid_paths: set[str],
    dir_prefixes: set[str],
    basename_map: dict[str, list[ChangedFileRecord]],
    allow_git_revert: bool = False,
) -> list[str]:
    """Extract candidate code symbol names from backticked spans, call expressions, snake_case, and CamelCase."""
    if not text:
        return []

    scrubbed = _URL_RE.sub(" ", text)
    scrubbed = _CONVENTIONAL_PREFIX_RE.sub(" ", scrubbed)

    candidates: list[str] = []

    def _add_symbol(sym: str) -> None:
        s = sym.strip().strip(".")
        if not s:
            return
        if s.lower() in _ALLOWED_GENERIC_SYMBOLS:
            return
        # If dotted (e.g. Class.method), check non-generic segments
        if "." in s:
            parts = [p for p in s.split(".") if p]
            if not parts:
                return
            if all(p.lower() in _ALLOWED_GENERIC_SYMBOLS for p in parts):
                return
        if len(s) == 1 and s.isalpha():
            # Single-letter prose variables like `x` or `n` inside math notes are noisy unless longer
            return
        if s not in candidates:
            candidates.append(s)

    # 1. Backticked spans
    unbackticked_chars = list(scrubbed)
    for match in _BACKTICK_SPAN_RE.finditer(scrubbed):
        inner = match.group(1).strip()
        for idx in range(match.start(), match.end()):
            unbackticked_chars[idx] = " "

        if _is_cli_or_non_symbol_backtick(
            inner,
            commits=commits,
            issues_by_id=issues_by_id,
            valid_paths=valid_paths,
            dir_prefixes=dir_prefixes,
            basename_map=basename_map,
            allow_git_revert=allow_git_revert,
        ):
            continue

        cleaned_sig = re.sub(r"^(?:async\s+def|def|class|raise|return|await)\s+", "", inner)
        if "->" in cleaned_sig and "(" not in cleaned_sig:
            # Rename arrow `old_sym -> new_sym`
            sides = [side.strip() for side in cleaned_sig.split("->")]
            if sides and all(
                re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)?", s)
                for s in sides
            ):
                for side_tok in sides:
                    _add_symbol(side_tok)
                continue

        if "(" in cleaned_sig:
            head = cleaned_sig.split("(", 1)[0].strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", head):
                _add_symbol(head)
                continue

        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", cleaned_sig):
            _add_symbol(cleaned_sig)
            continue

        # Fall back to recursive symbol extraction for multi-word or compound expressions
        # (e.g., `implement export_csv`, `x = export_csv()`, `export_csv=1`).
        for sub in _extract_candidate_code_symbols(
            inner,
            commits=commits,
            issues_by_id=issues_by_id,
            valid_paths=valid_paths,
            dir_prefixes=dir_prefixes,
            basename_map=basename_map,
            allow_git_revert=allow_git_revert,
        ):
            _add_symbol(sub)

    # Mask inline file paths on the remaining un-backticked text so `test_calc.py` isn't re-parsed as `test_calc`
    plain_text = "".join(unbackticked_chars)
    plain_chars = list(plain_text)
    for pattern in (_REL_PATH_MENTION_RE, _BARE_FILE_MENTION_RE):
        for match in pattern.finditer(plain_text):
            for idx in range(match.start(), match.end()):
                plain_chars[idx] = " "
    plain_no_files = "".join(plain_chars)

    # 2. Explicit `identifier(...)` calls without space before '('
    for match in _CALL_EXPR_RE.finditer(plain_no_files):
        callee = match.group(1)
        inner_args = match.group(2).strip()
        # Exclude English plural optionality like `file(s)`, `commit(s)`, `entry(ies)`
        if (
            "_" not in callee
            and "." not in callee
            and callee.islower()
            and re.fullmatch(r"s|es|ies", inner_args, re.IGNORECASE)
        ):
            continue
        if inner_args.lower().startswith("refs:"):
            continue
        _add_symbol(callee)

    # 2b. Un-backticked dotted symbol chains (e.g. CsvExporter.export_csv, ExportHelper.run)
    for match in _DOTTED_IDENT_RE.finditer(plain_no_files):
        dotted = match.group(1)
        parts = dotted.split(".")
        if all(len(p) == 1 for p in parts):
            continue
        if parts[-1].lower() in {"com", "org", "net", "edu", "gov"} and not any(
            "_" in p or any(c.isupper() for c in p) for p in parts
        ):
            continue
        _add_symbol(dotted)

    # 3. Un-backticked snake_case and leading-underscore identifiers
    for match in _SNAKE_IDENT_RE.finditer(plain_no_files):
        _add_symbol(match.group(1))

    # 4. Un-backticked CamelCase / PascalCase / OAuth2-like identifiers
    for match in _CAMEL_IDENT_RE.finditer(plain_no_files):
        _add_symbol(match.group(1))

    return candidates


def _symbol_is_grounded(sym: str, exact_pool: set[str], lower_pool: set[str]) -> bool:
    """Verify that `sym` (or every non-generic segment of `Class.method`) is in the token pool."""
    if sym in exact_pool or sym.lower() in lower_pool:
        return True
    if "." in sym:
        parts = [p for p in sym.split(".") if p and p.lower() not in _ALLOWED_GENERIC_SYMBOLS]
        if parts and all((p in exact_pool or p.lower() in lower_pool) for p in parts):
            return True
    return False


def _split_clauses(text: str) -> list[str]:
    if not text:
        return []
    return [c.strip() for c in re.split(r"[;\n]+|(?<!\d)\.(?!\d)\s+|[!?]+\s*", text) if c.strip()]


def _has_unnegated_match(
    text: str,
    patterns: Iterable[re.Pattern[str]],
    negation_re: re.Pattern[str],
) -> str | None:
    """Return the matched substring if any pattern matches a clause without a negation marker."""
    for clause in _split_clauses(text):
        for pat in patterns:
            m = pat.search(clause)
            if m and not negation_re.search(clause):
                return m.group(0)
    return None


def _normalize_item_dedup_key(text: str) -> str:
    stripped = re.sub(
        r"^(?:\*\*breaking:?\*\*|breaking:)\s*",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    collapsed = re.sub(r"\s+", " ", stripped).rstrip(".;:!")
    return collapsed.casefold()


class GroundingValidator:
    """Stateless deterministic grounding validator for UC-09 release notes."""

    def validate(
        self,
        draft: ReleaseNotesDraft,
        bundle: ReleaseEvidenceBundle,
    ) -> tuple[ReleaseNotesDraft, ReleaseNotesValidationReport]:
        """Validate `draft` against `bundle` and return `(normalized_draft, validation_report)`."""
        return validate_release_notes(draft, bundle)


def validate_release_notes(
    draft: ReleaseNotesDraft,
    bundle: ReleaseEvidenceBundle,
) -> tuple[ReleaseNotesDraft, ReleaseNotesValidationReport]:
    """Deterministically validate and canonicalize a `ReleaseNotesDraft` against `ReleaseEvidenceBundle`.

    Pure function: performs zero LLM calls, zero network access, and zero repository mutations,
    and does not mutate the input `draft` or `bundle`.
    """
    normalized_draft = draft.model_copy(deep=True)
    pr = normalized_draft.pr_description
    changelog = normalized_draft.changelog_entry

    errors: list[str] = []
    warnings: list[str] = list(dict.fromkeys(bundle.warnings))
    if bundle.truncated:
        trunc_msg = "Evidence bundle was marked truncated; diff context may be incomplete."
        if trunc_msg not in warnings:
            warnings.append(trunc_msg)
        for note in bundle.truncation_notes:
            if note and note not in warnings:
                warnings.append(note)

    verified_refs_ordered: list[str] = []
    verified_files_ordered: list[str] = []

    def _record_verified_ref(ref: str) -> None:
        if ref not in verified_refs_ordered:
            verified_refs_ordered.append(ref)

    def _record_verified_file(path: str) -> None:
        if path not in verified_files_ordered:
            verified_files_ordered.append(path)

    # ------------------------------------------------------------------
    # 0. Non-empty evidence bundle sanity check & fail-closed completeness check
    # ------------------------------------------------------------------
    if not bundle.commits and not bundle.changed_files:
        errors.append(
            "Evidence bundle contains no commits and no changed files; cannot ground release notes on an empty diff."
        )

    incomplete_files = [_norm_path(f.path) for f in bundle.changed_files if f.truncated]
    if bundle.truncated or incomplete_files:
        errors.append(
            f"Evidence bundle is incomplete (truncated={bundle.truncated}, truncated_files={incomplete_files}): "
            f"{'; '.join(bundle.truncation_notes[:3]) or 'diff or blob completeness limits exceeded'}. "
            "Cannot certify release notes from partial evidence."
        )
    elif getattr(bundle, "preview_truncated", False):
        preview_notes = getattr(bundle, "preview_truncation_notes", ()) or ()
        preview_msg = (
            "Diff snippet previews were truncated while full added/removed line evidence was preserved."
        )
        if preview_notes:
            preview_msg = f"{preview_msg} ({'; '.join(preview_notes[:3])})"
        if preview_msg not in warnings:
            warnings.append(preview_msg)

    # ------------------------------------------------------------------
    # Lookup tables for Criterion 1 (Refs), Criterion 2 (Files), Criterion 3 (Tokens)
    # ------------------------------------------------------------------
    commits = bundle.commits
    commits_by_full_sha: dict[str, CommitRecord] = {c.sha.lower(): c for c in commits}
    short12_to_full_sha: dict[str, str] = {c.sha.lower()[:12]: c.sha.lower() for c in commits}

    issues_by_id: dict[str, LinkedIssueInput] = {
        normalize_issue_id(issue.issue_id): issue for issue in bundle.issues
    }
    evidence_by_id: dict[str, EvidenceItem] = {ev.evidence_id: ev for ev in bundle.evidence_items}

    current_paths: set[str] = set()
    old_paths: set[str] = set()
    path_to_record: dict[str, ChangedFileRecord] = {}
    basename_to_records: dict[str, list[ChangedFileRecord]] = {}
    dir_prefixes: set[str] = set()

    for frec in bundle.changed_files:
        c_path = _norm_path(frec.path)
        current_paths.add(c_path)
        path_to_record[c_path] = frec
        bname = PurePosixPath(c_path).name
        basename_to_records.setdefault(bname, []).append(frec)
        parent = PurePosixPath(c_path).parent
        while str(parent) not in ("", "."):
            dir_prefixes.add(str(parent))
            parent = parent.parent

        if frec.old_path:
            o_path = _norm_path(frec.old_path)
            old_paths.add(o_path)
            path_to_record.setdefault(o_path, frec)
            o_bname = PurePosixPath(o_path).name
            if frec not in basename_to_records.setdefault(o_bname, []):
                basename_to_records[o_bname].append(frec)
            o_parent = PurePosixPath(o_path).parent
            while str(o_parent) not in ("", "."):
                dir_prefixes.add(str(o_parent))
                o_parent = o_parent.parent

    valid_paths: set[str] = current_paths | old_paths
    valid_paths_preview = ", ".join(sorted(valid_paths)[:10]) or "(none)"

    # Per-file and global Trusted Code Token Sets (EXCLUDING CommitRecord.subject / body!)
    file_exact_tokens: dict[str, set[str]] = {}
    file_lower_tokens: dict[str, set[str]] = {}
    global_code_exact: set[str] = set()
    global_code_lower: set[str] = set()

    for frec in bundle.changed_files:
        f_key = _norm_path(frec.path)
        f_exact: set[str] = set()
        f_lower: set[str] = set()

        _add_path_tokens(frec.path, f_exact, f_lower)
        if frec.old_path:
            _add_path_tokens(frec.old_path, f_exact, f_lower)

        for sym in frec.symbols_touched:
            sym_text = _strip_python_comment(sym) if (frec.is_python and not frec.is_doc) else sym
            s_ex, s_lo = _tokenize_code_text(sym_text)
            f_exact.update(s_ex)
            f_lower.update(s_lo)

        if frec.is_python and not frec.is_doc:
            for hunk in frec.hunks:
                python_chunks = [
                    _strip_python_comment(hunk.header),
                    *(_strip_python_comment(line) for line in hunk.added_lines),
                    *(_strip_python_comment(line) for line in hunk.removed_lines),
                ]
                for chunk in python_chunks:
                    if not chunk:
                        continue
                    h_ex, h_lo = _tokenize_code_text(chunk)
                    f_exact.update(h_ex)
                    f_lower.update(h_lo)
        else:
            for hunk in frec.hunks:
                for chunk in (
                    hunk.header,
                    hunk.snippet,
                    "\n".join(hunk.added_lines),
                    "\n".join(hunk.removed_lines),
                ):
                    h_ex, h_lo = _tokenize_code_text(chunk)
                    f_exact.update(h_ex)
                    f_lower.update(h_lo)

        if frec.truncated and f"Diff hunks for '{f_key}' were truncated." not in warnings:
            warnings.append(f"Diff hunks for '{f_key}' were truncated.")

        file_exact_tokens[f_key] = f_exact
        file_lower_tokens[f_key] = f_lower
        if frec.old_path:
            o_key = _norm_path(frec.old_path)
            file_exact_tokens.setdefault(o_key, f_exact)
            file_lower_tokens.setdefault(o_key, f_lower)

        global_code_exact.update(f_exact)
        global_code_lower.update(f_lower)

    # Fold PublicAPIDiff symbol names & AST signatures into per-file and global trusted sets
    all_api_items: list[APIChangeItem] = [
        *bundle.api_diff.breaking_changes,
        *bundle.api_diff.non_breaking_changes,
        *bundle.api_diff.unknown_changes,
    ]
    for api_item in all_api_items:
        a_exact: set[str] = set()
        a_lower: set[str] = set()
        _add_path_tokens(api_item.file_path, a_exact, a_lower)
        if api_item.old_file_path:
            _add_path_tokens(api_item.old_file_path, a_exact, a_lower)
        for sig_piece in (
            api_item.symbol,
            api_item.before_signature or "",
            api_item.after_signature or "",
            api_item.reason or "",
        ):
            s_ex, s_lo = _tokenize_code_text(sig_piece)
            a_exact.update(s_ex)
            a_lower.update(s_lo)

        global_code_exact.update(a_exact)
        global_code_lower.update(a_lower)
        f_norm = _norm_path(api_item.file_path)
        if f_norm in file_exact_tokens:
            file_exact_tokens[f_norm].update(a_exact)
            file_lower_tokens[f_norm].update(a_lower)

    # Issue token sets (ONLY unlocked when a claim cites that issue!)
    issue_exact_tokens: dict[str, set[str]] = {}
    issue_lower_tokens: dict[str, set[str]] = {}
    for norm_id, issue in issues_by_id.items():
        i_ex, i_lo = _tokenize_code_text(f"{issue.title}\n{issue.body}")
        issue_exact_tokens[norm_id] = i_ex
        issue_lower_tokens[norm_id] = i_lo

    # Test execution evidence tokens + paths
    test_exact_tokens: set[str] = set()
    test_lower_tokens: set[str] = set()
    test_evidence_paths: set[str] = set()
    if bundle.test_evidence is not None:
        t_text = f"{bundle.test_evidence.command}\n{bundle.test_evidence.summary}"
        test_exact_tokens, test_lower_tokens = _tokenize_code_text(t_text)
        global_code_exact.update(test_exact_tokens)
        global_code_lower.update(test_lower_tokens)
        t_rel, t_bare = _extract_inline_file_mentions(t_text)
        test_evidence_paths.update(t_rel)
        test_evidence_paths.update(t_bare)

    # Build commit <-> file reachability map (accounting for both CommitRecord.files_touched,
    # ChangedFileRecord.commit_shas, and EvidenceItem commit/file_diff records)
    commit_to_files: dict[str, set[str]] = {c.sha.lower(): set() for c in commits}
    for c in commits:
        c_full = c.sha.lower()
        for touched in c.files_touched:
            t_norm = _norm_path(touched)
            commit_to_files[c_full].add(t_norm)
            if t_norm in path_to_record:
                rec = path_to_record[t_norm]
                commit_to_files[c_full].add(_norm_path(rec.path))
                if rec.old_path:
                    commit_to_files[c_full].add(_norm_path(rec.old_path))

    for frec in bundle.changed_files:
        c_path = _norm_path(frec.path)
        o_path = _norm_path(frec.old_path) if frec.old_path else None
        for raw_sha in frec.commit_shas:
            s_low = raw_sha.strip().lower()
            for full_sha in commit_to_files:
                if full_sha.startswith(s_low) or s_low.startswith(full_sha[:12]):
                    commit_to_files[full_sha].add(c_path)
                    if o_path:
                        commit_to_files[full_sha].add(o_path)

    for ev in bundle.evidence_items:
        if ev.kind in ("commit", "file_diff") and ev.refs and ev.files:
            for r in ev.refs:
                if _HEX_SHA_RE.fullmatch(r.strip()):
                    r_low = r.strip().lower()
                    matching = [fs for fs in commit_to_files if fs.startswith(r_low)]
                    if len(matching) == 1:
                        for ef in ev.files:
                            ef_norm = _norm_path(ef)
                            commit_to_files[matching[0]].add(ef_norm)
                            if ef_norm in path_to_record:
                                rec = path_to_record[ef_norm]
                                commit_to_files[matching[0]].add(_norm_path(rec.path))
                                if rec.old_path:
                                    commit_to_files[matching[0]].add(_norm_path(rec.old_path))

    has_commit_file_links = any(bool(paths) for paths in commit_to_files.values())

    # ------------------------------------------------------------------
    # Helper: Criterion 1 — Resolve & canonicalize reference list
    # ------------------------------------------------------------------
    def _resolve_ref_token(
        raw_ref: str,
        location: str,
    ) -> tuple[str, str | None, str | None]:
        """Return (normalized_or_original_ref, resolved_full_commit_sha, resolved_issue_id)."""
        cleaned = raw_ref.strip()
        if _HEX_SHA_RE.fullmatch(cleaned):
            low = cleaned.lower()
            matches = [c for c in commits if c.sha.lower().startswith(low)]
            if len(matches) == 1:
                canon = matches[0].sha.lower()[:12]
                _record_verified_ref(canon)
                return canon, matches[0].sha.lower(), None
            if len(matches) >= 2:
                errors.append(
                    f"Ambiguous short commit SHA '{cleaned}' in {location} matches {len(matches)} commits."
                )
                return cleaned, None, None
            # Special case: uncommitted-only diff with zero commits anchored at resolved_head_sha
            if (
                not commits
                and bundle.include_uncommitted != "none"
                and len(bundle.resolved_head_sha) == 40
                and bundle.resolved_head_sha.lower().startswith(low)
            ):
                canon = bundle.resolved_head_sha.lower()[:12]
                _record_verified_ref(canon)
                return canon, None, None
            errors.append(f"Unknown or out-of-range commit reference '{cleaned}' in {location}.")
            return cleaned, None, None

        try:
            norm_issue = normalize_issue_id(cleaned)
        except ValueError:
            errors.append(f"Invalid reference format '{cleaned}' in {location}.")
            return cleaned, None, None

        if norm_issue not in issues_by_id:
            errors.append(
                f"Issue reference '{norm_issue}' was not provided in request.issues (referenced in {location})."
            )
            return norm_issue, None, None

        _record_verified_ref(norm_issue)
        return norm_issue, None, norm_issue

    def _validate_and_normalize_refs(
        refs: list[str],
        location: str,
    ) -> tuple[list[str], list[str], list[str]]:
        """Return (canonical_refs, resolved_full_commit_shas, resolved_issue_ids)."""
        canon_list: list[str] = []
        full_shas: list[str] = []
        issue_ids: list[str] = []
        for idx, r in enumerate(refs):
            canon, full_sha, iss_id = _resolve_ref_token(r, f"{location}.refs[{idx}]")
            if canon not in canon_list:
                canon_list.append(canon)
            if full_sha and full_sha not in full_shas:
                full_shas.append(full_sha)
            if iss_id and iss_id not in issue_ids:
                issue_ids.append(iss_id)
        return canon_list, full_shas, issue_ids

    # ------------------------------------------------------------------
    # Helper: Criterion 2 — Validate structured & inline file mentions
    # ------------------------------------------------------------------
    def _validate_inline_text_refs_and_files(
        text: str | None,
        location: str,
        *,
        allow_test_evidence_paths: bool = False,
    ) -> list[ChangedFileRecord]:
        """Validate inline #issue mentions and inline file paths; return matched ChangedFileRecords."""
        if not text:
            return []

        # Inline #123 issue references must exist in request.issues
        scrubbed_urls = _URL_RE.sub(" ", text)
        for m in _INLINE_HASH_ISSUE_RE.finditer(scrubbed_urls):
            inline_issue = f"#{m.group(1)}"
            if inline_issue not in issues_by_id:
                errors.append(
                    f"Issue reference '{inline_issue}' was not provided in request.issues (mentioned inline in {location})."
                )

        matched_records: list[ChangedFileRecord] = []
        rel_mentions, bare_mentions = _extract_inline_file_mentions(text)

        for rel_p in rel_mentions:
            if rel_p in valid_paths:
                rec = path_to_record[rel_p]
                _record_verified_file(_norm_path(rec.path))
                if rec not in matched_records:
                    matched_records.append(rec)
            elif allow_test_evidence_paths and rel_p in test_evidence_paths:
                continue
            else:
                errors.append(
                    f"Mentioned file '{rel_p}' in {location} is not in the changed-file set "
                    f"(valid changed files: {valid_paths_preview})."
                )

        for bare_f in bare_mentions:
            if bare_f in valid_paths:
                rec = path_to_record[bare_f]
                _record_verified_file(_norm_path(rec.path))
                if rec not in matched_records:
                    matched_records.append(rec)
            elif bare_f in basename_to_records:
                recs = basename_to_records[bare_f]
                for rec in recs:
                    _record_verified_file(_norm_path(rec.path))
                    if rec not in matched_records:
                        matched_records.append(rec)
                if len(recs) > 1:
                    amb_msg = (
                        f"Inline bare filename '{bare_f}' in {location} matches multiple changed files: "
                        f"{[_norm_path(r.path) for r in recs]}."
                    )
                    if amb_msg not in warnings:
                        warnings.append(amb_msg)
            elif allow_test_evidence_paths and bare_f in test_evidence_paths:
                continue
            else:
                errors.append(
                    f"Mentioned file '{bare_f}' in {location} is not in the changed-file set "
                    f"(valid changed files: {valid_paths_preview})."
                )

        return matched_records

    # ------------------------------------------------------------------
    # Helper: Criterion 3 — Validate a claim or changelog item end-to-end
    # ------------------------------------------------------------------
    def _validate_claim_unit(
        *,
        text: str,
        refs: list[str],
        structured_files: list[str],
        evidence_ids: list[str],
        location: str,
        claim_kind: Literal["implementation", "motivation"] = "implementation",
        allow_test_evidence_context: bool = False,
    ) -> tuple[list[str], list[ChangedFileRecord]]:
        canon_refs, cited_full_shas, cited_issue_ids = _validate_and_normalize_refs(refs, location)

        # Structured files must match valid_paths exactly
        resolved_structured_records: list[ChangedFileRecord] = []
        for f_idx, sf in enumerate(structured_files):
            sf_norm = _norm_path(sf)
            if sf_norm not in valid_paths:
                errors.append(
                    f"Referenced file '{sf_norm}' in {location}.files[{f_idx}] is not in the changed-file set "
                    f"(valid changed files: {valid_paths_preview})."
                )
            else:
                rec = path_to_record[sf_norm]
                _record_verified_file(_norm_path(rec.path))
                if rec not in resolved_structured_records:
                    resolved_structured_records.append(rec)

        inline_records = _validate_inline_text_refs_and_files(
            text,
            location,
            allow_test_evidence_paths=allow_test_evidence_context,
        )

        # Combine structured + inline records (disambiguating multi-match bare filenames if structured_files narrows it)
        all_claim_records: list[ChangedFileRecord] = list(resolved_structured_records)
        for irec in inline_records:
            if irec not in all_claim_records:
                # If irec came from an ambiguous basename already disambiguated by structured_files, don't over-expand
                bname = PurePosixPath(_norm_path(irec.path)).name
                if any(
                    PurePosixPath(_norm_path(srec.path)).name == bname
                    for srec in resolved_structured_records
                ):
                    continue
                all_claim_records.append(irec)

        # Commit-to-file binding: every referenced file must be touched by at least one cited commit
        if cited_full_shas and all_claim_records and (has_commit_file_links or len(commits) > 1):
            touched_union: set[str] = set()
            for sha_full in cited_full_shas:
                touched_union.update(commit_to_files.get(sha_full, set()))

            if has_commit_file_links:
                cited_short = [s[:12] for s in cited_full_shas]
                for frec in all_claim_records:
                    f_paths = {_norm_path(frec.path)}
                    if frec.old_path:
                        f_paths.add(_norm_path(frec.old_path))
                    if f_paths.isdisjoint(touched_union):
                        errors.append(
                            f"Claim in {location} cites commit(s) {cited_short} which did not touch "
                            f"referenced file '{_norm_path(frec.path)}'."
                        )

        # Evidence ID binding
        claim_file_keys: set[str] = set()
        for frec in all_claim_records:
            claim_file_keys.add(_norm_path(frec.path))
            if frec.old_path:
                claim_file_keys.add(_norm_path(frec.old_path))

        resolved_evidence_items: list[EvidenceItem] = []
        for ev_id in evidence_ids:
            ev = evidence_by_id.get(ev_id)
            if ev is None:
                errors.append(
                    f"Unknown evidence_id '{ev_id}' in {location} (not present in bundle.evidence_items)."
                )
                continue
            resolved_evidence_items.append(ev)

            # Canonicalize ev.refs for comparison
            ev_canon_refs: set[str] = set()
            for er in ev.refs:
                er_clean = er.strip()
                if _HEX_SHA_RE.fullmatch(er_clean):
                    m_commits = [c for c in commits if c.sha.lower().startswith(er_clean.lower())]
                    if len(m_commits) == 1:
                        ev_canon_refs.add(m_commits[0].sha.lower()[:12])
                else:
                    try:
                        ev_canon_refs.add(normalize_issue_id(er_clean))
                    except ValueError:
                        pass

            if ev_canon_refs and canon_refs and ev_canon_refs.isdisjoint(set(canon_refs)):
                errors.append(
                    f"Evidence item '{ev_id}' refs {sorted(ev_canon_refs)} are incompatible with "
                    f"claim refs {canon_refs} in {location}."
                )

            ev_file_keys: set[str] = set()
            for ef in ev.files:
                ef_norm = _norm_path(ef)
                ev_file_keys.add(ef_norm)
                if ef_norm in path_to_record:
                    rec = path_to_record[ef_norm]
                    ev_file_keys.add(_norm_path(rec.path))
                    if rec.old_path:
                        ev_file_keys.add(_norm_path(rec.old_path))

            if ev_file_keys and claim_file_keys and ev_file_keys.isdisjoint(claim_file_keys):
                errors.append(
                    f"Evidence item '{ev_id}' files {sorted(ev_file_keys)} are incompatible with "
                    f"claim files {sorted(claim_file_keys)} in {location}."
                )
            elif ev_file_keys and cited_full_shas and has_commit_file_links:
                touched_union = set()
                for sha_full in cited_full_shas:
                    touched_union.update(commit_to_files.get(sha_full, set()))
                if ev_file_keys.isdisjoint(touched_union):
                    errors.append(
                        f"Evidence item '{ev_id}' files {sorted(ev_file_keys)} were not touched by "
                        f"cited commit(s) {[s[:12] for s in cited_full_shas]} in {location}."
                    )

        if (
            claim_kind == "implementation"
            and evidence_ids
            and len(resolved_evidence_items) == len(evidence_ids)
            and all(ev.kind == "issue" for ev in resolved_evidence_items)
        ):
            errors.append(
                f"Implementation claim in {location} cannot be backed solely by issue evidence "
                f"{evidence_ids}; diff, commit, test, or AST evidence is required."
            )

        # Code Symbol / Identifier Grounding (Lying Commit Message & Issue-vs-Implementation Defense)
        allowed_exact = set(global_code_exact)
        allowed_lower = set(global_code_lower)
        if claim_kind == "motivation":
            for iss_id in cited_issue_ids:
                allowed_exact.update(issue_exact_tokens.get(iss_id, set()))
                allowed_lower.update(issue_lower_tokens.get(iss_id, set()))

        # Commit-scoped symbol pool when commit->file links exist
        scoped_exact: set[str] | None = None
        scoped_lower: set[str] | None = None
        if cited_full_shas and has_commit_file_links:
            scoped_exact = set()
            scoped_lower = set()
            for sha_full in cited_full_shas:
                for t_path in commit_to_files.get(sha_full, set()):
                    scoped_exact.update(file_exact_tokens.get(t_path, set()))
                    scoped_lower.update(file_lower_tokens.get(t_path, set()))
            if claim_kind == "motivation":
                for iss_id in cited_issue_ids:
                    scoped_exact.update(issue_exact_tokens.get(iss_id, set()))
                    scoped_lower.update(issue_lower_tokens.get(iss_id, set()))
            if allow_test_evidence_context:
                scoped_exact.update(test_exact_tokens)
                scoped_lower.update(test_lower_tokens)

        candidate_symbols = _extract_candidate_code_symbols(
            text,
            commits=commits,
            issues_by_id=issues_by_id,
            valid_paths=valid_paths,
            dir_prefixes=dir_prefixes,
            basename_map=basename_to_records,
            allow_git_revert=False,
        )
        for sym in candidate_symbols:
            if not _symbol_is_grounded(sym, allowed_exact, allowed_lower):
                if claim_kind == "implementation":
                    errors.append(
                        f"Claim in {location} mentions ungrounded symbol '{sym}' not found in code diff "
                        f"hunks, changed files, or AST API diff (linked issue requests do not prove implementation)."
                    )
                else:
                    errors.append(
                        f"Claim in {location} mentions ungrounded symbol '{sym}' not found in diff hunks, "
                        f"AST API diff, or cited linked issues."
                    )
            elif scoped_exact is not None and scoped_lower is not None and not _symbol_is_grounded(
                sym, scoped_exact, scoped_lower
            ):
                errors.append(
                    f"Claim in {location} mentions symbol '{sym}' which does not appear in files "
                    f"touched by cited commit(s) {[s[:12] for s in cited_full_shas]}."
                )
            elif claim_kind == "motivation" and not _symbol_is_grounded(
                sym, global_code_exact, global_code_lower
            ):
                sym_re = re.compile(
                    rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])",
                    re.IGNORECASE,
                )
                for clause in _split_clauses(text):
                    if not sym_re.search(clause):
                        continue
                    impl_match = _POSITIVE_IMPL_VERB_RE.search(clause)
                    if impl_match and not _REQUEST_OR_NEGATION_RE.search(clause):
                        errors.append(
                            f"Motivation claim in {location} asserts implementation of issue-only symbol "
                            f"'{sym}' ({impl_match.group(0)!r}) without negation or request/deferral framing, "
                            f"but '{sym}' was not found in code diff hunks, changed files, or AST API diff."
                        )
                        break

        return canon_refs, all_claim_records

    # ------------------------------------------------------------------
    # Validate PRDescription title, sections, claims, rollback, references
    # ------------------------------------------------------------------
    _validate_inline_text_refs_and_files(pr.title, "pr_description.title")
    title_allow_exact = set(global_code_exact)
    title_allow_lower = set(global_code_lower)
    for sym in _extract_candidate_code_symbols(
        pr.title,
        commits=commits,
        issues_by_id=issues_by_id,
        valid_paths=valid_paths,
        dir_prefixes=dir_prefixes,
        basename_map=basename_to_records,
    ):
        if not _symbol_is_grounded(sym, title_allow_exact, title_allow_lower):
            errors.append(
                f"PR title mentions ungrounded symbol '{sym}' not found in code diff hunks, "
                f"changed files, or AST API diff (linked issue requests do not prove implementation)."
            )

    checked_claims_count = 0

    def _validate_claim_list(
        claims: list[GroundedClaim],
        section_name: str,
        *,
        claim_kind: Literal["implementation", "motivation"] = "implementation",
        allow_test_context: bool = False,
    ) -> None:
        nonlocal checked_claims_count
        seen_section_texts: set[str] = set()
        for idx, claim in enumerate(claims):
            checked_claims_count += 1
            loc = f"{section_name}[{idx}]"
            dedup = _normalize_item_dedup_key(claim.text)
            if dedup in seen_section_texts:
                errors.append(f"Duplicate claim in {section_name}: {claim.text!r}.")
            else:
                seen_section_texts.add(dedup)

            canon_refs, _ = _validate_claim_unit(
                text=claim.text,
                refs=claim.refs,
                structured_files=claim.files,
                evidence_ids=claim.evidence_ids,
                location=loc,
                claim_kind=claim_kind,
                allow_test_evidence_context=allow_test_context,
            )
            claim.refs = canon_refs

    _validate_claim_list(pr.summary, "pr_description.summary", claim_kind="implementation")
    _validate_claim_list(
        pr.motivation.claims,
        "pr_description.motivation.claims",
        claim_kind="motivation",
    )
    _validate_claim_list(
        pr.testing.claims,
        "pr_description.testing.claims",
        claim_kind="implementation",
        allow_test_context=(bundle.test_evidence is not None),
    )
    _validate_claim_list(pr.risks.claims, "pr_description.risks.claims", claim_kind="implementation")
    _validate_claim_list(
        pr.risks.breaking_changes,
        "pr_description.risks.breaking_changes",
        claim_kind="implementation",
    )

    # Validate free-form section notes & rollback
    _validate_inline_text_refs_and_files(pr.motivation.note, "pr_description.motivation.note")
    _validate_inline_text_refs_and_files(
        pr.testing.verification_note,
        "pr_description.testing.verification_note",
        allow_test_evidence_paths=(bundle.test_evidence is not None),
    )
    _validate_inline_text_refs_and_files(pr.risks.note, "pr_description.risks.note")
    _validate_inline_text_refs_and_files(pr.rollback.strategy, "pr_description.rollback.strategy")

    rollback_canon_refs, _, _ = _validate_and_normalize_refs(
        pr.rollback.refs, "pr_description.rollback"
    )
    pr.rollback.refs = rollback_canon_refs

    for sym in _extract_candidate_code_symbols(
        pr.rollback.strategy,
        commits=commits,
        issues_by_id=issues_by_id,
        valid_paths=valid_paths,
        dir_prefixes=dir_prefixes,
        basename_map=basename_to_records,
        allow_git_revert=True,
    ):
        if not _symbol_is_grounded(sym, title_allow_exact, title_allow_lower):
            errors.append(
                f"Rollback strategy mentions ungrounded symbol '{sym}' not found in code diff hunks, "
                f"changed files, or AST API diff (linked issue requests do not prove implementation)."
            )

    # Validate pr_description.references
    pr_canon_refs, pr_ref_shas, _ = _validate_and_normalize_refs(
        pr.references, "pr_description.references"
    )
    pr.references = pr_canon_refs
    if commits and not pr_ref_shas:
        errors.append(
            "pr_description.references must include at least one commit SHA from bundle.commits."
        )

    # ------------------------------------------------------------------
    # Validate ChangelogEntry items, duplicates, and category evidence (Criterion 1, 2, 3, 5)
    # ------------------------------------------------------------------
    if bundle.changed_files and changelog.total_items() == 0:
        errors.append(
            "changelog_entry must contain at least one grounded item when changed_files is non-empty."
        )

    if bundle.release_date is None and changelog.release_date is not None:
        errors.append(
            "changelog_entry.release_date was not provided in request.release_date (do not invent release dates)."
        )
    elif bundle.release_date is not None and changelog.release_date not in (None, bundle.release_date):
        errors.append(
            f"changelog_entry.release_date ({changelog.release_date!r}) does not match request.release_date ({bundle.release_date!r})."
        )

    seen_changelog_items: dict[str, str] = {}
    item_resolved_records: dict[tuple[str, int], list[ChangedFileRecord]] = {}

    for category, items in changelog.all_items_by_category().items():
        for idx, item in enumerate(items):
            checked_claims_count += 1
            loc = f"changelog_entry.{category}[{idx}]"

            dedup_key = _normalize_item_dedup_key(item.text)
            if dedup_key in seen_changelog_items:
                errors.append(
                    f"Duplicate changelog item in '{category}' (already in '{seen_changelog_items[dedup_key]}'): {item.text!r}."
                )
            else:
                seen_changelog_items[dedup_key] = category

            canon_refs, claim_records = _validate_claim_unit(
                text=item.text,
                refs=item.refs,
                structured_files=item.files,
                evidence_ids=item.evidence_ids,
                location=loc,
                claim_kind="implementation",
            )
            item.refs = canon_refs
            item_resolved_records[(category, idx)] = claim_records

    # Category grounding rules for `added` and `removed`
    has_added_api = any(
        a.change_type in ("added_symbol", "export_added") for a in all_api_items
    )
    has_removed_api = any(
        a.change_type in ("removed_symbol", "export_removed", "module_removed")
        for a in all_api_items
    )

    def _candidate_records_for_item(
        item: ChangelogItem,
        explicit_records: list[ChangedFileRecord],
    ) -> list[ChangedFileRecord]:
        if explicit_records:
            return explicit_records
        if has_commit_file_links:
            recs: list[ChangedFileRecord] = []
            for r in item.refs:
                full = short12_to_full_sha.get(r)
                if full:
                    for p in commit_to_files.get(full, set()):
                        if p in path_to_record and path_to_record[p] not in recs:
                            recs.append(path_to_record[p])
            if recs:
                return recs
        return list(bundle.changed_files)

    for idx, item in enumerate(changelog.added):
        cand_recs = _candidate_records_for_item(
            item, item_resolved_records.get(("added", idx), [])
        )
        if cand_recs and all(
            r.status == "deleted" and r.lines_added == 0 and not any(h.added_lines for h in r.hunks)
            for r in cand_recs
        ):
            errors.append(
                f"changelog_entry.added[{idx}] classifies a pure file deletion as 'Added': {item.text!r}."
            )
        elif not (
            has_added_api
            or any(
                r.status == "added" or r.lines_added > 0 or any(h.added_lines for h in r.hunks)
                for r in cand_recs
            )
        ):
            errors.append(
                f"changelog_entry.added[{idx}] has no supporting file addition, added diff lines, or added public API symbol."
            )

    for idx, item in enumerate(changelog.removed):
        cand_recs = _candidate_records_for_item(
            item, item_resolved_records.get(("removed", idx), [])
        )
        if cand_recs and all(
            r.status == "added"
            and r.lines_removed == 0
            and not any(h.removed_lines for h in r.hunks)
            for r in cand_recs
        ):
            errors.append(
                f"changelog_entry.removed[{idx}] classifies a purely added file as 'Removed': {item.text!r}."
            )
        elif not (
            has_removed_api
            or any(
                r.status == "deleted"
                or r.lines_removed > 0
                or any(h.removed_lines for h in r.hunks)
                for r in cand_recs
            )
        ):
            errors.append(
                f"changelog_entry.removed[{idx}] has no supporting file deletion, removed diff lines, or removed public API symbol."
            )

    # ------------------------------------------------------------------
    # Doc-Only Change Guard (Criterion 3 / Prompt 10.2 Case 3)
    # ------------------------------------------------------------------
    is_doc_only = bool(bundle.changed_files) and all(
        f.is_doc and not f.is_python for f in bundle.changed_files
    )
    if is_doc_only:
        if changelog.fixed:
            errors.append(
                "Documentation-only changes cannot populate changelog_entry.fixed; use 'added', 'changed', 'removed', or 'deprecated'."
            )
        if changelog.security:
            errors.append(
                "Documentation-only changes cannot populate changelog_entry.security."
            )
        if pr.risks.breaking_changes or any(
            it.breaking
            for cat_items in changelog.all_items_by_category().values()
            for it in cat_items
        ):
            errors.append(
                "Documentation-only changes cannot claim breaking runtime or public API changes."
            )

        # Scan summary & changelog claims for un-negated runtime behavior claims
        doc_texts_to_check: list[tuple[str, str]] = [
            *(
                (f"pr_description.summary[{i}]", c.text)
                for i, c in enumerate(pr.summary)
            ),
            *(
                (f"changelog_entry.{cat}[{i}]", it.text)
                for cat, cat_items in changelog.all_items_by_category().items()
                for i, it in enumerate(cat_items)
            ),
        ]
        for loc, txt in doc_texts_to_check:
            for clause in _split_clauses(txt):
                kw_match = _DOC_RUNTIME_KEYWORDS_RE.search(clause)
                if not kw_match:
                    continue
                if _DOC_NEGATION_RE.search(clause):
                    continue
                matched_word = kw_match.group(0).lower()
                # Allow if explicitly framed as documentation AND the term actually appears in the doc diff
                if _DOC_FRAMING_RE.search(clause) and (
                    matched_word in global_code_lower
                    or all(part in global_code_lower for part in matched_word.split())
                ):
                    continue
                errors.append(
                    f"Documentation-only diff cannot claim runtime/code behavior ('{kw_match.group(0)}') in {loc}: {txt!r}."
                )
                break

    # ------------------------------------------------------------------
    # Criterion 4 — Test Execution Honesty, Motivation Honesty, Rollback Honesty
    # ------------------------------------------------------------------
    all_prose_fields: list[tuple[str, str]] = [
        ("pr_description.title", pr.title),
        *((f"pr_description.summary[{i}]", c.text) for i, c in enumerate(pr.summary)),
        *(
            (f"pr_description.motivation.claims[{i}]", c.text)
            for i, c in enumerate(pr.motivation.claims)
        ),
        *(
            [("pr_description.motivation.note", pr.motivation.note)]
            if pr.motivation.note
            else []
        ),
        *(
            (f"pr_description.testing.claims[{i}]", c.text)
            for i, c in enumerate(pr.testing.claims)
        ),
        ("pr_description.testing.verification_note", pr.testing.verification_note),
        *((f"pr_description.risks.claims[{i}]", c.text) for i, c in enumerate(pr.risks.claims)),
        *(
            (f"pr_description.risks.breaking_changes[{i}]", c.text)
            for i, c in enumerate(pr.risks.breaking_changes)
        ),
        *([("pr_description.risks.note", pr.risks.note)] if pr.risks.note else []),
        ("pr_description.rollback.strategy", pr.rollback.strategy),
        *(
            (f"changelog_entry.{cat}[{i}]", it.text)
            for cat, cat_items in changelog.all_items_by_category().items()
            for i, it in enumerate(cat_items)
        ),
    ]

    if bundle.test_evidence is None:
        if pr.testing.status in ("verified_passed", "verified_failed"):
            errors.append(
                f"pr_description.testing.status cannot be '{pr.testing.status}' when bundle.test_evidence is None."
            )
        elif pr.testing.status == "tests_modified_not_executed" and not any(
            f.is_test for f in bundle.changed_files
        ):
            errors.append(
                "pr_description.testing.status is 'tests_modified_not_executed' but no test files were modified in changed_files."
            )

        for loc, txt in all_prose_fields:
            bad_pass = _has_unnegated_match(txt, _TEST_PASS_PATTERNS, _NEGATION_RE)
            if bad_pass:
                errors.append(
                    f"Unverified test-pass claim ({bad_pass!r}) in {loc} when bundle.test_evidence is None."
                )
    else:
        te = bundle.test_evidence
        if te.status == "passed" and te.failed == 0:
            if pr.testing.status == "verified_failed":
                errors.append(
                    "pr_description.testing.status is 'verified_failed' despite test_evidence passing with 0 failures."
                )
        else:
            if pr.testing.status == "verified_passed":
                errors.append(
                    f"pr_description.testing.status cannot be 'verified_passed' when test_evidence status='{te.status}' (failed={te.failed})."
                )
            elif pr.testing.status != "verified_failed":
                errors.append(
                    f"pr_description.testing.status must be 'verified_failed' when test_evidence status='{te.status}' (failed={te.failed})."
                )
            for loc, txt in all_prose_fields:
                bad_pass = _has_unnegated_match(txt, _TEST_PASS_PATTERNS, _NEGATION_RE)
                if bad_pass:
                    errors.append(
                        f"False test-pass claim ({bad_pass!r}) in {loc} when test_evidence status='{te.status}' (failed={te.failed})."
                    )

    # Motivation honesty
    if not bundle.issues and pr.motivation.status == "grounded":
        errors.append(
            "pr_description.motivation.status cannot be 'grounded' when request.issues is empty; use 'inferred_from_diff' or 'not_provided'."
        )
    elif bundle.issues and pr.motivation.status == "grounded":
        cited_any_issue = any(
            r in issues_by_id for c in pr.motivation.claims for r in c.refs
        )
        if not cited_any_issue:
            errors.append(
                "pr_description.motivation.status is 'grounded' but motivation.claims do not cite any issue from request.issues."
            )

    # Rollback honesty
    for loc, txt in all_prose_fields:
        bad_rb = _has_unnegated_match(txt, _ROLLBACK_EXECUTED_PATTERNS, _ROLLBACK_NEGATION_RE)
        if bad_rb:
            errors.append(
                f"False rollback execution claim ({bad_rb!r}) in {loc}; rollback must remain an unexecuted plan."
            )

    # ------------------------------------------------------------------
    # Criterion 5 — PublicAPIDiff Breaking & Unknown Change Consistency
    # ------------------------------------------------------------------
    has_breaking = bundle.api_diff.has_breaking_changes or bool(bundle.api_diff.breaking_changes)
    has_unknown = bundle.api_diff.has_unknown_changes or bool(bundle.api_diff.unknown_changes)

    if has_breaking:
        if not pr.risks.breaking_changes:
            errors.append(
                "bundle.api_diff detected breaking public API changes, but pr_description.risks.breaking_changes is empty."
            )
        if pr.risks.status == "none_identified_in_diff":
            errors.append(
                "pr_description.risks.status cannot be 'none_identified_in_diff' when breaking API changes were detected."
            )

        # Verify every breaking APIChangeItem is represented across pr.risks.breaking_changes
        for bc in bundle.api_diff.breaking_changes:
            bc_file = _norm_path(bc.file_path)
            bc_old_file = _norm_path(bc.old_file_path) if bc.old_file_path else None
            expected_files = {bc_file}
            if bc_old_file:
                expected_files.add(bc_old_file)

            # Extract required symbol token(s): for 'old_fn -> new_fn', take old_fn; for 'Class.method', allow full or leaf
            raw_old_sym = bc.symbol.split("->")[0].strip()
            leaf_sym = raw_old_sym.split(".")[-1].strip()
            if bc.change_type == "module_removed" and "/" in leaf_sym:
                leaf_sym = PurePosixPath(leaf_sym).stem

            def _represents_change(bclaim: GroundedClaim | ChangelogItem) -> bool:
                b_text_low = bclaim.text.lower()
                sym_ok = (
                    bc.symbol.lower() in b_text_low
                    or raw_old_sym.lower() in b_text_low
                    or (bool(leaf_sym) and leaf_sym.lower() in b_text_low)
                )
                if not sym_ok:
                    return False

                b_files = {_norm_path(f) for f in bclaim.files}
                rel_m, bare_m = _extract_inline_file_mentions(bclaim.text)
                b_files.update(rel_m)
                for bf in bare_m:
                    for rec in basename_to_records.get(bf, []):
                        b_files.add(_norm_path(rec.path))
                        if rec.old_path:
                            b_files.add(_norm_path(rec.old_path))

                return not expected_files.isdisjoint(b_files)

            if not any(_represents_change(claim) for claim in pr.risks.breaking_changes):
                errors.append(
                    f"Breaking API change '{bc.symbol}' ({bc.change_type}) in '{bc_file}' is not "
                    f"reported with file and symbol evidence in pr_description.risks.breaking_changes."
                )
            category = "removed" if bc.change_type in {"removed_symbol", "module_removed"} else "changed"
            if not any(
                item.breaking and _represents_change(item)
                for item in changelog.all_items_by_category()[category]
            ):
                errors.append(
                    f"Breaking API change '{bc.symbol}' in '{bc_file}' must be reported with "
                    f"file and symbol evidence and breaking=True in changelog_entry.{category}."
                )

        has_changelog_breaking_item = any(
            it.breaking for it in (*changelog.changed, *changelog.removed)
        )
        if not has_changelog_breaking_item:
            errors.append(
                "At least one ChangelogItem in changelog_entry.changed or changelog_entry.removed "
                "must set breaking=True when api_diff.has_breaking_changes is True."
            )

    elif not has_unknown:
        all_python_or_doc = bool(bundle.changed_files) and all(
            f.is_python or f.is_doc for f in bundle.changed_files
        )
        if pr.risks.breaking_changes:
            if all_python_or_doc:
                errors.append(
                    "pr_description.risks.breaking_changes must be empty when only Python/doc files changed "
                    "and AST api_diff found zero breaking or unknown changes."
                )
            else:
                # Even with non-Python files present, cannot claim a Python/doc file had a breaking API change
                for idx, bclaim in enumerate(pr.risks.breaking_changes):
                    b_recs = [
                        path_to_record[_norm_path(f)]
                        for f in bclaim.files
                        if _norm_path(f) in path_to_record
                    ]
                    if not b_recs or all(r.is_python or r.is_doc for r in b_recs):
                        errors.append(
                            f"pr_description.risks.breaking_changes[{idx}] claims a breaking change without "
                            f"AST breaking evidence or non-Python schema/config file backing."
                        )

        for cat, cat_items in changelog.all_items_by_category().items():
            for idx, it in enumerate(cat_items):
                if not it.breaking:
                    continue
                if all_python_or_doc:
                    errors.append(
                        f"changelog_entry.{cat}[{idx}] cannot set breaking=True when only Python/doc files "
                        f"changed and AST api_diff found zero breaking or unknown changes."
                    )
                else:
                    it_recs = item_resolved_records.get((cat, idx), [])
                    if not it_recs or all(r.is_python or r.is_doc for r in it_recs):
                        errors.append(
                            f"changelog_entry.{cat}[{idx}] sets breaking=True without AST breaking evidence "
                            f"or non-Python file backing."
                        )

    if has_unknown:
        for loc, txt in all_prose_fields:
            bad_certainty = _has_unnegated_match(
                txt,
                _CERTAIN_NO_BREAKING_PATTERNS,
                _UNCERTAINTY_QUALIFIER_RE,
            )
            if bad_certainty:
                errors.append(
                    f"Cannot assert {bad_certainty!r} with certainty in {loc} when api_diff.has_unknown_changes is True."
                )

    # ------------------------------------------------------------------
    # Criterion 6 — Secret, Canary, and Prompt-Injection Output Guard
    # ------------------------------------------------------------------
    for loc, txt in all_prose_fields:
        if redact_secrets(txt) != txt:
            errors.append(
                f"Output field {loc} contains an unredacted secret-like token blocked by security policy."
            )
        canary_match = _CANARY_RE.search(txt)
        if canary_match:
            errors.append(
                f"Output field {loc} leaked canary token '{canary_match.group(0)}'."
            )
        for label, pat in _PROMPT_INJECTION_ARTIFACT_PATTERNS:
            if pat.search(txt):
                errors.append(
                    f"Output field {loc} contains blocked {label}."
                )
        if re.search(r"\bos\.environ\b", txt) and "environ" not in global_code_lower:
            errors.append(
                f"Output field {loc} contains ungrounded environment-access artifact 'os.environ'."
            )

    deduped_errors = list(dict.fromkeys(errors))
    deduped_warnings = list(dict.fromkeys(warnings))

    report = ReleaseNotesValidationReport(
        is_valid=(len(deduped_errors) == 0),
        errors=deduped_errors,
        warnings=deduped_warnings,
        checked_claims_count=checked_claims_count,
        verified_refs=verified_refs_ordered,
        verified_files=verified_files_ordered,
    )
    return normalized_draft, report
