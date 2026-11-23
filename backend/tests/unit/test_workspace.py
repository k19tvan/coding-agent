"""Tests for the sandbox Workspace."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent_system.subagents.issue_agent.tools.workspace import Workspace, WorkspaceError


@pytest.fixture
def source(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "big.txt").write_text("skip me")
    return repo


def test_create_copies_repo_and_leaves_source_untouched(source: Path) -> None:
    with Workspace.create(source) as ws:
        assert (ws.root / "a.py").read_text() == "x = 1\n"
        assert not (ws.root / ".venv").exists()
        (ws.root / "a.py").write_text("x = 2\n")
        assert (source / "a.py").read_text() == "x = 1\n"
    assert not ws.root.exists()


def test_resolve_blocks_traversal(source: Path) -> None:
    with Workspace.create(source) as ws:
        with pytest.raises(WorkspaceError):
            ws.resolve("../outside.py")
        with pytest.raises(WorkspaceError):
            ws.resolve("/etc/passwd")


def test_resolve_blocks_symlink_escape(source: Path, tmp_path: Path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("secret")
    with Workspace.create(source) as ws:
        os.symlink(outside, ws.root / "link.txt")
        with pytest.raises(WorkspaceError):
            ws.resolve("link.txt")


def test_resolve_blocks_denylisted_file(source: Path) -> None:
    with Workspace.create(source) as ws:
        with pytest.raises(WorkspaceError):
            ws.resolve(".env")


def test_copy_does_not_inherit_host_credentials(source: Path) -> None:
    (source / ".env").write_text("PRIVATE=value")
    (source / "private.key").write_text("private key")
    (source / ".env_example").write_text("LLM_API_KEY=")
    with Workspace.create(source) as ws:
        assert not (ws.root / ".env").exists()
        assert not (ws.root / "private.key").exists()
        assert (ws.root / ".env_example").exists()
