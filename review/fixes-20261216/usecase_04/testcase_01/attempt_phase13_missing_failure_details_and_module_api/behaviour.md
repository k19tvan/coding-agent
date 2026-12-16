# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-b4cad6dca59f560010203b6d`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-b4cad6dca59f560010203b6d
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.
Completed
Constraints
Raise `SQLParseError` if `strip_trailing_semicolon` is not a boolean.
Preserve a single space before trailing comments when stripping semicolons.
Ensure existing tests pass after each step.
Acceptance criteria
`sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True)` returns `"SELECT a, b FROM users"`.
`sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True)` returns `"SELECT 1 -- trailing comment"`.
Passing a non-boolean `strip_trailing_semicolon` raises `SQLParseError`.
CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
Plan steps
4 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments and whitespace
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments and whitespace | tests: 538 passed

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` to support `strip_trailing_semicolon`
Done

sqlparse/formatter.py

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` to support `strip_trailing_semicolon` | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser` | tests: 538 passed

Add regression tests for `strip_trailing_semicolon` functionality
Done

tests/test_strip_semicolon_regression.py

Add regression tests for `strip_trailing_semicolon` functionality | tests: 543 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,8 +164,58 @@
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
167
+
        # Handle trailing comments
168
+
        last_comment_idx = None
169
+
        for i, token in enumerate(stmt.tokens):
170
+
            if isinstance(token, sql.Comment) or token.ttype in T.Comment:
171
+
                last_comment_idx = i
172
+
 
173
+
        if last_comment_idx is not None:
174
+
            # Check if there is a semicolon before the comment
175
+
            # We look for a semicolon in the tokens preceding the comment
176
+
            # (ignoring whitespace)
177
+
            idx = last_comment_idx - 1
178
+
            found_semicolon = False
179
+
            semicolon_idx = -1
180
+
            while idx >= 0:
181
+
                if stmt.tokens[idx].value == ';':
182
+
                    found_semicolon = True
183
+
                    semicolon_idx = idx
184
+
                    break
185
+
                elif not stmt.tokens[idx].is_whitespace:
186
+
                    break
187
+
                idx -= 1
188
+
 
189
+
            if found_semicolon:
190
+
                # Find the range of tokens to remove: from the last non-whitespace
191
+
                # token before the semicolon up to the token before the comment.
192
+
                # We want to replace this whole gap with a single space.
193
+
 
194
+
                # 1. Find the last non-whitespace token before the semicolon
195
+
                prev_non_ws_idx = semicolon_idx - 1
196
+
                while prev_non_ws_idx >= 0 and stmt.tokens[prev_non_ws_idx].is_whitespace:
197
+
                    prev_non_ws_idx -= 1
198
+
 
199
+
                # 2. Find the first non-whitespace token after the semicolon but before the comment
200
+
                next_non_ws_idx = semicolon_idx + 1
201
+
                while next_non_ws_idx < last_comment_idx and stmt.tokens[next_non_ws_idx].is_whitespace:
202
+
                    next_non_ws_idx += 1
203
+
 
204
+
                # The gap to replace is from (prev_non_ws_idx + 1) to (last_comment_idx - 1)
205
+
                # This covers all whitespace and the semicolon itself.
206
+
                start_replace = prev_non_ws_idx + 1
207
+
                end_replace = last_comment_idx
208
+
 
209
+
                # If there is content before the gap, insert a single space
210
+
                if start_replace < end_replace:
211
+
                    replacement = [sql.Token(T.Whitespace, ' ')]
212
+
                else:
213
+
                    replacement = []
214
+
 
215
+
                stmt.tokens[start_replace:end_replace] = replacement
216
+
 
217
+
        # Standard trailing semicolon/whitespace removal
218
+
        while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
169
219
            stmt.tokens.pop()
170
220
        return stmt
171
221
 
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
        help='remove trailing semicolons')
163
169
    return parser
164
170
 
165
171
 
tests/test_strip_semicolon_regression.py (tệp mới)
@@ -0,0 +1,32 @@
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
def test_strip_trailing_semicolon_basic():
7
+
    assert sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) == "SELECT a, b FROM users"
8
+
 
9
+
def test_strip_trailing_semicolon_multiple():
10
+
    # Note: reindent=True adds newlines between statements
11
+
    result = sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True)
12
+
    assert result == "SELECT 1\n\nSELECT 2"
13
+
 
14
+
def test_strip_trailing_semicolon_with_comment():
15
+
    assert sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) == "SELECT 1 -- trailing comment"
16
+
 
17
+
def test_strip_trailing_semicolon_invalid_option():
18
+
    with pytest.raises(SQLParseError) as excinfo:
19
+
        sqlparse.format("SELECT 1;", strip_trailing_semicolon="yes")
20
+
    assert str(excinfo.value) == "Invalid value for strip_trailing_semicolon: 'yes'"
21
+
 
22
+
def test_cli_strip_semicolon(tmp_path, capsys):
23
+
    sql_file = tmp_path / "test.sql"
24
+
    sql_file.write_text("SELECT 1; -- comment")
25
+
 
26
+
    main(["--strip-semicolon", str(sql_file)])
27
+
 
28
+
    out, _ = capsys.readouterr()
29
+
    # sqlparse.cli.main prints to stdout. 
30
+
    # The output depends on default formatting, but semicolon should be gone.
31
+
    assert "SELECT 1 -- comment" in out
32
+
    assert ";" not in out.split("--")[0]
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
