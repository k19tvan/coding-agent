# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-adc69cf94a21ece908fd77f7`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-adc69cf94a21ece908fd77f7
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

Constraints
Validation of `strip_trailing_semicolon` must raise `SQLParseError` if not a boolean.
The semicolon removal must handle trailing comments correctly.
New tests must be in `tests/` and not edit existing test files.
Acceptance criteria
`sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True)` returns `"SELECT a, b FROM users"`.
`sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True)` returns `"SELECT 1 -- trailing comment"`.
Passing a non-boolean `strip_trailing_semicolon` raises `SQLParseError`.
CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
Plan steps
3 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments | tests: 538 passed

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option
Done

sqlparse/formatter.py

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for semicolon stripping and CLI integration
Failed

tests/test_strip_semicolon_regression.py

Regressions against the baseline: tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-adc69cf94a21ece908fd77f7/agent-ws-ecdk7p9c/repo-15-feature-001/.agent_memory/tasks/task-adc69cf94a21ece908fd77f7 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,26 @@
164
164
class StripTrailingSemicolonFilter:
165
165
 
166
166
    def process(self, stmt):
167
-
        while stmt.tokens and (stmt.tokens[-1].is_whitespace
168
-
                               or stmt.tokens[-1].value == ';'):
169
-
            stmt.tokens.pop()
170
-
        return stmt
167
+
            if not stmt.tokens:
168
+
                return stmt
169
+
 
170
+
            if stmt.tokens[-1].ttype in (T.Comment, sql.Comment):
171
+
                comment_idx = len(stmt.tokens) - 1
172
+
                while comment_idx > 0 and stmt.tokens[comment_idx - 1].ttype in (T.Comment, sql.Comment):
173
+
                    comment_idx -= 1
174
+
 
175
+
                stop = comment_idx
176
+
                start = stop
177
+
                while start > 0 and (stmt.tokens[start - 1].is_whitespace or stmt.tokens[start - 1].value == ';'):
178
+
                    start -= 1
179
+
 
180
+
                if start < stop:
181
+
                    stmt.tokens[start:stop] = [T.Token(T.Text, ' ')]
182
+
                return stmt
183
+
 
184
+
            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
185
+
                stmt.tokens.pop()
186
+
            return stmt
171
187
 
172
188
 
173
189
# ---------------------------
sqlparse/formatter.py
@@ -42,6 +42,12 @@
42
42
    if strip_ws not in [True, False]:
43
43
        raise SQLParseError('Invalid value for strip_whitespace: '
44
44
                            f'{strip_ws!r}')
45
+
 
46
+
    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)
47
+
    if strip_trailing_semicolon not in [True, False]:
48
+
        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '
49
+
                            f'{strip_trailing_semicolon!r}')
50
+
    options['strip_trailing_semicolon'] = strip_trailing_semicolon
45
51
 
46
52
    truncate_strings = options.get('truncate_strings')
47
53
    if truncate_strings is not None:
@@ -201,4 +207,6 @@
201
207
        if fltr is not None:
202
208
            stack.postprocess.append(fltr)
203
209
 
210
+
    if options.get('strip_trailing_semicolon'):
211
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
204
212
    return stack
sqlparse/cli.py
@@ -160,6 +160,12 @@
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
        '--strip-semicolon',
165
+
        dest='strip_trailing_semicolon',
166
+
        action='store_true',
167
+
        default=False,
168
+
        help='remove trailing semicolons')
163
169
    return parser
164
170
 
165
171
 
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
