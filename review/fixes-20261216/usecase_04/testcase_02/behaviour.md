# UC-04 / feature-002 — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `task-66d10df7bb343e2f5cbf7386`. Run chuyên trách: `task-66d10df7bb343e2f5cbf7386`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
Back to chat
Feature tasks

task-66d10df7bb343e2f5cbf7386
New task

Implement a `FunctionCaseFilter` to allow independent case formatting for SQL function names and add a corresponding CLI flag.
Completed
Constraints
Function names should not be case-converted if they are double-quoted.
Schema prefixes in qualified function calls (e.g., `schema.func()`) should have the function name case-converted but the schema name should remain untouched by this specific filter (though other filters might affect it).
Arguments inside function parentheses should not be altered by this filter.
The implementation must follow the existing `sqlparse` filter architecture.
Acceptance criteria
sqlparse.format(..., function_case='upper') converts function names to uppercase.
Double-quoted function names are preserved.
Schema-qualified function names (e.g., 'schema.FUNC()') are handled correctly.
Invalid 'function_case' values raise a SQLParseError.
The CLI flag `-f` or `--functions` correctly passes the case option to the formatter.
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

Update sqlparse/formatter.py to validate and use function_case
Done

sqlparse/formatter.py

Update sqlparse/formatter.py to validate and use function_case | tests: 538 passed

Add function_case option to sqlparse/cli.py
Done

sqlparse/cli.py

Add function_case option to sqlparse/cli.py | tests: 538 passed

Add regression tests for FunctionCaseFilter and CLI
Done

tests/test_function_case.py

Add regression tests for FunctionCaseFilter and CLI | tests: 543 passed

Repository conventions used
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Task changes
Trước / Sau
Unified Diff
sqlparse/filters/others.py
@@ -178,3 +178,39 @@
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
        self.case = case if case is not None else 'upper'
186
+
        self._case_func = getattr(str, self.case)
187
+
 
188
+
    def process(self, stmt):
189
+
        if isinstance(stmt, sql.Function):
190
+
            name_group = stmt.tokens[0]
191
+
            if name_group.is_group:
192
+
                group_tokens = name_group.tokens
193
+
                dot_idx = -1
194
+
                for i, t in enumerate(group_tokens):
195
+
                    if t.value == '.':
196
+
                        dot_idx = i
197
+
 
198
+
                start_idx = dot_idx + 1 if dot_idx != -1 else 0
199
+
                for i in range(start_idx, len(group_tokens)):
200
+
                    t = group_tokens[i]
201
+
                    if not t.is_whitespace and not t.value.strip().startswith('"'):
202
+
                        if not t.is_group:
203
+
                            t.value = self._case_func(t.value)
204
+
                        else:
205
+
                            leaves = list(t.flatten())
206
+
                            if leaves:
207
+
                                last_leaf = leaves[-1]
208
+
                                if not last_leaf.value.strip().startswith('"'):
209
+
                                    last_leaf.value = self._case_func(last_leaf.value)
210
+
            else:
211
+
                if not name_group.is_whitespace and not name_group.value.strip().startswith('"'):
212
+
                    name_group.value = self._case_func(name_group.value)
213
+
 
214
+
        for sgroup in stmt.get_sublists():
215
+
            self.process(sgroup)
216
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
@@ -150,6 +154,11 @@
150
154
        stack.preprocess.append(
151
155
            filters.IdentifierCaseFilter(options['identifier_case']))
152
156
 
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
161
+
 
153
162
    if options.get('truncate_strings'):
154
163
        stack.preprocess.append(filters.TruncateStringFilter(
155
164
            width=options['truncate_strings'], char=options['truncate_char']))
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
 
tests/test_function_case.py (tệp mới)
@@ -0,0 +1,50 @@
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
 
7
+
def test_function_case_formatting():
8
+
    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
9
+
    formatted = sqlparse.format(
10
+
        sql,
11
+
        keyword_case="upper",
12
+
        identifier_case="lower",
13
+
        function_case="upper",
14
+
    )
15
+
    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
16
+
 
17
+
 
18
+
def test_schema_qualified_function_case():
19
+
    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
20
+
    formatted = sqlparse.format(
21
+
        sql, identifier_case="lower", function_case="upper"
22
+
    )
23
+
    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
24
+
 
25
+
 
26
+
def test_double_quoted_function_name_preservation():
27
+
    sql = 'SELECT "myFunc"(col) FROM tbl'
28
+
    formatted = sqlparse.format(sql, function_case="upper")
29
+
    assert '"myFunc"' in formatted
30
+
 
31
+
 
32
+
def test_invalid_function_case_raises_error():
33
+
    with pytest.raises(SQLParseError) as excinfo:
34
+
        sqlparse.format("SELECT 1", function_case="invalid")
35
+
    assert "Invalid value for function_case: 'invalid'" in str(excinfo.value)
36
+
 
37
+
 
38
+
def test_cli_function_case(tmp_path, capsys):
39
+
    sql_file = tmp_path / "test.sql"
40
+
    sql_file.write_text("select count(user_id) from users")
41
+
 
42
+
    # Test upper
43
+
    main(["-f", "upper", str(sql_file)])
44
+
    out, _ = capsys.readouterr()
45
+
    assert "COUNT(user_id)" in out
46
+
 
47
+
    # Test lower
48
+
    main(["--functions", "lower", str(sql_file)])
49
+
    out, _ = capsys.readouterr()
50
+
    assert "count(user_id)" in out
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
      "sqlparse/filters/__init__.py",
      "sqlparse/filters/others.py",
      "sqlparse/formatter.py",
      "tests/test_function_case.py"
    ],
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
      "duration_seconds": 2.485,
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
  "raw_sha256": "4c9cc7ebcc84c13b495934a02368ee69fa0b6c7a638e78353f88a567b9ac55b0"
}
````

### files_changed

````json
[
  "sqlparse/cli.py",
  "sqlparse/filters/__init__.py",
  "sqlparse/filters/others.py",
  "sqlparse/formatter.py",
  "tests/test_function_case.py"
]
````

### Lệnh chấm 1

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_feature-002_4y92fkdw/candidate"
  ],
  "cwd": "/tmp/grade_feature-002_4y92fkdw/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-002_4y92fkdw/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.022
}
````

stdout:

````text
/tmp/grade_feature-002_4y92fkdw/candidate/sqlparse/__init__.py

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
    "--rootdir=/tmp/grade_feature-002_4y92fkdw/candidate",
    "-c",
    "/tmp/grade_feature-002_4y92fkdw/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_feature-002_4y92fkdw/junit.xml",
    "--basetemp=/tmp/grade_feature-002_4y92fkdw/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_feature-002_4y92fkdw/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_feature-002_4y92fkdw/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-002_4y92fkdw/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.485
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
541 passed, 2 xfailed, 1 xpassed in 1.77s

````

stderr:

````text

````

## Diff thực tế của sandbox

````diff
--- a/sqlparse/filters/others.py
+++ b/sqlparse/filters/others.py
@@ -178,3 +178,39 @@
     def process(stmt):
         lines = split_unquoted_newlines(stmt)
         return '\n'.join(line.rstrip() for line in lines)
+
+
+class FunctionCaseFilter:
+    def __init__(self, case=None):
+        self.case = case if case is not None else 'upper'
+        self._case_func = getattr(str, self.case)
+
+    def process(self, stmt):
+        if isinstance(stmt, sql.Function):
+            name_group = stmt.tokens[0]
+            if name_group.is_group:
+                group_tokens = name_group.tokens
+                dot_idx = -1
+                for i, t in enumerate(group_tokens):
+                    if t.value == '.':
+                        dot_idx = i
+
+                start_idx = dot_idx + 1 if dot_idx != -1 else 0
+                for i in range(start_idx, len(group_tokens)):
+                    t = group_tokens[i]
+                    if not t.is_whitespace and not t.value.strip().startswith('"'):
+                        if not t.is_group:
+                            t.value = self._case_func(t.value)
+                        else:
+                            leaves = list(t.flatten())
+                            if leaves:
+                                last_leaf = leaves[-1]
+                                if not last_leaf.value.strip().startswith('"'):
+                                    last_leaf.value = self._case_func(last_leaf.value)
+            else:
+                if not name_group.is_whitespace and not name_group.value.strip().startswith('"'):
+                    name_group.value = self._case_func(name_group.value)
+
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
@@ -150,6 +154,11 @@
         stack.preprocess.append(
             filters.IdentifierCaseFilter(options['identifier_case']))
 
+    if options.get('function_case'):
+        stack.enable_grouping()
+        stack.stmtprocess.append(
+            filters.FunctionCaseFilter(options['function_case']))
+
     if options.get('truncate_strings'):
         stack.preprocess.append(filters.TruncateStringFilter(
             width=options['truncate_strings'], char=options['truncate_char']))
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
+++ b/tests/test_function_case.py
@@ -0,0 +1,50 @@
+import pytest
+import sqlparse
+from sqlparse.exceptions import SQLParseError
+from sqlparse.cli import main
+
+
+def test_function_case_formatting():
+    sql = "select count(user_id), coalesce(lower(name), 'n/a') from users"
+    formatted = sqlparse.format(
+        sql,
+        keyword_case="upper",
+        identifier_case="lower",
+        function_case="upper",
+    )
+    assert formatted == "SELECT COUNT(user_id), COALESCE(LOWER(name), 'n/a') FROM users"
+
+
+def test_schema_qualified_function_case():
+    sql = "SELECT AppSchema.calc_total(OrderPrice) FROM Orders"
+    formatted = sqlparse.format(
+        sql, identifier_case="lower", function_case="upper"
+    )
+    assert formatted == "SELECT appschema.CALC_TOTAL(orderprice) FROM orders"
+
+
+def test_double_quoted_function_name_preservation():
+    sql = 'SELECT "myFunc"(col) FROM tbl'
+    formatted = sqlparse.format(sql, function_case="upper")
+    assert '"myFunc"' in formatted
+
+
+def test_invalid_function_case_raises_error():
+    with pytest.raises(SQLParseError) as excinfo:
+        sqlparse.format("SELECT 1", function_case="invalid")
+    assert "Invalid value for function_case: 'invalid'" in str(excinfo.value)
+
+
+def test_cli_function_case(tmp_path, capsys):
+    sql_file = tmp_path / "test.sql"
+    sql_file.write_text("select count(user_id) from users")
+
+    # Test upper
+    main(["-f", "upper", str(sql_file)])
+    out, _ = capsys.readouterr()
+    assert "COUNT(user_id)" in out
+
+    # Test lower
+    main(["--functions", "lower", str(sql_file)])
+    out, _ = capsys.readouterr()
+    assert "count(user_id)" in out

````

## Raw và trace

[final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [hidden-grade.json](hidden-grade.json) · [initial-state.json](initial-state.json) · [task-report.json](task-report.json)

## Các lượt trước đã giữ nguyên raw để đối chiếu

- [attempt_before_phase10_context_and_review](attempt_before_phase10_context_and_review/fresh-result.json)
- [attempt_before_phase13_json_context_fix](attempt_before_phase13_json_context_fix/fresh-result.json)
- [attempt_before_phase15](attempt_before_phase15/fresh-result.json)
- [attempt_before_phase16](attempt_before_phase16/fresh-result.json)
- [attempt_before_phase17](attempt_before_phase17/fresh-result.json)
- [attempt_before_phase21](attempt_before_phase21/fresh-result.json)
- [attempt_phase10_namespace_scope_and_invalid_cli_tests](attempt_phase10_namespace_scope_and_invalid_cli_tests/fresh-result.json)
- [attempt_phase13_missing_failure_details_and_module_api](attempt_phase13_missing_failure_details_and_module_api/fresh-result.json)
- [attempt_phase3_passed_before_hint_scoping](attempt_phase3_passed_before_hint_scoping/fresh-result.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
