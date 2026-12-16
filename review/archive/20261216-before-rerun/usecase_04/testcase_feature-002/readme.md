# UC-04 · feature-002

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner khởi tạo workflow tính năng từ checkout đã ghim.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/feature-002/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
Add `function_case` formatting option (`FunctionCaseFilter`) and `-f` / `--functions` CLI flag
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

```markdown
# Add `function_case` formatting option (`FunctionCaseFilter`) and `-f` / `--functions` CLI flag

## Overview

`sqlparse.format()` supports `keyword_case` and `identifier_case`, but because SQL function names are lexed as `Token.Name` before grouping, `identifier_case` changes the case of both column/table identifiers and function names together. Users cannot format function calls in uppercase (e.g. `COUNT(user_id)`, `COALESCE(LOWER(email), 'none')`) while keeping table and column identifiers in lowercase.

## Requirements

1. **`FunctionCaseFilter` (`sqlparse/filters/others.py` & `sqlparse/filters/__init__.py`)**:
   - Implement `FunctionCaseFilter(case=None)` in `sqlparse/filters/others.py` and export it in `sqlparse/filters/__init__.py` (`__all__`):
     - `case` defaults to `'upper'` when `None` and uses `getattr(str, case)` (`'upper'`, `'lower'`, `'capitalize'`).
     - `process(self, stmt)` recursively traverses `stmt` and its sublists (`get_sublists()`).
     - Whenever a `sql.Function` node is encountered, convert the unquoted function name token(s) in `func.tokens[0]` (skipping tokens whose stripped value starts with `"`), without altering function arguments inside `Parenthesis` or the schema prefix of a qualified function call (`my_schema.my_func(x)` -> `my_schema.MY_FUNC(x)`).

2. **Formatter Validation & Stack Wiring (`sqlparse/formatter.py`)**:
   - In `validate_options(options)`:
     - Validate `fncase = options.get('function_case')` is in `[None, 'upper', 'lower', 'capitalize']`; otherwise raise `SQLParseError(f'Invalid value for function_case: {fncase!r}')`.
   - In `build_filter_stack(stack, options)`:
     - When `options.get('function_case')` is set, call `stack.enable_grouping()` and append `filters.FunctionCaseFilter(options['function_case'])` to `stack.stmtprocess`.

3. **CLI Option (`sqlparse/cli.py`)**:
   - In `create_parser()`, add `-f`, `--functions` with `metavar='CHOICE'`, `dest='function_case'`, `choices=_CASE_CHOICES`.

## Acceptance Criteria

1. `sqlparse.format("select count(user_id), coalesce(lower(name), 'n/a') from users", keyword_case="upper", identifier_case="lower", function_case="upper")` returns `"SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"`.
2. Schema-qualified functions (`SELECT AppSchema.calc_total(OrderPrice) FROM Orders`) with `identifier_case="lower", function_case="upper"` format as `"SELECT appschema.CALC_TOTAL(orderprice) FROM orders"`.
3. Double-quoted function names (`SELECT "myFunc"(col) FROM tbl`) are not case-converted by `function_case`.
4. Passing an invalid `function_case="invalid"` raises `SQLParseError`.
5. CLI flag `-f upper` / `--functions lower` formats function names accordingly.
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc04 --live --out ../review/evidence --note hidden-feature-bank-live
```

Bộ chấm chạy ca `feature-002` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
