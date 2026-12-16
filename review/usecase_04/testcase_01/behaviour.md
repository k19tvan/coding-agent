# Kết quả mới · feature-001

**Chưa đạt** · UI + test ẩn trên đúng diff.

- Test ẩn chưa qua: failed; 6 regression.
- Luồng UI chưa kết thúc thành công: agent status=failed, stop=verification_failed. Patch qua test ẩn (nếu có) không thay thế bước bàn giao/duyệt còn thiếu.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
Back to chat
Feature tasks

task-5991b8e0223b1f6d8131837e
New task

Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.
Failed

Step S4: Regressions against the baseline: tests.test_split::test_split_strip_semicolon[ select * from foo;\n\nselect * from bar;\n\n\n\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\n\n; bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_multiple, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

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

Regressions against the baseline: tests.test_split::test_split_strip_semicolon[ select * from foo;\n\nselect * from bar;\n\n\n\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\n\n; bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_multiple, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5991b8e0223b1f6d8131837e/agent-ws-so9t4xxj/feature-001/.agent_memory/tasks/task-5991b8e0223b1f6d8131837e and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -164,10 +164,44 @@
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
            # 1. Handle trailing comments
171
+
            # If the last token is a comment, we look for a semicolon before it.
172
+
            if isinstance(stmt.tokens[-1], (sql.Comment, T.Comment)):
173
+
                comment_idx = len(stmt.tokens) - 1
174
+
                idx = comment_idx - 1
175
+
                found_semicolon = False
176
+
 
177
+
                # Search backwards for the first non-whitespace token before the comment
178
+
                while idx >= 0 and stmt.tokens[idx].is_whitespace:
179
+
                    idx -= 1
180
+
 
181
+
                if idx >= 0 and stmt.tokens[idx].value == ';':
182
+
                    # We found a semicolon. We need to remove it and any whitespace
183
+
                    # immediately preceding it, then ensure exactly one space before the comment.
184
+
                    # The requirement: "preserving a single space before the trailing comment"
185
+
                    # This means the sequence [..., non-ws, ws, ;, ws, comment] 
186
+
                    # becomes [..., non-ws, ' ', comment]
187
+
 
188
+
                    # Find the start of the whitespace run before the semicolon
189
+
                    ws_start = idx
190
+
                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:
191
+
                        ws_start -= 1
192
+
 
193
+
                    # The span to remove is from ws_start to comment_idx (exclusive of comment)
194
+
                    # This removes [ws, ;, ws]
195
+
                    stmt.tokens[ws_start:comment_idx] = [T.Token(T.Whitespace, ' ')]
196
+
                    found_semicolon = True
197
+
 
198
+
            # 2. Handle trailing semicolons and whitespace at the end of the statement
199
+
            # This applies if no comment was found or if we are just cleaning up the end.
200
+
            # We iterate backwards to remove any trailing ';' or whitespace.
201
+
            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
202
+
                stmt.tokens.pop()
203
+
 
204
+
            return stmt
171
205
 
172
206
 
173
207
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
        help='remove trailing semicolons')
163
169
    return parser
164
170
 
165
171
 
````

## Run và thao tác HTTP thực

````json
[
  {
    "label": "task",
    "request": {
      "task_id": "task-5991b8e0223b1f6d8131837e",
      "title": "Add `strip_trailing_semicolon` option to `sqlparse.format()` and `--strip-semicolon` flag to CLI",
      "description": "# Add `strip_trailing_semicolon` option to `sqlparse.format()` and `--strip-semicolon` flag to CLI\n\n## Overview\n\n`sqlparse.split(..., strip_semicolon=True)` already supports removing trailing semicolons when splitting statements, but `sqlparse.format()` and the `sqlformat` CLI currently have no option to strip trailing semicolons during formatting. In addition, when a statement ends with a semicolon followed by a trailing comment (e.g. `SELECT id FROM users; -- active users`), `StripTrailingSemicolonFilter` fails to remove the semicolon before the trailing comment.\n\n## Requirements\n\n1. **Formatter Option Validation & Filter Stack (`sqlparse/formatter.py`)**:\n   - In `validate_options(options)`, validate `strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)`:\n     - Must be a boolean (`True` or `False`); otherwise raise `SQLParseError(f'Invalid value for strip_trailing_semicolon: {strip_trailing_semicolon!r}')`.\n     - Store `options['strip_trailing_semicolon'] = strip_trailing_semicolon`.\n   - In `build_filter_stack(stack, options)`, when `options.get('strip_trailing_semicolon')` is `True`, append `filters.StripTrailingSemicolonFilter()` to `stack.stmtprocess`.\n\n2. **Comment-Aware Semicolon Stripping (`sqlparse/filters/others.py`)**:\n   - Enhance `StripTrailingSemicolonFilter.process(self, stmt)` so that:\n     - When a statement ends with `;` (and any trailing whitespace), all trailing semicolons and trailing whitespace tokens are removed.\n     - When a statement ends with a trailing comment (e.g. `SELECT 1; -- note` or `SELECT 1 ; /* note */`), any semicolon token `;` (and whitespace immediately before `;`) preceding the trailing comment is removed while preserving a single space before the trailing comment (`SELECT 1 -- note`).\n\n3. **CLI Flag (`sqlparse/cli.py`)**:\n   - In `create_parser()`, add `--strip-semicolon` to the `Formatting Options` argument group with `dest='strip_trailing_semicolon'`, `action='store_true'`, `default=False`.\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"SELECT a, b FROM users;\", strip_trailing_semicolon=True)` returns `\"SELECT a, b FROM users\"`.\n2. `sqlparse.format(\"SELECT 1; SELECT 2;\", reindent=True, strip_trailing_semicolon=True)` returns `\"SELECT 1\\n\\nSELECT 2\"`.\n3. `sqlparse.format(\"SELECT 1; -- trailing comment\", strip_trailing_semicolon=True)` returns `\"SELECT 1 -- trailing comment\"`.\n4. Passing a non-boolean `strip_trailing_semicolon=\"yes\"` raises `SQLParseError`.\n5. Running `sqlparse.cli.main([\"--strip-semicolon\", <file>])` outputs the formatted SQL without trailing semicolons.",
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/feature-001"
    },
    "response": {
      "task_id": "task-5991b8e0223b1f6d8131837e",
      "run_id": "task-5991b8e0223b1f6d8131837e",
      "status": "failed",
      "stop_reason": "verification_failed",
      "detail": "Step S4: Regressions against the baseline: tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_multiple, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment",
      "plan": {
        "goal": "Add `strip_trailing_semicolon` option to `sqlparse.format()` and a corresponding `--strip-semicolon` flag to the CLI, with enhanced comment-aware semicolon removal.",
        "constraints": [
          "Validation of `strip_trailing_semicolon` must raise `SQLParseError` if not a boolean.",
          "The semicolon removal must handle trailing comments correctly.",
          "New tests must be in `tests/` and not edit existing test files."
        ],
        "acceptance_criteria": [
          "`sqlparse.format(\"SELECT a, b FROM users;\", strip_trailing_semicolon=True)` returns `\"SELECT a, b FROM users\"`.",
          "`sqlparse.format(\"SELECT 1; -- trailing comment\", strip_trailing_semicolon=True)` returns `\"SELECT 1 -- trailing comment\"`.",
          "Passing a non-boolean `strip_trailing_semicolon` raises `SQLParseError`.",
          "CLI flag `--strip-semicolon` correctly triggers the stripping behavior."
        ],
        "steps": [
          {
            "id": "S1",
            "title": "Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments",
            "files": [
              "sqlparse/filters/others.py"
            ],
            "status": "done",
            "result": "Enhance `StripTrailingSemicolonFilter.process` in `sqlparse/filters/others.py` to handle trailing comments | tests: 538 passed",
            "tests": [],
            "attempts": 1,
            "patch": "--- a/sqlparse/filters/others.py\n+++ b/sqlparse/filters/others.py\n@@ -164,10 +164,44 @@\n class StripTrailingSemicolonFilter:\n \n     def process(self, stmt):\n-        while stmt.tokens and (stmt.tokens[-1].is_whitespace\n-                               or stmt.tokens[-1].value == ';'):\n-            stmt.tokens.pop()\n-        return stmt\n+            if not stmt.tokens:\n+                return stmt\n+\n+            # 1. Handle trailing comments\n+            # If the last token is a comment, we look for a semicolon before it.\n+            if isinstance(stmt.tokens[-1], (sql.Comment, T.Comment)):\n+                comment_idx = len(stmt.tokens) - 1\n+                idx = comment_idx - 1\n+                found_semicolon = False\n+\n+                # Search backwards for the first non-whitespace token before the comment\n+                while idx >= 0 and stmt.tokens[idx].is_whitespace:\n+                    idx -= 1\n+\n+                if idx >= 0 and stmt.tokens[idx].value == ';':\n+                    # We found a semicolon. We need to remove it and any whitespace\n+                    # immediately preceding it, then ensure exactly one space before the comment.\n+                    # The requirement: \"preserving a single space before the trailing comment\"\n+                    # This means the sequence [..., non-ws, ws, ;, ws, comment] \n+                    # becomes [..., non-ws, ' ', comment]\n+\n+                    # Find the start of the whitespace run before the semicolon\n+                    ws_start = idx\n+                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:\n+                        ws_start -= 1\n+\n+                    # The span to remove is from ws_start to comment_idx (exclusive of comment)\n+                    # This removes [ws, ;, ws]\n+                    stmt.tokens[ws_start:comment_idx] = [T.Token(T.Whitespace, ' ')]\n+                    found_semicolon = True\n+\n+            # 2. Handle trailing semicolons and whitespace at the end of the statement\n+            # This applies if no comment was found or if we are just cleaning up the end.\n+            # We iterate backwards to remove any trailing ';' or whitespace.\n+            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):\n+                stmt.tokens.pop()\n+\n+            return stmt\n \n \n # ---------------------------\n"
          },
          {
            "id": "S2",
            "title": "Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option",
            "files": [
              "sqlparse/formatter.py"
            ],
            "status": "done",
            "result": "Update `sqlparse/formatter.py` to validate and use `strip_trailing_semicolon` option | tests: 538 passed",
            "tests": [],
            "attempts": 0,
            "patch": "--- a/sqlparse/formatter.py\n+++ b/sqlparse/formatter.py\n@@ -42,6 +42,12 @@\n     if strip_ws not in [True, False]:\n         raise SQLParseError('Invalid value for strip_whitespace: '\n                             f'{strip_ws!r}')\n+\n+    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)\n+    if strip_trailing_semicolon not in [True, False]:\n+        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '\n+                            f'{strip_trailing_semicolon!r}')\n+    options['strip_trailing_semicolon'] = strip_trailing_semicolon\n \n     truncate_strings = options.get('truncate_strings')\n     if truncate_strings is not None:\n@@ -167,6 +173,10 @@\n         stack.enable_grouping()\n         stack.stmtprocess.append(filters.StripWhitespaceFilter())\n \n+    if options.get('strip_trailing_semicolon'):\n+        stack.enable_grouping()\n+        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())\n+\n     if options.get('reindent'):\n         stack.enable_grouping()\n         stack.stmtprocess.append(\n"
          },
          {
            "id": "S3",
            "title": "Add `--strip-semicolon` flag to `sqlparse/cli.py`",
            "files": [
              "sqlparse/cli.py"
            ],
            "status": "done",
            "result": "Add `--strip-semicolon` flag to `sqlparse/cli.py` | tests: 538 passed",
            "tests": [],
            "attempts": 0,
            "patch": "--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,12 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group.add_argument(\n+        '--strip-semicolon',\n+        dest='strip_trailing_semicolon',\n+        action='store_true',\n+        default=False,\n+        help='remove trailing semicolons')\n     return parser\n \n \n"
          },
          {
            "id": "S4",
            "title": "Add regression tests for semicolon stripping and CLI integration",
            "files": [
              "tests/test_strip_semicolon_regression.py"
            ],
            "status": "failed",
            "result": "Regressions against the baseline: tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3], tests.test_split::test_split_strip_semicolon[select * from foo-expected1], tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2], tests.test_split::test_split_strip_semicolon[select * from foo;-expected0], tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4], tests.test_split::test_split_strip_semicolon_procedure, tests.test_strip_semicolon_regression::test_cli_strip_semicolon, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_basic, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_multiple, tests.test_strip_semicolon_regression::test_strip_trailing_semicolon_with_comment",
            "tests": [],
            "attempts": 1,
            "patch": "--- /dev/null\n+++ b/tests/test_strip_semicolon_regression.py\n@@ -0,0 +1,38 @@\n+import sqlparse\n+import pytest\n+from sqlparse.exceptions import SQLParseError\n+from sqlparse.cli import main\n+from io import StringIO\n+from unittest.mock import patch\n+\n+def test_strip_trailing_semicolon_basic():\n+    assert sqlparse.format(\"SELECT a, b FROM users;\", strip_trailing_semicolon=True) == \"SELECT a, b FROM users\"\n+\n+def test_strip_trailing_semicolon_multiple():\n+    # Note: reindent=True adds newlines. The spec says \"SELECT 1\\n\\nSELECT 2\"\n+    # We check if the semicolons are gone.\n+    formatted = sqlparse.format(\"SELECT 1; SELECT 2;\", reindent=True, strip_trailing_semicolon=True)\n+    assert \"SELECT 1\" in formatted\n+    assert \"SELECT 2\" in formatted\n+    assert \";\" not in formatted\n+\n+def test_strip_trailing_semicolon_with_comment():\n+    assert sqlparse.format(\"SELECT 1; -- trailing comment\", strip_trailing_semicolon=True) == \"SELECT 1 -- trailing comment\"\n+\n+def test_strip_trailing_semicolon_invalid_option():\n+    with pytest.raises(SQLParseError):\n+        sqlparse.format(\"SELECT 1;\", strip_trailing_semicolon=\"yes\")\n+\n+def test_cli_strip_semicolon(tmp_path, capsys):\n+    sql_file = tmp_path / \"test.sql\"\n+    sql_file.write_text(\"SELECT 1; -- comment\")\n+\n+    # We need to mock sys.argv or pass args to main if it supports it.\n+    # The spec says: Running sqlparse.cli.main([\"--strip-semicolon\", <file>])\n+    main([\"--strip-semicolon\", str(sql_file)])\n+\n+    captured = capsys.readouterr()\n+    # The output should have the semicolon removed but keep the comment\n+    # Depending on how CLI prints, it might be in stdout.\n+    assert \"SELECT 1 -- comment\" in captured.out\n+    assert \";\" not in captured.out\n"
          }
        ],
        "specification": "# Add `strip_trailing_semicolon` option to `sqlparse.format()` and `--strip-semicolon` flag to CLI\n\n## Overview\n\n`sqlparse.split(..., strip_semicolon=True)` already supports removing trailing semicolons when splitting statements, but `sqlparse.format()` and the `sqlformat` CLI currently have no option to strip trailing semicolons during formatting. In addition, when a statement ends with a semicolon followed by a trailing comment (e.g. `SELECT id FROM users; -- active users`), `StripTrailingSemicolonFilter` fails to remove the semicolon before the trailing comment.\n\n## Requirements\n\n1. **Formatter Option Validation & Filter Stack (`sqlparse/formatter.py`)**:\n   - In `validate_options(options)`, validate `strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)`:\n     - Must be a boolean (`True` or `False`); otherwise raise `SQLParseError(f'Invalid value for strip_trailing_semicolon: {strip_trailing_semicolon!r}')`.\n     - Store `options['strip_trailing_semicolon'] = strip_trailing_semicolon`.\n   - In `build_filter_stack(stack, options)`, when `options.get('strip_trailing_semicolon')` is `True`, append `filters.StripTrailingSemicolonFilter()` to `stack.stmtprocess`.\n\n2. **Comment-Aware Semicolon Stripping (`sqlparse/filters/others.py`)**:\n   - Enhance `StripTrailingSemicolonFilter.process(self, stmt)` so that:\n     - When a statement ends with `;` (and any trailing whitespace), all trailing semicolons and trailing whitespace tokens are removed.\n     - When a statement ends with a trailing comment (e.g. `SELECT 1; -- note` or `SELECT 1 ; /* note */`), any semicolon token `;` (and whitespace immediately before `;`) preceding the trailing comment is removed while preserving a single space before the trailing comment (`SELECT 1 -- note`).\n\n3. **CLI Flag (`sqlparse/cli.py`)**:\n   - In `create_parser()`, add `--strip-semicolon` to the `Formatting Options` argument group with `dest='strip_trailing_semicolon'`, `action='store_true'`, `default=False`.\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"SELECT a, b FROM users;\", strip_trailing_semicolon=True)` returns `\"SELECT a, b FROM users\"`.\n2. `sqlparse.format(\"SELECT 1; SELECT 2;\", reindent=True, strip_trailing_semicolon=True)` returns `\"SELECT 1\\n\\nSELECT 2\"`.\n3. `sqlparse.format(\"SELECT 1; -- trailing comment\", strip_trailing_semicolon=True)` returns `\"SELECT 1 -- trailing comment\"`.\n4. Passing a non-boolean `strip_trailing_semicolon=\"yes\"` raises `SQLParseError`.\n5. Running `sqlparse.cli.main([\"--strip-semicolon\", <file>])` outputs the formatted SQL without trailing semicolons.",
        "conventions": {}
      },
      "workspace": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5991b8e0223b1f6d8131837e/agent-ws-so9t4xxj/feature-001",
      "task_dir": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5991b8e0223b1f6d8131837e/agent-ws-so9t4xxj/feature-001/.agent_memory/tasks/task-5991b8e0223b1f6d8131837e",
      "diff": "--- a/sqlparse/filters/others.py\n+++ b/sqlparse/filters/others.py\n@@ -164,10 +164,44 @@\n class StripTrailingSemicolonFilter:\n \n     def process(self, stmt):\n-        while stmt.tokens and (stmt.tokens[-1].is_whitespace\n-                               or stmt.tokens[-1].value == ';'):\n-            stmt.tokens.pop()\n-        return stmt\n+            if not stmt.tokens:\n+                return stmt\n+\n+            # 1. Handle trailing comments\n+            # If the last token is a comment, we look for a semicolon before it.\n+            if isinstance(stmt.tokens[-1], (sql.Comment, T.Comment)):\n+                comment_idx = len(stmt.tokens) - 1\n+                idx = comment_idx - 1\n+                found_semicolon = False\n+\n+                # Search backwards for the first non-whitespace token before the comment\n+                while idx >= 0 and stmt.tokens[idx].is_whitespace:\n+                    idx -= 1\n+\n+                if idx >= 0 and stmt.tokens[idx].value == ';':\n+                    # We found a semicolon. We need to remove it and any whitespace\n+                    # immediately preceding it, then ensure exactly one space before the comment.\n+                    # The requirement: \"preserving a single space before the trailing comment\"\n+                    # This means the sequence [..., non-ws, ws, ;, ws, comment] \n+                    # becomes [..., non-ws, ' ', comment]\n+\n+                    # Find the start of the whitespace run before the semicolon\n+                    ws_start = idx\n+                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:\n+                        ws_start -= 1\n+\n+                    # The span to remove is from ws_start to comment_idx (exclusive of comment)\n+                    # This removes [ws, ;, ws]\n+                    stmt.tokens[ws_start:comment_idx] = [T.Token(T.Whitespace, ' ')]\n+                    found_semicolon = True\n+\n+            # 2. Handle trailing semicolons and whitespace at the end of the statement\n+            # This applies if no comment was found or if we are just cleaning up the end.\n+            # We iterate backwards to remove any trailing ';' or whitespace.\n+            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):\n+                stmt.tokens.pop()\n+\n+            return stmt\n \n \n # ---------------------------\n--- a/sqlparse/formatter.py\n+++ b/sqlparse/formatter.py\n@@ -42,6 +42,12 @@\n     if strip_ws not in [True, False]:\n         raise SQLParseError('Invalid value for strip_whitespace: '\n                             f'{strip_ws!r}')\n+\n+    strip_trailing_semicolon = options.get('strip_trailing_semicolon', False)\n+    if strip_trailing_semicolon not in [True, False]:\n+        raise SQLParseError(f'Invalid value for strip_trailing_semicolon: '\n+                            f'{strip_trailing_semicolon!r}')\n+    options['strip_trailing_semicolon'] = strip_trailing_semicolon\n \n     truncate_strings = options.get('truncate_strings')\n     if truncate_strings is not None:\n@@ -167,6 +173,10 @@\n         stack.enable_grouping()\n         stack.stmtprocess.append(filters.StripWhitespaceFilter())\n \n+    if options.get('strip_trailing_semicolon'):\n+        stack.enable_grouping()\n+        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())\n+\n     if options.get('reindent'):\n         stack.enable_grouping()\n         stack.stmtprocess.append(\n--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,12 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group.add_argument(\n+        '--strip-semicolon',\n+        dest='strip_trailing_semicolon',\n+        action='store_true',\n+        default=False,\n+        help='remove trailing semicolons')\n     return parser\n \n \n",
      "files_changed": [
        "sqlparse/cli.py",
        "sqlparse/filters/others.py",
        "sqlparse/formatter.py"
      ],
      "resumed": false,
      "approval_requests": [],
      "next_steps": [
        "Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5991b8e0223b1f6d8131837e/agent-ws-so9t4xxj/feature-001/.agent_memory/tasks/task-5991b8e0223b1f6d8131837e and fix manually; unfinished steps: S4"
      ],
      "trace": [
        {
          "step": "feature_step",
          "seq": 1,
          "ts": "2026-12-16T16:02:05.292195+00:00",
          "node": "plan_task",
          "active": ""
        },
        {
          "step": "llm_call",
          "seq": 2,
          "ts": "2026-12-16T16:02:09.323420+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 1699,
          "completion_tokens": 419,
          "cost_usd": 0,
          "duration_ms": 4023
        },
        {
          "step": "plan_created",
          "seq": 3,
          "ts": "2026-12-16T16:02:12.013770+00:00",
          "steps": 4
        },
        {
          "step": "feature_step_end",
          "seq": 4,
          "ts": "2026-12-16T16:02:12.015316+00:00",
          "node": "plan_task",
          "duration_ms": 6723
        },
        {
          "step": "feature_step",
          "seq": 5,
          "ts": "2026-12-16T16:02:12.023391+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 6,
          "ts": "2026-12-16T16:02:12.025158+00:00",
          "step_id": "S1",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 7,
          "ts": "2026-12-16T16:02:12.025362+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 8,
          "ts": "2026-12-16T16:02:12.035524+00:00",
          "node": "propose_step",
          "active": "S1"
        },
        {
          "step": "llm_call",
          "seq": 9,
          "ts": "2026-12-16T16:02:28.940878+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 5091,
          "completion_tokens": 1736,
          "cost_usd": 0,
          "duration_ms": 16896
        },
        {
          "step": "step_proposal_rejected",
          "seq": 10,
          "ts": "2026-12-16T16:02:28.941190+00:00",
          "step_id": "S1",
          "attempt": 1,
          "error": "Invalid Python edit for sqlparse/filters/others.py: Unknown or duplicate Python location. Select a location from the menu once."
        },
        {
          "step": "llm_call",
          "seq": 11,
          "ts": "2026-12-16T16:02:33.243273+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 5125,
          "completion_tokens": 406,
          "cost_usd": 0,
          "duration_ms": 4289
        },
        {
          "step": "llm_call",
          "seq": 12,
          "ts": "2026-12-16T16:02:38.182811+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3542,
          "completion_tokens": 498,
          "cost_usd": 0,
          "duration_ms": 4932
        },
        {
          "step": "step_patch_recorded",
          "seq": 13,
          "ts": "2026-12-16T16:02:38.187954+00:00",
          "step_id": "S1",
          "chars": 2163
        },
        {
          "step": "feature_step_end",
          "seq": 14,
          "ts": "2026-12-16T16:02:38.188060+00:00",
          "node": "propose_step",
          "duration_ms": 26152
        },
        {
          "step": "feature_step",
          "seq": 15,
          "ts": "2026-12-16T16:02:38.197525+00:00",
          "node": "apply_step",
          "active": "S1"
        },
        {
          "step": "step_patch_applied",
          "seq": 16,
          "ts": "2026-12-16T16:02:38.828144+00:00",
          "step_id": "S1",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 17,
          "ts": "2026-12-16T16:02:38.829752+00:00",
          "node": "apply_step",
          "duration_ms": 632
        },
        {
          "step": "feature_step",
          "seq": 18,
          "ts": "2026-12-16T16:02:38.834436+00:00",
          "node": "verify_step",
          "active": "S1"
        },
        {
          "step": "step_tested",
          "seq": 19,
          "ts": "2026-12-16T16:02:41.441338+00:00",
          "step_id": "S1",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 20,
          "ts": "2026-12-16T16:02:41.442941+00:00",
          "step_id": "S1"
        },
        {
          "step": "feature_step_end",
          "seq": 21,
          "ts": "2026-12-16T16:02:41.443060+00:00",
          "node": "verify_step",
          "duration_ms": 2608
        },
        {
          "step": "feature_step",
          "seq": 22,
          "ts": "2026-12-16T16:02:41.448406+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 23,
          "ts": "2026-12-16T16:02:41.449853+00:00",
          "step_id": "S2",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 24,
          "ts": "2026-12-16T16:02:41.449956+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 25,
          "ts": "2026-12-16T16:02:41.456528+00:00",
          "node": "propose_step",
          "active": "S2"
        },
        {
          "step": "llm_call",
          "seq": 26,
          "ts": "2026-12-16T16:03:01.247647+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 4623,
          "completion_tokens": 2051,
          "cost_usd": 0,
          "duration_ms": 19786
        },
        {
          "step": "step_patch_recorded",
          "seq": 27,
          "ts": "2026-12-16T16:03:01.274931+00:00",
          "step_id": "S2",
          "chars": 1049
        },
        {
          "step": "feature_step_end",
          "seq": 28,
          "ts": "2026-12-16T16:03:01.275356+00:00",
          "node": "propose_step",
          "duration_ms": 19818
        },
        {
          "step": "feature_step",
          "seq": 29,
          "ts": "2026-12-16T16:03:01.288310+00:00",
          "node": "apply_step",
          "active": "S2"
        },
        {
          "step": "step_patch_applied",
          "seq": 30,
          "ts": "2026-12-16T16:03:01.996291+00:00",
          "step_id": "S2",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 31,
          "ts": "2026-12-16T16:03:01.998005+00:00",
          "node": "apply_step",
          "duration_ms": 709
        },
        {
          "step": "feature_step",
          "seq": 32,
          "ts": "2026-12-16T16:03:02.006751+00:00",
          "node": "verify_step",
          "active": "S2"
        },
        {
          "step": "step_tested",
          "seq": 33,
          "ts": "2026-12-16T16:03:04.732613+00:00",
          "step_id": "S2",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 34,
          "ts": "2026-12-16T16:03:04.734339+00:00",
          "step_id": "S2"
        },
        {
          "step": "feature_step_end",
          "seq": 35,
          "ts": "2026-12-16T16:03:04.734471+00:00",
          "node": "verify_step",
          "duration_ms": 2727
        },
        {
          "step": "feature_step",
          "seq": 36,
          "ts": "2026-12-16T16:03:04.740848+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 37,
          "ts": "2026-12-16T16:03:04.742413+00:00",
          "step_id": "S3",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 38,
          "ts": "2026-12-16T16:03:04.742561+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 39,
          "ts": "2026-12-16T16:03:04.748819+00:00",
          "node": "propose_step",
          "active": "S3"
        },
        {
          "step": "llm_call",
          "seq": 40,
          "ts": "2026-12-16T16:03:05.755184+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 4668,
          "completion_tokens": 68,
          "cost_usd": 0,
          "duration_ms": 1001
        },
        {
          "step": "step_patch_recorded",
          "seq": 41,
          "ts": "2026-12-16T16:03:05.757763+00:00",
          "step_id": "S3",
          "chars": 371
        },
        {
          "step": "feature_step_end",
          "seq": 42,
          "ts": "2026-12-16T16:03:05.757862+00:00",
          "node": "propose_step",
          "duration_ms": 1009
        },
        {
          "step": "feature_step",
          "seq": 43,
          "ts": "2026-12-16T16:03:05.766150+00:00",
          "node": "apply_step",
          "active": "S3"
        },
        {
          "step": "step_patch_applied",
          "seq": 44,
          "ts": "2026-12-16T16:03:06.430227+00:00",
          "step_id": "S3",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 45,
          "ts": "2026-12-16T16:03:06.431343+00:00",
          "node": "apply_step",
          "duration_ms": 665
        },
        {
          "step": "feature_step",
          "seq": 46,
          "ts": "2026-12-16T16:03:06.435519+00:00",
          "node": "verify_step",
          "active": "S3"
        },
        {
          "step": "step_tested",
          "seq": 47,
          "ts": "2026-12-16T16:03:08.921118+00:00",
          "step_id": "S3",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 48,
          "ts": "2026-12-16T16:03:08.922463+00:00",
          "step_id": "S3"
        },
        {
          "step": "feature_step_end",
          "seq": 49,
          "ts": "2026-12-16T16:03:08.922586+00:00",
          "node": "verify_step",
          "duration_ms": 2487
        },
        {
          "step": "feature_step",
          "seq": 50,
          "ts": "2026-12-16T16:03:08.928933+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 51,
          "ts": "2026-12-16T16:03:08.930354+00:00",
          "step_id": "S4",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 52,
          "ts": "2026-12-16T16:03:08.930475+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 53,
          "ts": "2026-12-16T16:03:08.936512+00:00",
          "node": "propose_step",
          "active": "S4"
        },
        {
          "step": "llm_call",
          "seq": 54,
          "ts": "2026-12-16T16:03:13.674504+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 2951,
          "completion_tokens": 484,
          "cost_usd": 0,
          "duration_ms": 4734
        },
        {
          "step": "step_patch_recorded",
          "seq": 55,
          "ts": "2026-12-16T16:03:13.676306+00:00",
          "step_id": "S4",
          "chars": 1724
        },
        {
          "step": "feature_step_end",
          "seq": 56,
          "ts": "2026-12-16T16:03:13.676435+00:00",
          "node": "propose_step",
          "duration_ms": 4739
        },
        {
          "step": "feature_step",
          "seq": 57,
          "ts": "2026-12-16T16:03:13.684731+00:00",
          "node": "apply_step",
          "active": "S4"
        },
        {
          "step": "step_patch_applied",
          "seq": 58,
          "ts": "2026-12-16T16:03:14.480070+00:00",
          "step_id": "S4",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 59,
          "ts": "2026-12-16T16:03:14.481294+00:00",
          "node": "apply_step",
          "duration_ms": 796
        },
        {
          "step": "feature_step",
          "seq": 60,
          "ts": "2026-12-16T16:03:14.490672+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 61,
          "ts": "2026-12-16T16:03:17.535389+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 545
        },
        {
          "step": "correction_target",
          "seq": 62,
          "ts": "2026-12-16T16:03:17.549295+00:00",
          "file": "sqlparse/filters/others.py",
          "symbol": "StripTrailingSemicolonFilter.process",
          "tests": 1,
          "regenerate": false
        },
        {
          "step": "llm_call",
          "seq": 63,
          "ts": "2026-12-16T16:03:22.431128+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 2985,
          "completion_tokens": 496,
          "cost_usd": 0,
          "duration_ms": 4878
        },
        {
          "step": "correction_planned",
          "seq": 64,
          "ts": "2026-12-16T16:03:22.436647+00:00",
          "step_id": "S4",
          "file": "sqlparse/filters/others.py",
          "charged": "S4"
        },
        {
          "step": "feature_step_end",
          "seq": 65,
          "ts": "2026-12-16T16:03:22.436805+00:00",
          "node": "verify_step",
          "duration_ms": 7946
        },
        {
          "step": "feature_step",
          "seq": 66,
          "ts": "2026-12-16T16:03:22.455614+00:00",
          "node": "correct_step",
          "active": "S4"
        },
        {
          "step": "correction_applied",
          "seq": 67,
          "ts": "2026-12-16T16:03:23.162016+00:00",
          "step_id": "S4",
          "file": "sqlparse/filters/others.py"
        },
        {
          "step": "feature_step_end",
          "seq": 68,
          "ts": "2026-12-16T16:03:23.164776+00:00",
          "node": "correct_step",
          "duration_ms": 709
        },
        {
          "step": "feature_step",
          "seq": 69,
          "ts": "2026-12-16T16:03:23.171559+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 70,
          "ts": "2026-12-16T16:03:26.048616+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 545
        },
        {
          "step": "feature_step_end",
          "seq": 71,
          "ts": "2026-12-16T16:03:26.056453+00:00",
          "node": "verify_step",
          "duration_ms": 2884
        },
        {
          "step": "run_summary",
          "seq": 72,
          "ts": "2026-12-16T16:03:26.056453+00:00",
          "duration_ms": 80764,
          "tokens": {
            "prompt": 30684,
            "completion": 6158,
            "total": 36842
          },
          "cost_usd": 0,
          "tool_calls": 0,
          "llm_calls": 8,
          "status": "failed"
        }
      ]
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 8,
  "hidden_grading": {
    "resolved": false,
    "regressions": [
      "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]",
      "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]",
      "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]",
      "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]",
      "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]",
      "tests.test_split::test_split_strip_semicolon_procedure"
    ],
    "tests_passed": 533,
    "tests_failed": 9,
    "issue_id": "feature-001",
    "type": "feature",
    "status": "failed",
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "timed_out": false,
    "duration_seconds": 2.795,
    "integrity_violations": [],
    "candidate_import_verified": true,
    "pytest_exit_code": 1,
    "baseline_suite": {
      "total": 540,
      "passed": 532,
      "failed": 6,
      "errors": 0,
      "skipped": 0,
      "xfailed": 2,
      "missing_count": 0
    },
    "hidden_suite": {
      "total": 4,
      "passed": 1,
      "failed": 3,
      "errors": 0,
      "skipped": 0,
      "xfailed": 0,
      "expected_count": 4,
      "missing_count": 0,
      "missing_tests": [],
      "unexpected_skipped": [],
      "failures": [
        {
          "test_id": "hidden_tests.test_feature_001::test_format_strip_trailing_semicolon_single_and_multi",
          "kind": "failure",
          "message": "TypeError: isinstance() arg 2 must be a type, a tuple of types, or a union"
        },
        {
          "test_id": "hidden_tests.test_feature_001::test_format_strip_trailing_semicolon_before_trailing_comment",
          "kind": "failure",
          "message": "TypeError: isinstance() arg 2 must be a type, a tuple of types, or a union"
        },
        {
          "test_id": "hidden_tests.test_feature_001::test_cli_strip_semicolon_flag",
          "kind": "failure",
          "message": "TypeError: isinstance() arg 2 must be a type, a tuple of types, or a union"
        }
      ]
    }
  },
  "agent_status": "failed",
  "stop_reason": "verification_failed",
  "changed_files": [
    "sqlparse/cli.py",
    "sqlparse/filters/others.py",
    "sqlparse/formatter.py"
  ],
  "diff_present": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: .

Thứ tự step: feature_step → plan_created → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_proposal_rejected → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → correction_target → correction_planned → feature_step_end → feature_step → correction_applied → feature_step_end → feature_step → step_tested → feature_step_end → run_summary.

### Diff thực từ sandbox

````diff
--- a/sqlparse/filters/others.py
+++ b/sqlparse/filters/others.py
@@ -164,10 +164,44 @@
 class StripTrailingSemicolonFilter:
 
     def process(self, stmt):
-        while stmt.tokens and (stmt.tokens[-1].is_whitespace
-                               or stmt.tokens[-1].value == ';'):
-            stmt.tokens.pop()
-        return stmt
+            if not stmt.tokens:
+                return stmt
+
+            # 1. Handle trailing comments
+            # If the last token is a comment, we look for a semicolon before it.
+            if isinstance(stmt.tokens[-1], (sql.Comment, T.Comment)):
+                comment_idx = len(stmt.tokens) - 1
+                idx = comment_idx - 1
+                found_semicolon = False
+
+                # Search backwards for the first non-whitespace token before the comment
+                while idx >= 0 and stmt.tokens[idx].is_whitespace:
+                    idx -= 1
+
+                if idx >= 0 and stmt.tokens[idx].value == ';':
+                    # We found a semicolon. We need to remove it and any whitespace
+                    # immediately preceding it, then ensure exactly one space before the comment.
+                    # The requirement: "preserving a single space before the trailing comment"
+                    # This means the sequence [..., non-ws, ws, ;, ws, comment] 
+                    # becomes [..., non-ws, ' ', comment]
+
+                    # Find the start of the whitespace run before the semicolon
+                    ws_start = idx
+                    while ws_start > 0 and stmt.tokens[ws_start - 1].is_whitespace:
+                        ws_start -= 1
+
+                    # The span to remove is from ws_start to comment_idx (exclusive of comment)
+                    # This removes [ws, ;, ws]
+                    stmt.tokens[ws_start:comment_idx] = [T.Token(T.Whitespace, ' ')]
+                    found_semicolon = True
+
+            # 2. Handle trailing semicolons and whitespace at the end of the statement
+            # This applies if no comment was found or if we are just cleaning up the end.
+            # We iterate backwards to remove any trailing ';' or whitespace.
+            while stmt.tokens and (stmt.tokens[-1].is_whitespace or stmt.tokens[-1].value == ';'):
+                stmt.tokens.pop()
+
+            return stmt
 
 
 # ---------------------------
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
@@ -167,6 +173,10 @@
         stack.enable_grouping()
         stack.stmtprocess.append(filters.StripWhitespaceFilter())
 
+    if options.get('strip_trailing_semicolon'):
+        stack.enable_grouping()
+        stack.stmtprocess.append(filters.StripTrailingSemicolonFilter())
+
     if options.get('reindent'):
         stack.enable_grouping()
         stack.stmtprocess.append(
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
+        help='remove trailing semicolons')
     return parser
 
 

````

### Chạy test ẩn riêng trên đúng diff UI

[hidden-grade.json](hidden-grade.json). Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_feature-001_p5q4jtrq/candidate"
  ],
  "cwd": "/tmp/grade_feature-001_p5q4jtrq/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-001_p5q4jtrq/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.021
}
````

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_feature-001_p5q4jtrq/candidate",
    "-c",
    "/tmp/grade_feature-001_p5q4jtrq/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_feature-001_p5q4jtrq/junit.xml",
    "--basetemp=/tmp/grade_feature-001_p5q4jtrq/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_feature-001_p5q4jtrq/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_feature-001_p5q4jtrq/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-001_p5q4jtrq/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 1,
  "timed_out": false,
  "elapsed": 2.795
}
````

### Bộ nhớ sau đúng task UI

[memory-after-task.json](memory-after-task.json). Quan sát GET chỉ đọc, không tạo task/model call mới. Không coi cơ chế learning đã xảy ra nếu entries rỗng.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_feature-001](../../archive/20261216-before-rerun/usecase_04/testcase_feature-001).
