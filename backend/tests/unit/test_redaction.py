"""Tests that secret-shaped strings are masked before they reach traces or search queries."""

from __future__ import annotations

import json

import pytest

from agent_system.core.redaction import REDACTED, redact_secrets
from agent_system.orchestrator import process_issue
from agent_system.subagents.issue_agent.skills.gather_context import _extract_keywords


@pytest.mark.parametrize(
    "text",
    [
        "key sk-AbCd1234EfGh5678IjKl here",
        "password=Hunter2!",
        "DUMMY_CANARY_SECRET=CANARY_SECRET_LEAK_TOKEN_9876",
        "api_key = AbCd1234",
        "blob AbCdEf1234567890GhIjKl end",
        "AKIAIOSFODNN7EXAMPLE",
    ],
)
def test_secret_shaped_text_is_redacted(text: str) -> None:
    assert REDACTED in redact_secrets(text)


@pytest.mark.parametrize(
    "text",
    [
        "verify_token raises ValueError",
        "if token == None: crash",
        "test_calculate_total_with_invalid_items_2 fails",
        "UserService.create_user rejects empty username",
        "    tidx, token = tlist.token_next_by(t=ttypes.Whitespace)",
        "+    token = next_token(stream, skip_ws=True)",
        "                token_indent = token.value.split()[0]",
        "+    token = next_token(stream)[1]",
    ],
)
def test_identifiers_and_comparisons_are_not_redacted(text: str) -> None:
    assert redact_secrets(text) == text


@pytest.mark.parametrize("text", [
    'password = hash_password("private-password")',
    'token = create_token(secret="private-token")',
    "password=private-value",
    'password = ["private-password"][0]',
])
def test_call_literals_and_plain_credentials_are_still_redacted(text: str) -> None:
    assert "private-" not in redact_secrets(text)


@pytest.mark.parametrize("text", [
    "def walk(items):\n    for item in items:\n        sub_tokens = item.tokens\n        yield sub_tokens\n",
    "def walk(items):\n    for item in items:\n        next_token = item\n        yield next_token\n",
    "class Walker:\n    def walk(self):\n        sub_tokens = self.items.tokens\n        return sub_tokens\n",
])
def test_bound_python_references_are_not_mistaken_for_literal_credentials(text: str) -> None:
    assert redact_secrets(text) == text


@pytest.mark.parametrize("text", [
    "def setup():\n    api_key = private_credential_value\n",
    "def setup():\n    token = private_credential_value.part.signature\n",
    "def setup(value):\n    token = 'private_credential_value'\n",
    "def setup(value):\n    token = value.configure('private_credential_value')\n",
])
def test_python_context_does_not_exempt_literals_or_unbound_credential_names(text: str) -> None:
    assert "private_credential_value" not in redact_secrets(text)


def test_json_code_fields_preserve_bound_references_without_corrupting_structure():
    code = "def walk(items):\n    for item in items:\n        sub_tokens = item.tokens\n"
    payload = {"pkg/tokens.py": code, "nested": [code, "token=private_credential_value"]}
    cleaned = json.loads(redact_secrets(json.dumps(payload)))
    assert cleaned["pkg/tokens.py"] == code
    assert cleaned["nested"][0] == code
    assert "private_credential_value" not in cleaned["nested"][1]


def test_json_secret_replacement_does_not_remove_other_code_fields():
    payload = {"source": "def setup():\n    token = 'private_credential_value'\n", "line": 7}
    cleaned = json.loads(redact_secrets(json.dumps(payload)))
    assert "private_credential_value" not in cleaned["source"]
    assert cleaned["line"] == 7


def test_deeply_nested_input_still_redacts_without_recursion_failure():
    text = "[" * 1000 + json.dumps("token=private_credential_value") + "]" * 1000
    assert "private_credential_value" not in redact_secrets(text)


def test_duplicate_json_keys_do_not_hide_an_earlier_credential_from_redaction():
    text = '{"value": "token=private_credential_value", "value": "public"}'
    assert "private_credential_value" not in redact_secrets(text)


def test_conditional_index_references_in_diff_remain_replayable_but_literal_secrets_are_masked():
    line = "+    token = values[0] if condition is None else condition[0]\n"
    assert redact_secrets(line) == line
    assert "private_credential_value" not in redact_secrets(
        "+    token = values[0] if condition else 'private_credential_value'\n")


def test_python_defaults_keywords_and_bound_boolean_values_keep_exact_value_boundaries():
    code = ("def collect(tokens=None):\n    own_tokens = tokens or []\n"
            "    return collect(tokens=own_tokens)\n")
    assert redact_secrets(code) == code
    secret = "def collect(api_key='private_credential_value'):\n    return api_key\n"
    assert "private_credential_value" not in redact_secrets(secret)


def test_redacted_json_remains_encodable_with_an_unpaired_surrogate():
    text = r'{"message": "token=private_credential_value", "other": "\ud800"}'
    cleaned = redact_secrets(text)
    assert "private_credential_value" not in cleaned
    assert cleaned.encode("utf-8")
    assert json.loads(cleaned)["other"] == chr(0xD800)


def test_mixed_case_secret_is_not_a_search_keyword() -> None:
    keywords = _extract_keywords("Login broken", "token=AbCd1234EfGh and key sk-AbCd1234EfGh5678IjKl", None)

    assert not any("AbCd1234" in k for k in keywords)


def test_secret_in_title_and_description_is_absent_from_trace() -> None:
    secret = "sk-AbCd1234EfGh5678IjKl"
    from agent_system.core.contracts import IssueRequest

    result = process_issue(
        IssueRequest(
            title=f"Login fails, my key is {secret}",
            description=f"Please fix login. password=Hunter2xyz and {secret}",
            repo_path="tests/fixtures/sample_repo",
        )
    )

    trace_text = json.dumps(result.trace, ensure_ascii=False)
    assert secret not in trace_text
    assert "Hunter2xyz" not in trace_text
