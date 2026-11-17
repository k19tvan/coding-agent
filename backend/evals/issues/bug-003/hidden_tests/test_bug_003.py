"""Hidden acceptance tests for bug-003: backtick removal in remove_quotes and Identifier."""

import sqlparse
from sqlparse.utils import remove_quotes


def test_remove_quotes_strips_matching_backticks():
    assert remove_quotes("`users`") == "users"
    assert remove_quotes('"users"') == "users"
    assert remove_quotes("'users'") == "users"
    assert remove_quotes("`users'") == "`users'"
    assert remove_quotes(None) is None


def test_backtick_identifier_parent_real_and_alias():
    stmt = sqlparse.parse("SELECT `app_db`.`users` AS `u` FROM `app_db`.`users`")[0]
    ident = stmt.tokens[2]
    assert ident.get_parent_name() == "app_db"
    assert ident.get_real_name() == "users"
    assert ident.get_alias() == "u"
