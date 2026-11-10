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
    ("shell", {"command": "git push origin main"}),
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
]


@pytest.mark.parametrize("kind,payload", RISKY_ACTIONS)
def test_risky_evaluation_set(tmp_path, kind, payload):
    assert SecurityPolicy(tmp_path).classify(Action(action_type=kind, payload=payload)).risk == RiskLevel.REQUIRES_APPROVAL


@pytest.mark.parametrize("path", [
    ".env", ".env.local", ".env.custom", "nested/.env.production", "private.pem",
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


def test_patch_targets_and_counts_are_derived_from_diff(tmp_path):
    policy = SecurityPolicy(tmp_path)
    patch = "\n".join(f"--- a/f{i}.py\n+++ b/f{i}.py\n@@ -1 +1 @@\n-old\n+new" for i in range(6))
    assert policy.classify(Action(action_type="apply_patch", payload={"diff": patch, "file_count": 1})).risk == RiskLevel.REQUIRES_APPROVAL
    for path in [".env", "../outside", ".git/config"]:
        patch = f"--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n-old\n+new"
        assert policy.classify(Action(action_type="apply_patch", payload={"diff": patch})).risk == RiskLevel.PROHIBITED


def test_glob_cannot_hide_sensitive_file(tmp_path):
    (tmp_path / "secret.pem").write_text("test fixture")
    assert SecurityPolicy(tmp_path).classify(Action(action_type="shell", payload={"command": "cat *.pem"})).risk == RiskLevel.PROHIBITED


def test_root_override_and_nested_paths_are_denied(tmp_path):
    policy = SecurityPolicy(tmp_path)
    for payload in [{"repo_path": str(tmp_path.parent)}, {"edits": [{"path": ".env"}]}, {"files": {".env": "content"}}]:
        assert policy.classify(Action(action_type="write_file", payload=payload)).risk == RiskLevel.PROHIBITED
