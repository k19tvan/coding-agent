# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-d6238454e66e2c24548461d4`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-d6238454e66e2c24548461d4
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Completed
Constraints
Validate `strip_trailing_semicolon` is a boolean in `validate_options`.
Ensure `StripTrailingSemicolonFilter` handles semicolons before trailing comments.
New tests must be in `tests/` and not modify existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) returns "SELECT a, b FROM users".
sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) returns "SELECT 1 -- trailing comment".
Passing a non-boolean value to `strip_trailing_semicolon` raises `SQLParseError`.
The CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
Plan steps
4 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments | tests: 538 passed

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` in `sqlparse/formatter.py`
Done

sqlparse/formatter.py

Update `sqlparse.formatter.validate_options` and `sqlparse.formatter.build_filter_stack` in `sqlparse/formatter.py` | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser` in `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse.cli.create_parser` in `sqlparse/cli.py` | tests: 538 passed

Add regression tests for `strip_trailing_semicolon` in `tests/test_strip_semicolon_regressions.py`
Done

tests/test_strip_semicolon_regressions.py

Add regression tests for `strip_trailing_semicolon` in `tests/test_strip_semicolon_regressions.py` | tests: 543 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,8 +164,49 @@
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
        comment_idx = -1
169
+
        for i in range(len(stmt.tokens) - 1, -1, -1):
170
+
            if stmt.tokens[i].ttype in T.Comment:
171
+
                comment_idx = i
172
+
                break
173
+
            elif not stmt.tokens[i].is_whitespace:
174
+
                break
175
+
 
176
+
        if comment_idx != -1:
177
+
            # Look for a semicolon before the comment
178
+
            # We need to find the semicolon and any whitespace immediately before it,
179
+
            # and any whitespace between the semicolon and the comment.
180
+
            # The goal is to replace that whole segment with a single space.
181
+
 
182
+
            # 1. Find the semicolon index by looking backwards from the comment
183
+
            semi_idx = -1
184
+
            for i in range(comment_idx - 1, -1, -1):
185
+
                if stmt.tokens[i].value == ';':
186
+
                    semi_idx = i
187
+
                    break
188
+
                elif not stmt.tokens[i].is_whitespace:
189
+
                    break
190
+
 
191
+
            if semi_idx != -1:
192
+
                # 2. Find the start of the whitespace preceding the semicolon
193
+
                ws_before_start = semi_idx
194
+
                while ws_before_start > 0 and stmt.tokens[ws_before_start - 1].is_whitespace:
195
+
                    ws_before_start -= 1
196
+
 
197
+
                # 3. Find the end of the whitespace following the semicolon (before the comment)
198
+
                ws_after_end = semi_idx + 1
199
+
                while ws_after_end < comment_idx and stmt.tokens[ws_after_end].is_whitespace:
200
+
                    ws_after_end += 1
201
+
 
202
+
                # Replace the entire range [ws_before_start, ws_after_end) with a single space
203
+
                # This removes the semicolon and all surrounding whitespace, then adds one space.
204
+
                stmt.tokens[ws_before_start:ws_after_end] = [sql.Token(T.Whitespace, ' ')]
205
+
                # Update comment_idx because the list changed
206
+
                comment_idx = ws_before_start + 1
207
+
 
208
+
        # Standard trailing semicolon/whitespace removal
209
+
        while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
169
210
            stmt.tokens.pop()
170
211
        return stmt
171
212
 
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
 
tests/test_strip_semicolon_regressions.py (tệp mới)
@@ -0,0 +1,33 @@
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
    # Note: reindent=True adds newlines. 
11
+
    # The spec says: returns "SELECT 1\n\nSELECT 2"
12
+
    # sqlparse.format with reindent=True usually produces specific spacing.
13
+
    # We follow the spec's exact expected output.
14
+
    result = sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True)
15
+
    assert result == "SELECT 1\n\nSELECT 2"
16
+
 
17
+
def test_strip_trailing_semicolon_with_comment():
18
+
    assert sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) == "SELECT 1 -- trailing comment"
19
+
 
20
+
def test_strip_trailing_semicolon_invalid_option():
21
+
    with pytest.raises(SQLParseError):
22
+
        sqlparse.format("SELECT 1;", strip_trailing_semicolon="yes")
23
+
 
24
+
def test_cli_strip_semicolon(tmp_path, capsys):
25
+
    sql_file = tmp_path / "test.sql"
26
+
    sql_file.write_text("SELECT 1; -- comment")
27
+
 
28
+
    # Running main with --strip-semicolon
29
+
    main(["--strip-semicolon", str(sql_file)])
30
+
 
31
+
    out, _ = capsys.readouterr()
32
+
    # The CLI output usually includes a newline at the end
33
+
    assert "SELECT 1 -- comment" in out
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
