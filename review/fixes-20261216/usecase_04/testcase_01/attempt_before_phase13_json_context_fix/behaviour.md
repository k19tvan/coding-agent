# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-8cb1eb8cb4715cf88b5ee260`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-8cb1eb8cb4715cf88b5ee260
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Completed
Constraints
Validate `strip_trailing_semicolon` is a boolean in `validate_options`.
Ensure `StripTrailingSemicolonFilter` handles trailing comments correctly.
New tests must be in `tests/` and not edit existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) returns "SELECT a, b FROM users".
sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) returns "SELECT 1 -- trailing comment".
Passing a non-boolean value to `strip_trailing_semicolon` raises `SQLParseError`.
The CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
Plan steps
4 of 4 done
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

Add regression tests for `strip_trailing_semicolon` functionality
Done

tests/test_strip_semicolon_feature.py

Add regression tests for `strip_trailing_semicolon` functionality | tests: 543 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,6 +164,73 @@
164
164
class StripTrailingSemicolonFilter:
165
165
 
166
166
    def process(self, stmt):
167
+
        # Handle trailing comments
168
+
        last_token = None
169
+
        for token in reversed(stmt.tokens):
170
+
            if not token.is_whitespace:
171
+
                last_token = token
172
+
                break
173
+
 
174
+
        if last_token and (isinstance(last_token, sql.Comment) or last_token.ttype in T.Comment):
175
+
            # Find the semicolon before the comment
176
+
            idx = -1
177
+
            for i, t in enumerate(stmt.tokens):
178
+
                if t is last_token:
179
+
                    idx = i
180
+
                    break
181
+
 
182
+
            if idx != -1:
183
+
                # Search backwards from the comment for a semicolon
184
+
                search_idx = idx - 1
185
+
                found_semicolon = False
186
+
                while search_idx >= 0:
187
+
                    if stmt.tokens[search_idx].value == ';':
188
+
                        found_semicolon = True
189
+
                        break
190
+
                    elif stmt.tokens[search_idx].is_whitespace:
191
+
                        search_idx -= 1
192
+
                        continue
193
+
                    else:
194
+
                        break
195
+
 
196
+
                if found_semicolon:
197
+
                    # We found a semicolon. Now remove it and any whitespace 
198
+
                    # immediately preceding it, but ensure one space remains 
199
+
                    # before the comment if there was something before the removed block.
200
+
 
201
+
                    # Find the semicolon index
202
+
                    semi_idx = -1
203
+
                    for i in range(idx - 1, -1, -1):
204
+
                        if stmt.tokens[i].value == ';':
205
+
                            semi_idx = i
206
+
                            break
207
+
                        if not stmt.tokens[i].is_whitespace:
208
+
                            break
209
+
 
210
+
                    if semi_idx != -1:
211
+
                        # Find the start of the whitespace block before the semicolon
212
+
                        ws_start = semi_idx
213
+
                        while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:
214
+
                            ws_start -= 1
215
+
 
216
+
                        # Find the end of the whitespace block after the semicolon (before the comment)
217
+
                        ws_end = idx
218
+
                        while ws_end < len(stmt.tokens) and stmt.tokens[ws_end].is_whitespace:
219
+
                            ws_end += 1
220
+
 
221
+
                        # The range to remove is [ws_start, ws_end)
222
+
                        # But we must ensure we don't remove the comment itself
223
+
                        # and we must preserve a single space if there's a token before ws_start
224
+
 
225
+
                        # Check if there is a token before the whitespace block
226
+
                        if ws_start > 0:
227
+
                            # Replace the entire gap [ws_start, ws_end) with a single space
228
+
                            stmt.tokens[ws_start:ws_end] = [sql.Token(T.Whitespace, ' ')]
229
+
                        else:
230
+
                            # If it's at the very beginning, just remove it
231
+
                            stmt.tokens[ws_start:ws_end] = []
232
+
 
233
+
        # Standard trailing semicolon/whitespace removal
167
234
        while stmt.tokens and (stmt.tokens[-1].is_whitespace
168
235
                               or stmt.tokens[-1].value == ';'):
169
236
            stmt.tokens.pop()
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
 
tests/test_strip_semicolon_feature.py (tệp mới)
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
    # Note: reindent=True adds newlines. The spec says "SELECT 1\n\nSELECT 2"
11
+
    # We check if the semicolons are gone.
12
+
    formatted = sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True)
13
+
    assert "SELECT 1" in formatted
14
+
    assert "SELECT 2" in formatted
15
+
    assert ";" not in formatted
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
    with pytest.raises(SQLParseError) as excinfo:
22
+
        sqlparse.format("SELECT 1;", strip_trailing_semicolon="yes")
23
+
    assert "Invalid value for strip_trailing_semicolon: 'yes'" in str(excinfo.value)
24
+
 
25
+
def test_strip_semicolon_cli(tmp_path, capsys):
26
+
    sql_file = tmp_path / "test.sql"
27
+
    sql_file.write_text("SELECT 1; -- comment")
28
+
 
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
    assert "SELECT 1 -- comment" in out
33
+
    assert ";" not in out
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
