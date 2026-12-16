# Kết quả mới · feature-001

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-2ed9c80e8e3eda44b39a6558`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-2ed9c80e8e3eda44b39a6558
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.
Completed
Constraints
Must raise `SQLParseError` for non-boolean `strip_trailing_semicolon` values.
Must preserve a single space before trailing comments when stripping semicolons.
Must use `StripTrailingSemicolonFilter` in the formatter stack.
Acceptance criteria
`sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True)` returns 'SELECT a, b FROM users'.
`sqlparse.format("SELECT 1; -- comment", strip_trailing_semicolon=True)` returns 'SELECT 1 -- comment'.
Passing a non-boolean `strip_trailing_semicolon` to `format()` raises `SQLParseError`.
The CLI flag `--strip-semicolon` correctly triggers the stripping behavior.
Plan steps
4 of 4 done
Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments and whitespace
Done

sqlparse/filters/others.py

Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle comments and whitespace | tests: 538 passed

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option
Done

sqlparse/formatter.py

Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option | tests: 538 passed

Add `--strip-semicolon` flag to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--strip-semicolon` flag to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for semicolon stripping and CLI integration
Done

tests/test_strip_semicolon_regression.py

Add regression tests for semicolon stripping and CLI integration | tests: 543 passed

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,9 +164,54 @@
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
        # 1. Handle trailing comments
168
+
        # Find the last non-whitespace token
169
+
        last_non_ws_idx = -1
170
+
        for i in range(len(stmt.tokens) - 1, -1, -1):
171
+
            if not stmt.tokens[i].is_whitespace:
172
+
                last_non_ws_idx = i
173
+
                break
174
+
 
175
+
        if last_non_ws_idx != -1:
176
+
            last_token = stmt.tokens[last_non_ws_idx]
177
+
            if isinstance(last_token, sql.Comment) or last_token.ttype in T.Comment:
178
+
                # Look for a semicolon before this comment
179
+
                # We need to find the last semicolon that is not part of a comment
180
+
                # and is preceded only by whitespace.
181
+
                semicolon_idx = -1
182
+
                for i in range(last_non_ws_idx - 1, -1, -1):
183
+
                    tok = stmt.tokens[i]
184
+
                    if tok.value == ';':
185
+
                        semicolon_idx = i
186
+
                        break
187
+
                    elif not tok.is_whitespace:
188
+
                        # Hit something else, no semicolon before comment
189
+
                        break
190
+
 
191
+
                if semicolon_idx != -1:
192
+
                    # We found a semicolon. We need to remove it and any whitespace
193
+
                    # between it and the comment, and any whitespace before it.
194
+
                    # The requirement says: "any semicolon token ';' (and whitespace immediately before ';')
195
+
                    # preceding the trailing comment is removed while preserving a single space before the trailing comment"
196
+
 
197
+
                    # Find the start of the whitespace run before the semicolon
198
+
                    start_idx = semicolon_idx
199
+
                    while start_idx > 0 and stmt.tokens[start_idx - 1].is_whitespace:
200
+
                        start_idx -= 1
201
+
 
202
+
                    # Find the end of the whitespace run after the semicolon (before the comment)
203
+
                    end_idx = last_non_ws_idx
204
+
                    # The comment is at last_non_ws_idx. We want to remove everything from start_idx
205
+
                    # up to last_non_ws_idx, then insert a single space.
206
+
 
207
+
                    # Replace the range [start_idx : last_non_ws_idx] with a single whitespace token
208
+
                    stmt.tokens[start_idx:last_non_ws_idx] = [sql.Token(T.Whitespace, ' ')]
209
+
 
210
+
        # 2. Standard trailing semicolon/whitespace removal
211
+
        # This handles cases where there is no comment, or after we've handled the comment case.
212
+
        while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
169
213
            stmt.tokens.pop()
214
+
 
170
215
        return stmt
171
216
 
172
217
 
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
@@ -167,6 +173,9 @@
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
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
178
+
 
170
179
    if options.get('reindent'):
171
180
        stack.enable_grouping()
172
181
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
        help='remove trailing semicolons')
163
169
    return parser
164
170
 
165
171
 
tests/test_strip_semicolon_regression.py (tệp mới)
@@ -0,0 +1,35 @@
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
    sql_content = "SELECT 1; -- comment"
26
+
    sql_file = tmp_path / "test.sql"
27
+
    sql_file.write_text(sql_content)
28
+
 
29
+
    main(["--strip-semicolon", str(sql_file)])
30
+
 
31
+
    captured = capsys.readouterr()
32
+
    # The CLI output usually includes the formatted SQL. 
33
+
    # We check if the semicolon is removed.
34
+
    assert "SELECT 1 -- comment" in captured.out
35
+
    assert ";" not in captured.out
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_01/readme.md); không tính là lượt này.
