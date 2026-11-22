"""Hidden acceptance tests for bug-006: use_space_around_operators across formatter and filter."""

import sqlparse


def test_spaces_around_arithmetic_and_comparison_operators():
    sql = "SELECT a+b, c-d FROM items WHERE x=1 AND y>=20 AND z!='ok'"
    formatted = sqlparse.format(sql, use_space_around_operators=True)
    assert formatted == "SELECT a + b, c - d FROM items WHERE x = 1 AND y >= 20 AND z != 'ok'"


def test_spaces_around_nested_parenthesis_operators():
    sql = "SELECT (a+b)*(c-d) FROM t WHERE (x<10 OR y>20)"
    formatted = sqlparse.format(sql, use_space_around_operators=True)
    assert formatted == "SELECT (a + b) * (c - d) FROM t WHERE (x < 10 OR y > 20)"
