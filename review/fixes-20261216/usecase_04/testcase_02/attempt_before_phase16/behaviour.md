# Kết quả mới · feature-002

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-2501f302fac264559a355d58`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-2501f302fac264559a355d58
New task

Implement a `function_case` formatting option and CLI flag to allow independent case control for SQL function names.
Completed
Constraints
`FunctionCaseFilter` must not alter quoted function names
It must not alter function arguments or schema prefixes in qualified calls
Invalid `function_case` values must raise `SQLParseError`
Acceptance criteria
`sqlparse.format(..., function_case='upper')` converts function names to uppercase while respecting `identifier_case` for other identifiers
Schema-qualified functions like `schema.FUNC()` have the function part cased but the schema part follows `identifier_case`
Double-quoted function names are preserved
CLI flag `-f` / `--functions` works correctly
Invalid `function_case` raises `SQLParseError`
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

Add `function_case` CLI option in `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `function_case` CLI option in `sqlparse/cli.py` | tests: 538 passed

Add regression tests for `function_case` functionality
Done

tests/test_function_case.py

Add regression tests for `function_case` functionality | tests: 544 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,29 @@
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
            name_part = stmt.tokens[0]
190
+
            leaves = list(name_part.flatten())
191
+
            target_leaf = None
192
+
            for i in range(len(leaves) - 1, -1, -1):
193
+
                leaf = leaves[i]
194
+
                if leaf.match(T.Punctuation, '.'):
195
+
                    continue
196
+
                if leaf.is_whitespace:
197
+
                    continue
198
+
                if not leaf.value.strip().startswith('"'):
199
+
                    target_leaf = leaf
200
+
                break
201
+
            if target_leaf:
202
+
                target_leaf.value = self.case_func(target_leaf.value)
203
+
 
204
+
        for group in stmt.get_sublists():
205
+
            self.process(group)
206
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
 
tests/test_function_case.py (tệp mới)
@@ -0,0 +1,70 @@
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
from sqlparse.cli import create_parser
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
def test_function_case_schema_qualified():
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
        identifier_case="lower",
21
+
        function_case="upper"
22
+
    )
23
+
    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
24
+
 
25
+
def test_function_case_quoted_names():
26
+
    sql = 'SELECT "myFunc"(col) FROM tbl'
27
+
    formatted = sqlparse.format(
28
+
        sql,
29
+
        function_case="upper"
30
+
    )
31
+
    assert '"myFunc"' in formatted
32
+
 
33
+
def test_function_case_invalid_option():
34
+
    with pytest.raises(SQLParseError) as excinfo:
35
+
        sqlparse.format("SELECT 1", function_case="invalid")
36
+
    assert "Invalid value for function_case: 'invalid'" in str(excinfo.value)
37
+
 
38
+
def test_cli_function_case(tmp_path):
39
+
    sql_file = tmp_path / "test.sql"
40
+
    sql_file.write_text("SELECT count(id) FROM users")
41
+
 
42
+
    # Test --functions upper
43
+
    from sqlparse.cli import main
44
+
    import sys
45
+
    from io import StringIO
46
+
 
47
+
    # We need to capture stdout to verify the result
48
+
    # Since main() prints to stdout, we can use capsys
49
+
    from sqlparse.cli import main
50
+
 
51
+
    # Using a more direct way to test CLI via parser if main is hard to capture
52
+
    parser = create_parser()
53
+
    args = parser.parse_args(['-f', 'upper', str(sql_file)])
54
+
    assert args.function_case == 'upper'
55
+
 
56
+
    args = parser.parse_args(['--functions', 'lower', str(sql_file)])
57
+
    assert args.function_case == 'lower'
58
+
 
59
+
def test_cli_function_case_integration(tmp_path, capsys):
60
+
    sql_file = tmp_path / "test.sql"
61
+
    sql_file.write_text("SELECT count(id) FROM users")
62
+
 
63
+
    from sqlparse.cli import main
64
+
    main([str(sql_file), '-f', 'upper'])
65
+
    out, _ = capsys.readouterr()
66
+
    assert "COUNT" in out
67
+
 
68
+
    main([str(sql_file), '-f', 'lower'])
69
+
    out, _ = capsys.readouterr()
70
+
    assert "count" in out
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_02/readme.md); không tính là lượt này.
