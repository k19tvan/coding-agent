# Kết quả mới · feature-002

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-36114bf676ab3018accbde22`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-36114bf676ab3018accbde22
New task

Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names, including a new `function_case` option in `sqlparse.format()` and a corresponding CLI flag.
Needs approval

Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:191 [index-bound] The `process` method in `FunctionCaseFilter` uses recursion on `stmt.get_sublists()` without checking if the current `stmt` is actually a `TokenList`. While `sql.Function` is a `TokenList`, the `stmt` passed to `process` might be a base `Token` if the caller is not careful, although `get_sublists` usually handles this. More importantly, the recursion `self.process(group)` is called on every group, but the `if isinstance(stmt, sql.Function)` check only applies to the top-level `stmt`. If a `Function` is nested inside another `TokenList` (like `Parenthesis`), it will be reached via `get_sublists()`, but the logic only processes it if the *current* `stmt` is a `Function`. This is correct for finding functions, but the recursion pattern is slightly inefficient as it calls `process` on every single sub-token group.

Constraints
Function names inside double quotes must not be case-converted.
Schema prefixes in qualified function calls (e.g., `schema.func()`) must not be altered by the function case filter.
Function arguments inside parentheses must not be altered by the function case filter.
New tests must be placed in new files under `tests/`.
Existing tests must pass after every step.
Acceptance criteria
sqlparse.format("select count(user_id) from users", keyword_case="upper", identifier_case="lower", function_case="upper") returns "SELECT COUNT(user_id) FROM users".
Schema-qualified functions like `AppSchema.calc_total(x)` with `function_case="upper"` format as `appschema.CALC_TOTAL(x)` (assuming identifier_case is lower).
Double-quoted function names like `"myFunc"(col)` remain unchanged.
Invalid `function_case` values raise `SQLParseError`.
CLI flag `-f` or `--functions` correctly applies the function case filter.
Plan steps
5 of 5 done
Implement `FunctionCaseFilter.process` in `sqlparse/filters/others.py`
Done

sqlparse/filters/others.py

Implement `FunctionCaseFilter.process` in `sqlparse/filters/others.py` | tests: 538 passed

Export `FunctionCaseFilter` in `sqlparse/filters/__init__.py`
Done

sqlparse/filters/__init__.py

Export `FunctionCaseFilter` in `sqlparse/filters/__init__.py` | tests: 538 passed

Add `function_case` validation and stack wiring in `sqlparse/formatter.py`
Done

sqlparse/formatter.py

Add `function_case` validation and stack wiring in `sqlparse/formatter.py` | tests: 538 passed

Add `--functions` / `-f` CLI option in `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--functions` / `-f` CLI option in `sqlparse/cli.py` | tests: 538 passed

Add regression tests for `function_case` functionality
Done

tests/test_function_case_regression.py

Add regression tests for `function_case` functionality | tests: 543 passed

Repository conventions used
Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:191 [index-bound] The `process` method in `FunctionCaseFilter` uses recursion on `stmt.get_sublists()` without checking if the current `stmt` is actually a `TokenList`. While `sql.Function` is a `TokenList`, the `stmt` passed to `process` might be a base `Token` if the caller is not careful, although `get_sublists` usually handles this. More importantly, the recursion `self.process(group)` is called on every group, but the `if isinstance(stmt, sql.Function)` check only applies to the top-level `stmt`. If a `Function` is nested inside another `TokenList` (like `Parenthesis`), it will be reached via `get_sublists()`, but the logic only processes it if the *current* `stmt` is a `Function`. This is correct for finding functions, but the recursion pattern is slightly inefficient as it calls `process` on every single sub-token group.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,32 @@
178
178
    def process(stmt):
179
179
        lines = split_unquoted_newlines(stmt)
180
180
        return '\n'.join(line.rstrip() for line in lines)
181
+
 
182
+
 
183
+
class FunctionCaseFilter:
184
+
    def __init__(self, case=None):
185
+
        self.case_func = getattr(str, case if case else 'upper')
186
+
 
187
+
    def process(self, stmt):
188
+
        if isinstance(stmt, sql.Function):
189
+
            self._process_function(stmt)
190
+
        for group in stmt.get_sublists():
191
+
            self.process(group)
192
+
        return stmt
193
+
 
194
+
    def _process_function(self, func):
195
+
        if not func.tokens:
196
+
            return
197
+
        name_token = func.tokens[0]
198
+
        if isinstance(name_token, sql.Identifier):
199
+
            leaves = list(name_token.flatten())
200
+
            if leaves:
201
+
                last_leaf = leaves[-1]
202
+
                if not last_leaf.value.strip().startswith('"'):
203
+
                    last_leaf.value = self.case_func(last_leaf.value)
204
+
        else:
205
+
            leaves = list(name_token.flatten())
206
+
            if leaves:
207
+
                last_leaf = leaves[-1]
208
+
                if not last_leaf.value.strip().startswith('"'):
209
+
                    last_leaf.value = self.case_func(last_leaf.value)
sqlparse/filters/__init__.py
@@ -21,6 +21,7 @@
21
21
    KeywordCaseFilter,
22
22
    TruncateStringFilter,
23
23
)
24
+
from sqlparse.filters.others import FunctionCaseFilter
24
25
 
25
26
__all__ = [
26
27
    'AlignedIndentFilter',
@@ -36,4 +37,5 @@
36
37
    'StripTrailingSemicolonFilter',
37
38
    'StripWhitespaceFilter',
38
39
    'TruncateStringFilter',
40
+
    'FunctionCaseFilter',
39
41
]
sqlparse/formatter.py
@@ -22,6 +22,10 @@
22
22
    if idcase not in [None, 'upper', 'lower', 'capitalize']:
23
23
        raise SQLParseError('Invalid value for identifier_case: '
24
24
                            f'{idcase!r}')
25
+
 
26
+
    fncase = options.get('function_case')
27
+
    if fncase not in [None, 'upper', 'lower', 'capitalize']:
28
+
        raise SQLParseError(f'Invalid value for function_case: {fncase!r}')
25
29
 
26
30
    ofrmt = options.get('output_format')
27
31
    if ofrmt not in [None, 'sql', 'python', 'php']:
@@ -150,6 +154,11 @@
150
154
        stack.preprocess.append(
151
155
            filters.IdentifierCaseFilter(options['identifier_case']))
152
156
 
157
+
    if options.get('function_case'):
158
+
        stack.enable_grouping()
159
+
        stack.stmtprocess.append(
160
+
            filters.FunctionCaseFilter(options['function_case']))
161
+
 
153
162
    if options.get('truncate_strings'):
154
163
        stack.preprocess.append(filters.TruncateStringFilter(
155
164
            width=options['truncate_strings'], char=options['truncate_char']))
sqlparse/cli.py
@@ -76,6 +76,14 @@
76
76
        dest='identifier_case',
77
77
        choices=_CASE_CHOICES,
78
78
        help='change case of identifiers, CHOICE is one of {}'.format(
79
+
            ', '.join(f'"{x}"' for x in _CASE_CHOICES)))
80
+
 
81
+
    group.add_argument(
82
+
        '-f', '--functions',
83
+
        metavar='CHOICE',
84
+
        dest='function_case',
85
+
        choices=_CASE_CHOICES,
86
+
        help='change case of functions, CHOICE is one of {}'.format(
79
87
            ', '.join(f'"{x}"' for x in _CASE_CHOICES)))
80
88
 
81
89
    group.add_argument(
tests/test_function_case_regression.py (tệp mới)
@@ -0,0 +1,59 @@
1
+
import pytest
2
+
import sqlparse
3
+
from sqlparse.exceptions import SQLParseError
4
+
from sqlparse.cli import main
5
+
 
6
+
 
7
+
def test_function_case_formatting():
8
+
    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
9
+
    formatted = sqlparse.format(
10
+
        sql,
11
+
        keyword_case="upper",
12
+
        identifier_case="lower",
13
+
        function_case="upper",
14
+
    )
15
+
    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
16
+
 
17
+
 
18
+
def test_schema_qualified_function_case():
19
+
    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
20
+
    formatted = sqlparse.format(
21
+
        sql,
22
+
        keyword_case="upper",
23
+
        identifier_case="lower",
24
+
        function_case="upper",
25
+
    )
26
+
    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
27
+
 
28
+
 
29
+
def test_double_quoted_function_name():
30
+
    sql = 'SELECT "myFunc"(col) FROM tbl'
31
+
    formatted = sqlparse.format(
32
+
        sql,
33
+
        keyword_case="upper",
34
+
        identifier_case="lower",
35
+
        function_case="upper",
36
+
    )
37
+
    assert formatted == 'SELECT "myFunc"(col) FROM tbl'
38
+
 
39
+
 
40
+
def test_invalid_function_case():
41
+
    with pytest.raises(SQLParseError) as excinfo:
42
+
        sqlparse.format("SELECT 1", function_case="invalid")
43
+
    assert "Invalid value for function_case: 'invalid'" in str(excinfo.value)
44
+
 
45
+
 
46
+
def test_cli_function_case(tmp_path, capsys):
47
+
    sql_file = tmp_path / "test.sql"
48
+
    sql_content = "select count(user_id) from users"
49
+
    sql_file.write_text(sql_content)
50
+
 
51
+
    # Test -f upper
52
+
    main(["-f", "upper", str(sql_file)])
53
+
    out, _ = capsys.readouterr()
54
+
    assert "COUNT(user_id)" in out
55
+
 
56
+
    # Test --functions lower
57
+
    main(["--functions", "lower", str(sql_file)])
58
+
    out, _ = capsys.readouterr()
59
+
    assert "count(user_id)" in out
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_02/readme.md); không tính là lượt này.
