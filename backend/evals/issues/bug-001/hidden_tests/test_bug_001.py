"""Hidden acceptance tests for bug-001: TruncateStringFilter exact width boundary."""

import sqlparse
from sqlparse import tokens as T
from sqlparse.filters.tokens import TruncateStringFilter


def test_truncate_strings_exact_boundary_not_truncated():
    sql = "SELECT 'abcdef', 'abc' FROM items"
    result = sqlparse.format(sql, truncate_strings=6)
    assert result == "SELECT 'abcdef', 'abc' FROM items"


def test_truncate_strings_strictly_longer_is_truncated():
    sql = "SELECT 'abcdef', 'abcdefg', 'abcdefghij' FROM items"
    result = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
    assert result == "SELECT 'abcdef', 'abcdef...', 'abcdef...' FROM items"


def test_truncate_string_filter_double_single_quotes_exact_boundary():
    flt = TruncateStringFilter(width=4, char="[...]")
    stream = [
        (T.Literal.String.Single, "''1234''"),
        (T.Literal.String.Single, "''12345''"),
    ]
    out = [val for _ttype, val in flt.process(stream)]
    assert out == ["''1234''", "''1234[...]''"]
