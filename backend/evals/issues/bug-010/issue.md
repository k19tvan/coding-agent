# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`

## Description

When initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.

## Steps to Reproduce

```python
from sqlparse import keywords, tokens
from sqlparse.lexer import Lexer

lex = Lexer()
lex.default_initialization()
print(lex.is_keyword("QUALIFY"))
print(lex.is_keyword("BIGNUMERIC"))
print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)
```

## Expected Behavior

- `lex.is_keyword("QUALIFY")` returns `(Token.Keyword, 'QUALIFY')`.
- `lex.is_keyword("BIGNUMERIC")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.
- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.

## Actual Behavior

`lex.is_keyword("QUALIFY")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.
