# Kết quả mới · feature-002

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-9e63afdcd8026bcba17a0d58`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-9e63afdcd8026bcba17a0d58
New task

Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names, including a new `function_case` option in `sqlparse.format()` and a corresponding CLI flag.
Needs approval

Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:201 [index-bound] The `FunctionCaseFilter.process` method modifies token values in-place during a recursive traversal. While it correctly identifies `sql.Function` nodes, it modifies `t.value` for tokens within the function's name identifier. If the same token is part of multiple structures or if the tree is traversed in a way that re-processes these tokens, it could lead to unexpected side effects. More importantly, the current implementation modifies the token's value directly, which is generally discouraged in `sqlparse` filters unless the token is intended to be permanently transformed in the tree. However, the immediate logic error is that `t.value = self.case_func(t.value)` might be applied to tokens that are not part of the function name if the `Identifier` logic is slightly off, though the current implementation attempts to skip the schema prefix.

Constraints
Function names inside double quotes must not be case-converted.
Schema prefixes in qualified function calls (e.g., `schema.func()`) must not be altered by the function case filter.
Function arguments inside parentheses must not be altered by the function case filter.
New tests must be placed in a new file under `tests/`.
Existing tests must pass after every step.
Acceptance criteria
sqlparse.format("select count(user_id) from users", keyword_case="upper", identifier_case="lower", function_case="upper") returns "SELECT COUNT(user_id) FROM users".
Schema-qualified functions like 'AppSchema.calc_total(x)' with function_case='upper' become 'appschema.CALC_TOTAL(x)' if identifier_case is 'lower'.
Double-quoted function names like '"myFunc"(col)' remain unchanged.
Invalid 'function_case' values raise a SQLParseError.
The CLI flag `-f` or `--functions` correctly applies the function case filter.
Plan steps
5 of 5 done
Implement FunctionCaseFilter in sqlparse/filters/others.py
Done

sqlparse/filters/others.py

Implement FunctionCaseFilter in sqlparse/filters/others.py | tests: 538 passed

Export FunctionCaseFilter in sqlparse/filters/__init__.py
Done

sqlparse/filters/__init__.py

Export FunctionCaseFilter in sqlparse/filters/__init__.py | tests: 538 passed

Update sqlparse/formatter.py to validate and use function_case option
Done

sqlparse/formatter.py

Update sqlparse/formatter.py to validate and use function_case option | tests: 538 passed

Add function_case option to sqlparse/cli.py
Done

sqlparse/cli.py

Add function_case option to sqlparse/cli.py | tests: 538 passed

Add regression tests for function_case functionality
Done

tests/test_function_case_regression.py

Add regression tests for function_case functionality | tests: 543 passed

Repository conventions used
Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:201 [index-bound] The `FunctionCaseFilter.process` method modifies token values in-place during a recursive traversal. While it correctly identifies `sql.Function` nodes, it modifies `t.value` for tokens within the function's name identifier. If the same token is part of multiple structures or if the tree is traversed in a way that re-processes these tokens, it could lead to unexpected side effects. More importantly, the current implementation modifies the token's value directly, which is generally discouraged in `sqlparse` filters unless the token is intended to be permanently transformed in the tree. However, the immediate logic error is that `t.value = self.case_func(t.value)` might be applied to tokens that are not part of the function name if the `Identifier` logic is slightly off, though the current implementation attempts to skip the schema prefix.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,31 @@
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
        if case is None:
186
+
            case = 'upper'
187
+
        self.case_func = getattr(str, case)
188
+
 
189
+
    def process(self, stmt):
190
+
        if isinstance(stmt, sql.Function):
191
+
            name_token = stmt.tokens[0]
192
+
            if isinstance(name_token, sql.Identifier):
193
+
                dot_idx = None
194
+
                for i, t in enumerate(name_token.tokens):
195
+
                    if t.match(T.Punctuation, '.'):
196
+
                        dot_idx = i
197
+
                start_idx = dot_idx + 1 if dot_idx is not None else 0
198
+
                for i in range(start_idx, len(name_token.tokens)):
199
+
                    t = name_token.tokens[i]
200
+
                    if not t.value.strip().startswith('"'):
201
+
                        t.value = self.case_func(t.value)
202
+
            else:
203
+
                if not name_token.value.strip().startswith('"'):
204
+
                    name_token.value = self.case_func(name_token.value)
205
+
 
206
+
        for group in stmt.get_sublists():
207
+
            self.process(group)
208
+
        return stmt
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
@@ -160,6 +160,13 @@
160
160
        default='utf-8',
161
161
        help='Specify the input encoding (default utf-8)')
162
162
 
163
+
    group.add_argument(
164
+
        '-f', '--functions',
165
+
        metavar='CHOICE',
166
+
        dest='function_case',
167
+
        choices=_CASE_CHOICES,
168
+
        help='change case of functions, CHOICE is one of {}'.format(
169
+
            ', '.join(f'"{x}"' for x in _CASE_CHOICES)))
163
170
    return parser
164
171
 
165
172
 
tests/test_function_case_regression.py (tệp mới)
@@ -0,0 +1,54 @@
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
def test_function_case_formatting():
7
+
    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
8
+
    formatted = sqlparse.format(
9
+
        sql,
10
+
        keyword_case="upper",
11
+
        identifier_case="lower",
12
+
        function_case="upper"
13
+
    )
14
+
    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
15
+
 
16
+
def test_schema_qualified_function_case():
17
+
    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
18
+
    formatted = sqlparse.format(
19
+
        sql,
20
+
        keyword_case="upper",
21
+
        identifier_case="lower",
22
+
        function_case="upper"
23
+
    )
24
+
    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
25
+
 
26
+
def test_double_quoted_function_name():
27
+
    sql = 'SELECT "myFunc"(col) FROM tbl'
28
+
    formatted = sqlparse.format(
29
+
        sql,
30
+
        keyword_case="upper",
31
+
        identifier_case="lower",
32
+
        function_case="upper"
33
+
    )
34
+
    assert '"myFunc"' in formatted
35
+
 
36
+
def test_invalid_function_case():
37
+
    with pytest.raises(SQLParseError):
38
+
        sqlparse.format("select count(x) from y", function_case="invalid")
39
+
 
40
+
def test_cli_function_case(tmp_path, capsys):
41
+
    # Since main() usually prints to stdout and might exit, 
42
+
    # we test the parser behavior via main if possible, 
43
+
    # but main() in sqlparse.cli is designed for CLI.
44
+
    # We'll simulate the CLI call.
45
+
    from sqlparse.cli import create_parser
46
+
    parser = create_parser()
47
+
 
48
+
    args = ["-f", "upper", "select count(x) from y"]
49
+
    parsed = parser.parse_args(args)
50
+
    assert parsed.function_case == "upper"
51
+
 
52
+
    args = ["--functions", "lower", "select count(x) from y"]
53
+
    parsed = parser.parse_args(args)
54
+
    assert parsed.function_case == "lower"
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_02/readme.md); không tính là lượt này.
