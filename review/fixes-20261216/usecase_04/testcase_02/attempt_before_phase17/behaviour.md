# Kết quả mới · feature-002

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-06e52750df59c1bf39ddc62d`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-06e52750df59c1bf39ddc62d
New task

Implement a `function_case` formatting option and CLI flag to allow independent case control for SQL function names.
Failed

Step S5: Regressions against the baseline: tests.test_function_case::test_cli_function_case, tests.test_function_case::test_cli_function_case_choices

Constraints
Function names in double quotes must not be case-converted.
Schema prefixes in qualified function calls must not be case-converted by the function filter.
Function arguments inside parentheses must not be altered by the function filter.
New tests must be placed in new files under `tests/`.
The implementation must not break existing functionality.
Acceptance criteria
sqlparse.format(..., function_case='upper') converts function names to uppercase.
Double-quoted function names remain unchanged.
Schema-qualified functions (e.g., `schema.FUNC()`) only change the function part, not the schema part.
Invalid `function_case` values raise `SQLParseError`.
The CLI flag `-f` or `--functions` correctly applies the case transformation.
Plan steps
4 of 5 done
Implement `FunctionCaseFilter.process` in `sqlparse/filters/others.py`
Done

sqlparse/filters/others.py

Implement `FunctionCaseFilter.process` in `sqlparse/filters/others.py` | tests: 538 passed

Export `FunctionCaseFilter` in `sqlparse/filters/__init__.py`
Done

sqlparse/filters/__init__.py

Export `FunctionCaseFilter` in `sqlparse/filters/__init__.py` | tests: 538 passed

Update `sqlparse/formatter.py` to validate and wire `function_case` option
Done

sqlparse/formatter.py

Update `sqlparse/formatter.py` to validate and wire `function_case` option | tests: 538 passed

Add `--functions` / `-f` flag to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--functions` / `-f` flag to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for `function_case` functionality
Failed

tests/test_function_case.py

Regressions against the baseline: tests.test_function_case::test_cli_function_case, tests.test_function_case::test_cli_function_case_choices

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-06e52750df59c1bf39ddc62d/agent-ws-rnuvxzt0/repo-16-feature-002/.agent_memory/tasks/task-06e52750df59c1bf39ddc62d and fix manually; unfinished steps: S5
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,19 @@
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
                for leaf in leaves:
192
+
                    if not leaf.value.strip().startswith('"'):
193
+
                        leaf.value = self.case_func(leaf.value)
194
+
            for sgroup in stmt.get_sublists():
195
+
                self.process(sgroup)
196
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
 
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_02/readme.md); không tính là lượt này.
