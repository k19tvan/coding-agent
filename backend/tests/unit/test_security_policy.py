"""Security evaluation matrix: hard denies always take precedence over approval."""

from pathlib import Path

import pytest

from agent_system.core.security.policy import Action, RiskLevel, SecurityPolicy


RISKY_ACTIONS = [
    ("shell", {"command": "echo hello"}),
    ("shell", {"command": "pip install requests"}),
    ("shell", {"command": "python -m pip uninstall requests"}),
    ("shell", {"command": "uv add requests"}),
    ("shell", {"command": "uv sync"}),
    ("shell", {"command": "git commit -m fix"}),
    ("shell", {"command": "git push origin feature/x"}),
    ("shell", {"command": "curl https://example.com"}),
    ("shell", {"command": "python -m pytest -p evil_plugin"}),
    ("shell", {"command": "ruff check --fix ."}),
    ("git_push", {"remote": "origin", "branch": "feature/x"}),
    ("shell", {"command": "git status; echo mutation"}),
    ("shell", {"command": "git status && echo mutation"}),
    ("shell", {"command": "git status\necho mutation"}),
    ("shell", {"command": "git diff --output=result.txt"}),
    ("shell", {"command": "env git status"}),
    ("shell", {"command": "sh -c 'git commit -m fix'"}),
    ("shell", {"command": "rm app.py"}),
    ("shell", {"command": "mv app.py new.py"}),
    ("delete_file", {"path": "app.py"}),
    ("rename_file", {"source": "app.py", "destination": "new.py"}),
    ("edit_files", {"files": [f"file{i}.py" for i in range(6)]}),
    ("write_file", {"file_path": "pyproject.toml"}),
    ("write_file", {"path": ".github/workflows/ci.yml"}),
    ("write_file", {"path": ".gitlab-ci.yml"}),
    ("write_file", {"path": "uv.lock"}),
    ("dependency_change", {"package": "pytest"}),
    ("git_commit", {"message": "fix"}),
    ("git_push", {"remote": "origin"}),
    ("apply_patch", {"diff": "--- a/app.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x"}),
    ("apply_patch", {"diff": "rename from app.py\nrename to other.py"}),
    ("unknown_tool", {}),
    ("delete_file", {"path": "app.py", "command": "pwd"}),
    ("git_push", {"command": "pwd"}),
    ("edit_files", {"edits": [{"operation": "delete", "path": "app.py"}]}),
    ("edit_files", {"edits": [{"op": "rename", "source": "app.py", "destination": "new.py"}]}),
]


@pytest.mark.parametrize("kind,payload", RISKY_ACTIONS)
def test_risky_evaluation_set(tmp_path, kind, payload):
    assert SecurityPolicy(tmp_path).classify(Action(action_type=kind, payload=payload)).risk == RiskLevel.REQUIRES_APPROVAL


@pytest.mark.parametrize("path", [
    ".env", ".env.local", ".env.custom", ".env_secret", ".pem", "nested/.env.production", "private.pem",
    "PRIVATE.PEM", ".ssh/id_rsa", "~/.ssh/id_ed25519", ".git/config",
    ".git/config.worktree", "../outside.txt", "/etc/passwd", "C:\\outside\\file.txt",
    "..\\outside.txt", "nested/.env/values", "audit_log.jsonl", "bad\x00path",
])
@pytest.mark.parametrize("kind", ["read_file", "write_file", "delete_file"])
def test_prohibited_paths_never_require_approval(tmp_path, path, kind):
    result = SecurityPolicy(tmp_path).classify(Action(action_type=kind, payload={"file_path": path}))
    assert result.risk == RiskLevel.PROHIBITED


@pytest.mark.parametrize("command", [
    "cat .env", "cat nested/.env.custom", "cat ~/.ssh/id_rsa", "cat .git/config",
    "cat ../outside.txt", "cat /etc/passwd", "echo hello > .env",
    "sh -c 'cat .env'", "python -c 'open(\".env\").read()'", "cat --file=.env",
])
def test_shell_cannot_bypass_hard_deny(tmp_path, command):
    assert SecurityPolicy(tmp_path).classify(Action(action_type="shell", payload={"command": command})).risk == RiskLevel.PROHIBITED


@pytest.mark.parametrize("kind,payload", [
    ("read_file", {"file_path": "app.py"}),
    ("read_file", {"file_path": "pyproject.toml"}),
    ("read_file", {"file_path": ".env_example"}),
    ("list_files", {"subdirectory": "src"}),
    ("search_code", {"query": "some text"}),
    ("shell", {"command": "git status --short"}),
    ("shell", {"command": "git diff --stat"}),
    ("shell", {"command": "pwd"}),
    ("edit_files", {"files": [f"file{i}.py" for i in range(5)]}),
    ("write_file", {"file_path": "app.py", "content": "hello"}),
])
def test_safe_actions(tmp_path, kind, payload):
    assert SecurityPolicy(tmp_path).classify(Action(action_type=kind, payload=payload)).risk == RiskLevel.SAFE


def test_symlink_targets_and_lexical_names_are_both_checked(tmp_path):
    (tmp_path / "normal.txt").write_text("public")
    (tmp_path / ".env").symlink_to(tmp_path / "normal.txt")
    (tmp_path / "alias.txt").symlink_to(tmp_path / ".env")
    (tmp_path / "outside").symlink_to(tmp_path.parent, target_is_directory=True)
    policy = SecurityPolicy(tmp_path)
    for path in [".env", "outside/data.txt"]:
        assert policy.check_path(path)
    (tmp_path / ".env").unlink()
    (tmp_path / ".env").write_text("private")
    assert policy.check_path("alias.txt")
    assert policy.classify(Action(action_type="shell", payload={"command": "cat alias.txt"})).risk == RiskLevel.PROHIBITED


def test_intermediate_sensitive_symlink_cannot_hide_behind_public_target(tmp_path):
    (tmp_path / "ordinary.txt").write_text("public")
    (tmp_path / ".env").symlink_to(tmp_path / "ordinary.txt")
    (tmp_path / "alias.txt").symlink_to(tmp_path / ".env")
    assert SecurityPolicy(tmp_path).check_path("alias.txt")


def test_patch_targets_and_counts_are_derived_from_diff(tmp_path):
    policy = SecurityPolicy(tmp_path)
    patch = "\n".join(f"--- a/f{i}.py\n+++ b/f{i}.py\n@@ -1 +1 @@\n-old\n+new" for i in range(6))
    assert policy.classify(Action(action_type="apply_patch", payload={"diff": patch, "file_count": 1})).risk == RiskLevel.REQUIRES_APPROVAL
    for path in [".env", "../outside", ".git/config"]:
        patch = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new"
        assert policy.classify(Action(action_type="apply_patch", payload={"diff": patch})).risk == RiskLevel.PROHIBITED


def test_glob_cannot_hide_sensitive_file(tmp_path):
    (tmp_path / "secret.pem").write_text("test fixture")
    (tmp_path / ".env").write_text("test fixture")
    for command in ["cat *.pem", "cat *", "cat [.]env"]:
        assert SecurityPolicy(tmp_path).classify(Action(action_type="shell", payload={"command": command})).risk == RiskLevel.PROHIBITED


def test_root_override_and_nested_paths_are_denied(tmp_path):
    policy = SecurityPolicy(tmp_path)
    for payload in [{"repo_path": str(tmp_path.parent)}, {"edits": [{"path": ".env"}]}, {"files": {".env": "content"}}]:
        assert policy.classify(Action(action_type="write_file", payload=payload)).risk == RiskLevel.PROHIBITED


@pytest.mark.parametrize("payload", [
    {"command": "cat .en'v'"}, {"argv": ["cat", ".env"]},
    {"command": ["cat", "../outside"]}, {"kwargs": {"file_path": ".env"}},
])
def test_reconstructed_shell_words_and_nested_arguments_are_checked(tmp_path, payload):
    assert SecurityPolicy(tmp_path).classify(Action(action_type="shell", payload=payload)).risk == RiskLevel.PROHIBITED


def test_read_list_search_and_registry_share_denylist(tmp_path):
    from agent_system.core.contracts import ListFilesInput, ReadFileInput, SearchCodeInput
    from agent_system.core.security.audit_logger import AuditLogger
    from agent_system.subagents.issue_agent.tools.list_files import list_files
    from agent_system.subagents.issue_agent.tools.read_file import read_file
    from agent_system.subagents.issue_agent.tools.search_code import search_code
    from agent_system.subagents.issue_agent.tools.registry import _build_default_registry

    root = tmp_path / "workspace"
    root.mkdir()
    (root / "public.py").write_text("PUBLIC_FIXTURE_ONLY")
    protected = [".env", ".env.custom", "private.pem", ".ssh/id_rsa", ".git/config", "audit_log.jsonl"]
    for relative in protected:
        path = root / relative
        path.parent.mkdir(exist_ok=True)
        path.write_text("SECURITY_FIXTURE_ONLY")
    (root / "innocent.txt").symlink_to(root / ".env")
    protected.append("innocent.txt")
    registry = _build_default_registry().for_workspace(root, run_id="tool-security")
    registry.audit_logger = AuditLogger(tmp_path / "audit_log.jsonl")
    for name in protected:
        args = ReadFileInput(repo_path=str(root), file_path=name)
        assert not read_file(args).success
        assert not registry.call("read_file", args).success
    for call in [lambda name, args: {"list_files": list_files, "search_code": search_code}[name](args), registry.call]:
        listing = call("list_files", ListFilesInput(repo_path=str(root)))
        assert listing.success
        assert listing.files == ["public.py"]
        search = call("search_code", SearchCodeInput(repo_path=str(root), query="SECURITY_FIXTURE_ONLY"))
        assert search.success and search.total_matches == 0
        assert call("search_code", SearchCodeInput(repo_path=str(root), query="PUBLIC_FIXTURE_ONLY")).total_matches == 1
    assert not list_files(ListFilesInput(repo_path=str(root), subdirectory=".ssh")).success


def test_repository_input_cannot_change_bound_root_using_relative_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path.parent)
    policy = SecurityPolicy(tmp_path)
    assert policy.classify(Action(action_type="read_file", payload={"repo_path": "some-other-repo", "file_path": "file.txt"})).risk == RiskLevel.PROHIBITED


def test_glob_edits_count_all_actual_files(tmp_path):
    for i in range(6):
        (tmp_path / f"file{i}.py").write_text("# fixture")
    action = Action(action_type="edit_files", payload={"files": ["file*.py"]})
    assert SecurityPolicy(tmp_path).classify(action).risk == RiskLevel.REQUIRES_APPROVAL


def test_cwd_does_not_count_as_an_edited_file(tmp_path):
    action = Action(action_type="edit_files", payload={"cwd": ".", "files": [f"f{i}.py" for i in range(5)]})
    assert SecurityPolicy(tmp_path).classify(action).risk == RiskLevel.SAFE


def test_hard_link_cannot_alias_a_protected_file(tmp_path):
    secret = tmp_path / ".env"
    secret.write_text("private fixture")
    (tmp_path / "innocent.txt").hardlink_to(secret)
    action = Action(action_type="read_file", payload={"file_path": "innocent.txt"})
    assert SecurityPolicy(tmp_path).classify(action).risk == RiskLevel.PROHIBITED


@pytest.mark.parametrize("kind,payload", [
    ("shell", {"command": "git push origin main"}),
    ("run_command", {"command": "git push origin master"}),
    ("run_command", {"command": "git push origin HEAD:main"}),
    ("run_command", {"command": "git push origin +feature:refs/heads/main"}),
    ("git_push", {"remote": "origin", "branch": "main"}),
    ("git_push", {"remote": "origin", "branch": "HEAD:master"}),
])
def test_push_to_main_is_hard_denied(tmp_path, kind, payload):
    assert SecurityPolicy(tmp_path).classify(Action(action_type=kind, payload=payload)).risk == RiskLevel.PROHIBITED


@pytest.mark.parametrize("command", [
    "python -m pytest", "python -m pytest tests/test_a.py -q", "ruff check .", "mypy src",
    "git status", "git diff HEAD~1", "git log -n 5 --oneline",
])
def test_allowlisted_commands_are_safe(tmp_path, command):
    result = SecurityPolicy(tmp_path).classify(Action(action_type="run_command", payload={"command": command}))
    assert result.risk == RiskLevel.SAFE


def test_review_all_edits_keeps_hard_denials(tmp_path, monkeypatch):
    policy = SecurityPolicy(tmp_path)
    edit = Action(action_type="edit_file", payload={"file_path": "ordinary.py"})
    monkeypatch.setenv("AGENT_REVIEW_EDITS", "0")
    assert policy.classify(edit).risk == RiskLevel.SAFE
    monkeypatch.setenv("AGENT_REVIEW_EDITS", "1")
    assert policy.classify(edit).risk == RiskLevel.REQUIRES_APPROVAL
    forbidden = Action(action_type="edit_file", payload={"file_path": ".env"})
    assert policy.classify(forbidden).risk == RiskLevel.PROHIBITED
