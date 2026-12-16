# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-8aaf6e3ce1864ddc613f57fa`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-8aaf6e3ce1864ddc613f57fa
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_semicolon_stripping::test_cli_strip_semicolon, tests.test_semicolon_stripping::test_strip_trailing_semicolon_with_comment

Constraints
New tests must be in new files under `tests/`.
Existing tests must pass after every step.
Validation and use of the new option must be together in the same module.
The implementation must handle semicolons followed by trailing comments correctly.
Acceptance criteria
sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) returns "SELECT a, b FROM users".
sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True) returns "SELECT 1\n\nSELECT 2".
sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) returns "SELECT 1 -- trailing comment".
Passing a non-boolean strip_trailing_semicolon value raises SQLParseError.
The CLI flag --strip-semicolon correctly triggers the semicolon stripping behavior.
Plan steps
3 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments | tests: 538 passed

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option
Done

sqlparse/formatter.py

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for semicolon stripping in `tests/test_semicolon_stripping.py`
Failed

tests/test_semicolon_stripping.py

Regressions against the baseline: tests.test_semicolon_stripping::test_cli_strip_semicolon, tests.test_semicolon_stripping::test_strip_trailing_semicolon_with_comment

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-8aaf6e3ce1864ddc613f57fa/agent-ws-jwhsx4tk/repo-15-feature-001/.agent_memory/tasks/task-8aaf6e3ce1864ddc613f57fa and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,75 @@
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
            # Find the last non-comment, non-whitespace token
171
+
            last_content_idx = -1
172
+
            for i in range(len(stmt.tokens) - 1, -1, -1):
173
+
                token = stmt.tokens[i]
174
+
                if token.ttype in (T.Comment, T.Comment.SingleLine, T.Comment.Multiline) or token.is_group:
175
+
                    # Check if it's a comment group or a raw comment token
176
+
                    if token.ttype in (T.Comment, T.Comment.SingleLine, T.Comment.Multiline):
177
+
                        continue
178
+
                if not token.is_whitespace:
179
+
                    last_content_idx = i
180
+
                    break
181
+
 
182
+
            # If the statement ends with a comment, find the content before it
183
+
            if last_content_idx == -1:
184
+
                # All tokens are whitespace or comments
185
+
                return stmt
186
+
 
187
+
            # Check if there is a trailing comment
188
+
            trailing_comment_idx = -1
189
+
            for i in range(last_content_idx + 1, len(stmt.tokens)):
190
+
                token = stmt.tokens[i]
191
+
                if token.ttype in (T.Comment, T.Comment.SingleLine, T.Comment.Multiline):
192
+
                    trailing_comment_idx = i
193
+
                elif token.is_whitespace:
194
+
                    continue
195
+
                else:
196
+
                    break
197
+
 
198
+
            if trailing_comment_idx != -1:
199
+
                # We have a trailing comment. Look for a semicolon before it.
200
+
                # The semicolon might be preceded by whitespace.
201
+
                search_idx = trailing_comment_idx - 1
202
+
                while search_idx >= 0 and stmt.tokens[search_idx].is_whitespace:
203
+
                    search_idx -= 1
204
+
 
205
+
                if search_idx >= 0 and stmt.tokens[search_idx].value == ';':
206
+
                    # Found a semicolon. We need to remove the semicolon and any whitespace
207
+
                    # immediately preceding it, but leave one space before the comment.
208
+
                    # To preserve exactly one space, we find the start of the whitespace run
209
+
                    # before the semicolon.
210
+
                    ws_start = search_idx
211
+
                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:
212
+
                        ws_start -= 1
213
+
 
214
+
                    # The range to remove is [ws_start, trailing_comment_idx - 1]
215
+
                    # But we must ensure we don't remove the space that should exist
216
+
                    # between the content and the comment. 
217
+
                    # Actually, the spec says: "remove semicolon (and whitespace immediately before ;) 
218
+
                    # while preserving a single space before the trailing comment".
219
+
                    # Let's find the content token before the semicolon.
220
+
                    content_before_ws = ws_start - 1
221
+
                    if content_before_ws >= 0 and not stmt.tokens[content_before_ws].is_whitespace:
222
+
                        # Remove from ws_start to trailing_comment_idx - 1
223
+
                        # This leaves stmt.tokens[content_before_ws] and stmt.tokens[trailing_comment_idx]
224
+
                        # We need to insert a single whitespace token if one doesn't exist.
225
+
                        stmt.tokens[ws_start:trailing_comment_idx] = [T.Whitespace(None, ' ')]
226
+
                    else:
227
+
                        # This case shouldn't happen if last_content_idx is correct
228
+
                        stmt.tokens[ws_start:trailing_comment_idx] = []
229
+
                return stmt
230
+
 
231
+
            # No trailing comment, just strip trailing semicolons and whitespace
232
+
            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
233
+
                stmt.tokens.pop()
234
+
 
235
+
            return stmt
171
236
 
172
237
 
173
238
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
@@ -167,6 +173,10 @@
167
173
        stack.enable_grouping()
168
174
        stack.stmtprocess.append(filters.StripWhitespaceFilter())
169
175
 
176
+
    if options.get('strip_trailing_semicolon'):
177
+
        stack.enable_grouping()
178
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
179
+
 
170
180
    if options.get('reindent'):
171
181
        stack.enable_grouping()
172
182
        stack.stmtprocess.append(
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
