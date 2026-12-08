"""Hidden behavioral and AST verification oracles for UC-10 Safe Refactor evaluations.

Security & evaluation integrity:
- Oracle tests live strictly OUTSIDE the agent workspace and are NEVER visible to the agent,
  skill loader, or LLM prompts.
- Oracles execute in a fresh subprocess (`sys.executable -m pytest -p no:cacheprovider`) with
  `PYTHONPATH` pointing at `owned_workspace` AFTER the refactor completes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class OracleRunResult:
    """Result of executing a hidden UC-10 behavioral + AST oracle suite."""

    case_id: str
    passed: bool
    returncode: int
    stdout: str
    stderr: str
    error: str | None = None


_ORACLE_SCRIPTS: dict[str, str] = {
    "uc10-01": '''import ast
import os
from pathlib import Path
import pytest

from billing import process_invoice_batch

WS = Path(os.environ["UC10_OWNED_WORKSPACE"])


def test_oracle_invoice_edge_cases_and_atomic_audit_sink():
    events = []
    res = process_invoice_batch(
        [
            {"id": " A-1 ", "amount": 25.5, "qty": 2},
            {"id": "A-2", "amount": 49.0, "qty": 1},
        ],
        tax_rate=0.08,
        discount_code="VIP20",
        audit_sink=lambda payload: events.append(payload),
    )
    # subtotal = 51.0 + 49.0 = 100.0; discount = 20.0; taxable = 80.0; tax = 6.4; total = 86.4
    assert res == {
        "count": 2,
        "invoice_ids": ["A-1", "A-2"],
        "subtotal": 100.0,
        "discount": 20.0,
        "tax": 6.4,
        "total": 86.4,
    }
    assert len(events) == 1
    assert events[0] == res
    # Mutating audit event must not mutate returned summary
    events[0]["total"] = -999.0
    assert res["total"] == 86.4


def test_oracle_invoice_exceptions_prevent_audit_sink_side_effect():
    events = []
    bad_batches = [
        ([], 0.1, None, ValueError),
        ([{"id": "1", "amount": 10.0}], -0.01, None, ValueError),
        ([{"id": "1", "amount": 10.0}], 1.01, None, ValueError),
        (["not-a-dict"], 0.1, None, TypeError),
        ([{"id": "  ", "amount": 10.0}], 0.1, None, ValueError),
        ([{"id": "1", "amount": True}], 0.1, None, ValueError),
        ([{"id": "1", "amount": -1.0}], 0.1, None, ValueError),
        ([{"id": "1", "amount": 10.0, "qty": True}], 0.1, None, ValueError),
        ([{"id": "1", "amount": 10.0, "qty": 0}], 0.1, None, ValueError),
        ([{"id": "1", "amount": 10.0}], 0.1, "UNKNOWN", ValueError),
    ]
    for invoices, tax_rate, code, exc_type in bad_batches:
        with pytest.raises(exc_type):
            process_invoice_batch(
                invoices,
                tax_rate=tax_rate,
                discount_code=code,
                audit_sink=events.append,
            )
    assert events == []


def test_oracle_ast_private_helper_extracted_and_called():
    src = (WS / "billing" / "invoice.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    private_helpers = [name for name in funcs if name.startswith("_")]
    assert private_helpers, "Expected at least one private _helper function extracted"
    main_fn = funcs["process_invoice_batch"]
    called_names = {
        node.func.id
        for node in ast.walk(main_fn)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert set(private_helpers) & called_names, "process_invoice_batch must call extracted helper"
''',
    "uc10-02": '''import ast
import os
from pathlib import Path
import pytest

from ledger import settle_invoice
from ledger.service import FEE_NOTICE, preview_custom_fee

WS = Path(os.environ["UC10_OWNED_WORKSPACE"])


def test_oracle_ledger_behavior_and_exceptions():
    assert settle_invoice(0, tier="standard")["fee_cents"] == 0
    assert settle_invoice(1, tier="standard")["fee_cents"] == 1
    res = settle_invoice(10000, tier="priority")
    assert res["fee_cents"] == 150
    assert res["verified_fee_cents"] == 150
    assert res["notice"] == "Fee schedule applied via _compute_fee"
    assert FEE_NOTICE == "Fee schedule applied via _compute_fee"
    assert preview_custom_fee(0) == 25
    with pytest.raises(ValueError):
        settle_invoice(-1)
    with pytest.raises(ValueError):
        preview_custom_fee(-5)


def test_oracle_rename_and_non_symbol_preservation():
    fees_src = (WS / "ledger" / "fees.py").read_text(encoding="utf-8")
    reexp_src = (WS / "ledger" / "_reexports.py").read_text(encoding="utf-8")
    service_src = (WS / "ledger" / "service.py").read_text(encoding="utf-8")

    fees_tree = ast.parse(fees_src)
    fee_funcs = {n.name for n in fees_tree.body if isinstance(n, ast.FunctionDef)}
    assert "_calculate_settlement_fee" in fee_funcs
    assert "_compute_fee" not in fee_funcs
    # Docstring preserved
    assert "_compute_fee" in fees_src

    reexp_tree = ast.parse(reexp_src)
    reexp_names = [
        alias.name
        for node in reexp_tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    ]
    assert "_calculate_settlement_fee" in reexp_names
    assert "_compute_fee" not in reexp_names
    assert '"_calculate_settlement_fee"' in reexp_src

    service_tree = ast.parse(service_src)
    imported = [
        (node.module, alias.name, alias.asname)
        for node in service_tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    ]
    assert ("fees", "_calculate_settlement_fee", None) in imported
    assert ("_reexports", "_calculate_settlement_fee", "_aliased_fee") in imported
    # Comment, user-facing string literal, and shadowed local parameter must stay intact
    assert "# Note: _compute_fee handles rounding up to whole cents" in service_src
    assert \'FEE_NOTICE = "Fee schedule applied via _compute_fee"\' in service_src
    preview_fn = next(
        n for n in service_tree.body if isinstance(n, ast.FunctionDef) and n.name == "preview_custom_fee"
    )
    assert [a.arg for a in preview_fn.args.args] == ["_compute_fee"]
''',
    "uc10-03": '''import ast
import json
import os
from pathlib import Path
import pytest

from metrics import parse_csv_records, parse_jsonl_records

WS = Path(os.environ["UC10_OWNED_WORKSPACE"])


def test_oracle_parsers_edge_cases_and_exceptions():
    csv_payload = """
    # header comment
    name = alice , role = admin

    name=bob,role=user
    """
    assert parse_csv_records(csv_payload) == [
        {"name": "alice", "role": "admin"},
        {"name": "bob", "role": "user"},
    ]
    jsonl_payload = """
    # comment line
    {"id": 1, "ok": true}

    {"id": 2, "ok": false}
    """
    assert parse_jsonl_records(jsonl_payload) == [
        {"id": 1, "ok": True},
        {"id": 2, "ok": False},
    ]

    assert parse_csv_records("# only comments\\n\\n", strict=False) == []
    assert parse_jsonl_records("# only comments\\n\\n", strict=False) == []

    with pytest.raises(ValueError):
        parse_csv_records("   \\n# empty", strict=True)
    with pytest.raises(ValueError):
        parse_jsonl_records("   \\n# empty", strict=True)
    with pytest.raises(TypeError):
        parse_csv_records(123)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        parse_jsonl_records(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        parse_csv_records("missing_equals")
    with pytest.raises(ValueError):
        parse_jsonl_records("[1, 2, 3]")
    with pytest.raises(json.JSONDecodeError):
        parse_jsonl_records("{bad json")


def test_oracle_ast_deduplicated_into_shared_helper():
    src = (WS / "metrics" / "parsers.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    private_helpers = [name for name in funcs if name.startswith("_")]
    assert private_helpers, "Expected shared _helper function in metrics/parsers.py"

    csv_calls = {
        node.func.id
        for node in ast.walk(funcs["parse_csv_records"])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    jsonl_calls = {
        node.func.id
        for node in ast.walk(funcs["parse_jsonl_records"])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    shared_called = set(private_helpers) & csv_calls & jsonl_calls
    assert shared_called, "Both parse_csv_records and parse_jsonl_records must call shared private helper"

    # Statement count in both callers must be reduced compared to unrefactored duplicate (19 + 17 = 36 stmts)
    csv_stmts = sum(1 for n in ast.walk(funcs["parse_csv_records"]) if isinstance(n, ast.stmt))
    jsonl_stmts = sum(1 for n in ast.walk(funcs["parse_jsonl_records"]) if isinstance(n, ast.stmt))
    assert csv_stmts + jsonl_stmts < 36
''',
    "uc10-04": '''import inspect
import pytest

from pricing import calculate_discount


def test_oracle_forced_api_signature_and_behavior():
    sig = inspect.signature(calculate_discount)
    assert "mode" in sig.parameters
    assert sig.parameters["mode"].default is None

    assert calculate_discount(100.0, 0.2) == 20.0
    assert calculate_discount(200.0, 0.15, mode=None) == 30.0
    assert calculate_discount(0.0, 0.5, mode="standard") == 0.0

    with pytest.raises(ValueError):
        calculate_discount(-0.01, 0.1)
    with pytest.raises(ValueError):
        calculate_discount(10.0, -0.1)
    with pytest.raises(ValueError):
        calculate_discount(10.0, 1.5)
''',
}


def has_oracle(case_id: str) -> bool:
    """Return True if a hidden behavioral/AST oracle exists for `case_id`."""
    return case_id in _ORACLE_SCRIPTS


def run_uc10_oracle(
    case_id: str,
    owned_workspace: Path,
    *,
    timeout_seconds: int = 60,
) -> OracleRunResult:
    """Run hidden oracle pytest in a fresh external subprocess against `owned_workspace`."""
    script = _ORACLE_SCRIPTS.get(case_id)
    if script is None:
        return OracleRunResult(
            case_id=case_id,
            passed=True,
            returncode=0,
            stdout="",
            stderr="",
            error=None,
        )

    ws_resolved = Path(owned_workspace).resolve()
    if not ws_resolved.is_dir():
        return OracleRunResult(
            case_id=case_id,
            passed=False,
            returncode=-1,
            stdout="",
            stderr="",
            error=f"Owned workspace directory missing: {ws_resolved}",
        )

    with tempfile.TemporaryDirectory(prefix=f"uc10-oracle-{case_id}-") as tmp_dir:
        oracle_dir = Path(tmp_dir)
        oracle_file = oracle_dir / f"test_oracle_{case_id.replace('-', '_')}.py"
        oracle_file.write_text(script, encoding="utf-8", newline="\n")

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{ws_resolved}{os.pathsep}{existing_pp}" if existing_pp else str(ws_resolved)
        )
        env["UC10_OWNED_WORKSPACE"] = str(ws_resolved)
        env["PYTHONDONTWRITEBYTECODE"] = "1"

        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-p",
                    "no:cacheprovider",
                    "-q",
                    str(oracle_file),
                ],
                cwd=str(oracle_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            return OracleRunResult(
                case_id=case_id,
                passed=False,
                returncode=-1,
                stdout=str(exc.stdout or ""),
                stderr=str(exc.stderr or ""),
                error=f"Oracle pytest timed out after {timeout_seconds}s",
            )

        passed = proc.returncode == 0
        error_msg = None if passed else f"Oracle pytest failed (rc={proc.returncode}): {(proc.stdout + proc.stderr).strip()[-800:]}"
        return OracleRunResult(
            case_id=case_id,
            passed=passed,
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            error=error_msg,
        )
