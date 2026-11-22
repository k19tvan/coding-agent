"""Acceptance tests for feature-001: strip_trailing_semicolon in format() and CLI."""

import pytest
import sqlparse
from sqlparse import cli
from sqlparse.exceptions import SQLParseError


def test_format_strip_trailing_semicolon_single_and_multi():
    assert (
        sqlparse.format("SELECT a, b FROM users;   ", strip_trailing_semicolon=True)
        == "SELECT a, b FROM users"
    )
    multi = "SELECT 1; SELECT 2;"
    assert (
        sqlparse.format(multi, reindent=True, strip_trailing_semicolon=True)
        == "SELECT 1\n\nSELECT 2"
    )


def test_format_strip_trailing_semicolon_before_trailing_comment():
    sql = "SELECT id FROM users; -- fetch ids"
    formatted = sqlparse.format(sql, strip_trailing_semicolon=True)
    assert formatted == "SELECT id FROM users -- fetch ids"


def test_format_strip_trailing_semicolon_invalid_option():
    with pytest.raises(SQLParseError):
        sqlparse.format("SELECT 1;", strip_trailing_semicolon="invalid")


def test_cli_strip_semicolon_flag(tmp_path, capsys):
    sql_file = tmp_path / "query.sql"
    sql_file.write_text("select id from users;\n", encoding="utf-8")
    rc = cli.main(["-k", "upper", "--strip-semicolon", str(sql_file)])
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "SELECT id FROM users"
