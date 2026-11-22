"""Acceptance tests for feature-002: FunctionCaseFilter, function_case option, and CLI -f/--functions."""

import pytest
import sqlparse
from sqlparse import cli, filters
from sqlparse.exceptions import SQLParseError


def test_function_case_upper_with_identifier_case_lower():
    sql = "select count(User_ID), coalesce(lower(User_Name), 'anon') from App_Users"
    formatted = sqlparse.format(
        sql,
        keyword_case="upper",
        identifier_case="lower",
        function_case="upper",
    )
    assert (
        formatted
        == "SELECT COUNT(user_id), COALESCE(LOWER(user_name), 'anon') FROM app_users"
    )


def test_function_case_qualified_and_quoted_functions():
    sql = 'SELECT MySchema.calc_tax(Price), "ExactFunc"(Amount) FROM Orders'
    formatted = sqlparse.format(
        sql,
        identifier_case="lower",
        function_case="upper",
    )
    assert formatted == 'SELECT myschema.CALC_TAX(price), "ExactFunc"(amount) FROM orders'


def test_function_case_capitalize_and_invalid_option():
    assert hasattr(filters, "FunctionCaseFilter")
    sql = "SELECT MAX(score), MIN_SCORE(score) FROM results"
    assert (
        sqlparse.format(sql, function_case="capitalize")
        == "SELECT Max(score), Min_score(score) FROM results"
    )
    with pytest.raises(SQLParseError):
        sqlparse.format(sql, function_case="camel")


def test_cli_functions_flag(tmp_path, capsys):
    sql_file = tmp_path / "fn.sql"
    sql_file.write_text("select count(ID), sum(Total) from Sales;", encoding="utf-8")
    rc = cli.main(["-i", "lower", "-f", "upper", str(sql_file)])
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "select COUNT(id), SUM(total) from sales;"
