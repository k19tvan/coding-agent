# UC-03 · bug-010

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner áp seed của ca trước khi giao issue.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/bug-010/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
`Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

````markdown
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
````

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc03 --live --out ../review/evidence --note hidden-bug-bank-live
```

Bộ chấm chạy ca `bug-010` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
