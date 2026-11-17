"""Acceptance tests for feature-003: Statement.get_tables(), extract_tables(), and CLI --list-tables."""

import sqlparse
from sqlparse import cli


def test_statement_get_tables_joins_and_comma_lists():
    sql = (
        "SELECT u.id, o.total "
        "FROM public.users AS u, accounts a "
        "LEFT JOIN sales.orders o ON u.id = o.user_id "
        "INNER JOIN order_items oi ON o.id = oi.order_id"
    )
    stmt = sqlparse.parse(sql)[0]
    assert stmt.get_tables() == [
        "public.users",
        "accounts",
        "sales.orders",
        "order_items",
    ]


def test_extract_tables_handles_ctes_subqueries_and_quotes():
    sql = (
        'WITH active_users AS (SELECT id FROM "auth"."users" WHERE active = 1) '
        "SELECT * FROM active_users au "
        "JOIN (SELECT user_id FROM audit_logs) al ON au.id = al.user_id;"
    )
    assert sqlparse.extract_tables(sql) == ["auth.users", "audit_logs"]


def test_extract_tables_multi_statement_dml_deduplicated():
    sql = (
        "INSERT INTO events VALUES (1, 'login'); "
        "UPDATE user_sessions SET active = 0 WHERE id = 1; "
        "DELETE FROM temp_tokens; "
        "SELECT * FROM events;"
    )
    assert sqlparse.extract_tables(sql) == [
        "events",
        "user_sessions",
        "temp_tokens",
    ]


def test_cli_list_tables_flag(tmp_path, capsys):
    sql_file = tmp_path / "script.sql"
    sql_file.write_text(
        "SELECT * FROM users JOIN roles ON users.role_id = roles.id;\n"
        "INSERT INTO audit_trail VALUES (1);\n",
        encoding="utf-8",
    )
    rc = cli.main(["--list-tables", str(sql_file)])
    assert rc == 0
    out_lines = [line.strip() for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert out_lines == ["users", "roles", "audit_trail"]
