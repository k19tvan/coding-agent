"""Hidden acceptance tests for bug-004: simple CASE expression with operand before WHEN."""

import sqlparse
from sqlparse import sql


def test_simple_case_get_cases_does_not_raise_index_error():
    stmt = sqlparse.parse("CASE status WHEN 1 THEN 'active' ELSE 'inactive' END")[0]
    case_token = stmt.tokens[0]
    assert isinstance(case_token, sql.Case)
    cases = case_token.get_cases(skip_ws=True)
    assert len(cases) == 3
    assert [str(t) for t in cases[0][0]] == ["status"]
    assert cases[0][1] == []
    assert [str(t) for t in cases[1][0]] == ["WHEN", "1"]
    assert [str(t) for t in cases[1][1]] == ["THEN", "'active'"]
    assert cases[2][0] is None
    assert [str(t) for t in cases[2][1]] == ["ELSE", "'inactive'"]


def test_simple_case_reindent_formatting_succeeds():
    sql_text = "SELECT CASE x WHEN 1 THEN 'one' WHEN 2 THEN 'two' ELSE 'other' END FROM tbl"
    formatted = sqlparse.format(sql_text, reindent=True)
    assert "WHEN 1 THEN 'one'" in formatted
    assert "ELSE 'other'" in formatted
