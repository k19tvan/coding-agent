# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-b1c4956b2ac676893b0f754d`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-b1c4956b2ac676893b0f754d
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_strip_semicolon::test_cli_strip_semicolon, tests.test_strip_semicolon::test_strip_trailing_semicolon_with_comment

Constraints
Validate `strip_trailing_semicolon` is a boolean in `sqlparse.formatter.validate_options`.
Ensure `StripTrailingSemicolonFilter` handles semicolons before trailing comments.
New tests must be in `tests/` and not modify existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) returns "SELECT a, b FROM users".
sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) returns "SELECT 1 -- trailing comment".
Passing a non-boolean value to `strip_trailing_semicolon` raises `SQLParseError`.
The CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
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

Add regression tests for semicolon stripping in `tests/test_strip_semicolon.py`
Failed

tests/test_strip_semicolon.py

Regressions against the baseline: tests.test_strip_semicolon::test_cli_strip_semicolon, tests.test_strip_semicolon::test_strip_trailing_semicolon_with_comment

Repository conventions used
Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-b1c4956b2ac676893b0f754d/agent-ws-uw17hh8d/repo-15-feature-001/.agent_memory/tasks/task-b1c4956b2ac676893b0f754d and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,31 @@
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
            has_comment = False
171
+
            if isinstance(stmt.tokens[-1], sql.Comment) or stmt.tokens[-1].ttype in T.Comment:
172
+
                has_comment = True
173
+
                comment = stmt.tokens.pop()
174
+
 
175
+
            if has_comment:
176
+
                idx = len(stmt.tokens) - 1
177
+
                while idx >= 0 and stmt.tokens[idx].is_whitespace:
178
+
                    idx -= 1
179
+
 
180
+
                if idx >= 0 and stmt.tokens[idx].value == ';':
181
+
                    ws_start = idx
182
+
                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:
183
+
                        ws_start -= 1
184
+
                    stmt.tokens[ws_start:idx + 1] = [sql.Token(T.Whitespace, ' ')]
185
+
 
186
+
                stmt.tokens.append(comment)
187
+
            else:
188
+
                while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
189
+
                    stmt.tokens.pop()
190
+
 
191
+
            return stmt
171
192
 
172
193
 
173
194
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
        raise SQLParseError('Invalid value for strip_trailing_semicolon: '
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
 
@@ -166,6 +172,9 @@
166
172
    if options.get('strip_whitespace') or options.get('reindent'):
167
173
        stack.enable_grouping()
168
174
        stack.stmtprocess.append(filters.StripWhitespaceFilter())
175
+
 
176
+
    if options.get('strip_trailing_semicolon'):
177
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
169
178
 
170
179
    if options.get('reindent'):
171
180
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
