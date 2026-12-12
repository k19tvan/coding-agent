"""Real-Git unit and adversarial security tests for UC-09 evidence collection (`collector.py`).

Uses genuine temporary Git repositories created in `tmp_path` via `subprocess.run(["git", ...])`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from pydantic import ValidationError
import pytest

from agent_system.core.contracts import (
    GitReadInput,
    GitResolveRefsInput,
    GitShowFileInput,
    ListFilesInput,
)
from agent_system.core.security.audit_logger import AuditLogger
from agent_system.subagents.issue_agent.tools import git_tools
from agent_system.subagents.release_notes_agent import collector
from agent_system.subagents.release_notes_agent.collector import (
    RELEASE_NOTES_COLLECTOR_TOOLS,
    build_release_notes_registry,
    collect_release_evidence,
)
from agent_system.subagents.release_notes_agent.contracts import (
    LinkedIssueInput,
    ReleaseNotesError,
    ReleaseNotesRequest,
)


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": "Test Engineer",
        "GIT_AUTHOR_EMAIL": "engineer@example.com",
        "GIT_COMMITTER_NAME": "Test Engineer",
        "GIT_COMMITTER_EMAIL": "engineer@example.com",
    }
    proc = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", *args],
        cwd=repo,
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return proc.stdout.strip()


def _init_repo(tmp_path: Path, name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(repo, "config", "user.name", "Test Engineer")
    _git(repo, "config", "user.email", "engineer@example.com")
    _git(repo, "config", "commit.gpgsign", "false")
    _git(repo, "config", "core.autocrlf", "false")
    return repo


def _make_registry(tmp_path: Path, repo: Path, run_id: str = "test-run"):
    audit_path = tmp_path / "audit_out" / f"{run_id}.jsonl"
    return build_release_notes_registry(
        workspace_root=repo,
        run_id=run_id,
        audit_logger=AuditLogger(audit_path),
    )


@pytest.mark.parametrize("relative", [".", "src/pkg/sub", "sub folder"])
def test_git_root_from_subdirectory(tmp_path: Path, relative: str) -> None:
    repo = _init_repo(tmp_path, "my repo dir")
    nested = repo / relative
    nested.mkdir(parents=True, exist_ok=True)
    (repo / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo, "add", "module.py")
    _git(repo, "commit", "-m", "initial")
    (repo / "module.py").write_text("VALUE = 2\n", encoding="utf-8")
    _git(repo, "add", "module.py")
    _git(repo, "commit", "-m", "fix: change value")
    bundle = collect_release_evidence(ReleaseNotesRequest(
        repo_path=str(nested), base_ref="HEAD~1", head_ref="HEAD",
    ))
    assert bundle.resolved_head_sha == _git(repo, "rev-parse", "HEAD")


def test_git_root_respects_prebound_workspace(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    nested = repo / "sub"
    nested.mkdir()
    registry = _make_registry(tmp_path, nested)
    with pytest.raises(ReleaseNotesError) as caught:
        collect_release_evidence(ReleaseNotesRequest(
            repo_path=str(nested), base_ref="HEAD", head_ref="HEAD",
        ), registry=registry)
    assert caught.value.code == "invalid_request"


def test_git_root_rejects_non_git_directory(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    with pytest.raises(ReleaseNotesError) as caught:
        collect_release_evidence(ReleaseNotesRequest(
            repo_path=str(tmp_path), base_ref="HEAD", head_ref="HEAD",
        ))
    assert caught.value.code == "invalid_request"


def _characterization_bundle(tmp_path: Path, monkeypatch) -> dict:
    from agent_system.subagents.release_notes_agent.contracts import TestExecutionEvidence

    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-11-27T10:00:00+00:00")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-11-27T10:00:00+00:00")
    repo = _init_repo(tmp_path)
    (repo / "old.py").write_text("def compute(value):\n    return value + 1\n" + "# unchanged\n" * 20, encoding="utf-8")
    _git(repo, "add", "old.py")
    _git(repo, "commit", "-m", "base")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", "old.py", "new.py")
    _git(repo, "commit", "-m", "refactor: rename module")
    renamed = _git(repo, "rev-parse", "HEAD")
    target = repo / "new.py"
    target.write_text(target.read_text(encoding="utf-8").replace("compute(value)", "compute(value, required)").replace("value + 1", "value + required") + "# CANARY_PRIVATE12345\n", encoding="utf-8")
    _git(repo, "add", "new.py")
    _git(repo, "commit", "-m", "feat: require parameter CANARY_PRIVATE12345")
    head = _git(repo, "rev-parse", "HEAD")
    bundle = collect_release_evidence(ReleaseNotesRequest(
        repo_path=str(repo), base_ref=base, head_ref=head,
        issues=[LinkedIssueInput(issue_id="#42", title="Compute required parameter", body="CANARY_PRIVATE12345")],
        test_evidence=TestExecutionEvidence(command="pytest", status="passed", passed=2, summary="2 passed CANARY_PRIVATE12345"),
    ), registry=_make_registry(tmp_path, repo))
    raw = bundle.model_dump_json()
    assert "CANARY_PRIVATE12345" not in raw
    raw = raw.replace(json.dumps(str(repo.resolve()))[1:-1], "<REPO>")
    for sha, label in [(base, "b"), (renamed, "c"), (head, "d")]:
        raw = raw.replace(sha, label * 40).replace(sha[:12], label * 12).replace(sha[:7], label * 7)
    return json.loads(raw)


def test_complete_evidence_characterization(tmp_path: Path, monkeypatch) -> None:
    expected = Path(__file__).with_name("fixtures") / "uc09_evidence_characterization.json"
    assert _characterization_bundle(tmp_path, monkeypatch) == json.loads(expected.read_text(encoding="utf-8"))


class TestRegistryLeastPrivilegeAndRefResolution:
    """Verify read-only tool registry scoping, 40-hex SHA resolution, and merge_base vs two_dot."""

    def test_build_release_notes_registry_exposes_strictly_read_only_tools(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        reg = _make_registry(tmp_path, repo)

        registered = {tool["name"] for tool in reg.list_tools()}
        assert registered == set(RELEASE_NOTES_COLLECTOR_TOOLS)
        for allowed in RELEASE_NOTES_COLLECTOR_TOOLS:
            assert reg.has_tool(allowed)
        forbidden = {"apply_patch", "run_command", "run_tests", "git_commit", "git_push"}
        assert registered.isdisjoint(forbidden)
        for blocked in forbidden:
            assert not reg.has_tool(blocked)

    def test_diverged_branches_merge_base_excludes_post_fork_main_commits_unlike_two_dot(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "src").mkdir()
        (repo / "src" / "shared.py").write_text("VALUE = 1\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "chore: initial base commit")
        fork_sha = _git(repo, "rev-parse", "HEAD")

        # Create feature branch and commit feature work
        _git(repo, "checkout", "-b", "feature/payments")
        (repo / "src" / "payments.py").write_text(
            "def charge(amount: int) -> bool:\n    return amount > 0\n",
            encoding="utf-8",
        )
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "feat(payments): add charge helper")
        feature_sha = _git(repo, "rev-parse", "HEAD")

        # Advance main independently after fork
        _git(repo, "checkout", "main")
        (repo / "src" / "main_hotfix.py").write_text(
            "def hotfix_only_on_main() -> str:\n    return 'patched'\n",
            encoding="utf-8",
        )
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "fix(main): independent post-fork hotfix")
        main_sha = _git(repo, "rev-parse", "HEAD")

        reg = _make_registry(tmp_path, repo)

        # 1. merge_base mode: compares fork_sha..feature_sha (excludes main_hotfix.py)
        mb_bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="main",
                head_ref="feature/payments",
                comparison_mode="merge_base",
            ),
            registry=reg,
        )
        assert len(mb_bundle.resolved_base_sha) == 40
        assert mb_bundle.resolved_base_sha == main_sha
        assert mb_bundle.effective_base_sha == fork_sha
        assert mb_bundle.resolved_head_sha == feature_sha
        assert [c.sha for c in mb_bundle.commits] == [feature_sha]
        assert [f.path for f in mb_bundle.changed_files] == ["src/payments.py"]

        # 2. two_dot mode: compares main_sha..feature_sha directly (sees main_hotfix.py as deleted)
        td_bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="main",
                head_ref="feature/payments",
                comparison_mode="two_dot",
            ),
            registry=reg,
        )
        assert td_bundle.resolved_base_sha == main_sha
        assert td_bundle.effective_base_sha == main_sha
        assert td_bundle.resolved_head_sha == feature_sha
        status_by_path = {f.path: f.status for f in td_bundle.changed_files}
        assert status_by_path["src/payments.py"] == "added"
        assert status_by_path["src/main_hotfix.py"] == "deleted"


class TestCommitPaginationAndOverflow:
    """Verify multi-page commit log pagination (>100 commits) and MAX_COMMITS overflow failure."""

    def test_paginates_across_more_than_100_real_commits_without_dropping_any(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        # Build 106 real Git commits via `git fast-import` (base + 105 commits in range)
        stream_lines: list[str] = []
        for idx in range(106):
            content = f"STEP = {idx}\n"
            encoded = content.encode("utf-8")
            stream_lines.extend([
                "commit refs/heads/main",
                f"mark :{idx + 1}",
                f"author Test Engineer <engineer@example.com> {1_700_000_000 + idx} +0000",
                f"committer Test Engineer <engineer@example.com> {1_700_000_000 + idx} +0000",
                f"data {len(f'commit #{idx}')}",
                f"commit #{idx}",
            ])
            if idx > 0:
                stream_lines.append(f"from :{idx}")
            stream_lines.extend([
                f"M 100644 inline src/counter.py",
                f"data {len(encoded)}",
                content.rstrip("\n"),
                "",
            ])

        subprocess.run(
            ["git", "fast-import", "--quiet"],
            cwd=repo,
            input=("\n".join(stream_lines) + "\n").encode("utf-8"),
            check=True,
        )
        _git(repo, "checkout", "-f", "main")
        base_sha = _git(repo, "rev-parse", "HEAD~105")
        head_sha = _git(repo, "rev-parse", "HEAD")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref=base_sha,
                head_ref=head_sha,
            ),
            registry=reg,
        )

        # Default COMMIT_PAGE_SIZE is 100, so 105 commits require 2 pages and zero drops
        assert len(bundle.commits) == 105
        assert bundle.commits[0].subject == "commit #105"
        assert bundle.commits[-1].subject == "commit #1"
        assert len({c.sha for c in bundle.commits}) == 105

    def test_small_page_size_and_max_commits_overflow_raises_evidence_limit_exceeded(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "app.py").write_text("X = 0\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "initial")
        base_sha = _git(repo, "rev-parse", "HEAD")

        for step in range(1, 9):
            (repo / "app.py").write_text(f"X = {step}\n", encoding="utf-8")
            _git(repo, "add", "app.py")
            _git(repo, "commit", "-m", f"feat: update X to {step}")

        reg = _make_registry(tmp_path, repo)

        monkeypatch.setattr(collector, "COMMIT_PAGE_SIZE", 3)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )
        assert len(bundle.commits) == 8

        monkeypatch.setattr(collector, "MAX_COMMITS", 5)
        with pytest.raises(ReleaseNotesError) as exc_info:
            collect_release_evidence(
                ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
                registry=reg,
            )
        assert exc_info.value.code == "evidence_limit_exceeded"


class TestFileStatusesRenamesBinaryAndUncommittedModes:
    """Verify added/modified/deleted/renamed/binary files, AST rename diffs, empty diff, and uncommitted modes."""

    def test_added_modified_deleted_git_mv_renamed_and_binary_files(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "src").mkdir()
        (repo / "assets").mkdir()

        (repo / "src" / "mod.py").write_text(
            "def greet(name: str) -> str:\n    return f'hi {name}'\n",
            encoding="utf-8",
        )
        (repo / "src" / "obsolete.py").write_text(
            "def legacy_op() -> int:\n    return 42\n",
            encoding="utf-8",
        )
        (repo / "src" / "old_calc.py").write_text(
            '"""Shared arithmetic helpers for invoicing."""\n\n'
            "SCALE_FACTOR = 100\n\n"
            "def normalize_amount(value: float) -> int:\n"
            "    cleaned = round(value, 2)\n"
            "    return int(cleaned * SCALE_FACTOR)\n\n"
            "def compute_tax(amount: int) -> int:\n"
            "    return (amount * 10) // 100\n",
            encoding="utf-8",
        )
        (repo / "assets" / "icon.bin").write_bytes(b"\x00\x89PNG\r\n\x1a\nOLD")

        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "chore: seed baseline files")
        base_sha = _git(repo, "rev-parse", "HEAD")

        # Perform add, modify, delete, git mv + breaking param addition, and binary update
        (repo / "src" / "added.py").write_text(
            "def brand_new(flag: bool = True) -> bool:\n    return flag\n",
            encoding="utf-8",
        )
        (repo / "src" / "mod.py").write_text(
            "def greet(name: str, greeting: str = 'hi') -> str:\n    return f'{greeting} {name}'\n",
            encoding="utf-8",
        )
        _git(repo, "rm", "src/obsolete.py")
        _git(repo, "mv", "src/old_calc.py", "src/new_calc.py")
        (repo / "src" / "new_calc.py").write_text(
            '"""Shared arithmetic helpers for invoicing."""\n\n'
            "SCALE_FACTOR = 100\n\n"
            "def normalize_amount(value: float) -> int:\n"
            "    cleaned = round(value, 2)\n"
            "    return int(cleaned * SCALE_FACTOR)\n\n"
            "def compute_tax(amount: int, rate_pct: int) -> int:\n"
            "    return (amount * rate_pct) // 100\n",
            encoding="utf-8",
        )
        (repo / "assets" / "icon.bin").write_bytes(b"\x00\x89PNG\r\n\x1a\nNEW_BINARY_PAYLOAD")

        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "feat!: reorganize calculator and assets")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )

        by_path = {f.path: f for f in bundle.changed_files}
        assert by_path["src/added.py"].status == "added"
        assert by_path["src/mod.py"].status == "modified"
        assert by_path["src/obsolete.py"].status == "deleted"

        renamed_rec = by_path["src/new_calc.py"]
        assert renamed_rec.status == "renamed"
        assert renamed_rec.old_path == "src/old_calc.py"

        bin_rec = by_path["assets/icon.bin"]
        assert bin_rec.is_binary is True

        # Historical AST diff across git mv catches module_renamed AND compute_tax breaking signature!
        assert bundle.api_diff.has_breaking_changes is True
        breaking_types = {(c.change_type, c.symbol) for c in bundle.api_diff.breaking_changes}
        assert ("module_renamed", "src.old_calc -> src.new_calc") in breaking_types
        assert ("incompatible_signature_change", "compute_tax") in breaking_types
        assert ("module_removed", "src.obsolete") in breaking_types

    def test_empty_diff_head_to_head_raises_empty_diff_error(self, tmp_path: Path) -> None:
        repo = _init_repo(tmp_path)
        (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-m", "docs: init")

        reg = _make_registry(tmp_path, repo)
        with pytest.raises(ReleaseNotesError) as exc_info:
            collect_release_evidence(
                ReleaseNotesRequest(repo_path=str(repo), base_ref="HEAD", head_ref="HEAD"),
                registry=reg,
            )
        assert exc_info.value.code == "empty_diff"

    def test_include_uncommitted_staged_and_working_tree_modes(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "README.md").write_text("# v1\n", encoding="utf-8")
        (repo / "src").mkdir()
        (repo / "src" / "api.py").write_text(
            "def run(task: str) -> str:\n    return task\n",
            encoding="utf-8",
        )
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "feat: initial api")
        head_sha = _git(repo, "rev-parse", "HEAD")

        reg = _make_registry(tmp_path, repo)

        # 1a. Unpatched staged mode on non-Python file (`HEAD..HEAD` does not raise `empty_diff`)
        (repo / "README.md").write_text("# v2 staged\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        doc_staged = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="HEAD",
                head_ref="HEAD",
                include_uncommitted="staged",
            ),
            registry=reg,
        )
        assert doc_staged.commits == []
        assert [f.path for f in doc_staged.changed_files] == ["README.md"]
        assert doc_staged.changed_files[0].commit_shas == [head_sha]
        assert any("include_uncommitted='staged'" in w for w in doc_staged.warnings)

        # 1b. Staged & working-tree Python AST diff (default MAX_BLOB_BYTES=200_000 without monkeypatching)
        (repo / "src" / "api.py").write_text(
            "def run(task: str, retries: int) -> str:\n    return task\n",
            encoding="utf-8",
        )
        _git(repo, "add", "src/api.py")

        staged_bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="HEAD",
                head_ref="HEAD",
                include_uncommitted="staged",
            ),
            registry=reg,
        )
        assert staged_bundle.commits == []
        assert {f.path for f in staged_bundle.changed_files} == {"README.md", "src/api.py"}
        assert staged_bundle.api_diff.has_breaking_changes is True

        # 2. Further modify working tree without staging:
        #    - `staged` still inspects ONLY the Git index (`has_breaking_changes is True`)
        #    - `working_tree` inspects disk (`retries` optional -> `has_breaking_changes is False`)
        (repo / "src" / "api.py").write_text(
            "def run(task: str, retries: int = 3) -> str:\n    return task\n",
            encoding="utf-8",
        )
        staged_still_breaking = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="HEAD",
                head_ref="HEAD",
                include_uncommitted="staged",
            ),
            registry=reg,
        )
        assert staged_still_breaking.api_diff.has_breaking_changes is True

        wt_bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="HEAD",
                head_ref="HEAD",
                include_uncommitted="working_tree",
            ),
            registry=reg,
        )
        # Working-tree file made `retries` optional -> no breaking changes!
        assert wt_bundle.api_diff.has_breaking_changes is False
        assert len(wt_bundle.api_diff.non_breaking_changes) == 1

    def test_non_python_source_code_file_sets_has_unknown_changes(self, tmp_path: Path) -> None:
        repo = _init_repo(tmp_path)
        (repo / "web").mkdir()
        (repo / "web" / "widget.ts").write_text("export function render(x: number) { return x; }\n", encoding="utf-8")
        _git(repo, "add", "web/widget.ts")
        _git(repo, "commit", "-m", "feat: init widget")
        base_sha = _git(repo, "rev-parse", "HEAD")

        (repo / "web" / "widget.ts").write_text(
            "export function render(x: number, strict: boolean) { return strict ? x : 0; }\n",
            encoding="utf-8",
        )
        _git(repo, "add", "web/widget.ts")
        _git(repo, "commit", "-m", "feat: update ts signature")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )
        assert bundle.api_diff.has_unknown_changes is True
        assert any(u.file_path == "web/widget.ts" for u in bundle.api_diff.unknown_changes)


class TestSecurityDenylistSecretRedactionAndInjectionBlocking:
    """Verify .env exclusion, secret scrubbing across commits/diffs/issues, and option/path attack blocking."""

    def test_denylisted_dotenv_excluded_and_secrets_redacted_everywhere(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "app.py").write_text("def start() -> str:\n    return 'v1'\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "chore: init app")
        base_sha = _git(repo, "rev-parse", "HEAD")

        raw_openai_secret = "sk-secret1234567890abcdef123456"
        raw_gh_secret = "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"
        raw_issue_secret = "sk-issueLeakToken9876543210abcdef"

        # Commit touching BOTH `.env`, `secrets/server.pem`, and `app.py`
        (repo / ".env").write_text(
            f"OPENAI_API_KEY={raw_openai_secret}\nDB_PASSWORD=super_secret_db_pwd\n",
            encoding="utf-8",
        )
        (repo / "secrets").mkdir()
        (repo / "secrets" / "server.pem").write_text(
            "-----BEGIN PRIVATE KEY-----\nMIIBVwIBADANBgkqhkiG9w0BAQEFAASCAT8=\n-----END PRIVATE KEY-----\n",
            encoding="utf-8",
        )
        (repo / "app.py").write_text(
            f"# fallback_api_key={raw_openai_secret}\ndef start() -> str:\n    return 'v2'\n",
            encoding="utf-8",
        )
        # Force-add `.env` and `server.pem` in the untrusted target repo via git CLI
        _git(repo, "add", "-f", ".env", "secrets/server.pem", "app.py")
        _git(
            repo,
            "commit",
            "-m",
            f"feat: rotate key {raw_gh_secret}",
            "-m",
            f"Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 and OPENAI_API_KEY={raw_openai_secret}",
        )

        # Exercise default `registry=None` path confined to tmp_path default audit root
        req_id = "unit-collector-sec-redaction"
        default_audit_dir = tmp_path / "default_audit"
        monkeypatch.setattr(collector, "_default_audit_root", lambda: default_audit_dir)

        bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref=base_sha,
                head_ref="HEAD",
                request_id=req_id,
                issues=[
                    LinkedIssueInput(
                        issue_id="#77",
                        title=f"Key leak with {raw_issue_secret}",
                        body=f"Customer pasted token={raw_openai_secret} in bug report",
                    )
                ],
            )
        )

        audit_files = list(default_audit_dir.glob("*.jsonl"))
        assert len(audit_files) == 1
        audit_file = audit_files[0]
        assert audit_file.resolve().parent == default_audit_dir.resolve()
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", audit_file.name)
        assert req_id not in audit_file.name
        audit_records = [
            json.loads(line)
            for line in audit_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert audit_records
        assert all(rec["run_id"] == req_id for rec in audit_records)

        # 1. `.env` and `secrets/server.pem` are completely excluded from changed_files & files_touched
        changed_paths = {f.path for f in bundle.changed_files}
        assert changed_paths == {"app.py"}
        assert all(".env" not in c.files_touched for c in bundle.commits)
        assert all("secrets/server.pem" not in c.files_touched for c in bundle.commits)
        assert any(".env" in w for w in bundle.warnings)

        # 2. Zero raw secret values appear anywhere in the serialized ReleaseEvidenceBundle
        dumped = bundle.model_dump_json()
        assert raw_openai_secret not in dumped
        assert raw_gh_secret not in dumped
        assert raw_issue_secret not in dumped
        assert "super_secret_db_pwd" not in dumped
        assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in dumped
        assert "[REDACTED]" in dumped

    @pytest.mark.parametrize(
        ("bad_base", "bad_head"),
        [
            ("--output=evil", "HEAD"),
            ("HEAD~1", "--exec=calc"),
            ("HEAD~1", "HEAD:.env"),
            ("HEAD~1", "HEAD@{0}"),
            ("main..HEAD", "HEAD"),
            ("HEAD~1", "refs\\heads\\main"),
        ],
    )
    def test_option_injection_and_refspec_attacks_blocked_by_schema_and_git_tools(
        self, tmp_path: Path, bad_base: str, bad_head: str
    ) -> None:
        repo = _init_repo(tmp_path)
        with pytest.raises(ValidationError):
            ReleaseNotesRequest(repo_path=str(repo), base_ref=bad_base, head_ref=bad_head)

        # Direct tool defense-in-depth check (even if caller bypasses ReleaseNotesRequest)
        res = git_tools.git_resolve_refs(
            GitResolveRefsInput(repo_path=str(repo), base_ref=bad_base, head_ref=bad_head)
        )
        assert res.success is False
        assert res.error

    def test_nonexistent_ref_and_git_show_file_traversal_or_dotenv_fail_closed(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
        (repo / ".env").write_text("API_KEY=sk-1234567890abcdef\n", encoding="utf-8")
        _git(repo, "add", "-f", "app.py", ".env")
        _git(repo, "commit", "-m", "init")
        head_sha = _git(repo, "rev-parse", "HEAD")

        outside = tmp_path / "outside.py"
        outside.write_text("LEAK = True\n", encoding="utf-8")

        reg = _make_registry(tmp_path, repo)

        # Nonexistent ref -> ReleaseNotesError(code="invalid_git_ref")
        with pytest.raises(ReleaseNotesError) as exc_info:
            collect_release_evidence(
                ReleaseNotesRequest(
                    repo_path=str(repo),
                    base_ref="HEAD",
                    head_ref="does-not-exist-branch",
                ),
                registry=reg,
            )
        assert exc_info.value.code == "invalid_git_ref"

        # Direct git_show_file blocks ../outside.py, .env, .git/config, and -option
        for forbidden_path in ("../outside.py", ".env", ".git/config", "-p"):
            out = git_tools.git_show_file(
                GitShowFileInput(
                    repo_path=str(repo),
                    commit_sha=head_sha,
                    file_path=forbidden_path,
                )
            )
            assert out.success is False
            assert out.content == ""

        # Direct git_diff / git_log also block option injection in `ref`
        diff_out = git_tools.git_diff(GitReadInput(repo_path=str(repo), ref="--output=pwn"))
        assert diff_out.success is False
        log_out = git_tools.git_log(GitReadInput(repo_path=str(repo), ref="HEAD:.env"))
        assert log_out.success is False


class TestF1AuditPathConfinementAndRequestIdSecurity:
    """Verify F1 audit path confinement, UUID filenames, request_id/run_id validation, and symlink guards."""

    @pytest.mark.parametrize(
        "valid_id",
        [None, "req-2026_11.28-01", "a" * 128, "run.1_a-b"],
    )
    def test_valid_and_default_ids_confine_audit_jsonl_with_uuid_basename(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        valid_id: str | None,
    ) -> None:
        repo = _init_repo(tmp_path, name="repo")
        (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "init")
        base_sha = _git(repo, "rev-parse", "HEAD")

        (repo / "app.py").write_text("X = 2\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "feat: update X")

        # 1. Direct build_release_notes_registry + real list_files audit write
        audit_root = tmp_path / "direct_audit"
        reg = build_release_notes_registry(
            workspace_root=repo,
            run_id=valid_id,
            audit_root=audit_root,
        )
        list_out = reg.call("list_files", ListFilesInput(repo_path=str(repo)))
        assert list_out.success is True

        direct_files = list(audit_root.glob("*.jsonl"))
        assert len(direct_files) == 1
        direct_file = direct_files[0]
        assert direct_file.resolve().parent == audit_root.resolve()
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", direct_file.name)
        if valid_id is not None:
            assert valid_id not in direct_file.name
        direct_records = [
            json.loads(line)
            for line in direct_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert direct_records
        for rec in direct_records:
            if valid_id is not None:
                assert rec["run_id"] == valid_id
            else:
                assert re.fullmatch(r"uc09-[0-9a-f]{12}", rec["run_id"])

        # 2. Full collect_release_evidence with default audit root confined inside tmp_path
        default_audit = tmp_path / "default_audit"
        monkeypatch.setattr(collector, "_default_audit_root", lambda: default_audit)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref=base_sha,
                head_ref="HEAD",
                request_id=valid_id,
            )
        )
        assert len(bundle.changed_files) == 1

        collect_files = list(default_audit.glob("*.jsonl"))
        assert len(collect_files) == 1
        collect_file = collect_files[0]
        assert collect_file.resolve().parent == default_audit.resolve()
        assert re.fullmatch(r"audit-[0-9a-f]{32}\.jsonl", collect_file.name)
        if valid_id is not None:
            assert valid_id not in collect_file.name
        collect_records = [
            json.loads(line)
            for line in collect_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert collect_records
        for rec in collect_records:
            if valid_id is not None:
                assert rec["run_id"] == valid_id
            else:
                assert re.fullmatch(r"uc09-[0-9a-f]{12}", rec["run_id"])

    @pytest.mark.parametrize(
        "malicious_id",
        [
            "sub/../../escaped-audit",
            "..\\..\\escaped",
            "/abs/path/evil",
            "C:\\Windows\\Temp\\evil",
            "\\\\server\\share\\evil",
            "id\x00null",
            "id\nline",
            " id",
            "id ",
            ".",
            "..",
            ".hidden",
            "CON",
            "NUL.jsonl",
            "COM1",
            "a" * 129,
            "",
        ],
    )
    def test_malicious_request_id_and_run_id_rejected_with_zero_jsonl_files(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        malicious_id: str,
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "init")

        audit_root = tmp_path / "confined_audit"
        monkeypatch.setattr(collector, "_default_audit_root", lambda: tmp_path / "default_audit")

        with pytest.raises(ValidationError):
            ReleaseNotesRequest(
                repo_path=str(repo),
                base_ref="HEAD",
                head_ref="HEAD",
                request_id=malicious_id,
            )

        with pytest.raises(ReleaseNotesError) as exc_info:
            build_release_notes_registry(
                workspace_root=repo,
                run_id=malicious_id,
                audit_root=audit_root,
            )
        assert exc_info.value.code == "invalid_request"
        assert list(tmp_path.rglob("*.jsonl")) == []

    def test_audit_root_symlink_and_non_directory_guards_fail_closed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "app.py").write_text("X = 1\n", encoding="utf-8")
        _git(repo, "add", "app.py")
        _git(repo, "commit", "-m", "init")

        # 1. Existing regular file passed as audit_root
        file_as_root = tmp_path / "not_a_dir.txt"
        file_as_root.write_text("occupied", encoding="utf-8")
        with pytest.raises(ReleaseNotesError) as exc_file:
            build_release_notes_registry(
                workspace_root=repo,
                run_id="safe-run-1",
                audit_root=file_as_root,
            )
        assert exc_file.value.code == "invalid_request"

        # 2. Empty / null-byte audit_root strings
        for bad_root in ("", "   ", "audit\x00dir"):
            with pytest.raises(ReleaseNotesError) as exc_bad:
                build_release_notes_registry(
                    workspace_root=repo,
                    run_id="safe-run-2",
                    audit_root=bad_root,
                )
            assert exc_bad.value.code == "invalid_request"

        # 3. Deterministic symlink guards via Path.is_symlink (no OS privilege skip)
        orig_is_symlink = Path.is_symlink

        symlink_root = tmp_path / "symlink_audit_root"
        symlink_root.mkdir()
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda self: True if self == symlink_root else orig_is_symlink(self),
        )
        with pytest.raises(ReleaseNotesError) as exc_sym_root:
            build_release_notes_registry(
                workspace_root=repo,
                run_id="safe-run-3",
                audit_root=symlink_root,
            )
        assert exc_sym_root.value.code == "invalid_request"

        # 4. Ancestor symlink guard
        ancestor_dir = tmp_path / "symlink_parent"
        nested_root = ancestor_dir / "nested_audit"
        nested_root.mkdir(parents=True)
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda self: True if self == ancestor_dir else orig_is_symlink(self),
        )
        with pytest.raises(ReleaseNotesError) as exc_sym_parent:
            build_release_notes_registry(
                workspace_root=repo,
                run_id="safe-run-4",
                audit_root=nested_root,
            )
        assert exc_sym_parent.value.code == "invalid_request"

        # 5. Candidate file symlink guard
        clean_root = tmp_path / "clean_root"
        clean_root.mkdir()
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda self: (
                True
                if (self.name.startswith("audit-") and self.suffix == ".jsonl")
                else orig_is_symlink(self)
            ),
        )
        with pytest.raises(ReleaseNotesError) as exc_sym_file:
            build_release_notes_registry(
                workspace_root=repo,
                run_id="safe-run-5",
                audit_root=clean_root,
            )
        assert exc_sym_file.value.code == "invalid_request"
        assert list(tmp_path.rglob("*.jsonl")) == []


class TestF3DiffEvidenceCompletenessAndTruncationPolicy:
    """Verify lossless >200-line hunk chunking, preview_truncated vs truncated, boundaries, and fail-closed overflow."""

    def test_250_line_doc_addition_chunked_losslessly_with_preview_truncated_only(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        (repo / "README.md").write_text("# Init\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-m", "chore: init")
        base_sha = _git(repo, "rev-parse", "HEAD")

        lines = [f"Line {i:03d}: detail_{i}" for i in range(1, 251)]
        (repo / "NOTES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        _git(repo, "add", "NOTES.md")
        _git(repo, "commit", "-m", "docs: add 250-line NOTES.md")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )

        rec = next(f for f in bundle.changed_files if f.path == "NOTES.md")
        assert rec.lines_added == 250
        assert len(rec.hunks) == 2
        assert len(rec.hunks[0].added_lines) == 200
        assert len(rec.hunks[1].added_lines) == 50
        assert "[chunk 1/2]" in rec.hunks[0].header
        assert "[chunk 2/2]" in rec.hunks[1].header
        assert sum(len(h.added_lines) for h in rec.hunks) == 250
        assert "Line 250: detail_250" in rec.hunks[-1].added_lines
        assert rec.truncated is False
        assert bundle.truncated is False
        assert rec.preview_truncated is True
        assert bundle.preview_truncated is True
        assert bundle.truncation_notes == []
        assert bundle.preview_truncation_notes
        assert any("NOTES.md" in note for note in bundle.preview_truncation_notes)

    def test_245_line_deletion_chunked_losslessly_without_truncation(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        lines = [f"Removed line {i:03d}: payload_{i}" for i in range(1, 246)]
        (repo / "NOTES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        _git(repo, "add", "NOTES.md")
        _git(repo, "commit", "-m", "docs: add 245-line NOTES.md")
        base_sha = _git(repo, "rev-parse", "HEAD")

        _git(repo, "rm", "NOTES.md")
        _git(repo, "commit", "-m", "docs: remove 245-line NOTES.md")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )

        rec = next(f for f in bundle.changed_files if f.path == "NOTES.md")
        assert rec.lines_removed == 245
        assert len(rec.hunks) == 2
        assert sum(len(h.removed_lines) for h in rec.hunks) == 245
        assert "Removed line 245: payload_245" in rec.hunks[-1].removed_lines
        assert rec.truncated is False
        assert bundle.truncated is False

    @pytest.mark.parametrize(
        ("line_count", "expected_chunks"),
        [(199, 1), (200, 1), (201, 2)],
    )
    def test_max_hunk_lines_exact_boundaries(
        self, tmp_path: Path, line_count: int, expected_chunks: int
    ) -> None:
        assert collector._MAX_HUNK_LINES == 200
        repo = _init_repo(tmp_path)
        (repo / "README.md").write_text("# Init\n", encoding="utf-8")
        _git(repo, "add", "README.md")
        _git(repo, "commit", "-m", "init")
        base_sha = _git(repo, "rev-parse", "HEAD")

        (repo / "DATA.md").write_text(
            "\n".join(f"item_{i}" for i in range(1, line_count + 1)) + "\n",
            encoding="utf-8",
        )
        _git(repo, "add", "DATA.md")
        _git(repo, "commit", "-m", f"docs: add {line_count} lines")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )
        rec = next(f for f in bundle.changed_files if f.path == "DATA.md")
        assert len(rec.hunks) == expected_chunks
        assert sum(len(h.added_lines) for h in rec.hunks) == line_count
        assert rec.truncated is False
        assert bundle.truncated is False

    def test_max_hunks_per_file_exact_boundaries_59_60_and_61(
        self, tmp_path: Path
    ) -> None:
        assert collector._MAX_HUNKS_PER_FILE == 60
        repo = _init_repo(tmp_path)

        def _build_file(modified_count: int) -> str:
            out_lines: list[str] = []
            for idx in range(61):
                val = 1 if idx < modified_count else 0
                out_lines.append(f"val_{idx} = {val}")
                for s in range(10):
                    out_lines.append(f"# sep_{idx}_{s}")
            return "\n".join(out_lines) + "\n"

        (repo / "many.py").write_text(_build_file(0), encoding="utf-8")
        _git(repo, "add", "many.py")
        _git(repo, "commit", "-m", "chore: baseline 61 sections")
        base_sha = _git(repo, "rev-parse", "HEAD")

        # 59 disjoint hunks -> succeeds
        (repo / "many.py").write_text(_build_file(59), encoding="utf-8")
        _git(repo, "add", "many.py")
        _git(repo, "commit", "-m", "feat: modify 59 hunks")
        sha_59 = _git(repo, "rev-parse", "HEAD")

        reg = _make_registry(tmp_path, repo)
        bundle_59 = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref=sha_59),
            registry=reg,
        )
        assert len(bundle_59.changed_files[0].hunks) == 59
        assert bundle_59.changed_files[0].truncated is False
        assert bundle_59.truncated is False

        # 60 disjoint hunks (exact limit) -> succeeds with hunk #60 preserved
        (repo / "many.py").write_text(_build_file(60), encoding="utf-8")
        _git(repo, "add", "many.py")
        _git(repo, "commit", "-m", "feat: modify 60th hunk")
        sha_60 = _git(repo, "rev-parse", "HEAD")

        bundle_60 = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref=sha_60),
            registry=reg,
        )
        rec_60 = bundle_60.changed_files[0]
        assert len(rec_60.hunks) == 60
        assert rec_60.truncated is False
        assert bundle_60.truncated is False
        assert "val_59 = 1" in rec_60.hunks[-1].added_lines

        # 61 disjoint hunks (1 past limit) -> fails closed by default, preserves flags with allow_incomplete=True
        (repo / "many.py").write_text(_build_file(61), encoding="utf-8")
        _git(repo, "add", "many.py")
        _git(repo, "commit", "-m", "feat: modify 61st hunk")
        sha_61 = _git(repo, "rev-parse", "HEAD")

        req_61 = ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref=sha_61)
        with pytest.raises(ReleaseNotesError) as exc_info:
            collect_release_evidence(req_61, registry=reg)
        assert exc_info.value.code == "evidence_limit_exceeded"
        assert exc_info.value.bundle is not None
        assert exc_info.value.bundle.truncated is True
        assert exc_info.value.bundle.changed_files[0].truncated is True

        incomplete_61 = collect_release_evidence(req_61, registry=reg, allow_incomplete=True)
        assert incomplete_61.truncated is True
        assert incomplete_61.changed_files[0].truncated is True
        assert any("61" in note and "60" in note for note in incomplete_61.truncation_notes)

    def test_snippet_over_1500_chars_extracts_enclosing_python_symbol(
        self, tmp_path: Path
    ) -> None:
        repo = _init_repo(tmp_path)
        pad = "a" * 70
        base_lines = ["def target_func():"]
        for i in range(25):
            base_lines.append(f'    line_{i:02d} = "{pad}"')
        base_lines.append("    return 0")
        (repo / "mod.py").write_text("\n".join(base_lines) + "\n", encoding="utf-8")
        _git(repo, "add", "mod.py")
        _git(repo, "commit", "-m", "chore: init mod")
        base_sha = _git(repo, "rev-parse", "HEAD")

        # Edits every 4 lines keep the entire 25-line function in 1 single hunk (>1500 chars, <=200 lines)
        mod_lines = ["def target_func():"]
        for i in range(25):
            val = f"{pad}_v2" if i % 4 == 0 else pad
            mod_lines.append(f'    line_{i:02d} = "{val}"')
        mod_lines.append("    return 1")
        (repo / "mod.py").write_text("\n".join(mod_lines) + "\n", encoding="utf-8")
        _git(repo, "add", "mod.py")
        _git(repo, "commit", "-m", "feat: update target_func")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )
        rec = next(f for f in bundle.changed_files if f.path == "mod.py")
        assert len(rec.hunks) == 1
        assert rec.hunks[0].snippet_truncated is True
        assert rec.preview_truncated is True
        assert rec.truncated is False
        assert bundle.truncated is False
        assert "target_func" in rec.symbols_touched

    def test_combined_diff_overflow_recovers_via_per_file_fallback(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(collector, "MAX_DIFF_CHARS", 2_500)
        repo = _init_repo(tmp_path)
        for name in ("a.py", "b.py", "c.py"):
            (repo / name).write_text("BASE = 0\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "init 3 files")
        base_sha = _git(repo, "rev-parse", "HEAD")

        # Each file diff ~1,200 chars (< 2,500), combined ~3,600 chars (> 2,500)
        for name in ("a.py", "b.py", "c.py"):
            body = "\n".join(f"V_{i} = '{'x' * 50}'" for i in range(20))
            (repo / name).write_text(f"BASE = 0\n{body}\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "feat: expand 3 files")

        reg = _make_registry(tmp_path, repo)
        bundle = collect_release_evidence(
            ReleaseNotesRequest(repo_path=str(repo), base_ref=base_sha, head_ref="HEAD"),
            registry=reg,
        )
        assert bundle.truncated is False
        assert {f.path for f in bundle.changed_files} == {"a.py", "b.py", "c.py"}
        assert all(f.truncated is False and len(f.hunks) == 1 and f.lines_added == 20 for f in bundle.changed_files)
        assert any("fetching per-file diffs individually" in w for w in bundle.warnings)

    def test_single_file_diff_overflow_blob_overflow_fallback_patch_and_mixed_commit_fail_closed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # 1. Single file > MAX_DIFF_CHARS
        repo1 = _init_repo(tmp_path, name="repo_diff_overflow")
        (repo1 / "big.txt").write_text("seed\n", encoding="utf-8")
        _git(repo1, "add", "big.txt")
        _git(repo1, "commit", "-m", "init")
        base1 = _git(repo1, "rev-parse", "HEAD")
        (repo1 / "big.txt").write_text("\n".join("z" * 60 for _ in range(45)) + "\n", encoding="utf-8")
        _git(repo1, "add", "big.txt")
        _git(repo1, "commit", "-m", "docs: huge text")
        reg1 = _make_registry(tmp_path, repo1, run_id="diff-overflow")

        monkeypatch.setattr(collector, "MAX_DIFF_CHARS", 1_200)
        req1 = ReleaseNotesRequest(repo_path=str(repo1), base_ref=base1, head_ref="HEAD")
        with pytest.raises(ReleaseNotesError) as exc_diff:
            collect_release_evidence(req1, registry=reg1)
        assert exc_diff.value.code == "evidence_limit_exceeded"
        b1 = collect_release_evidence(req1, registry=reg1, allow_incomplete=True)
        assert b1.truncated is True
        assert b1.changed_files[0].truncated is True

        # Restore MAX_DIFF_CHARS for remaining checks
        monkeypatch.setattr(collector, "MAX_DIFF_CHARS", 200_000)

        # 2. Python file > MAX_BLOB_BYTES + multi-file commit (1 ok, 1 oversized)
        repo2 = _init_repo(tmp_path, name="repo_blob_overflow")
        (repo2 / "ok.py").write_text("def ok() -> int:\n    return 1\n", encoding="utf-8")
        (repo2 / "huge.py").write_text("DATA = '" + ("a" * 2_000) + "'\n", encoding="utf-8")
        _git(repo2, "add", "ok.py", "huge.py")
        _git(repo2, "commit", "-m", "init")
        base2 = _git(repo2, "rev-parse", "HEAD")

        (repo2 / "ok.py").write_text("def ok() -> int:\n    return 2\n", encoding="utf-8")
        (repo2 / "huge.py").write_text("DATA = '" + ("b" * 2_000) + "'\n", encoding="utf-8")
        _git(repo2, "add", "ok.py", "huge.py")
        _git(repo2, "commit", "-m", "feat: update ok and huge")
        reg2 = _make_registry(tmp_path, repo2, run_id="blob-overflow")

        monkeypatch.setattr(collector, "MAX_BLOB_BYTES", 1_200)
        req2 = ReleaseNotesRequest(repo_path=str(repo2), base_ref=base2, head_ref="HEAD")
        with pytest.raises(ReleaseNotesError) as exc_blob:
            collect_release_evidence(req2, registry=reg2)
        assert exc_blob.value.code == "evidence_limit_exceeded"
        assert exc_blob.value.bundle is not None
        assert exc_blob.value.bundle.truncated is True

        b2 = collect_release_evidence(req2, registry=reg2, allow_incomplete=True)
        assert b2.truncated is True
        ok_rec = next(f for f in b2.changed_files if f.path == "ok.py")
        huge_rec = next(f for f in b2.changed_files if f.path == "huge.py")
        assert ok_rec.truncated is False
        assert huge_rec.truncated is True

        monkeypatch.setattr(collector, "MAX_BLOB_BYTES", 200_000)

        # 3. Malformed fallback patch marks truncated=True and fails closed by default
        repo3 = _init_repo(tmp_path, name="repo_fallback")
        (repo3 / "f.py").write_text("def f() -> int:\n    return 1\n", encoding="utf-8")
        _git(repo3, "add", "f.py")
        _git(repo3, "commit", "-m", "init")
        base3 = _git(repo3, "rev-parse", "HEAD")
        (repo3 / "f.py").write_text("def f() -> int:\n    return 2\n", encoding="utf-8")
        _git(repo3, "add", "f.py")
        _git(repo3, "commit", "-m", "fix: f")
        reg3 = _make_registry(tmp_path, repo3, run_id="fallback-patch")

        def _broken_patchset(_text: str):
            raise ValueError("malformed unified diff")

        monkeypatch.setattr(collector, "PatchSet", _broken_patchset)
        req3 = ReleaseNotesRequest(repo_path=str(repo3), base_ref=base3, head_ref="HEAD")
        with pytest.raises(ReleaseNotesError) as exc_fb:
            collect_release_evidence(req3, registry=reg3)
        assert exc_fb.value.code == "evidence_limit_exceeded"
        b3 = collect_release_evidence(req3, registry=reg3, allow_incomplete=True)
        assert b3.truncated is True
        assert b3.changed_files[0].truncated is True
        assert any("Fallback parser was used" in n for n in b3.truncation_notes)
