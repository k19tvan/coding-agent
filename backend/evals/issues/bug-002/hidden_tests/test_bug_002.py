"""Hidden acceptance tests for bug-002: multi-part dotted identifier get_real_name."""

import sqlparse
from sqlparse import sql


def test_three_part_dotted_identifier_real_name():
    stmt = sqlparse.parse("SELECT * FROM catalog.schema.users AS u")[0]
    ident = stmt.tokens[-1]
    assert isinstance(ident, sql.Identifier)
    assert ident.get_real_name() == "users"
    assert ident.get_parent_name() == "catalog"
    assert ident.get_alias() == "u"


def test_quoted_three_part_dotted_identifier_real_name():
    stmt = sqlparse.parse('SELECT "cat"."sch"."orders" o FROM dual')[0]
    ident = stmt.tokens[2]
    assert isinstance(ident, sql.Identifier)
    assert ident.get_real_name() == "orders"
    assert ident.get_alias() == "o"
