# UC-04 · feature-001

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner khởi tạo workflow tính năng từ checkout đã ghim.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/feature-001/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
Add `strip_trailing_semicolon` option to `sqlparse.format()` and `--strip-semicolon` flag to CLI
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

```markdown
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
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc04 --live --out ../review/evidence --note hidden-feature-bank-live
```

Bộ chấm chạy ca `feature-001` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
