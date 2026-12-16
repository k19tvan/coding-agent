# UC-04 · feature-002 · chạy mới

Thời điểm UTC: 2026-12-16T21:00:20.132Z. Origin chính xác: http://localhost:8000. Browser: Playwright Chromium (không có tool @Browser trong phiên).

## Repo và trạng thái ban đầu

`/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-16-feature-002`. Bản sao fixture riêng; không sửa repo người dùng. Nguồn: `backend/evals/issues/feature-002/issue.md`.
Model xác minh trước ca: `gemma-4-26b`, provider `openai_compatible`, offline=false.

## Nguyên văn đầu vào

### Tin nhắn 1

````text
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

````

## Thao tác theo thứ tự

1. Mở http://localhost:8000/?task=&repo=<repo>; nhập Repository path, Title và toàn bộ Description từ issue cũ.
2. Bấm Start task; chờ phản hồi cuối, không apply diff.

## Kết quả kỳ vọng

```json
"Hidden acceptance tests pass with no baseline regressions."
```

Ảnh: [đầu vào](01-chat.png) · [kết quả](02-result.png). Dữ liệu: [fresh-result.json](fresh-result.json).
