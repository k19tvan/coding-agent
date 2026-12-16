# UC-04 / feature-001 — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `task-50800386c52c4ddf53906137`. Run chuyên trách: `task-50800386c52c4ddf53906137`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
Back to chat
Feature tasks

task-50800386c52c4ddf53906137
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with improved comment-aware semicolon removal.
Completed
Constraints
Raise `SQLParseError` if `strip_trailing_semicolon` is not a boolean.
Ensure `StripTrailingSemicolonFilter` handles semicolons before trailing comments correctly.
New tests must be in `tests/` and not modify existing test files.
The CLI flag must use `dest='strip_trailing_semicolon'`.
Acceptance criteria
sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) returns "SELECT a, b FROM users".
sqlparse.format("SELECT 1; -- comment", strip_trailing_semicolon=True) returns "SELECT 1 -- comment".
Passing a non-boolean value to strip_trailing_semicolon raises SQLParseError.
The CLI flag --strip-semicolon correctly triggers the stripping behavior.
Plan steps
4 of 4 done
Enhance StripTrailingSemicolonFilter.process in sqlparse/filters/others.py
Done

sqlparse/filters/others.py

Enhance StripTrailingSemicolonFilter.process in sqlparse/filters/others.py | tests: 538 passed

Update sqlparse/formatter.py to validate and use strip_trailing_semicolon
Done

sqlparse/formatter.py

Update sqlparse/formatter.py to validate and use strip_trailing_semicolon | tests: 538 passed

Add --strip-semicolon flag to sqlparse/cli.py
Done

sqlparse/cli.py

Add --strip-semicolon flag to sqlparse/cli.py | tests: 538 passed

Add regression tests for strip_trailing_semicolon functionality
Done

tests/test_strip_semicolon_regression.py

Add regression tests for strip_trailing_semicolon functionality | tests: 543 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,9 +164,61 @@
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
        if not stmt.tokens:
168
+
            return stmt
169
+
 
170
+
        # Check if the last token is a comment
171
+
        last_token = stmt.tokens[-1]
172
+
        if last_token.ttype in T.Comment or isinstance(last_token, sql.Comment):
173
+
            # Find the semicolon and whitespace before the comment
174
+
            # We want to remove the semicolon and any whitespace immediately preceding it,
175
+
            # but ensure exactly one space remains before the comment if there was content before.
176
+
            idx = len(stmt.tokens) - 1
177
+
            found_semicolon = False
178
+
            semicolon_idx = -1
179
+
 
180
+
            # Search backwards for the semicolon
181
+
            for i in range(idx - 1, -1, -1):
182
+
                token = stmt.tokens[i]
183
+
                if token.value == ';':
184
+
                    semicolon_idx = i
185
+
                    found_semicolon = True
186
+
                    break
187
+
                elif not token.is_whitespace:
188
+
                    break
189
+
 
190
+
            if found_semicolon:
191
+
                # Identify the range of tokens to remove: the semicolon and all whitespace before it
192
+
                # We also need to handle whitespace between the semicolon and the comment
193
+
                # to ensure we can replace the whole gap with a single space.
194
+
 
195
+
                # 1. Find the start of the whitespace/semicolon block preceding the comment
196
+
                # The block ends at the comment (idx)
197
+
                # The block starts at the first non-whitespace/non-semicolon token before the comment
198
+
 
199
+
                # Let's find the last token that is NOT whitespace and NOT a semicolon
200
+
                # that appears before the comment.
201
+
                content_idx = -1
202
+
                for i in range(idx - 1, -1, -1):
203
+
                    token = stmt.tokens[i]
204
+
                    if token.value == ';' or token.is_whitespace:
205
+
                        continue
206
+
                    else:
207
+
                        content_idx = i
208
+
                        break
209
+
 
210
+
                if content_idx != -1:
211
+
                    # We found content. The gap is from content_idx + 1 to idx.
212
+
                    # We replace the entire gap with a single whitespace token.
213
+
                    stmt.tokens[content_idx + 1:idx] = [sql.Token(T.Whitespace, ' ')]
214
+
                else:
215
+
                    # No content before the semicolon/whitespace block. Just remove the block.
216
+
                    stmt.tokens[0:idx] = []
217
+
 
218
+
        # Standard trailing semicolon and whitespace removal for the end of the statement
219
+
        while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
169
220
            stmt.tokens.pop()
221
+
 
170
222
        return stmt
171
223
 
172
224
 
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
@@ -163,6 +169,10 @@
163
169
        stack.enable_grouping()
164
170
        stack.stmtprocess.append(filters.StripCommentsFilter())
165
171
 
172
+
    if options.get('strip_trailing_semicolon'):
173
+
        stack.enable_grouping()
174
+
        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
175
+
 
166
176
    if options.get('strip_whitespace') or options.get('reindent'):
167
177
        stack.enable_grouping()
168
178
        stack.stmtprocess.append(filters.StripWhitespaceFilter())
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
 
tests/test_strip_semicolon_regression.py (tệp mới)
@@ -0,0 +1,34 @@
1
+
import sqlparse
2
+
import pytest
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
def test_strip_trailing_semicolon_reindent():
10
+
    # Note: reindent=True adds newlines. The spec says "SELECT 1\n\nSELECT 2"
11
+
    # We check if the semicolon is gone.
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
def test_strip_trailing_semicolon_comment():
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
    assert str(excinfo.value) == "Invalid value for strip_trailing_semicolon: 'yes'"
24
+
 
25
+
def test_cli_strip_semicolon(tmp_path, capsys):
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
    # The CLI output might include trailing newline depending on implementation
33
+
    assert "SELECT 1 -- comment" in out
34
+
    assert ";" not in out
````

## Response Markdown / dữ liệu của chính các message

````json
[]
````

## Chấm độc lập, file và kết quả test

````json
{
  "status": "Đạt",
  "reasons": [],
  "metrics": {
    "ui_result_status": null,
    "actual_model_calls_in_parent_trace": 0,
    "unexpected_source_changes": [],
    "agent_status": "completed",
    "stop_reason": "all_steps_done",
    "changed_files": [
      "sqlparse/cli.py",
      "sqlparse/filters/others.py",
      "sqlparse/formatter.py",
      "tests/test_strip_semicolon_regression.py"
    ],
    "hidden_grading": {
      "resolved": true,
      "regressions": [],
      "tests_passed": 542,
      "tests_failed": 0,
      "issue_id": "feature-001",
      "type": "feature",
      "status": "resolved",
      "errors": 0,
      "skipped": 0,
      "xfailed": 2,
      "timed_out": false,
      "duration_seconds": 4.989,
      "integrity_violations": [],
      "candidate_import_verified": true,
      "pytest_exit_code": 0,
      "baseline_suite": {
        "total": 540,
        "passed": 538,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 2,
        "missing_count": 0
      },
      "hidden_suite": {
        "total": 4,
        "passed": 4,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 0,
        "expected_count": 4,
        "missing_count": 0,
        "missing_tests": [],
        "unexpected_skipped": [],
        "failures": []
      }
    }
  },
  "mode": "Actual UI outputs + independent acceptance/oracle checks",
  "raw_sha256": "daf9f89e0ff1cbb1ca32395c483f8b285e74efa76186ab89d5d42e96fa823ed8"
}
````

### files_changed

````json
[
  "sqlparse/cli.py",
  "sqlparse/filters/others.py",
  "sqlparse/formatter.py",
  "tests/test_strip_semicolon_regression.py"
]
````

### Lệnh chấm 1

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_feature-001_7ijlh2fh/candidate"
  ],
  "cwd": "/tmp/grade_feature-001_7ijlh2fh/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-001_7ijlh2fh/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.028
}
````

stdout:

````text
/tmp/grade_feature-001_7ijlh2fh/candidate/sqlparse/__init__.py

````

stderr:

````text

````

### Lệnh chấm 2

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_feature-001_7ijlh2fh/candidate",
    "-c",
    "/tmp/grade_feature-001_7ijlh2fh/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_feature-001_7ijlh2fh/junit.xml",
    "--basetemp=/tmp/grade_feature-001_7ijlh2fh/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_feature-001_7ijlh2fh/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_feature-001_7ijlh2fh/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-001_7ijlh2fh/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 4.989
}
````

stdout:

````text
........................................................................ [ 13%]
........x..........................x.................................... [ 26%]
........................................................................ [ 39%]
........................................................................ [ 52%]
........................................................................ [ 66%]
.......................X................................................ [ 79%]
........................................................................ [ 92%]
........................................                                 [100%]
541 passed, 2 xfailed, 1 xpassed in 3.50s

````

stderr:

````text

````

## Diff thực tế của sandbox

````diff
--- a/sqlparse/filters/others.py
+++ b/sqlparse/filters/others.py
@@ -164,9 +164,61 @@
 class StripTrailingSemicolonFilter:
 
     def process(self, stmt):
-        while stmt.tokens and (stmt.tokens[-1].is_whitespace
-                               or stmt.tokens[-1].value == ';'):
+        if not stmt.tokens:
+            return stmt
+
+        # Check if the last token is a comment
+        last_token = stmt.tokens[-1]
+        if last_token.ttype in T.Comment or isinstance(last_token, sql.Comment):
+            # Find the semicolon and whitespace before the comment
+            # We want to remove the semicolon and any whitespace immediately preceding it,
+            # but ensure exactly one space remains before the comment if there was content before.
+            idx = len(stmt.tokens) - 1
+            found_semicolon = False
+            semicolon_idx = -1
+
+            # Search backwards for the semicolon
+            for i in range(idx - 1, -1, -1):
+                token = stmt.tokens[i]
+                if token.value == ';':
+                    semicolon_idx = i
+                    found_semicolon = True
+                    break
+                elif not token.is_whitespace:
+                    break
+
+            if found_semicolon:
+                # Identify the range of tokens to remove: the semicolon and all whitespace before it
+                # We also need to handle whitespace between the semicolon and the comment
+                # to ensure we can replace the whole gap with a single space.
+
+                # 1. Find the start of the whitespace/semicolon block preceding the comment
+                # The block ends at the comment (idx)
+                # The block starts at the first non-whitespace/non-semicolon token before the comment
+
+                # Let's find the last token that is NOT whitespace and NOT a semicolon
+                # that appears before the comment.
+                content_idx = -1
+                for i in range(idx - 1, -1, -1):
+                    token = stmt.tokens[i]
+                    if token.value == ';' or token.is_whitespace:
+                        continue
+                    else:
+                        content_idx = i
+                        break
+
+                if content_idx != -1:
+                    # We found content. The gap is from content_idx + 1 to idx.
+                    # We replace the entire gap with a single whitespace token.
+                    stmt.tokens[content_idx + 1:idx] = [sql.Token(T.Whitespace, ' ')]
+                else:
+                    # No content before the semicolon/whitespace block. Just remove the block.
+                    stmt.tokens[0:idx] = []
+
+        # Standard trailing semicolon and whitespace removal for the end of the statement
+        while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
             stmt.tokens.pop()
+
         return stmt
 
 
--- a/sqlparse/formatter.py
+++ b/sqlparse/formatter.py
@@ -42,6 +42,12 @@
     if strip_ws not in [True, False]:
         raise SQLParseError('Invalid value for strip_whitespace: '
                             f'{strip_ws!r}')
+
+    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)
+    if strip_trailing_semicolon not in [True, False]:
+        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '
+                            f'{strip_trailing_semicolon!r}')
+    options['strip_trailing_semicolon'] = strip_trailing_semicolon
 
     truncate_strings = options.get('truncate_strings')
     if truncate_strings is not None:
@@ -163,6 +169,10 @@
         stack.enable_grouping()
         stack.stmtprocess.append(filters.StripCommentsFilter())
 
+    if options.get('strip_trailing_semicolon'):
+        stack.enable_grouping()
+        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
+
     if options.get('strip_whitespace') or options.get('reindent'):
         stack.enable_grouping()
         stack.stmtprocess.append(filters.StripWhitespaceFilter())
--- a/sqlparse/cli.py
+++ b/sqlparse/cli.py
@@ -160,6 +160,12 @@
         default='utf-8',
         help='Specify the input encoding (default utf-8)')
 
+    group.add_argument(
+        '--strip-semicolon',
+        dest='strip_trailing_semicolon',
+        action='store_true',
+        default=False,
+        help='strip trailing semicolons')
     return parser
 
 
--- /dev/null
+++ b/tests/test_strip_semicolon_regression.py
@@ -0,0 +1,34 @@
+import sqlparse
+import pytest
+from sqlparse.exceptions import SQLParseError
+from sqlparse.cli import main
+
+def test_strip_trailing_semicolon_basic():
+    assert sqlparse.format("SELECT a, b FROM users;", strip_trailing_semicolon=True) == "SELECT a, b FROM users"
+
+def test_strip_trailing_semicolon_reindent():
+    # Note: reindent=True adds newlines. The spec says "SELECT 1\n\nSELECT 2"
+    # We check if the semicolon is gone.
+    formatted = sqlparse.format("SELECT 1; SELECT 2;", reindent=True, strip_trailing_semicolon=True)
+    assert "SELECT 1" in formatted
+    assert "SELECT 2" in formatted
+    assert ";" not in formatted
+
+def test_strip_trailing_semicolon_comment():
+    assert sqlparse.format("SELECT 1; -- trailing comment", strip_trailing_semicolon=True) == "SELECT 1 -- trailing comment"
+
+def test_strip_trailing_semicolon_invalid_option():
+    with pytest.raises(SQLParseError) as excinfo:
+        sqlparse.format("SELECT 1;", strip_trailing_semicolon="yes")
+    assert str(excinfo.value) == "Invalid value for strip_trailing_semicolon: 'yes'"
+
+def test_cli_strip_semicolon(tmp_path, capsys):
+    sql_file = tmp_path / "test.sql"
+    sql_file.write_text("SELECT 1; -- comment")
+
+    main(["--strip-semicolon", str(sql_file)])
+
+    out, _ = capsys.readouterr()
+    # The CLI output might include trailing newline depending on implementation
+    assert "SELECT 1 -- comment" in out
+    assert ";" not in out

````

## Raw và trace

[final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [hidden-grade.json](hidden-grade.json) · [initial-state.json](initial-state.json) · [task-report.json](task-report.json)

## Các lượt trước đã giữ nguyên raw để đối chiếu

- [attempt_01_incomplete_dependency_contracts](../attempt_01_incomplete_dependency_contracts/fresh-result.json)
- [attempt_before_phase10_context_and_review](../attempt_before_phase10_context_and_review/fresh-result.json)
- [attempt_before_phase13_json_context_fix](../attempt_before_phase13_json_context_fix/fresh-result.json)
- [attempt_before_phase15](../attempt_before_phase15/fresh-result.json)
- [attempt_before_phase16](../attempt_before_phase16/fresh-result.json)
- [attempt_before_phase17](../attempt_before_phase17/fresh-result.json)
- [attempt_phase10_namespace_scope_and_invalid_cli_tests](../attempt_phase10_namespace_scope_and_invalid_cli_tests/fresh-result.json)
- [attempt_phase13_missing_failure_details_and_module_api](../attempt_phase13_missing_failure_details_and_module_api/fresh-result.json)
- [attempt_phase4_passed_before_hint_scoping](../attempt_phase4_passed_before_hint_scoping/fresh-result.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
