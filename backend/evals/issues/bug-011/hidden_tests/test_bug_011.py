"""Hidden acceptance tests for bug-011: Lexer.default_initialization registers Snowflake & BigQuery."""

from sqlparse import keywords, tokens
from sqlparse.lexer import Lexer


def test_lexer_default_initialization_includes_snowflake_and_bigquery():
    lex = Lexer()
    lex.default_initialization()
    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords
    assert keywords.KEYWORDS_BIGQUERY in lex._keywords
    assert lex.is_keyword("QUALIFY") == (tokens.Keyword, "QUALIFY")
    assert lex.is_keyword("VARIANT") == (tokens.Name.Builtin, "VARIANT")
    assert lex.is_keyword("TABLESAMPLE") == (tokens.Keyword, "TABLESAMPLE")
    assert lex.is_keyword("BIGNUMERIC") == (tokens.Name.Builtin, "BIGNUMERIC")
