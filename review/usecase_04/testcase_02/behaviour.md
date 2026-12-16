# Kết quả mới · feature-002

**Chưa đạt** · UI + test ẩn trên đúng diff.

- Luồng UI chưa kết thúc thành công: agent status=needs_user, stop=review_required. Patch qua test ẩn (nếu có) không thay thế bước bàn giao/duyệt còn thiếu.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
Back to chat
Feature tasks

task-2bd9fc6770abdf1b8cd70d3e
New task

Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names and expose it via `sqlparse.format()` and the CLI.
Needs approval

Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:184 [missing-test] New behavior has no corresponding test change in this diff. - sqlparse/filters/others.py:187 [missing-test] New behavior has no corresponding test change in this diff.

Constraints
Function names in double quotes must not be case-converted.
Schema prefixes in qualified function calls (e.g., `schema.func()`) must not be case-converted.
Function arguments inside `Parenthesis` must not be case-converted.
New tests must be in new files under `tests/`.
The implementation must not break existing functionality.
Acceptance criteria
sqlparse.format("select count(user_id) from users", function_case="upper") returns "SELECT COUNT(user_id) FROM users".
Schema-qualified functions like 'schema.func()' have the function part uppercased but the schema part preserved (or handled by identifier_case).
Double-quoted function names like '"myFunc"()' are not modified.
Invalid 'function_case' values raise a SQLParseError.
The CLI flag `-f` or `--functions` correctly applies the case filter.
Plan steps
5 of 5 done
Implement FunctionCaseFilter in sqlparse/filters/others.py
Done

sqlparse/filters/others.py

Implement FunctionCaseFilter in sqlparse/filters/others.py | tests: 538 passed

Export FunctionCaseFilter in sqlparse/filters/__init__.py
Done

sqlparse/filters/__init__.py

Export FunctionCaseFilter in sqlparse/filters/__init__.py | tests: 538 passed

Update sqlparse/formatter.py to validate and use FunctionCaseFilter
Done

sqlparse/formatter.py

Update sqlparse/formatter.py to validate and use FunctionCaseFilter | tests: 538 passed

Add function_case option to sqlparse/cli.py
Done

sqlparse/cli.py

Add function_case option to sqlparse/cli.py | tests: 538 passed

Add regression tests for FunctionCaseFilter
Done

tests/test_function_case_regression.py

Add regression tests for FunctionCaseFilter | tests: 544 passed

Cần người duyệt kiểm tra bản vá trước khi áp dụng. - sqlparse/filters/others.py:184 [missing-test] New behavior has no corresponding test change in this diff. - sqlparse/filters/others.py:187 [missing-test] New behavior has no corresponding test change in this diff.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,20 @@
178
178
    def process(stmt):
179
179
        lines = split_unquoted_newlines(stmt)
180
180
        return '\n'.join(line.rstrip() for line in lines)
181
+
 
182
+
 
183
+
class FunctionCaseFilter:
184
+
    def __init__(self, case=None):
185
+
        self.case_func = getattr(str, case if case else 'upper')
186
+
 
187
+
    def process(self, stmt):
188
+
        if isinstance(stmt, sql.Function):
189
+
            name_token = stmt.tokens[0]
190
+
            leaves = list(name_token.flatten())
191
+
            if leaves:
192
+
                leaf = leaves[-1]
193
+
                if not leaf.value.strip().startswith('"'):
194
+
                    leaf.value = self.case_func(leaf.value)
195
+
        for sgroup in stmt.get_sublists():
196
+
            self.process(sgroup)
197
+
        return stmt
sqlparse/filters/__init__.py
@@ -21,6 +21,7 @@
21
21
    KeywordCaseFilter,
22
22
    TruncateStringFilter,
23
23
)
24
+
from sqlparse.filters.others import FunctionCaseFilter
24
25
 
25
26
__all__ = [
26
27
    'AlignedIndentFilter',
@@ -36,4 +37,5 @@
36
37
    'StripTrailingSemicolonFilter',
37
38
    'StripWhitespaceFilter',
38
39
    'TruncateStringFilter',
40
+
    'FunctionCaseFilter',
39
41
]
sqlparse/formatter.py
@@ -22,6 +22,10 @@
22
22
    if idcase not in [None, 'upper', 'lower', 'capitalize']:
23
23
        raise SQLParseError('Invalid value for identifier_case: '
24
24
                            f'{idcase!r}')
25
+
 
26
+
    fncase = options.get('function_case')
27
+
    if fncase not in [None, 'upper', 'lower', 'capitalize']:
28
+
        raise SQLParseError(f'Invalid value for function_case: {fncase!r}')
25
29
 
26
30
    ofrmt = options.get('output_format')
27
31
    if ofrmt not in [None, 'sql', 'python', 'php']:
@@ -74,7 +78,7 @@
74
78
    reindent_aligned = options.get('reindent_aligned', False)
75
79
    if reindent_aligned not in [True, False]:
76
80
        raise SQLParseError('Invalid value for reindent_aligned: '
77
-
                            f'{reindent!r}')
81
+
                            f'{reindent_aligned!r}')
78
82
    elif reindent_aligned:
79
83
        options['strip_whitespace'] = True
80
84
 
@@ -149,6 +153,11 @@
149
153
    if options.get('identifier_case'):
150
154
        stack.preprocess.append(
151
155
            filters.IdentifierCaseFilter(options['identifier_case']))
156
+
 
157
+
    if options.get('function_case'):
158
+
        stack.enable_grouping()
159
+
        stack.stmtprocess.append(
160
+
            filters.FunctionCaseFilter(options['function_case']))
152
161
 
153
162
    if options.get('truncate_strings'):
154
163
        stack.preprocess.append(filters.TruncateStringFilter(
sqlparse/cli.py
@@ -160,6 +160,13 @@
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
        '-f', '--functions',
165
+
        metavar='CHOICE',
166
+
        dest='function_case',
167
+
        choices=_CASE_CHOICES,
168
+
        help='change case of functions, CHOICE is one of {}'.format(
169
+
            ', '.join(f'"{x}"' for x in _CASE_CHOICES)))
163
170
    return parser
164
171
 
165
172
 
tests/test_function_case_regression.py (tệp mới)
@@ -0,0 +1,55 @@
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
def test_function_case_formatting():
7
+
    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
8
+
    formatted = sqlparse.format(
9
+
        sql,
10
+
        keyword_case="upper",
11
+
        identifier_case="lower",
12
+
        function_case="upper"
13
+
    )
14
+
    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
15
+
 
16
+
def test_schema_qualified_function():
17
+
    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
18
+
    formatted = sqlparse.format(
19
+
        sql,
20
+
        identifier_case="lower",
21
+
        function_case="upper"
22
+
    )
23
+
    # Note: identifier_case="lower" affects AppSchema and OrderPrice
24
+
    # function_case="upper" affects calc_total
25
+
    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
26
+
 
27
+
def test_double_quoted_function_name():
28
+
    sql = 'SELECT "myFunc"(col) FROM tbl'
29
+
    formatted = sqlparse.format(
30
+
        sql,
31
+
        function_case="upper"
32
+
    )
33
+
    assert '"myFunc"' in formatted
34
+
 
35
+
def test_invalid_function_case():
36
+
    with pytest.raises(SQLParseError):
37
+
        sqlparse.format("select count(x) from y", function_case="invalid")
38
+
 
39
+
def test_cli_function_case(capsys):
40
+
    from sqlparse.cli import create_parser
41
+
    import argparse
42
+
 
43
+
    parser = create_parser()
44
+
    # Simulate CLI call via parser.parse_args
45
+
    args = parser.parse_args(['-f', 'upper', 'select count(x) from y'])
46
+
    assert args.function_case == 'upper'
47
+
 
48
+
    args = parser.parse_args(['--functions', 'lower', 'select count(x) from y'])
49
+
    assert args.function_case == 'lower'
50
+
 
51
+
def test_cli_invalid_function_case():
52
+
    from sqlparse.cli import create_parser
53
+
    parser = create_parser()
54
+
    with pytest.raises(SystemExit):
55
+
        parser.parse_args(['-f', 'invalid', 'select count(x) from y'])
````

## Run và thao tác HTTP thực

````json
[
  {
    "label": "task",
    "request": {
      "task_id": "task-2bd9fc6770abdf1b8cd70d3e",
      "title": "Add `function_case` formatting option (`FunctionCaseFilter`) and `-f` / `--functions` CLI flag",
      "description": "# Add `function_case` formatting option (`FunctionCaseFilter`) and `-f` / `--functions` CLI flag\n\n## Overview\n\n`sqlparse.format()` supports `keyword_case` and `identifier_case`, but because SQL function names are lexed as `Token.Name` before grouping, `identifier_case` changes the case of both column/table identifiers and function names together. Users cannot format function calls in uppercase (e.g. `COUNT(user_id)`, `COALESCE(LOWER(email), 'none')`) while keeping table and column identifiers in lowercase.\n\n## Requirements\n\n1. **`FunctionCaseFilter` (`sqlparse/filters/others.py` & `sqlparse/filters/__init__.py`)**:\n   - Implement `FunctionCaseFilter(case=None)` in `sqlparse/filters/others.py` and export it in `sqlparse/filters/__init__.py` (`__all__`):\n     - `case` defaults to `'upper'` when `None` and uses `getattr(str, case)` (`'upper'`, `'lower'`, `'capitalize'`).\n     - `process(self, stmt)` recursively traverses `stmt` and its sublists (`get_sublists()`).\n     - Whenever a `sql.Function` node is encountered, convert the unquoted function name token(s) in `func.tokens[0]` (skipping tokens whose stripped value starts with `\"`), without altering function arguments inside `Parenthesis` or the schema prefix of a qualified function call (`my_schema.my_func(x)` -> `my_schema.MY_FUNC(x)`).\n\n2. **Formatter Validation & Stack Wiring (`sqlparse/formatter.py`)**:\n   - In `validate_options(options)`:\n     - Validate `fncase = options.get('function_case')` is in `[None, 'upper', 'lower', 'capitalize']`; otherwise raise `SQLParseError(f'Invalid value for function_case: {fncase!r}')`.\n   - In `build_filter_stack(stack, options)`:\n     - When `options.get('function_case')` is set, call `stack.enable_grouping()` and append `filters.FunctionCaseFilter(options['function_case'])` to `stack.stmtprocess`.\n\n3. **CLI Option (`sqlparse/cli.py`)**:\n   - In `create_parser()`, add `-f`, `--functions` with `metavar='CHOICE'`, `dest='function_case'`, `choices=_CASE_CHOICES`.\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"select count(user_id), coalesce(lower(name), 'n/a') from users\", keyword_case=\"upper\", identifier_case=\"lower\", function_case=\"upper\")` returns `\"SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users\"`.\n2. Schema-qualified functions (`SELECT AppSchema.calc_total(OrderPrice) FROM Orders`) with `identifier_case=\"lower\", function_case=\"upper\"` format as `\"SELECT appschema.CALC_TOTAL(orderprice) FROM orders\"`.\n3. Double-quoted function names (`SELECT \"myFunc\"(col) FROM tbl`) are not case-converted by `function_case`.\n4. Passing an invalid `function_case=\"invalid\"` raises `SQLParseError`.\n5. CLI flag `-f upper` / `--functions lower` formats function names accordingly.",
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/feature-002"
    },
    "response": {
      "task_id": "task-2bd9fc6770abdf1b8cd70d3e",
      "run_id": "task-2bd9fc6770abdf1b8cd70d3e",
      "status": "needs_user",
      "stop_reason": "review_required",
      "detail": "Cần người duyệt kiểm tra bản vá trước khi áp dụng.\n- sqlparse/filters/others.py:184 [missing-test] New behavior has no corresponding test change in this diff.\n- sqlparse/filters/others.py:187 [missing-test] New behavior has no corresponding test change in this diff.",
      "plan": {
        "goal": "Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names and expose it via `sqlparse.format()` and the CLI.",
        "constraints": [
          "Function names in double quotes must not be case-converted.",
          "Schema prefixes in qualified function calls (e.g., `schema.func()`) must not be case-converted.",
          "Function arguments inside `Parenthesis` must not be case-converted.",
          "New tests must be in new files under `tests/`.",
          "The implementation must not break existing functionality."
        ],
        "acceptance_criteria": [
          "sqlparse.format(\"select count(user_id) from users\", function_case=\"upper\") returns \"SELECT COUNT(user_id) FROM users\".",
          "Schema-qualified functions like 'schema.func()' have the function part uppercased but the schema part preserved (or handled by identifier_case).",
          "Double-quoted function names like '\"myFunc\"()' are not modified.",
          "Invalid 'function_case' values raise a SQLParseError.",
          "The CLI flag `-f` or `--functions` correctly applies the case filter."
        ],
        "steps": [
          {
            "id": "S1",
            "title": "Implement FunctionCaseFilter in sqlparse/filters/others.py",
            "files": [
              "sqlparse/filters/others.py"
            ],
            "status": "done",
            "result": "Implement FunctionCaseFilter in sqlparse/filters/others.py | tests: 538 passed",
            "tests": [
              "tests/test_format.py"
            ],
            "attempts": 0,
            "patch": "--- a/sqlparse/filters/others.py\n+++ b/sqlparse/filters/others.py\n@@ -178,3 +178,20 @@\n     def process(stmt):\n         lines = split_unquoted_newlines(stmt)\n         return '\\n'.join(line.rstrip() for line in lines)\n+\n+\n+class FunctionCaseFilter:\n+    def __init__(self, case=None):\n+        self.case_func = getattr(str, case if case else 'upper')\n+\n+    def process(self, stmt):\n+        if isinstance(stmt, sql.Function):\n+            name_token = stmt.tokens[0]\n+            leaves = list(name_token.flatten())\n+            if leaves:\n+                leaf = leaves[-1]\n+                if not leaf.value.strip().startswith('\"'):\n+                    leaf.value = self.case_func(leaf.value)\n+        for sgroup in stmt.get_sublists():\n+            self.process(sgroup)\n+        return stmt\n"
          },
          {
            "id": "S2",
            "title": "Export FunctionCaseFilter in sqlparse/filters/__init__.py",
            "files": [
              "sqlparse/filters/__init__.py"
            ],
            "status": "done",
            "result": "Export FunctionCaseFilter in sqlparse/filters/__init__.py | tests: 538 passed",
            "tests": [],
            "attempts": 0,
            "patch": "--- a/sqlparse/filters/__init__.py\n+++ b/sqlparse/filters/__init__.py\n@@ -21,6 +21,7 @@\n     KeywordCaseFilter,\n     TruncateStringFilter,\n )\n+from sqlparse.filters.others import FunctionCaseFilter\n \n __all__ = [\n     'AlignedIndentFilter',\n@@ -36,4 +37,5 @@\n     'StripTrailingSemicolonFilter',\n     'StripWhitespaceFilter',\n     'TruncateStringFilter',\n+    'FunctionCaseFilter',\n ]\n"
          },
          {
            "id": "S3",
            "title": "Update sqlparse/formatter.py to validate and use FunctionCaseFilter",
            "files": [
              "sqlparse/formatter.py"
            ],
            "status": "done",
            "result": "Update sqlparse/formatter.py to validate and use FunctionCaseFilter | tests: 538 passed",
            "tests": [
              "tests/test_format.py"
            ],
            "attempts": 0,
            "patch": "--- a/sqlparse/formatter.py\n+++ b/sqlparse/formatter.py\n@@ -22,6 +22,10 @@\n     if idcase not in [None, 'upper', 'lower', 'capitalize']:\n         raise SQLParseError('Invalid value for identifier_case: '\n                             f'{idcase!r}')\n+\n+    fncase = options.get('function_case')\n+    if fncase not in [None, 'upper', 'lower', 'capitalize']:\n+        raise SQLParseError(f'Invalid value for function_case: {fncase!r}')\n \n     ofrmt = options.get('output_format')\n     if ofrmt not in [None, 'sql', 'python', 'php']:\n@@ -74,7 +78,7 @@\n     reindent_aligned = options.get('reindent_aligned', False)\n     if reindent_aligned not in [True, False]:\n         raise SQLParseError('Invalid value for reindent_aligned: '\n-                            f'{reindent!r}')\n+                            f'{reindent_aligned!r}')\n     elif reindent_aligned:\n         options['strip_whitespace'] = True\n \n@@ -149,6 +153,11 @@\n     if options.get('identifier_case'):\n         stack.preprocess.append(\n             filters.IdentifierCaseFilter(options['identifier_case']))\n+\n+    if options.get('function_case'):\n+        stack.enable_grouping()\n+        stack.stmtprocess.append(\n+            filters.FunctionCaseFilter(options['function_case']))\n \n     if options.get('truncate_strings'):\n         stack.preprocess.append(filters.TruncateStringFilter(\n"
          },
          {
            "id": "S4",
            "title": "Add function_case option to sqlparse/cli.py",
            "files": [
              "sqlparse/cli.py"
            ],
            "status": "done",
            "result": "Add function_case option to sqlparse/cli.py | tests: 538 passed",
            "tests": [
              "tests/test_cli.py"
            ],
            "attempts": 0,
            "patch": "--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,13 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group.add_argument(\n+        '-f', '--functions',\n+        metavar='CHOICE',\n+        dest='function_case',\n+        choices=_CASE_CHOICES,\n+        help='change case of functions, CHOICE is one of {}'.format(\n+            ', '.join(f'\"{x}\"' for x in _CASE_CHOICES)))\n     return parser\n \n \n"
          },
          {
            "id": "S5",
            "title": "Add regression tests for FunctionCaseFilter",
            "files": [
              "tests/test_function_case_regression.py"
            ],
            "status": "done",
            "result": "Add regression tests for FunctionCaseFilter | tests: 544 passed",
            "tests": [],
            "attempts": 0,
            "patch": "--- /dev/null\n+++ b/tests/test_function_case_regression.py\n@@ -0,0 +1,55 @@\n+import pytest\n+import sqlparse\n+from sqlparse.exceptions import SQLParseError\n+from sqlparse.cli import main\n+\n+def test_function_case_formatting():\n+    sql = \"select count(user_id), coalesce(lower(name), 'n/a') from users\"\n+    formatted = sqlparse.format(\n+        sql,\n+        keyword_case=\"upper\",\n+        identifier_case=\"lower\",\n+        function_case=\"upper\"\n+    )\n+    assert formatted == \"SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users\"\n+\n+def test_schema_qualified_function():\n+    sql = \"SELECT AppSchema.calc_total(OrderPrice) FROM Orders\"\n+    formatted = sqlparse.format(\n+        sql,\n+        identifier_case=\"lower\",\n+        function_case=\"upper\"\n+    )\n+    # Note: identifier_case=\"lower\" affects AppSchema and OrderPrice\n+    # function_case=\"upper\" affects calc_total\n+    assert formatted == \"SELECT appschema.CALC_TOTAL(orderprice) FROM orders\"\n+\n+def test_double_quoted_function_name():\n+    sql = 'SELECT \"myFunc\"(col) FROM tbl'\n+    formatted = sqlparse.format(\n+        sql,\n+        function_case=\"upper\"\n+    )\n+    assert '\"myFunc\"' in formatted\n+\n+def test_invalid_function_case():\n+    with pytest.raises(SQLParseError):\n+        sqlparse.format(\"select count(x) from y\", function_case=\"invalid\")\n+\n+def test_cli_function_case(capsys):\n+    from sqlparse.cli import create_parser\n+    import argparse\n+\n+    parser = create_parser()\n+    # Simulate CLI call via parser.parse_args\n+    args = parser.parse_args(['-f', 'upper', 'select count(x) from y'])\n+    assert args.function_case == 'upper'\n+\n+    args = parser.parse_args(['--functions', 'lower', 'select count(x) from y'])\n+    assert args.function_case == 'lower'\n+\n+def test_cli_invalid_function_case():\n+    from sqlparse.cli import create_parser\n+    parser = create_parser()\n+    with pytest.raises(SystemExit):\n+        parser.parse_args(['-f', 'invalid', 'select count(x) from y'])\n"
          }
        ],
        "specification": "# Add `function_case` formatting option (`FunctionCaseFilter`) and `-f` / `--functions` CLI flag\n\n## Overview\n\n`sqlparse.format()` supports `keyword_case` and `identifier_case`, but because SQL function names are lexed as `Token.Name` before grouping, `identifier_case` changes the case of both column/table identifiers and function names together. Users cannot format function calls in uppercase (e.g. `COUNT(user_id)`, `COALESCE(LOWER(email), 'none')`) while keeping table and column identifiers in lowercase.\n\n## Requirements\n\n1. **`FunctionCaseFilter` (`sqlparse/filters/others.py` & `sqlparse/filters/__init__.py`)**:\n   - Implement `FunctionCaseFilter(case=None)` in `sqlparse/filters/others.py` and export it in `sqlparse/filters/__init__.py` (`__all__`):\n     - `case` defaults to `'upper'` when `None` and uses `getattr(str, case)` (`'upper'`, `'lower'`, `'capitalize'`).\n     - `process(self, stmt)` recursively traverses `stmt` and its sublists (`get_sublists()`).\n     - Whenever a `sql.Function` node is encountered, convert the unquoted function name token(s) in `func.tokens[0]` (skipping tokens whose stripped value starts with `\"`), without altering function arguments inside `Parenthesis` or the schema prefix of a qualified function call (`my_schema.my_func(x)` -> `my_schema.MY_FUNC(x)`).\n\n2. **Formatter Validation & Stack Wiring (`sqlparse/formatter.py`)**:\n   - In `validate_options(options)`:\n     - Validate `fncase = options.get('function_case')` is in `[None, 'upper', 'lower', 'capitalize']`; otherwise raise `SQLParseError(f'Invalid value for function_case: {fncase!r}')`.\n   - In `build_filter_stack(stack, options)`:\n     - When `options.get('function_case')` is set, call `stack.enable_grouping()` and append `filters.FunctionCaseFilter(options['function_case'])` to `stack.stmtprocess`.\n\n3. **CLI Option (`sqlparse/cli.py`)**:\n   - In `create_parser()`, add `-f`, `--functions` with `metavar='CHOICE'`, `dest='function_case'`, `choices=_CASE_CHOICES`.\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"select count(user_id), coalesce(lower(name), 'n/a') from users\", keyword_case=\"upper\", identifier_case=\"lower\", function_case=\"upper\")` returns `\"SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users\"`.\n2. Schema-qualified functions (`SELECT AppSchema.calc_total(OrderPrice) FROM Orders`) with `identifier_case=\"lower\", function_case=\"upper\"` format as `\"SELECT appschema.CALC_TOTAL(orderprice) FROM orders\"`.\n3. Double-quoted function names (`SELECT \"myFunc\"(col) FROM tbl`) are not case-converted by `function_case`.\n4. Passing an invalid `function_case=\"invalid\"` raises `SQLParseError`.\n5. CLI flag `-f upper` / `--functions lower` formats function names accordingly.",
        "conventions": {}
      },
      "workspace": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-2bd9fc6770abdf1b8cd70d3e/agent-ws-1xcuqd51/feature-002",
      "task_dir": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-2bd9fc6770abdf1b8cd70d3e/agent-ws-1xcuqd51/feature-002/.agent_memory/tasks/task-2bd9fc6770abdf1b8cd70d3e",
      "diff": "--- a/sqlparse/filters/others.py\n+++ b/sqlparse/filters/others.py\n@@ -178,3 +178,20 @@\n     def process(stmt):\n         lines = split_unquoted_newlines(stmt)\n         return '\\n'.join(line.rstrip() for line in lines)\n+\n+\n+class FunctionCaseFilter:\n+    def __init__(self, case=None):\n+        self.case_func = getattr(str, case if case else 'upper')\n+\n+    def process(self, stmt):\n+        if isinstance(stmt, sql.Function):\n+            name_token = stmt.tokens[0]\n+            leaves = list(name_token.flatten())\n+            if leaves:\n+                leaf = leaves[-1]\n+                if not leaf.value.strip().startswith('\"'):\n+                    leaf.value = self.case_func(leaf.value)\n+        for sgroup in stmt.get_sublists():\n+            self.process(sgroup)\n+        return stmt\n--- a/sqlparse/filters/__init__.py\n+++ b/sqlparse/filters/__init__.py\n@@ -21,6 +21,7 @@\n     KeywordCaseFilter,\n     TruncateStringFilter,\n )\n+from sqlparse.filters.others import FunctionCaseFilter\n \n __all__ = [\n     'AlignedIndentFilter',\n@@ -36,4 +37,5 @@\n     'StripTrailingSemicolonFilter',\n     'StripWhitespaceFilter',\n     'TruncateStringFilter',\n+    'FunctionCaseFilter',\n ]\n--- a/sqlparse/formatter.py\n+++ b/sqlparse/formatter.py\n@@ -22,6 +22,10 @@\n     if idcase not in [None, 'upper', 'lower', 'capitalize']:\n         raise SQLParseError('Invalid value for identifier_case: '\n                             f'{idcase!r}')\n+\n+    fncase = options.get('function_case')\n+    if fncase not in [None, 'upper', 'lower', 'capitalize']:\n+        raise SQLParseError(f'Invalid value for function_case: {fncase!r}')\n \n     ofrmt = options.get('output_format')\n     if ofrmt not in [None, 'sql', 'python', 'php']:\n@@ -74,7 +78,7 @@\n     reindent_aligned = options.get('reindent_aligned', False)\n     if reindent_aligned not in [True, False]:\n         raise SQLParseError('Invalid value for reindent_aligned: '\n-                            f'{reindent!r}')\n+                            f'{reindent_aligned!r}')\n     elif reindent_aligned:\n         options['strip_whitespace'] = True\n \n@@ -149,6 +153,11 @@\n     if options.get('identifier_case'):\n         stack.preprocess.append(\n             filters.IdentifierCaseFilter(options['identifier_case']))\n+\n+    if options.get('function_case'):\n+        stack.enable_grouping()\n+        stack.stmtprocess.append(\n+            filters.FunctionCaseFilter(options['function_case']))\n \n     if options.get('truncate_strings'):\n         stack.preprocess.append(filters.TruncateStringFilter(\n--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,13 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group.add_argument(\n+        '-f', '--functions',\n+        metavar='CHOICE',\n+        dest='function_case',\n+        choices=_CASE_CHOICES,\n+        help='change case of functions, CHOICE is one of {}'.format(\n+            ', '.join(f'\"{x}\"' for x in _CASE_CHOICES)))\n     return parser\n \n \n--- /dev/null\n+++ b/tests/test_function_case_regression.py\n@@ -0,0 +1,55 @@\n+import pytest\n+import sqlparse\n+from sqlparse.exceptions import SQLParseError\n+from sqlparse.cli import main\n+\n+def test_function_case_formatting():\n+    sql = \"select count(user_id), coalesce(lower(name), 'n/a') from users\"\n+    formatted = sqlparse.format(\n+        sql,\n+        keyword_case=\"upper\",\n+        identifier_case=\"lower\",\n+        function_case=\"upper\"\n+    )\n+    assert formatted == \"SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users\"\n+\n+def test_schema_qualified_function():\n+    sql = \"SELECT AppSchema.calc_total(OrderPrice) FROM Orders\"\n+    formatted = sqlparse.format(\n+        sql,\n+        identifier_case=\"lower\",\n+        function_case=\"upper\"\n+    )\n+    # Note: identifier_case=\"lower\" affects AppSchema and OrderPrice\n+    # function_case=\"upper\" affects calc_total\n+    assert formatted == \"SELECT appschema.CALC_TOTAL(orderprice) FROM orders\"\n+\n+def test_double_quoted_function_name():\n+    sql = 'SELECT \"myFunc\"(col) FROM tbl'\n+    formatted = sqlparse.format(\n+        sql,\n+        function_case=\"upper\"\n+    )\n+    assert '\"myFunc\"' in formatted\n+\n+def test_invalid_function_case():\n+    with pytest.raises(SQLParseError):\n+        sqlparse.format(\"select count(x) from y\", function_case=\"invalid\")\n+\n+def test_cli_function_case(capsys):\n+    from sqlparse.cli import create_parser\n+    import argparse\n+\n+    parser = create_parser()\n+    # Simulate CLI call via parser.parse_args\n+    args = parser.parse_args(['-f', 'upper', 'select count(x) from y'])\n+    assert args.function_case == 'upper'\n+\n+    args = parser.parse_args(['--functions', 'lower', 'select count(x) from y'])\n+    assert args.function_case == 'lower'\n+\n+def test_cli_invalid_function_case():\n+    from sqlparse.cli import create_parser\n+    parser = create_parser()\n+    with pytest.raises(SystemExit):\n+        parser.parse_args(['-f', 'invalid', 'select count(x) from y'])\n",
      "files_changed": [
        "sqlparse/cli.py",
        "sqlparse/filters/__init__.py",
        "sqlparse/filters/others.py",
        "sqlparse/formatter.py",
        "tests/test_function_case_regression.py"
      ],
      "resumed": false,
      "approval_requests": [],
      "next_steps": [
        "Cần người duyệt kiểm tra bản vá trước khi áp dụng.\n- sqlparse/filters/others.py:184 [missing-test] New behavior has no corresponding test change in this diff.\n- sqlparse/filters/others.py:187 [missing-test] New behavior has no corresponding test change in this diff."
      ],
      "trace": [
        {
          "step": "feature_step",
          "seq": 1,
          "ts": "2026-12-16T16:03:28.632019+00:00",
          "node": "plan_task",
          "active": ""
        },
        {
          "step": "llm_call",
          "seq": 2,
          "ts": "2026-12-16T16:03:34.533524+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 1753,
          "completion_tokens": 619,
          "cost_usd": 0,
          "duration_ms": 5894
        },
        {
          "step": "plan_created",
          "seq": 3,
          "ts": "2026-12-16T16:03:37.503863+00:00",
          "steps": 5
        },
        {
          "step": "feature_step_end",
          "seq": 4,
          "ts": "2026-12-16T16:03:37.505195+00:00",
          "node": "plan_task",
          "duration_ms": 8873
        },
        {
          "step": "feature_step",
          "seq": 5,
          "ts": "2026-12-16T16:03:37.514852+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 6,
          "ts": "2026-12-16T16:03:37.516476+00:00",
          "step_id": "S1",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 7,
          "ts": "2026-12-16T16:03:37.516640+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 8,
          "ts": "2026-12-16T16:03:37.526507+00:00",
          "node": "propose_step",
          "active": "S1"
        },
        {
          "step": "llm_call",
          "seq": 9,
          "ts": "2026-12-16T16:03:39.357928+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 5448,
          "completion_tokens": 145,
          "cost_usd": 0,
          "duration_ms": 1820
        },
        {
          "step": "llm_call",
          "seq": 10,
          "ts": "2026-12-16T16:03:41.168360+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3569,
          "completion_tokens": 161,
          "cost_usd": 0,
          "duration_ms": 1804
        },
        {
          "step": "step_patch_recorded",
          "seq": 11,
          "ts": "2026-12-16T16:03:41.173009+00:00",
          "step_id": "S1",
          "chars": 795
        },
        {
          "step": "feature_step_end",
          "seq": 12,
          "ts": "2026-12-16T16:03:41.173137+00:00",
          "node": "propose_step",
          "duration_ms": 3646
        },
        {
          "step": "feature_step",
          "seq": 13,
          "ts": "2026-12-16T16:03:41.182254+00:00",
          "node": "apply_step",
          "active": "S1"
        },
        {
          "step": "step_patch_applied",
          "seq": 14,
          "ts": "2026-12-16T16:03:41.887216+00:00",
          "step_id": "S1",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 15,
          "ts": "2026-12-16T16:03:41.889116+00:00",
          "node": "apply_step",
          "duration_ms": 706
        },
        {
          "step": "feature_step",
          "seq": 16,
          "ts": "2026-12-16T16:03:41.895348+00:00",
          "node": "verify_step",
          "active": "S1"
        },
        {
          "step": "step_tested",
          "seq": 17,
          "ts": "2026-12-16T16:03:44.591221+00:00",
          "step_id": "S1",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 18,
          "ts": "2026-12-16T16:03:44.593090+00:00",
          "step_id": "S1"
        },
        {
          "step": "feature_step_end",
          "seq": 19,
          "ts": "2026-12-16T16:03:44.593226+00:00",
          "node": "verify_step",
          "duration_ms": 2697
        },
        {
          "step": "feature_step",
          "seq": 20,
          "ts": "2026-12-16T16:03:44.602656+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 21,
          "ts": "2026-12-16T16:03:44.604703+00:00",
          "step_id": "S2",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 22,
          "ts": "2026-12-16T16:03:44.604853+00:00",
          "node": "select_step",
          "duration_ms": 2
        },
        {
          "step": "feature_step",
          "seq": 23,
          "ts": "2026-12-16T16:03:44.611183+00:00",
          "node": "propose_step",
          "active": "S2"
        },
        {
          "step": "llm_call",
          "seq": 24,
          "ts": "2026-12-16T16:03:45.508520+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 2993,
          "completion_tokens": 67,
          "cost_usd": 0,
          "duration_ms": 894
        },
        {
          "step": "step_patch_recorded",
          "seq": 25,
          "ts": "2026-12-16T16:03:45.509981+00:00",
          "step_id": "S2",
          "chars": 385
        },
        {
          "step": "feature_step_end",
          "seq": 26,
          "ts": "2026-12-16T16:03:45.510083+00:00",
          "node": "propose_step",
          "duration_ms": 898
        },
        {
          "step": "feature_step",
          "seq": 27,
          "ts": "2026-12-16T16:03:45.517782+00:00",
          "node": "apply_step",
          "active": "S2"
        },
        {
          "step": "step_patch_applied",
          "seq": 28,
          "ts": "2026-12-16T16:03:46.227043+00:00",
          "step_id": "S2",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 29,
          "ts": "2026-12-16T16:03:46.229409+00:00",
          "node": "apply_step",
          "duration_ms": 711
        },
        {
          "step": "feature_step",
          "seq": 30,
          "ts": "2026-12-16T16:03:46.234602+00:00",
          "node": "verify_step",
          "active": "S2"
        },
        {
          "step": "step_tested",
          "seq": 31,
          "ts": "2026-12-16T16:03:48.851534+00:00",
          "step_id": "S2",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 32,
          "ts": "2026-12-16T16:03:48.853152+00:00",
          "step_id": "S2"
        },
        {
          "step": "feature_step_end",
          "seq": 33,
          "ts": "2026-12-16T16:03:48.853290+00:00",
          "node": "verify_step",
          "duration_ms": 2618
        },
        {
          "step": "feature_step",
          "seq": 34,
          "ts": "2026-12-16T16:03:48.859364+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 35,
          "ts": "2026-12-16T16:03:48.861353+00:00",
          "step_id": "S3",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 36,
          "ts": "2026-12-16T16:03:48.861562+00:00",
          "node": "select_step",
          "duration_ms": 2
        },
        {
          "step": "feature_step",
          "seq": 37,
          "ts": "2026-12-16T16:03:48.870846+00:00",
          "node": "propose_step",
          "active": "S3"
        },
        {
          "step": "llm_call",
          "seq": 38,
          "ts": "2026-12-16T16:04:08.335892+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 4765,
          "completion_tokens": 2012,
          "cost_usd": 0,
          "duration_ms": 19459
        },
        {
          "step": "step_patch_recorded",
          "seq": 39,
          "ts": "2026-12-16T16:04:08.340415+00:00",
          "step_id": "S3",
          "chars": 1346
        },
        {
          "step": "feature_step_end",
          "seq": 40,
          "ts": "2026-12-16T16:04:08.340556+00:00",
          "node": "propose_step",
          "duration_ms": 19469
        },
        {
          "step": "feature_step",
          "seq": 41,
          "ts": "2026-12-16T16:04:08.347854+00:00",
          "node": "apply_step",
          "active": "S3"
        },
        {
          "step": "step_patch_applied",
          "seq": 42,
          "ts": "2026-12-16T16:04:09.146829+00:00",
          "step_id": "S3",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 43,
          "ts": "2026-12-16T16:04:09.149290+00:00",
          "node": "apply_step",
          "duration_ms": 801
        },
        {
          "step": "feature_step",
          "seq": 44,
          "ts": "2026-12-16T16:04:09.157161+00:00",
          "node": "verify_step",
          "active": "S3"
        },
        {
          "step": "step_tested",
          "seq": 45,
          "ts": "2026-12-16T16:04:12.332925+00:00",
          "step_id": "S3",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 46,
          "ts": "2026-12-16T16:04:12.334231+00:00",
          "step_id": "S3"
        },
        {
          "step": "feature_step_end",
          "seq": 47,
          "ts": "2026-12-16T16:04:12.334340+00:00",
          "node": "verify_step",
          "duration_ms": 3177
        },
        {
          "step": "feature_step",
          "seq": 48,
          "ts": "2026-12-16T16:04:12.340650+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 49,
          "ts": "2026-12-16T16:04:12.342107+00:00",
          "step_id": "S4",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 50,
          "ts": "2026-12-16T16:04:12.342240+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 51,
          "ts": "2026-12-16T16:04:12.349711+00:00",
          "node": "propose_step",
          "active": "S4"
        },
        {
          "step": "llm_call",
          "seq": 52,
          "ts": "2026-12-16T16:04:13.556765+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 4798,
          "completion_tokens": 93,
          "cost_usd": 0,
          "duration_ms": 1202
        },
        {
          "step": "step_patch_recorded",
          "seq": 53,
          "ts": "2026-12-16T16:04:13.560182+00:00",
          "step_id": "S4",
          "chars": 449
        },
        {
          "step": "feature_step_end",
          "seq": 54,
          "ts": "2026-12-16T16:04:13.560403+00:00",
          "node": "propose_step",
          "duration_ms": 1210
        },
        {
          "step": "feature_step",
          "seq": 55,
          "ts": "2026-12-16T16:04:13.570134+00:00",
          "node": "apply_step",
          "active": "S4"
        },
        {
          "step": "step_patch_applied",
          "seq": 56,
          "ts": "2026-12-16T16:04:14.299167+00:00",
          "step_id": "S4",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 57,
          "ts": "2026-12-16T16:04:14.300476+00:00",
          "node": "apply_step",
          "duration_ms": 730
        },
        {
          "step": "feature_step",
          "seq": 58,
          "ts": "2026-12-16T16:04:14.308054+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 59,
          "ts": "2026-12-16T16:04:17.014359+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 60,
          "ts": "2026-12-16T16:04:17.015986+00:00",
          "step_id": "S4"
        },
        {
          "step": "feature_step_end",
          "seq": 61,
          "ts": "2026-12-16T16:04:17.016293+00:00",
          "node": "verify_step",
          "duration_ms": 2708
        },
        {
          "step": "feature_step",
          "seq": 62,
          "ts": "2026-12-16T16:04:17.023995+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 63,
          "ts": "2026-12-16T16:04:17.026028+00:00",
          "step_id": "S5",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 64,
          "ts": "2026-12-16T16:04:17.026197+00:00",
          "node": "select_step",
          "duration_ms": 2
        },
        {
          "step": "feature_step",
          "seq": 65,
          "ts": "2026-12-16T16:04:17.032829+00:00",
          "node": "propose_step",
          "active": "S5"
        },
        {
          "step": "llm_call",
          "seq": 66,
          "ts": "2026-12-16T16:04:22.322126+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3115,
          "completion_tokens": 541,
          "cost_usd": 0,
          "duration_ms": 5285
        },
        {
          "step": "step_patch_recorded",
          "seq": 67,
          "ts": "2026-12-16T16:04:22.324570+00:00",
          "step_id": "S5",
          "chars": 1975
        },
        {
          "step": "feature_step_end",
          "seq": 68,
          "ts": "2026-12-16T16:04:22.324705+00:00",
          "node": "propose_step",
          "duration_ms": 5291
        },
        {
          "step": "feature_step",
          "seq": 69,
          "ts": "2026-12-16T16:04:22.333961+00:00",
          "node": "apply_step",
          "active": "S5"
        },
        {
          "step": "step_patch_applied",
          "seq": 70,
          "ts": "2026-12-16T16:04:23.020949+00:00",
          "step_id": "S5",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 71,
          "ts": "2026-12-16T16:04:23.022420+00:00",
          "node": "apply_step",
          "duration_ms": 688
        },
        {
          "step": "feature_step",
          "seq": 72,
          "ts": "2026-12-16T16:04:23.032276+00:00",
          "node": "verify_step",
          "active": "S5"
        },
        {
          "step": "step_tested",
          "seq": 73,
          "ts": "2026-12-16T16:04:25.835225+00:00",
          "step_id": "S5",
          "status": "completed",
          "tests": 546
        },
        {
          "step": "step_done",
          "seq": 74,
          "ts": "2026-12-16T16:04:25.837655+00:00",
          "step_id": "S5"
        },
        {
          "step": "feature_step_end",
          "seq": 75,
          "ts": "2026-12-16T16:04:25.837895+00:00",
          "node": "verify_step",
          "duration_ms": 2805
        },
        {
          "step": "feature_step",
          "seq": 76,
          "ts": "2026-12-16T16:04:25.844193+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "feature_step_end",
          "seq": 77,
          "ts": "2026-12-16T16:04:25.844351+00:00",
          "node": "select_step",
          "duration_ms": 0
        },
        {
          "step": "feature_step",
          "seq": 78,
          "ts": "2026-12-16T16:04:25.850037+00:00",
          "node": "finalize",
          "active": ""
        },
        {
          "step": "review_request",
          "seq": 79,
          "ts": "2026-12-16T16:04:25.853840+00:00",
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "llm_call",
          "seq": 80,
          "ts": "2026-12-16T16:04:28.292598+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 5022,
          "completion_tokens": 13,
          "cost_usd": 0,
          "duration_ms": 362
        },
        {
          "step": "review_report",
          "seq": 81,
          "ts": "2026-12-16T16:04:28.293213+00:00",
          "verdict": "request_changes",
          "findings": [
            {
              "file": "sqlparse/filters/others.py",
              "line": 184,
              "severity": "medium",
              "rule": "missing-test",
              "message": "New behavior has no corresponding test change in this diff.",
              "suggestion": "Add a test covering the new function and its boundary behavior."
            },
            {
              "file": "sqlparse/filters/others.py",
              "line": 187,
              "severity": "medium",
              "rule": "missing-test",
              "message": "New behavior has no corresponding test change in this diff.",
              "suggestion": "Add a test covering the new function and its boundary behavior."
            }
          ],
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "delivery_review",
          "seq": 82,
          "ts": "2026-12-16T16:04:28.293435+00:00",
          "status": "needs_revision",
          "rounds": 1,
          "diff_sha256": "27eddc5faa212a2c354c4e24105dfb26c0f06e09ff5737621cd7aa79608bb091"
        },
        {
          "step": "feature_step_end",
          "seq": 83,
          "ts": "2026-12-16T16:04:28.295692+00:00",
          "node": "finalize",
          "duration_ms": 2445
        },
        {
          "step": "run_summary",
          "seq": 84,
          "ts": "2026-12-16T16:04:28.295692+00:00",
          "duration_ms": 59663,
          "tokens": {
            "prompt": 31463,
            "completion": 3651,
            "total": 35114
          },
          "cost_usd": 0,
          "tool_calls": 0,
          "llm_calls": 8,
          "status": "needs_user"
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
    "resolved": true,
    "regressions": [],
    "tests_passed": 542,
    "tests_failed": 0,
    "issue_id": "feature-002",
    "type": "feature",
    "status": "resolved",
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "timed_out": false,
    "duration_seconds": 2.679,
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
  },
  "agent_status": "needs_user",
  "stop_reason": "review_required",
  "changed_files": [
    "sqlparse/cli.py",
    "sqlparse/filters/__init__.py",
    "sqlparse/filters/others.py",
    "sqlparse/formatter.py",
    "tests/test_function_case_regression.py"
  ],
  "diff_present": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: .

Thứ tự step: feature_step → plan_created → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → feature_step_end → feature_step → review_request → review_report → delivery_review → feature_step_end → run_summary.

### Diff thực từ sandbox

````diff
--- a/sqlparse/filters/others.py
+++ b/sqlparse/filters/others.py
@@ -178,3 +178,20 @@
     def process(stmt):
         lines = split_unquoted_newlines(stmt)
         return '\n'.join(line.rstrip() for line in lines)
+
+
+class FunctionCaseFilter:
+    def __init__(self, case=None):
+        self.case_func = getattr(str, case if case else 'upper')
+
+    def process(self, stmt):
+        if isinstance(stmt, sql.Function):
+            name_token = stmt.tokens[0]
+            leaves = list(name_token.flatten())
+            if leaves:
+                leaf = leaves[-1]
+                if not leaf.value.strip().startswith('"'):
+                    leaf.value = self.case_func(leaf.value)
+        for sgroup in stmt.get_sublists():
+            self.process(sgroup)
+        return stmt
--- a/sqlparse/filters/__init__.py
+++ b/sqlparse/filters/__init__.py
@@ -21,6 +21,7 @@
     KeywordCaseFilter,
     TruncateStringFilter,
 )
+from sqlparse.filters.others import FunctionCaseFilter
 
 __all__ = [
     'AlignedIndentFilter',
@@ -36,4 +37,5 @@
     'StripTrailingSemicolonFilter',
     'StripWhitespaceFilter',
     'TruncateStringFilter',
+    'FunctionCaseFilter',
 ]
--- a/sqlparse/formatter.py
+++ b/sqlparse/formatter.py
@@ -22,6 +22,10 @@
     if idcase not in [None, 'upper', 'lower', 'capitalize']:
         raise SQLParseError('Invalid value for identifier_case: '
                             f'{idcase!r}')
+
+    fncase = options.get('function_case')
+    if fncase not in [None, 'upper', 'lower', 'capitalize']:
+        raise SQLParseError(f'Invalid value for function_case: {fncase!r}')
 
     ofrmt = options.get('output_format')
     if ofrmt not in [None, 'sql', 'python', 'php']:
@@ -74,7 +78,7 @@
     reindent_aligned = options.get('reindent_aligned', False)
     if reindent_aligned not in [True, False]:
         raise SQLParseError('Invalid value for reindent_aligned: '
-                            f'{reindent!r}')
+                            f'{reindent_aligned!r}')
     elif reindent_aligned:
         options['strip_whitespace'] = True
 
@@ -149,6 +153,11 @@
     if options.get('identifier_case'):
         stack.preprocess.append(
             filters.IdentifierCaseFilter(options['identifier_case']))
+
+    if options.get('function_case'):
+        stack.enable_grouping()
+        stack.stmtprocess.append(
+            filters.FunctionCaseFilter(options['function_case']))
 
     if options.get('truncate_strings'):
         stack.preprocess.append(filters.TruncateStringFilter(
--- a/sqlparse/cli.py
+++ b/sqlparse/cli.py
@@ -160,6 +160,13 @@
         default='utf-8',
         help='Specify the input encoding (default utf-8)')
 
+    group.add_argument(
+        '-f', '--functions',
+        metavar='CHOICE',
+        dest='function_case',
+        choices=_CASE_CHOICES,
+        help='change case of functions, CHOICE is one of {}'.format(
+            ', '.join(f'"{x}"' for x in _CASE_CHOICES)))
     return parser
 
 
--- /dev/null
+++ b/tests/test_function_case_regression.py
@@ -0,0 +1,55 @@
+import pytest
+import sqlparse
+from sqlparse.exceptions import SQLParseError
+from sqlparse.cli import main
+
+def test_function_case_formatting():
+    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
+    formatted = sqlparse.format(
+        sql,
+        keyword_case="upper",
+        identifier_case="lower",
+        function_case="upper"
+    )
+    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
+
+def test_schema_qualified_function():
+    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
+    formatted = sqlparse.format(
+        sql,
+        identifier_case="lower",
+        function_case="upper"
+    )
+    # Note: identifier_case="lower" affects AppSchema and OrderPrice
+    # function_case="upper" affects calc_total
+    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
+
+def test_double_quoted_function_name():
+    sql = 'SELECT "myFunc"(col) FROM tbl'
+    formatted = sqlparse.format(
+        sql,
+        function_case="upper"
+    )
+    assert '"myFunc"' in formatted
+
+def test_invalid_function_case():
+    with pytest.raises(SQLParseError):
+        sqlparse.format("select count(x) from y", function_case="invalid")
+
+def test_cli_function_case(capsys):
+    from sqlparse.cli import create_parser
+    import argparse
+
+    parser = create_parser()
+    # Simulate CLI call via parser.parse_args
+    args = parser.parse_args(['-f', 'upper', 'select count(x) from y'])
+    assert args.function_case == 'upper'
+
+    args = parser.parse_args(['--functions', 'lower', 'select count(x) from y'])
+    assert args.function_case == 'lower'
+
+def test_cli_invalid_function_case():
+    from sqlparse.cli import create_parser
+    parser = create_parser()
+    with pytest.raises(SystemExit):
+        parser.parse_args(['-f', 'invalid', 'select count(x) from y'])

````

### Chạy test ẩn riêng trên đúng diff UI

[hidden-grade.json](hidden-grade.json). Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_feature-002_dveqglq9/candidate"
  ],
  "cwd": "/tmp/grade_feature-002_dveqglq9/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-002_dveqglq9/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.02
}
````

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_feature-002_dveqglq9/candidate",
    "-c",
    "/tmp/grade_feature-002_dveqglq9/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_feature-002_dveqglq9/junit.xml",
    "--basetemp=/tmp/grade_feature-002_dveqglq9/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_feature-002_dveqglq9/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_feature-002_dveqglq9/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-002_dveqglq9/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.679
}
````

### Bộ nhớ sau đúng task UI

[memory-after-task.json](memory-after-task.json). Quan sát GET chỉ đọc, không tạo task/model call mới. Không coi cơ chế learning đã xảy ra nếu entries rỗng.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_feature-002](../../archive/20261216-before-rerun/usecase_04/testcase_feature-002).
