"""Hidden acceptance tests for bug-008: multi-CTE get_type() and AS WITH grouping."""

import sqlparse


def test_multi_cte_statement_get_type():
    sql = "WITH a AS (SELECT 1), b AS (SELECT 2) SELECT * FROM a JOIN b ON a.id = b.id"
    stmt = sqlparse.parse(sql)[0]
    assert stmt.get_type() == "SELECT"

    sql_insert = "WITH src AS (SELECT 1), filtered AS (SELECT * FROM src) INSERT INTO dst SELECT * FROM filtered"
    stmt_insert = sqlparse.parse(sql_insert)[0]
    assert stmt_insert.get_type() == "INSERT"


def test_as_followed_by_cte_with_is_not_grouped_as_alias():
    tokens = sqlparse.parse("foo AS WITH apple AS 1, banana AS 2")[0].tokens
    assert len(tokens) > 4
    assert tokens[0].get_alias() is None
    assert tokens[2].value == "AS"
    assert tokens[4].value == "WITH"
