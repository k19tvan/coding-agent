"""E2E tests for UC-10 Safe Refactor entry points (CLI, adapter, and HTTP server)."""

from __future__ import annotations

import http.client
import json
import subprocess
import threading
from pathlib import Path

import pytest

from agent_system.interfaces.adapter import (
    InvalidInputError,
    NotFoundError,
    call_safe_refactor,
    call_safe_refactor_resume,
)
from agent_system.interfaces.cli import run_cli
from agent_system.interfaces.server import create_server
from agent_system.subagents.safe_refactor_agent.__main__ import run_safe_refactor_cli


def _git_init_commit(repo: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    env = {
        "PATH": __import__("os").environ.get("PATH", ""),
        "SystemRoot": __import__("os").environ.get("SystemRoot", "C:\\Windows"),
        "GIT_AUTHOR_NAME": "nhanbui246",
        "GIT_AUTHOR_EMAIL": "24521226@gm.uit.edu.vn",
        "GIT_COMMITTER_NAME": "nhanbui246",
        "GIT_COMMITTER_EMAIL": "24521226@gm.uit.edu.vn",
    }
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "nhanbui246"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "24521226@gm.uit.edu.vn"], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, env=env, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, env=env, check=True, capture_output=True)


def _sample_extract_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "extract_repo"
    repo.mkdir()
    _git_init_commit(
        repo,
        {
            "billing.py": (
                "def process_orders(orders, tax_rate=0.1):\n"
                "    if not isinstance(orders, list):\n"
                "        raise TypeError('orders must be a list')\n"
                "    validated = []\n"
                "    for item in orders:\n"
                "        qty = item.get('qty', 0)\n"
                "        price = item.get('price', 0)\n"
                "        if qty < 0:\n"
                "            raise ValueError('negative qty')\n"
                "        if price < 0:\n"
                "            raise ValueError('negative price')\n"
                "        validated.append((qty, price))\n"
                "    subtotal = 0.0\n"
                "    for qty, price in validated:\n"
                "        line = qty * price\n"
                "        if qty >= 10:\n"
                "            line = line * 0.9\n"
                "        subtotal += line\n"
                "    tax = round(subtotal * tax_rate, 2)\n"
                "    total = round(subtotal + tax, 2)\n"
                "    return {'subtotal': round(subtotal, 2), 'tax': tax, 'total': total}\n"
            ),
            "tests/test_billing.py": (
                "import pytest\n"
                "from billing import process_orders\n\n"
                "def test_process_orders_basic():\n"
                "    res = process_orders([{'qty': 2, 'price': 10.0}])\n"
                "    assert res == {'subtotal': 20.0, 'tax': 2.0, 'total': 22.0}\n\n"
                "def test_process_orders_negative_raises():\n"
                "    with pytest.raises(ValueError):\n"
                "        process_orders([{'qty': -1, 'price': 5.0}])\n"
            ),
        },
    )
    return repo


def _sample_api_change_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "api_repo"
    repo.mkdir()
    _git_init_commit(
        repo,
        {
            "pricing.py": (
                "def calculate_discount(subtotal: float, rate: float) -> float:\n"
                "    if subtotal < 0:\n"
                "        raise ValueError('negative subtotal')\n"
                "    return round(subtotal * rate, 2)\n\n"
                "def quote(subtotal: float) -> float:\n"
                "    return round(subtotal - calculate_discount(subtotal, 0.1), 2)\n"
            ),
            "tests/test_pricing.py": (
                "from pricing import quote\n\n"
                "def test_quote():\n"
                "    assert quote(100.0) == 90.0\n"
            ),
        },
    )
    return repo


def test_cli_safe_refactor_module_and_main_cli_extract(tmp_path: Path, capsys):
    repo = _sample_extract_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"

    code = run_safe_refactor_cli(
        [
            "--repo-path",
            str(repo),
            "--goal",
            "Extract helper function from process_orders",
            "--scope",
            "billing.py",
            "--audit-log",
            str(audit_path),
            "--json",
        ]
    )
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "completed"
    assert out["api_invariants"]["invariant_status"] == "preserved"

    code2 = run_cli(
        [
            "--safe-refactor",
            "--repo",
            str(repo),
            "--goal",
            "Extract helper function from process_orders",
            "--scope",
            "billing.py",
            "--audit-log",
            str(audit_path),
            "--json",
        ]
    )
    assert code2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["status"] == "completed"


def test_cli_safe_refactor_api_change_pause_and_resume(tmp_path: Path, capsys):
    repo = _sample_api_change_repo(tmp_path)
    audit_path = tmp_path / "audit.jsonl"
    db_path = tmp_path / "checkpoints.db"
    thread_id = "cli-uc10-api-thread"

    code = run_cli(
        [
            "--safe-refactor",
            "--repo",
            str(repo),
            "--goal",
            "Change public API signature of calculate_discount to add parameter mode",
            "--scope",
            "pricing.py",
            "--allow-api-change",
            "--thread-id",
            thread_id,
            "--audit-log",
            str(audit_path),
            "--checkpoint-db",
            str(db_path),
            "--json",
        ]
    )
    assert code == 2  # awaiting_approval
    paused = json.loads(capsys.readouterr().out)
    assert paused["status"] == "awaiting_approval"
    req_id = paused["pending_approval"]["request_id"]

    code_resumed = run_cli(
        [
            "--refactor-resume",
            thread_id,
            "--decision",
            "approve",
            "--approver",
            "cli_reviewer",
            "--request-id",
            req_id,
            "--json",
        ]
    )
    assert code_resumed == 0
    completed = json.loads(capsys.readouterr().out)
    assert completed["status"] == "completed"
    assert completed["approvals"][0]["approver"] == "cli_reviewer"


def test_adapter_safe_refactor_validation_and_not_found(tmp_path: Path):
    with pytest.raises(InvalidInputError):
        call_safe_refactor({"repo_path": str(tmp_path / "missing"), "goal": "x"})

    with pytest.raises(NotFoundError):
        call_safe_refactor_resume(
            {"thread_id": "nonexistent-thread", "decision": "approve", "approver": "lead"}
        )


def test_http_server_safe_refactor_and_resume_roundtrip(tmp_path: Path):
    repo = _sample_api_change_repo(tmp_path)
    audit_path = tmp_path / "server_audit.jsonl"
    server = create_server("127.0.0.1", 0)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        body = json.dumps(
            {
                "repo_path": str(repo),
                "goal": "Change public API signature of calculate_discount to add parameter mode",
                "scope_paths": ["pricing.py"],
                "allow_api_change": True,
                "thread_id": "http-uc10-thread",
                "audit_log_path": str(audit_path),
            }
        )
        conn.request("POST", "/api/safe-refactor", body=body, headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        data = json.loads(resp.read().decode("utf-8"))
        assert resp.status == 200
        assert data["status"] == "awaiting_approval"
        req_id = data["pending_approval"]["request_id"]

        resume_body = json.dumps(
            {
                "thread_id": "http-uc10-thread",
                "request_id": req_id,
                "decision": "approve",
                "approver": "web_lead",
            }
        )
        conn.request(
            "POST",
            "/api/safe-refactor/resume",
            body=resume_body,
            headers={"Content-Type": "application/json"},
        )
        resp2 = conn.getresponse()
        data2 = json.loads(resp2.read().decode("utf-8"))
        assert resp2.status == 200
        assert data2["status"] == "completed"
        assert data2["approvals"][0]["approver"] == "web_lead"

        # Replay/duplicate resume on finalized thread must fail with 404 NotFound (not execute twice)
        conn.request(
            "POST",
            "/api/safe-refactor/resume",
            body=resume_body,
            headers={"Content-Type": "application/json"},
        )
        resp3 = conn.getresponse()
        _ = resp3.read()
        assert resp3.status == 404
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
