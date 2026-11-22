# Add `strip_trailing_semicolon` option to `sqlparse.format()` and `--strip-semicolon` flag to CLI

## Overview

`sqlparse.split(..., strip_semicolon=True)` already supports removing trailing semicolons when splitting statements, but `sqlparse.format()` and the `sqlformat` CLI currently have no option to strip trailing semicolons during formatting. In addition, when a statement ends with a semicolon followed by a trailing comment (e.g. `SELECT id FROM users; -- active users`), `StripTrailingSemicolonFilter` fails to remove the semicolon before the trailing comment.

## Requirements

1. **Formatter Option Validation & Filter Stack (`sqlparse/formatter.py`)**:
   - In `validate_options(options)`, validate `strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)`:
     - Must be a boolean (`True` or `False`); otherwise raise `SQLParseError(f'Invalid value for strip_trailing_semicolon: {strip_trailing_semicolon!r}')`.
     - Store `options['strip_trailing_semicolon'] = strip_trailing_semicolon`.
   - In `build_filter_stack(stack, options)`, when `options.get('strip_trailing_semicolon')` is `True`, append `filters.StripTrailingSemicolonFilter()` to `stack.stmtprocess`.

2. **Comment-Aware Semicolon Stripping (`sqlparse/filters/others.py`)**:
   - Enhance `StripTrailingSemicolonFilter.process(self, stmt)` so that:
     - When a statement ends with `;` (and any trailing whitespace), all trailing semicolons and trailing whitespace tokens are removed.
     - When a statement ends with a trailing comment (e.g. `SELECT 1; -- note` or `SELECT 1 ; /* note */`), any semicolon token `;` (and whitespace immediately before `;`) preceding the trailing comment is removed while preserving a single space before the trailing comment (`SELECT 1 -- note`).

3. **CLI Flag (`sqlparse/cli.py`)**:
   - In `create_parser()`, add `--strip-semicolon` to the `Formatting Options` argument group with `dest='strip_trailing_semicolon'`, `action='store_true'`, `default=False`.

## Acceptance Criteria

1. `sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True)` returns `"SELECT a, b FROM users"`.
2. `sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True)` returns `"SELECT 1\n\nSELECT 2"`.
3. `sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True)` returns `"SELECT 1 -- trailing comment"`.
4. Passing a non-boolean `strip_trailing_semicolon="yes"` raises `SQLParseError`.
5. Running `sqlparse.cli.main(["--strip-semicolon", <file>])` outputs the formatted SQL without trailing semicolons.
