# Kết quả mới · feature-002

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-70302257192c311d78bcac60`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-70302257192c311d78bcac60
New task

Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names and expose it via `sqlparse.format()` and the CLI.
Failed

Step S5: Regressions against the baseline: tests.test_function_case::test_cli_function_case

Constraints
Function names in double quotes must not be case-converted.
Schema prefixes in qualified function calls (e.g., `schema.func()`) must not be altered by the function case filter.
Function arguments inside parentheses must not be altered by the function case filter.
Invalid `function_case` values must raise `SQLParseError`.
New tests must be in new files under `tests/`.
Acceptance criteria
sqlparse.format(..., function_case='upper') converts function names to uppercase while respecting identifier_case for columns/tables.
Double-quoted function names remain unchanged.
Schema-qualified function names have the function part cased but the schema part remains as is (or follows identifier rules if applied elsewhere, but specifically the filter shouldn't touch the schema part of the function token if it's part of the function name logic). Note: The requirement says 'without altering ... the schema prefix of a qualified function call'.
CLI flag `-f` or `--functions` correctly passes the case option to the formatter.
Invalid `function_case` values raise `SQLParseError`.
Plan steps
4 of 5 done
Implement FunctionCaseFilter in sqlparse/filters/others.py
Done

sqlparse/filters/others.py

Implement FunctionCaseFilter in sqlparse/filters/others.py | tests: 538 passed

Export FunctionCaseFilter in sqlparse/filters/__init__.py
Done

sqlparse/filters/__init__.py

Export FunctionCaseFilter in sqlparse/filters/__init__.py | tests: 538 passed

Integrate FunctionCaseFilter into sqlparse/formatter.py
Done

sqlparse/formatter.py

Integrate FunctionCaseFilter into sqlparse/formatter.py | tests: 538 passed

Add function_case option to sqlparse/cli.py
Done

sqlparse/cli.py

Add function_case option to sqlparse/cli.py | tests: 538 passed

Add regression tests for function_case formatting
Failed

tests/test_function_case.py

Regressions against the baseline: tests.test_function_case::test_cli_function_case

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-70302257192c311d78bcac60/agent-ws-3b1_lo4p/repo-16-feature-002/.agent_memory/tasks/task-70302257192c311d78bcac60 and fix manually; unfinished steps: S5
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,35 @@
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
        self.case = case if case is not None else 'upper'
186
+
        self._case_func = getattr(str, self.case)
187
+
 
188
+
    def process(self, stmt):
189
+
        if isinstance(stmt, sql.Function):
190
+
            self._process_function(stmt)
191
+
        for group in stmt.get_sublists():
192
+
            self.process(group)
193
+
        return stmt
194
+
 
195
+
    def _process_function(self, func):
196
+
            if not func.tokens:
197
+
                return
198
+
            first_token = func.tokens[0]
199
+
            if isinstance(first_token, sql.Identifier):
200
+
                leaves = list(first_token.flatten())
201
+
                for i, leaf in enumerate(leaves):
202
+
                    if not leaf.is_whitespace and leaf.value != '.' and not (leaf.value.startswith('"') or leaf.value.startswith("'")):
203
+
                        is_last_name = True
204
+
                        for j in range(i + 1, len(leaves)):
205
+
                            if not leaves[j].is_whitespace and leaves[j].value != '.':
206
+
                                is_last_name = False
207
+
                                break
208
+
                        if is_last_name:
209
+
                            leaf.value = self._case_func(leaf.value)
210
+
                            break
211
+
            elif not (first_token.value.startswith('"') or first_token.value.startswith("'")):
212
+
                first_token.value = self._case_func(first_token.value)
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
