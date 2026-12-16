# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-4e593b9ef36f46baab3a96d1`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-4e593b9ef36f46baab3a96d1
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

Constraints
Validate `strip_trailing_semicolon` is a boolean in `sqlparse.formatter.validate_options`.
Ensure `StripTrailingSemicolonFilter` handles semicolons before trailing comments.
New tests must be in `tests/` and not edit existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format('SELECT a, b FROM users;', strip_trailing_semicolon=True) returns 'SELECT a, b FROM users'.
sqlparse.format('SELECT 1; -- trailing comment', strip_trailing_semicolon=True) returns 'SELECT 1 -- trailing comment'.
Passing a non-boolean value to `strip_trailing_semicolon` raises `SQLParseError`.
The CLI `--strip-semicolon` flag correctly applies the formatting option.
Plan steps
3 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments | tests: 538 passed

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` to support `strip_trailing_semicolon`
Done

sqlparse/formatter.py

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` to support `strip_trailing_semicolon` | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser` | tests: 538 passed

Add regression tests for `strip_trailing_semicolon` functionality
Failed

tests/test_strip_semicolon_regression.py

Regressions against the baseline: tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-4e593b9ef36f46baab3a96d1/agent-ws-m25prbkj/repo-15-feature-001/.agent_memory/tasks/task-4e593b9ef36f46baab3a96d1 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,59 @@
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
                # Identify the last non-whitespace token
171
+
                last_non_ws_idx = -1
172
+
                for i in range(len(stmt.tokens) - 1, -1, -1):
173
+
                    if not stmt.tokens[i].is_whitespace:
174
+
                        last_non_ws_idx = i
175
+
                        break
176
+
 
177
+
                if last_non_ws_idx == -1:
178
+
                    # Only whitespace or empty
179
+
                    stmt.tokens.clear()
180
+
                    return stmt
181
+
 
182
+
                last_token = stmt.tokens[last_non_ws_idx]
183
+
                is_comment = isinstance(last_token, sql.Comment) or last_token.ttype in (T.Comment, T.Comment.Multiline, T.Comment.Single)
184
+
 
185
+
                if is_comment:
186
+
                    # Look for a semicolon before the comment
187
+
                    semicolon_idx = -1
188
+
                    search_idx = last_non_ws_idx - 1
189
+
                    while search_idx >= 0:
190
+
                        if stmt.tokens[search_idx].value == ';':
191
+
                            semicolon_idx = search_idx
192
+
                            break
193
+
                        elif not stmt.tokens[search_idx].is_whitespace:
194
+
                            break
195
+
                        search_idx -= 1
196
+
 
197
+
                    if semicolon_idx != -1:
198
+
                        # Find the start of the whitespace run before the semicolon
199
+
                        ws_start_idx = semicolon_idx
200
+
                        while ws_start_idx > 0 and stmt.tokens[ws_start_idx - 1].is_whitespace:
201
+
                            ws_start_idx -= 1
202
+
 
203
+
                        # Find the start of the content before the whitespace
204
+
                        content_end_idx = ws_start_idx
205
+
                        while content_end_idx > 0 and stmt.tokens[content_end_idx - 1].is_whitespace:
206
+
                            content_end_idx -= 1
207
+
 
208
+
                        # The span to remove is [content_end_idx, semicolon_idx + 1]
209
+
                        # We replace it with a single space token if there is a token before it
210
+
                        if content_end_idx > 0:
211
+
                            stmt.tokens[content_end_idx : semicolon_idx + 1] = [sql.Token(T.Whitespace, ' ')]
212
+
                        else:
213
+
                            stmt.tokens[content_end_idx : semicolon_idx + 1] = []
214
+
 
215
+
                # Standard trailing semicolon/whitespace removal for the end of the statement
216
+
                while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
217
+
                    stmt.tokens.pop()
218
+
 
219
+
                return stmt
171
220
 
172
221
 
173
222
# ---------------------------
sqlparse/formatter.py
@@ -131,6 +131,12 @@
131
131
            raise SQLParseError('right_margin requires an integer > 10')
132
132
    options['right_margin'] = right_margin
133
133
 
134
+
    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)
135
+
    if strip_trailing_semicolon not in [True, False]:
136
+
        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '
137
+
                            f'{strip_trailing_semicolon!r}')
138
+
    options['strip_trailing_semicolon'] = strip_trailing_semicolon
139
+
 
134
140
    return options
135
141
 
136
142
 
@@ -162,6 +168,10 @@
162
168
    if options.get('strip_comments'):
163
169
        stack.enable_grouping()
164
170
        stack.stmtprocess.append(filters.StripCommentsFilter())
171
+
 
172
+
    if options.get('strip_trailing_semicolon'):
173
+
        stack.enable_grouping()
174
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
165
175
 
166
176
    if options.get('strip_whitespace') or options.get('reindent'):
167
177
        stack.enable_grouping()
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
        help='strip trailing semicolons')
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
