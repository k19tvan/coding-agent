"""Real-Git unit and adversarial security tests for UC-09 evidence collection (`collector.py`).

Uses genuine temporary Git repositories created in `tmp_path` via `subprocess.run(["git", ...])`.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

from pydantic import ValidationError
import pytest

from agent_system.core.contracts import (
    GitReadInput,
    GitResolveRefsInput,
    GitShowFileInput,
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
        self, tmp_path: Path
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

        # Also exercise default `registry=None` path and clean up its temp audit file
        req_id = "unit-collector-sec-redaction"
        default_audit_file = (
            Path(tempfile.gettempdir()).resolve()
            / "se373-uc09-audit"
            / f"audit-{req_id}.jsonl"
        )
        try:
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
        finally:
            default_audit_file.unlink(missing_ok=True)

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
