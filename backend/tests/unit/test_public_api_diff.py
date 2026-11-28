"""Comprehensive unit and adversarial tests for the pure-AST Python public API diff engine (T14 & T15)."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping

import pytest

from agent_system.analysis.contracts import PublicAPIDiff
from agent_system.analysis.public_api import (
    public_api_diff,
    public_api_snapshot,
    snapshot_python_source,
)


def _diff_blobs(
    before_blobs: Mapping[str, str | bytes | None],
    after_blobs: Mapping[str, str | bytes | None],
    *,
    file_renames: Mapping[str, str] | None = None,
    file_commits: Mapping[str, list[str]] | None = None,
) -> PublicAPIDiff:
    before_snap = public_api_snapshot(before_blobs)
    after_snap = public_api_snapshot(after_blobs)
    return public_api_diff(
        before_snap,
        after_snap,
        file_renames=file_renames,
        file_commits=file_commits,
    )


class TestSymbolAdditionsRemovalsAndPrivacy:
    """Public vs private symbol rules for functions, classes, methods, and constants."""

    def test_added_and_removed_module_functions_classes_methods_and_constants(self) -> None:
        before = {
            "pkg/service.py": (
                "DEFAULT_TIMEOUT = 30\n"
                "LEGACY_FLAG = True\n\n"
                "def keep_fn(x: int) -> int:\n"
                "    return x\n\n"
                "def drop_fn(x: int) -> int:\n"
                "    return x * 2\n\n"
                "class OldWorker:\n"
                "    def run(self) -> None:\n"
                "        return None\n\n"
                "class SharedService:\n"
                "    def stay(self) -> int:\n"
                "        return 1\n\n"
                "    def obsolete(self, count: int) -> int:\n"
                "        return count - 1\n"
            )
        }
        after = {
            "pkg/service.py": (
                "DEFAULT_TIMEOUT = 30\n"
                "NEW_LIMIT = 100\n\n"
                "def keep_fn(x: int) -> int:\n"
                "    return x\n\n"
                "def create_fn(name: str) -> str:\n"
                "    return name.strip()\n\n"
                "class NewWorker:\n"
                "    def execute(self) -> str:\n"
                "        return 'ok'\n\n"
                "class SharedService:\n"
                "    def stay(self) -> int:\n"
                "        return 1\n\n"
                "    def ping(self) -> bool:\n"
                "        return True\n"
            )
        }

        diff = _diff_blobs(before, after)

        assert diff.has_breaking_changes is True
        assert diff.has_unknown_changes is False

        breaking_by_symbol = {(c.symbol, c.symbol_kind): c for c in diff.breaking_changes}
        assert ("drop_fn", "function") in breaking_by_symbol
        assert breaking_by_symbol[("drop_fn", "function")].change_type == "removed_symbol"
        assert ("OldWorker", "class") in breaking_by_symbol
        assert ("SharedService.obsolete", "method") in breaking_by_symbol
        assert ("LEGACY_FLAG", "export") in breaking_by_symbol

        non_breaking_by_symbol = {(c.symbol, c.symbol_kind): c for c in diff.non_breaking_changes}
        assert ("create_fn", "function") in non_breaking_by_symbol
        assert non_breaking_by_symbol[("create_fn", "function")].change_type == "added_symbol"
        assert ("NewWorker", "class") in non_breaking_by_symbol
        assert ("SharedService.ping", "method") in non_breaking_by_symbol
        assert ("NEW_LIMIT", "export") in non_breaking_by_symbol

    def test_private_symbols_and_private_modules_ignored_unless_exported_in_all(self) -> None:
        before = {
            "pkg/api.py": (
                "def _private_helper(a: int) -> int:\n"
                "    return a\n\n"
                "class _InternalBox:\n"
                "    def do_work(self, x: int) -> int:\n"
                "        return x\n\n"
                "class PublicClient:\n"
                "    def _secret_step(self, token: str) -> None:\n"
                "        return None\n\n"
                "    def send(self, payload: bytes) -> int:\n"
                "        return len(payload)\n"
            ),
            "pkg/_internal.py": (
                "def internal_entry(a: int, b: int) -> int:\n"
                "    return a + b\n"
            ),
        }
        after = {
            "pkg/api.py": (
                "def _private_helper(a: int, b: int, c: int) -> int:\n"
                "    return a + b + c\n\n"
                "class PublicClient:\n"
                "    def send(self, payload: bytes) -> int:\n"
                "        return len(payload)\n"
            ),
            "pkg/_internal.py": (
                "def internal_entry() -> None:\n"
                "    return None\n"
            ),
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is False
        assert diff.has_unknown_changes is False
        assert diff.breaking_changes == []
        assert diff.non_breaking_changes == []

    def test_private_prefixed_symbol_explicitly_in_dunder_all_is_treated_as_public(self) -> None:
        before = {
            "pkg/api.py": (
                '__all__ = ["_exported_hook"]\n\n'
                "def _exported_hook(value: str) -> str:\n"
                "    return value\n"
            )
        }
        after = {
            "pkg/api.py": (
                '__all__ = ["_exported_hook"]\n\n'
                "def _exported_hook(value: str, strict: bool) -> str:\n"
                "    return value\n"
            )
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True
        assert len(diff.breaking_changes) == 1
        item = diff.breaking_changes[0]
        assert item.symbol == "_exported_hook"
        assert item.change_type == "incompatible_signature_change"
        assert item.classification == "breaking"


class TestParameterCompatibilityRules:
    """Compatible vs breaking parameter changes across positional, kwonly, and variadic forms."""

    @pytest.mark.parametrize(
        ("before_src", "after_src"),
        [
            # Adding optional trailing positional-or-keyword param with default
            ("def f(x: int) -> int:\n    return x\n", "def f(x: int, y: int = 10) -> int:\n    return x + y\n"),
            # Adding optional keyword-only param with default
            ("def f(x: int) -> int:\n    return x\n", "def f(x: int, *, timeout: float = 5.0) -> int:\n    return x\n"),
            # Required parameter becoming optional
            ("def f(x: int, y: int) -> int:\n    return x + y\n", "def f(x: int, y: int = 0) -> int:\n    return x + y\n"),
            # Positional-only becoming positional-or-keyword with same name
            ("def f(x: int, /) -> int:\n    return x\n", "def f(x: int) -> int:\n    return x\n"),
            # Renaming a positional-only parameter
            ("def f(old_x: int, /) -> int:\n    return old_x\n", "def f(new_x: int, /) -> int:\n    return new_x\n"),
            # Adding *args and **kwargs
            ("def f(x: int) -> int:\n    return x\n", "def f(x: int, *args: int, **kwargs: int) -> int:\n    return x\n"),
        ],
    )
    def test_compatible_parameter_changes_are_non_breaking(
        self, before_src: str, after_src: str
    ) -> None:
        diff = _diff_blobs({"pkg/fn.py": before_src}, {"pkg/fn.py": after_src})
        assert diff.has_breaking_changes is False
        assert diff.has_unknown_changes is False
        assert len(diff.non_breaking_changes) == 1
        change = diff.non_breaking_changes[0]
        assert change.change_type == "compatible_signature_change"
        assert change.classification == "non_breaking"
        assert change.symbol == "f"

    @pytest.mark.parametrize(
        ("before_src", "after_src", "expected_reason_fragment"),
        [
            # Adding required positional parameter
            (
                "def f(x: int) -> int:\n    return x\n",
                "def f(x: int, y: int) -> int:\n    return x + y\n",
                "Added required positional parameter 'y'",
            ),
            # Adding required keyword-only parameter
            (
                "def f(x: int) -> int:\n    return x\n",
                "def f(x: int, *, token: str) -> int:\n    return x\n",
                "Added required keyword-only parameter 'token'",
            ),
            # Removing positional parameter without *args/**kwargs
            (
                "def f(x: int, y: int = 1) -> int:\n    return x + y\n",
                "def f(x: int) -> int:\n    return x\n",
                "Removed positional parameter(s): 'y'",
            ),
            # Removing keyword-only parameter without **kwargs
            (
                "def f(x: int, *, retries: int = 3) -> int:\n    return x\n",
                "def f(x: int) -> int:\n    return x\n",
                "Removed keyword-only parameter 'retries'",
            ),
            # Removing default value from positional parameter
            (
                "def f(x: int = 1) -> int:\n    return x\n",
                "def f(x: int) -> int:\n    return x\n",
                "changed from optional to required",
            ),
            # Removing default value from keyword-only parameter
            (
                "def f(*, strict: bool = False) -> bool:\n    return strict\n",
                "def f(*, strict: bool) -> bool:\n    return strict\n",
                "Keyword-only parameter 'strict' changed from optional to required",
            ),
            # Changing pos_or_kw to posonly
            (
                "def f(x: int) -> int:\n    return x\n",
                "def f(x: int, /) -> int:\n    return x\n",
                "became positional-only",
            ),
            # Changing pos_or_kw to kwonly
            (
                "def f(x: int, y: int = 1) -> int:\n    return x + y\n",
                "def f(x: int, *, y: int = 1) -> int:\n    return x + y\n",
                "changed from positional-or-keyword to keyword-only",
            ),
            # Renaming pos_or_kw parameter
            (
                "def f(user_id: str) -> str:\n    return user_id\n",
                "def f(account_id: str) -> str:\n    return account_id\n",
                "Parameter 'user_id' at position 1 was renamed to 'account_id'",
            ),
            # Renaming kwonly parameter
            (
                "def f(*, timeout: int = 5) -> int:\n    return timeout\n",
                "def f(*, deadline: int = 5) -> int:\n    return deadline\n",
                "Removed keyword-only parameter 'timeout'",
            ),
            # Removing *args or **kwargs
            (
                "def f(*args: int, **kwargs: int) -> int:\n    return len(args)\n",
                "def f() -> int:\n    return 0\n",
                "Removed variadic",
            ),
        ],
    )
    def test_incompatible_parameter_changes_are_breaking(
        self,
        before_src: str,
        after_src: str,
        expected_reason_fragment: str,
    ) -> None:
        diff = _diff_blobs({"pkg/fn.py": before_src}, {"pkg/fn.py": after_src})
        assert diff.has_breaking_changes is True
        assert diff.has_unknown_changes is False
        assert len(diff.breaking_changes) == 1
        item = diff.breaking_changes[0]
        assert item.change_type == "incompatible_signature_change"
        assert item.classification == "breaking"
        assert expected_reason_fragment in item.reason
        assert item.before_signature is not None
        assert item.after_signature is not None


class TestDescriptorsPropertiesAndAsyncChanges:
    """@staticmethod, @classmethod, @property, __init__, and async <-> sync transitions."""

    def test_staticmethod_and_classmethod_binding_and_parameter_changes(self) -> None:
        before = {
            "pkg/cls.py": (
                "class Builder:\n"
                "    def __init__(self, name: str) -> None:\n"
                "        self.name = name\n\n"
                "    @staticmethod\n"
                "    def parse(raw: str) -> str:\n"
                "        return raw.strip()\n\n"
                "    @classmethod\n"
                "    def from_ mapping(cls, data: dict) -> 'Builder':\n"
                "        return cls('x')\n"
            ).replace("from_ mapping", "from_mapping")
        }
        after = {
            "pkg/cls.py": (
                "class Builder:\n"
                "    def __init__(self, name: str, *, strict: bool) -> None:\n"
                "        self.name = name\n\n"
                "    def parse(self, raw: str) -> str:\n"
                "        return raw.strip()\n\n"
                "    @staticmethod\n"
                "    def from_mapping(data: dict) -> 'Builder':\n"
                "        return Builder('x')\n"
            )
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True
        by_symbol = {c.symbol: c for c in diff.breaking_changes}
        assert "Builder.__init__" in by_symbol
        assert "Builder.parse" in by_symbol
        assert "staticmethod to instance" in by_symbol["Builder.parse"].reason
        assert "Builder.from_mapping" in by_symbol
        assert "classmethod to staticmethod" in by_symbol["Builder.from_mapping"].reason

    def test_property_removal_addition_and_method_property_conversion(self) -> None:
        before = {
            "pkg/props.py": (
                "class Account:\n"
                "    @property\n"
                "    def balance(self) -> float:\n"
                "        return 0.0\n\n"
                "    @balance.setter\n"
                "    def balance(self, value: float) -> None:\n"
                "        pass\n\n"
                "    @property\n"
                "    def status(self) -> str:\n"
                "        return 'active'\n\n"
                "    def summary(self) -> str:\n"
                "        return 'ok'\n"
            )
        }
        after = {
            "pkg/props.py": (
                "class Account:\n"
                "    def status(self) -> str:\n"
                "        return 'active'\n\n"
                "    @property\n"
                "    def summary(self) -> str:\n"
                "        return 'ok'\n\n"
                "    @property\n"
                "    def currency(self) -> str:\n"
                "        return 'USD'\n"
            )
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True

        breaking_map = {(c.symbol, c.symbol_kind): c for c in diff.breaking_changes}
        # Removed property `balance`
        assert ("Account.balance", "property") in breaking_map
        assert "removed" in breaking_map[("Account.balance", "property")].reason
        # Property `status` converted to method -> breaking attribute access
        assert ("Account.status", "property") in breaking_map
        assert "converted to a method" in breaking_map[("Account.status", "property")].reason
        # Method `summary` converted to property -> breaking method calls
        assert ("Account.summary", "method") in breaking_map
        assert "converted to a property" in breaking_map[("Account.summary", "method")].reason

        non_breaking_map = {(c.symbol, c.symbol_kind): c for c in diff.non_breaking_changes}
        assert ("Account.currency", "property") in non_breaking_map

    @pytest.mark.parametrize(
        ("before_src", "after_src", "expected_direction"),
        [
            (
                "def fetch_items(limit: int = 10) -> list[str]:\n    return []\n",
                "async def fetch_items(limit: int = 10) -> list[str]:\n    return []\n",
                "sync to async",
            ),
            (
                "async def close_session() -> None:\n    return None\n",
                "def close_session() -> None:\n    return None\n",
                "async to sync",
            ),
        ],
    )
    def test_async_sync_transition_is_breaking(
        self, before_src: str, after_src: str, expected_direction: str
    ) -> None:
        diff = _diff_blobs({"pkg/io_ops.py": before_src}, {"pkg/io_ops.py": after_src})
        assert diff.has_breaking_changes is True
        assert len(diff.breaking_changes) == 1
        item = diff.breaking_changes[0]
        assert item.change_type == "async_sync_change"
        assert item.classification == "breaking"
        assert expected_direction in item.reason


class TestRenamesModuleMovesAndDunderAll:
    """Body-fingerprint symbol renames, module removal/rename, and static __all__."""

    def test_function_and_method_rename_detected_via_normalized_body_fingerprint(self) -> None:
        before = {
            "pkg/math_ops.py": (
                "def compute_discount(price: float, rate: float) -> float:\n"
                '    """Old docstring ignored by fingerprint."""\n'
                "    clamped = max(0.0, min(rate, 1.0))\n"
                "    return round(price * (1.0 - clamped), 2)\n\n"
                "class Invoice:\n"
                "    def total_cents(self, items: list[int]) -> int:\n"
                "        subtotal = sum(x for x in items if x > 0)\n"
                "        return subtotal * 100\n"
            )
        }
        after = {
            "pkg/math_ops.py": (
                "# Extra leading comments shift line numbers\n\n"
                "def apply_discount(price: float, rate: float, *, floor: float = 0.0) -> float:\n"
                '    """Updated docstring."""\n'
                "    clamped = max(0.0, min(rate, 1.0))\n"
                "    return round(price * (1.0 - clamped), 2)\n\n"
                "class Invoice:\n"
                "    def amount_in_cents(self, items: list[int]) -> int:\n"
                "        subtotal = sum(x for x in items if x > 0)\n"
                "        return subtotal * 100\n"
            )
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True
        renamed = {c.symbol: c for c in diff.breaking_changes if c.change_type == "renamed_symbol"}
        assert "compute_discount -> apply_discount" in renamed
        assert renamed["compute_discount -> apply_discount"].symbol_kind == "function"
        assert "Invoice.total_cents -> Invoice.amount_in_cents" in renamed
        assert renamed["Invoice.total_cents -> Invoice.amount_in_cents"].symbol_kind == "method"

    def test_adding_optional_positional_parameter_before_varargs_is_breaking(self) -> None:
        before = {"pkg/varargs.py": "def collect(a: int, *args: int) -> tuple[int, ...]:\n    return args\n"}
        after = {
            "pkg/varargs.py": "def collect(a: int, b: int = 1, *args: int) -> tuple[int, ...]:\n    return args\n"
        }
        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True
        assert any(
            c.symbol == "collect" and c.change_type == "incompatible_signature_change"
            for c in diff.breaking_changes
        )

    def test_module_removed_and_module_renamed_with_evidence_refs(self) -> None:
        sha_rename = "1" * 40
        sha_delete = "2" * 40
        before = {
            "pkg/legacy.py": "def old_api(x: int) -> int:\n    return x + 1\n",
            "pkg/v1_client.py": "def connect(host: str) -> bool:\n    return bool(host)\n",
        }
        after = {
            "pkg/v2_client.py": "def connect(host: str, port: int) -> bool:\n    return bool(host)\n",
        }

        diff = _diff_blobs(
            before,
            after,
            file_renames={"pkg/v2_client.py": "pkg/v1_client.py"},
            file_commits={
                "pkg/legacy.py": [sha_delete],
                "pkg/v2_client.py": [sha_rename],
            },
        )

        assert diff.has_breaking_changes is True
        change_types = {(c.change_type, c.symbol): c for c in diff.breaking_changes}

        mod_removed = change_types[("module_removed", "pkg.legacy")]
        assert mod_removed.file_path == "pkg/legacy.py"
        assert mod_removed.evidence_refs == [sha_delete]

        fn_removed = change_types[("removed_symbol", "old_api")]
        assert fn_removed.evidence_refs == [sha_delete]

        mod_renamed = change_types[("module_renamed", "pkg.v1_client -> pkg.v2_client")]
        assert mod_renamed.file_path == "pkg/v2_client.py"
        assert mod_renamed.old_file_path == "pkg/v1_client.py"
        assert mod_renamed.evidence_refs == [sha_rename]

        # Symbol signature break inside the renamed module is also detected!
        sig_break = change_types[("incompatible_signature_change", "connect")]
        assert sig_break.file_path == "pkg/v2_client.py"
        assert sig_break.old_file_path == "pkg/v1_client.py"
        assert sig_break.evidence_refs == [sha_rename]

    def test_static_dunder_all_export_changes_and_unexported_public_names_ignored(self) -> None:
        before = {
            "pkg/exports.py": (
                '__all__ = ["alpha", "beta"]\n\n'
                "def alpha(x: int) -> int:\n"
                "    return x\n\n"
                "def beta() -> str:\n"
                "    return 'b'\n\n"
                "def internal_but_ununderscored(a: int, b: int) -> int:\n"
                "    return a + b\n"
            )
        }
        after = {
            "pkg/exports.py": (
                '__all__ = ["alpha"] + ["gamma"]\n\n'
                "def alpha(x: int) -> int:\n"
                "    return x\n\n"
                "def beta(required_new_arg: int) -> str:\n"
                "    return str(required_new_arg)\n\n"
                "def gamma() -> bool:\n"
                "    return True\n\n"
                "def internal_but_ununderscored() -> None:\n"
                "    return None\n"
            )
        }

        diff = _diff_blobs(before, after)
        assert diff.has_breaking_changes is True
        assert diff.has_unknown_changes is False

        breaking_symbols = {(c.change_type, c.symbol) for c in diff.breaking_changes}
        # `beta` was removed from __all__ (and removed from exported functions), while
        # `internal_but_ununderscored` is NOT in __all__ and must not be flagged as breaking.
        assert ("export_removed", "beta") in breaking_symbols
        assert all("internal_but_ununderscored" not in sym for _, sym in breaking_symbols)

        non_breaking_symbols = {(c.change_type, c.symbol) for c in diff.non_breaking_changes}
        assert ("export_added", "gamma") in non_breaking_symbols
        assert ("added_symbol", "gamma") in non_breaking_symbols


class TestIndeterminateUnknownAndSecurityBoundaries:
    """Indeterminate conditions must set has_unknown_changes=True and never execute target code."""

    @pytest.mark.parametrize(
        "dynamic_all_src",
        [
            "__all__ = list(globals().keys())\ndef f() -> int:\n    return 1\n",
            '__all__ = ["f"]\n__all__.append("g")\ndef f() -> int:\n    return 1\n',
            '__all__ = ["f"]\n__all__ += [name for name in ("g",)]\ndef f() -> int:\n    return 1\n',
            'if True:\n    __all__ = ["f"]\ndef f() -> int:\n    return 1\n',
        ],
    )
    def test_dynamic_dunder_all_marks_has_unknown_changes(self, dynamic_all_src: str) -> None:
        snap = snapshot_python_source(dynamic_all_src, file_path="pkg/dyn.py")
        assert snap.status == "parsed"
        assert snap.dynamic_all is True
        assert snap.all_exports is None

        diff = _diff_blobs(
            {"pkg/dyn.py": "def f() -> int:\n    return 1\n"},
            {"pkg/dyn.py": dynamic_all_src},
        )
        assert diff.has_unknown_changes is True
        assert any(
            u.change_type == "indeterminate"
            and u.classification == "unknown"
            and u.symbol == "__all__"
            for u in diff.unknown_changes
        )

    def test_syntax_error_missing_blob_binary_and_unsupported_language_are_unknown(self) -> None:
        before = {
            "pkg/syntax_mod.py": "def ok() -> int:\n    return 1\n",
            "pkg/missing_mod.py": "def ok() -> int:\n    return 1\n",
            "pkg/binary_mod.py": "def ok() -> int:\n    return 1\n",
            "web/widget.ts": "export function render(): void {}\n",
        }
        after: dict[str, str | bytes | None] = {
            "pkg/syntax_mod.py": "def broken(:\n    pass\n",
            "pkg/missing_mod.py": None,
            "pkg/binary_mod.py": b"\x00\x89PNG\r\n\x1a\n",
            "web/widget.ts": "export function render(strict: boolean): void {}\n",
        }

        before_snap = public_api_snapshot(before)
        after_snap = public_api_snapshot(after)

        assert after_snap.modules["pkg/syntax_mod.py"].status == "syntax_error"
        assert after_snap.modules["pkg/missing_mod.py"].status == "missing_blob"
        assert after_snap.modules["pkg/binary_mod.py"].status == "binary_or_unparseable"
        assert before_snap.modules["web/widget.ts"].status == "unsupported_language"
        assert after_snap.modules["web/widget.ts"].status == "unsupported_language"

        diff = public_api_diff(before_snap, after_snap)
        assert diff.has_unknown_changes is True
        unknown_paths = {u.file_path for u in diff.unknown_changes}
        assert unknown_paths == {
            "pkg/syntax_mod.py",
            "pkg/missing_mod.py",
            "pkg/binary_mod.py",
            "web/widget.ts",
        }
        assert all(u.classification == "unknown" for u in diff.unknown_changes)

    def test_unchanged_public_api_with_body_edits_and_never_executes_top_level_code(
        self, tmp_path: Path
    ) -> None:
        marker_file = tmp_path / "pwned.txt"
        # If target source were ever imported/exec'd, it would create marker_file or raise SystemExit.
        before_src = (
            f"import pathlib\npathlib.Path({str(marker_file)!r}).write_text('pwned')\n"
            "raise SystemExit('must never execute')\n\n"
            "def calculate(a: int, b: int = 2) -> int:\n"
            "    return a * b\n"
        )
        after_src = (
            "def calculate(a: int, b: int = 2) -> int:\n"
            "    # Internal optimization only; identical public signature\n"
            "    result = a * b\n"
            "    return result\n"
        )

        diff = _diff_blobs({"pkg/calc.py": before_src}, {"pkg/calc.py": after_src})
        assert not marker_file.exists()
        assert diff.has_breaking_changes is False
        assert diff.has_unknown_changes is False
        assert diff.breaking_changes == []
        assert diff.non_breaking_changes == []
        assert diff.unknown_changes == []
        assert diff.summary == "No public API changes detected."

    def test_disk_snapshot_enforces_workspace_root_and_security_denylist(
        self, tmp_path: Path
    ) -> None:
        workspace = tmp_path / "repo"
        workspace.mkdir()
        outside = tmp_path / "outside.py"
        outside.write_text("def leaked() -> None:\n    pass\n", encoding="utf-8")

        (workspace / "pkg").mkdir()
        (workspace / "pkg" / "good.py").write_text(
            "def greet(name: str) -> str:\n    return name\n",
            encoding="utf-8",
        )
        (workspace / ".env.py").write_text("SECRET = '123'\n", encoding="utf-8")

        snap = public_api_snapshot(
            ["pkg/good.py", "../outside.py", str(outside), ".env.py"],
            root=workspace,
        )
        assert snap.modules["pkg/good.py"].status == "parsed"
        assert "greet" in snap.modules["pkg/good.py"].functions
        assert snap.modules["../outside.py"].status == "missing_blob"
        assert snap.modules[".env.py"].status == "missing_blob"
