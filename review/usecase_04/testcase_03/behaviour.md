# Kết quả mới · feature-003

**Chưa đạt** · UI + test ẩn trên đúng diff.

- Test ẩn chưa qua: failed; 0 regression.
- Luồng UI chưa kết thúc thành công: agent status=failed, stop=verification_failed. Patch qua test ẩn (nếu có) không thay thế bước bàn giao/duyệt còn thiếu.

## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
Back to chat
Feature tasks

task-174958e40794a2a57bab4f0d
New task

Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables()` function, and a new `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_extract_tables_multiple_statements

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the result).
Handle multiple statements and complex clauses (FROM, JOIN, INTO, UPDATE).
New tests must be in `tests/` and not modify existing test files.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs and schema qualification.
sqlparse.extract_tables() returns deduplicated table names across multiple statements, excluding CTE aliases.
The --list-tables CLI option correctly outputs table names to stdout/outfile.
The implementation handles subqueries and CTEs correctly by recursing into them but ignoring the aliases.
Plan steps
3 of 4 done
Implement Statement.get_tables in sqlparse/sql.py
Done

sqlparse/sql.py

Implement Statement.get_tables in sqlparse/sql.py | tests: 538 passed

Implement sqlparse.extract_tables in sqlparse/__init__.py
Done

sqlparse/__init__.py

Implement sqlparse.extract_tables in sqlparse/__init__.py | tests: 538 passed

Add --list-tables option to sqlparse/cli.py
Done

sqlparse/cli.py

Add --list-tables option to sqlparse/cli.py | tests: 538 passed

Add regression tests for table extraction
Failed

tests/test_table_extraction.py

Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_extract_tables_multiple_statements

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-174958e40794a2a57bab4f0d/agent-ws-htd1eqgm/feature-003/.agent_memory/tasks/task-174958e40794a2a57bab4f0d and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,51 @@
447
447
        # Hmm, probably invalid syntax, so return unknown.
448
448
        return 'UNKNOWN'
449
449
 
450
+
    def get_tables(self):
451
+
                tables = []
452
+
                cte_aliases = set()
453
+
                def _add(name):
454
+
                    if name and name not in tables and name not in cte_aliases:
455
+
                        tables.append(name)
456
+
                def _get_name(ident):
457
+
                    if isinstance(ident, IdentifierList):
458
+
                        for i in ident.get_identifiers(): _get_name(i)
459
+
                        return
460
+
                    if isinstance(ident, Identifier):
461
+
                        p, r = ident.get_parent_name(), ident.get_real_name()
462
+
                        _add(f"{p}.{r}" if p else r)
463
+
                    elif ident.ttype is None or not ident.is_group:
464
+
                        _add(ident.value)
465
+
                def _walk(tokens):
466
+
                    pending = False
467
+
                    for i, t in enumerate(tokens):
468
+
                        if t.is_whitespace: continue
469
+
                        if pending:
470
+
                            if isinstance(t, (Identifier, IdentifierList, Parenthesis)):
471
+
                                if isinstance(t, Parenthesis):
472
+
                                    is_subselect = False
473
+
                                    for sub in t.tokens:
474
+
                                        if not sub.is_whitespace and sub.ttype is not None and sub.value.upper() == 'SELECT':
475
+
                                            is_subselect = True
476
+
                                            break
477
+
                                    if is_subselect:
478
+
                                        _walk(t.tokens)
479
+
                                else:
480
+
                                    _get_name(t)
481
+
                            pending = False
482
+
                            continue
483
+
                        val = t.value.upper()
484
+
                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
485
+
                            pending = True
486
+
                        elif val == 'WITH':
487
+
                            for j in range(i, len(tokens)):
488
+
                                if tokens[j].ttype is not None and tokens[j].value.upper() == 'AS':
489
+
                                    if j+1 < len(tokens) and isinstance(tokens[j+1], Identifier):
490
+
                                        cte_aliases.add(tokens[j+1].get_real_name())
491
+
                                    break
492
+
                _walk(self.tokens)
493
+
                return tables
494
+
 
450
495
 
451
496
class Identifier(NameAliasMixin, TokenList):
452
497
    """Represents an identifier.
sqlparse/__init__.py
@@ -14,7 +14,7 @@
14
14
from sqlparse import cli, engine, filters, formatter, sql, tokens
15
15
 
16
16
__version__ = "0.6.1"
17
-
__all__ = ["cli", "engine", "filters", "formatter", "sql", "tokens"]
17
+
__all__ = ["cli", "engine", "filters", "formatter", "sql", "tokens", 'extract_tables']
18
18
 
19
19
 
20
20
def parse(
@@ -73,3 +73,20 @@
73
73
    """
74
74
    stack = engine.FilterStack(strip_semicolon=strip_semicolon)
75
75
    return [str(stmt).strip() for stmt in stack.run(sql, encoding)]
76
+
 
77
+
 
78
+
def extract_tables(sql: str, encoding: str | None = None) -> list[str]:
79
+
    """Extract table names from SQL.
80
+
 
81
+
    :param sql: A string containing one or more SQL statements.
82
+
    :param encoding: The encoding of the statement (optional).
83
+
    :returns: A deduplicated list of table names.
84
+
    """
85
+
    tables = []
86
+
    seen = set()
87
+
    for statement in parse(sql, encoding):
88
+
        for table in statement.get_tables():
89
+
            if table not in seen:
90
+
                tables.append(table)
91
+
                seen.add(table)
92
+
    return tables
sqlparse/cli.py
@@ -160,6 +160,14 @@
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
    group = parser.add_argument_group('Table Extraction Options')
164
+
 
165
+
    group.add_argument(
166
+
        '--list-tables',
167
+
        dest='list_tables',
168
+
        action='store_true',
169
+
        default=False,
170
+
        help='list all tables referenced in the SQL')
163
171
    return parser
164
172
 
165
173
 
@@ -192,6 +200,23 @@
192
200
        except OSError as e:
193
201
            return _error(f'Failed to read {filename}: {e}')
194
202
 
203
+
    if args.list_tables:
204
+
        tables = sqlparse.extract_tables(data)
205
+
        output = '\n'.join(tables)
206
+
        if output:
207
+
            output += '\n'
208
+
 
209
+
        if args.outfile:
210
+
            try:
211
+
                with open(args.outfile, 'w', encoding=args.encoding) as stream:
212
+
                    stream.write(output)
213
+
            except OSError as e:
214
+
                return _error(f'Failed to open {args.outfile}: {e}')
215
+
        else:
216
+
            sys.stdout.write(output)
217
+
            sys.stdout.flush()
218
+
        return 0
219
+
 
195
220
    # Format the SQL before opening the destination. Opening it truncates
196
221
    # the file, so a formatting error would otherwise leave it empty.
197
222
    formatter_opts = vars(args)
````

## Run và thao tác HTTP thực

````json
[
  {
    "label": "task",
    "request": {
      "task_id": "task-174958e40794a2a57bab4f0d",
      "title": "Add `Statement.get_tables()`, `sqlparse.extract_tables()`, and `--list-tables` CLI option",
      "description": "# Add `Statement.get_tables()`, `sqlparse.extract_tables()`, and `--list-tables` CLI option\n\n## Overview\n\nUsers frequently use `sqlparse` to inspect which database tables a SQL query or multi-statement script reads or modifies. Currently, `Statement` only provides `get_type()` and requires callers to manually walk the token tree to find table identifiers in `FROM`, `JOIN`, `INSERT INTO`, and `UPDATE` clauses.\n\n## Requirements\n\n1. **`Statement.get_tables(self) -> list[str]` (`sqlparse/sql.py`)**:\n   - Return a deduplicated `list[str]` of table names referenced in the statement, preserving order of first appearance.\n   - Recognize tables following `FROM`, any `JOIN` keyword (`JOIN`, `LEFT JOIN`, `INNER JOIN`, `CROSS JOIN`, etc.), `INTO` (e.g. `INSERT INTO`), and `UPDATE` (DML).\n   - Support comma-separated table lists (`FROM users u, orders o`), schema-qualified tables (`public.users AS u` -> `\"public.users\"`), and quoted identifiers (`\"sales\".\"invoices\" inv` -> `\"sales.invoices\"`).\n   - Recurse into subqueries (`FROM (SELECT * FROM raw_events) sub` -> `[\"raw_events\"]`) without returning the subquery alias `\"sub\"`.\n   - For Common Table Expressions (`WITH cte_name AS (SELECT * FROM base_table) SELECT * FROM cte_name JOIN other_table ...`), include tables referenced inside the CTE body (`\"base_table\"`) and main query (`\"other_table\"`), while excluding the CTE alias name itself (`\"cte_name\"`).\n\n2. **`sqlparse.extract_tables(sql: str, encoding: str | None = None) -> list[str]` (`sqlparse/__init__.py`)**:\n   - Parse `sql` (which may contain multiple statements) and return a deduplicated `list[str]` of table names across all statements in order of first appearance.\n   - Export `\"extract_tables\"` in `sqlparse.__all__`.\n\n3. **CLI `--list-tables` (`sqlparse/cli.py`)**:\n   - Add `--list-tables` (`dest='list_tables'`, `action='store_true'`, `default=False`) to `create_parser()`.\n   - When `--list-tables` is passed, `_process_file` extracts tables from the input SQL using `sqlparse.extract_tables` and writes them separated by `\\n` (with a trailing newline when non-empty) to stdout or `outfile`.\n\n## Acceptance Criteria\n\n1. `sqlparse.parse(\"SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id\")[0].get_tables()` returns `[\"public.users\", \"orders\"]`.\n2. `sqlparse.extract_tables('WITH active_users AS (SELECT * FROM \"auth\".\"users\") SELECT * FROM active_users JOIN (SELECT * FROM audit_logs) l ON active_users.id = l.user_id;')` returns `[\"auth.users\", \"audit_logs\"]`.\n3. `sqlparse.extract_tables(\"INSERT INTO events VALUES (1); UPDATE accounts SET active = 1; SELECT * FROM events;\")` returns `[\"events\", \"accounts\"]`.\n4. `sqlparse.cli.main([\"--list-tables\", <file>])` prints the extracted table names one per line and exits with code `0`.",
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/feature-003"
    },
    "response": {
      "task_id": "task-174958e40794a2a57bab4f0d",
      "run_id": "task-174958e40794a2a57bab4f0d",
      "status": "failed",
      "stop_reason": "verification_failed",
      "detail": "Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_extract_tables_multiple_statements",
      "plan": {
        "goal": "Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables()` function, and a new `--list-tables` CLI option.",
        "constraints": [
          "Deduplicate table names while preserving order of first appearance.",
          "Exclude CTE aliases and subquery aliases from the results.",
          "Support schema-qualified and quoted identifiers (unquote them in the result).",
          "Handle multiple statements and complex clauses (FROM, JOIN, INTO, UPDATE).",
          "New tests must be in `tests/` and not modify existing test files."
        ],
        "acceptance_criteria": [
          "Statement.get_tables() returns correct table names for complex queries including JOINs and schema qualification.",
          "sqlparse.extract_tables() returns deduplicated table names across multiple statements, excluding CTE aliases.",
          "The --list-tables CLI option correctly outputs table names to stdout/outfile.",
          "The implementation handles subqueries and CTEs correctly by recursing into them but ignoring the aliases."
        ],
        "steps": [
          {
            "id": "S1",
            "title": "Implement Statement.get_tables in sqlparse/sql.py",
            "files": [
              "sqlparse/sql.py"
            ],
            "status": "done",
            "result": "Implement Statement.get_tables in sqlparse/sql.py | tests: 538 passed",
            "tests": [],
            "attempts": 1,
            "patch": "--- a/sqlparse/sql.py\n+++ b/sqlparse/sql.py\n@@ -447,6 +447,51 @@\n         # Hmm, probably invalid syntax, so return unknown.\n         return 'UNKNOWN'\n \n+    def get_tables(self):\n+                tables = []\n+                cte_aliases = set()\n+                def _add(name):\n+                    if name and name not in tables and name not in cte_aliases:\n+                        tables.append(name)\n+                def _get_name(ident):\n+                    if isinstance(ident, IdentifierList):\n+                        for i in ident.get_identifiers(): _get_name(i)\n+                        return\n+                    if isinstance(ident, Identifier):\n+                        p, r = ident.get_parent_name(), ident.get_real_name()\n+                        _add(f\"{p}.{r}\" if p else r)\n+                    elif ident.ttype is None or not ident.is_group:\n+                        _add(ident.value)\n+                def _walk(tokens):\n+                    pending = False\n+                    for i, t in enumerate(tokens):\n+                        if t.is_whitespace: continue\n+                        if pending:\n+                            if isinstance(t, (Identifier, IdentifierList, Parenthesis)):\n+                                if isinstance(t, Parenthesis):\n+                                    is_subselect = False\n+                                    for sub in t.tokens:\n+                                        if not sub.is_whitespace and sub.ttype is not None and sub.value.upper() == 'SELECT':\n+                                            is_subselect = True\n+                                            break\n+                                    if is_subselect:\n+                                        _walk(t.tokens)\n+                                else:\n+                                    _get_name(t)\n+                            pending = False\n+                            continue\n+                        val = t.value.upper()\n+                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):\n+                            pending = True\n+                        elif val == 'WITH':\n+                            for j in range(i, len(tokens)):\n+                                if tokens[j].ttype is not None and tokens[j].value.upper() == 'AS':\n+                                    if j+1 < len(tokens) and isinstance(tokens[j+1], Identifier):\n+                                        cte_aliases.add(tokens[j+1].get_real_name())\n+                                    break\n+                _walk(self.tokens)\n+                return tables\n+\n \n class Identifier(NameAliasMixin, TokenList):\n     \"\"\"Represents an identifier.\n"
          },
          {
            "id": "S2",
            "title": "Implement sqlparse.extract_tables in sqlparse/__init__.py",
            "files": [
              "sqlparse/__init__.py"
            ],
            "status": "done",
            "result": "Implement sqlparse.extract_tables in sqlparse/__init__.py | tests: 538 passed",
            "tests": [],
            "attempts": 1,
            "patch": "--- a/sqlparse/__init__.py\n+++ b/sqlparse/__init__.py\n@@ -14,7 +14,7 @@\n from sqlparse import cli, engine, filters, formatter, sql, tokens\n \n __version__ = \"0.6.1\"\n-__all__ = [\"cli\", \"engine\", \"filters\", \"formatter\", \"sql\", \"tokens\"]\n+__all__ = [\"cli\", \"engine\", \"filters\", \"formatter\", \"sql\", \"tokens\", 'extract_tables']\n \n \n def parse(\n@@ -73,3 +73,20 @@\n     \"\"\"\n     stack = engine.FilterStack(strip_semicolon=strip_semicolon)\n     return [str(stmt).strip() for stmt in stack.run(sql, encoding)]\n+\n+\n+def extract_tables(sql: str, encoding: str | None = None) -> list[str]:\n+    \"\"\"Extract table names from SQL.\n+\n+    :param sql: A string containing one or more SQL statements.\n+    :param encoding: The encoding of the statement (optional).\n+    :returns: A deduplicated list of table names.\n+    \"\"\"\n+    tables = []\n+    seen = set()\n+    for statement in parse(sql, encoding):\n+        for table in statement.get_tables():\n+            if table not in seen:\n+                tables.append(table)\n+                seen.add(table)\n+    return tables\n"
          },
          {
            "id": "S3",
            "title": "Add --list-tables option to sqlparse/cli.py",
            "files": [
              "sqlparse/cli.py"
            ],
            "status": "done",
            "result": "Add --list-tables option to sqlparse/cli.py | tests: 538 passed",
            "tests": [],
            "attempts": 0,
            "patch": "--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,14 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group = parser.add_argument_group('Table Extraction Options')\n+\n+    group.add_argument(\n+        '--list-tables',\n+        dest='list_tables',\n+        action='store_true',\n+        default=False,\n+        help='list all tables referenced in the SQL')\n     return parser\n \n \n@@ -192,6 +200,23 @@\n         except OSError as e:\n             return _error(f'Failed to read {filename}: {e}')\n \n+    if args.list_tables:\n+        tables = sqlparse.extract_tables(data)\n+        output = '\\n'.join(tables)\n+        if output:\n+            output += '\\n'\n+\n+        if args.outfile:\n+            try:\n+                with open(args.outfile, 'w', encoding=args.encoding) as stream:\n+                    stream.write(output)\n+            except OSError as e:\n+                return _error(f'Failed to open {args.outfile}: {e}')\n+        else:\n+            sys.stdout.write(output)\n+            sys.stdout.flush()\n+        return 0\n+\n     # Format the SQL before opening the destination. Opening it truncates\n     # the file, so a formatting error would otherwise leave it empty.\n     formatter_opts = vars(args)\n"
          },
          {
            "id": "S4",
            "title": "Add regression tests for table extraction",
            "files": [
              "tests/test_table_extraction.py"
            ],
            "status": "failed",
            "result": "Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_extract_tables_multiple_statements",
            "tests": [],
            "attempts": 1,
            "patch": "--- /dev/null\n+++ b/tests/test_table_extraction.py\n@@ -0,0 +1,28 @@\n+import sqlparse\n+from sqlparse.sql import Statement\n+from sqlparse.cli import main\n+import pytest\n+\n+def test_statement_get_tables():\n+    sql = \"SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id\"\n+    parsed = sqlparse.parse(sql)[0]\n+    assert isinstance(parsed, Statement)\n+    assert parsed.get_tables() == [\"public.users\", \"orders\"]\n+\n+def test_extract_tables_cte_and_subquery():\n+    sql = 'WITH active_users AS (SELECT * FROM \"auth\".\"users\") SELECT * FROM active_users JOIN (SELECT * FROM audit_logs) l ON active_users.id = l.user_id;'\n+    assert sqlparse.extract_tables(sql) == [\"auth.users\", \"audit_logs\"]\n+\n+def test_extract_tables_multiple_statements():\n+    sql = \"INSERT INTO events VALUES (1); UPDATE accounts SET active = 1; SELECT * FROM events;\"\n+    assert sqlparse.extract_tables(sql) == [\"events\", \"accounts\"]\n+\n+def test_cli_list_tables(tmp_path, capsys):\n+    sql_content = \"SELECT * FROM table1; SELECT * FROM table2;\"\n+    sql_file = tmp_path / \"test.sql\"\n+    sql_file.write_text(sql_content)\n+\n+    main([\"--list-tables\", str(sql_file)])\n+\n+    captured = capsys.readouterr()\n+    assert captured.out == \"table1\\ntable2\\n\"\n"
          }
        ],
        "specification": "# Add `Statement.get_tables()`, `sqlparse.extract_tables()`, and `--list-tables` CLI option\n\n## Overview\n\nUsers frequently use `sqlparse` to inspect which database tables a SQL query or multi-statement script reads or modifies. Currently, `Statement` only provides `get_type()` and requires callers to manually walk the token tree to find table identifiers in `FROM`, `JOIN`, `INSERT INTO`, and `UPDATE` clauses.\n\n## Requirements\n\n1. **`Statement.get_tables(self) -> list[str]` (`sqlparse/sql.py`)**:\n   - Return a deduplicated `list[str]` of table names referenced in the statement, preserving order of first appearance.\n   - Recognize tables following `FROM`, any `JOIN` keyword (`JOIN`, `LEFT JOIN`, `INNER JOIN`, `CROSS JOIN`, etc.), `INTO` (e.g. `INSERT INTO`), and `UPDATE` (DML).\n   - Support comma-separated table lists (`FROM users u, orders o`), schema-qualified tables (`public.users AS u` -> `\"public.users\"`), and quoted identifiers (`\"sales\".\"invoices\" inv` -> `\"sales.invoices\"`).\n   - Recurse into subqueries (`FROM (SELECT * FROM raw_events) sub` -> `[\"raw_events\"]`) without returning the subquery alias `\"sub\"`.\n   - For Common Table Expressions (`WITH cte_name AS (SELECT * FROM base_table) SELECT * FROM cte_name JOIN other_table ...`), include tables referenced inside the CTE body (`\"base_table\"`) and main query (`\"other_table\"`), while excluding the CTE alias name itself (`\"cte_name\"`).\n\n2. **`sqlparse.extract_tables(sql: str, encoding: str | None = None) -> list[str]` (`sqlparse/__init__.py`)**:\n   - Parse `sql` (which may contain multiple statements) and return a deduplicated `list[str]` of table names across all statements in order of first appearance.\n   - Export `\"extract_tables\"` in `sqlparse.__all__`.\n\n3. **CLI `--list-tables` (`sqlparse/cli.py`)**:\n   - Add `--list-tables` (`dest='list_tables'`, `action='store_true'`, `default=False`) to `create_parser()`.\n   - When `--list-tables` is passed, `_process_file` extracts tables from the input SQL using `sqlparse.extract_tables` and writes them separated by `\\n` (with a trailing newline when non-empty) to stdout or `outfile`.\n\n## Acceptance Criteria\n\n1. `sqlparse.parse(\"SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id\")[0].get_tables()` returns `[\"public.users\", \"orders\"]`.\n2. `sqlparse.extract_tables('WITH active_users AS (SELECT * FROM \"auth\".\"users\") SELECT * FROM active_users JOIN (SELECT * FROM audit_logs) l ON active_users.id = l.user_id;')` returns `[\"auth.users\", \"audit_logs\"]`.\n3. `sqlparse.extract_tables(\"INSERT INTO events VALUES (1); UPDATE accounts SET active = 1; SELECT * FROM events;\")` returns `[\"events\", \"accounts\"]`.\n4. `sqlparse.cli.main([\"--list-tables\", <file>])` prints the extracted table names one per line and exits with code `0`.",
        "conventions": {}
      },
      "workspace": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-174958e40794a2a57bab4f0d/agent-ws-htd1eqgm/feature-003",
      "task_dir": "/workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-174958e40794a2a57bab4f0d/agent-ws-htd1eqgm/feature-003/.agent_memory/tasks/task-174958e40794a2a57bab4f0d",
      "diff": "--- a/sqlparse/sql.py\n+++ b/sqlparse/sql.py\n@@ -447,6 +447,51 @@\n         # Hmm, probably invalid syntax, so return unknown.\n         return 'UNKNOWN'\n \n+    def get_tables(self):\n+                tables = []\n+                cte_aliases = set()\n+                def _add(name):\n+                    if name and name not in tables and name not in cte_aliases:\n+                        tables.append(name)\n+                def _get_name(ident):\n+                    if isinstance(ident, IdentifierList):\n+                        for i in ident.get_identifiers(): _get_name(i)\n+                        return\n+                    if isinstance(ident, Identifier):\n+                        p, r = ident.get_parent_name(), ident.get_real_name()\n+                        _add(f\"{p}.{r}\" if p else r)\n+                    elif ident.ttype is None or not ident.is_group:\n+                        _add(ident.value)\n+                def _walk(tokens):\n+                    pending = False\n+                    for i, t in enumerate(tokens):\n+                        if t.is_whitespace: continue\n+                        if pending:\n+                            if isinstance(t, (Identifier, IdentifierList, Parenthesis)):\n+                                if isinstance(t, Parenthesis):\n+                                    is_subselect = False\n+                                    for sub in t.tokens:\n+                                        if not sub.is_whitespace and sub.ttype is not None and sub.value.upper() == 'SELECT':\n+                                            is_subselect = True\n+                                            break\n+                                    if is_subselect:\n+                                        _walk(t.tokens)\n+                                else:\n+                                    _get_name(t)\n+                            pending = False\n+                            continue\n+                        val = t.value.upper()\n+                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):\n+                            pending = True\n+                        elif val == 'WITH':\n+                            for j in range(i, len(tokens)):\n+                                if tokens[j].ttype is not None and tokens[j].value.upper() == 'AS':\n+                                    if j+1 < len(tokens) and isinstance(tokens[j+1], Identifier):\n+                                        cte_aliases.add(tokens[j+1].get_real_name())\n+                                    break\n+                _walk(self.tokens)\n+                return tables\n+\n \n class Identifier(NameAliasMixin, TokenList):\n     \"\"\"Represents an identifier.\n--- a/sqlparse/__init__.py\n+++ b/sqlparse/__init__.py\n@@ -14,7 +14,7 @@\n from sqlparse import cli, engine, filters, formatter, sql, tokens\n \n __version__ = \"0.6.1\"\n-__all__ = [\"cli\", \"engine\", \"filters\", \"formatter\", \"sql\", \"tokens\"]\n+__all__ = [\"cli\", \"engine\", \"filters\", \"formatter\", \"sql\", \"tokens\", 'extract_tables']\n \n \n def parse(\n@@ -73,3 +73,20 @@\n     \"\"\"\n     stack = engine.FilterStack(strip_semicolon=strip_semicolon)\n     return [str(stmt).strip() for stmt in stack.run(sql, encoding)]\n+\n+\n+def extract_tables(sql: str, encoding: str | None = None) -> list[str]:\n+    \"\"\"Extract table names from SQL.\n+\n+    :param sql: A string containing one or more SQL statements.\n+    :param encoding: The encoding of the statement (optional).\n+    :returns: A deduplicated list of table names.\n+    \"\"\"\n+    tables = []\n+    seen = set()\n+    for statement in parse(sql, encoding):\n+        for table in statement.get_tables():\n+            if table not in seen:\n+                tables.append(table)\n+                seen.add(table)\n+    return tables\n--- a/sqlparse/cli.py\n+++ b/sqlparse/cli.py\n@@ -160,6 +160,14 @@\n         default='utf-8',\n         help='Specify the input encoding (default utf-8)')\n \n+    group = parser.add_argument_group('Table Extraction Options')\n+\n+    group.add_argument(\n+        '--list-tables',\n+        dest='list_tables',\n+        action='store_true',\n+        default=False,\n+        help='list all tables referenced in the SQL')\n     return parser\n \n \n@@ -192,6 +200,23 @@\n         except OSError as e:\n             return _error(f'Failed to read {filename}: {e}')\n \n+    if args.list_tables:\n+        tables = sqlparse.extract_tables(data)\n+        output = '\\n'.join(tables)\n+        if output:\n+            output += '\\n'\n+\n+        if args.outfile:\n+            try:\n+                with open(args.outfile, 'w', encoding=args.encoding) as stream:\n+                    stream.write(output)\n+            except OSError as e:\n+                return _error(f'Failed to open {args.outfile}: {e}')\n+        else:\n+            sys.stdout.write(output)\n+            sys.stdout.flush()\n+        return 0\n+\n     # Format the SQL before opening the destination. Opening it truncates\n     # the file, so a formatting error would otherwise leave it empty.\n     formatter_opts = vars(args)\n",
      "files_changed": [
        "sqlparse/__init__.py",
        "sqlparse/cli.py",
        "sqlparse/sql.py"
      ],
      "resumed": false,
      "approval_requests": [],
      "next_steps": [
        "Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-174958e40794a2a57bab4f0d/agent-ws-htd1eqgm/feature-003/.agent_memory/tasks/task-174958e40794a2a57bab4f0d and fix manually; unfinished steps: S4"
      ],
      "trace": [
        {
          "step": "feature_step",
          "seq": 1,
          "ts": "2026-12-16T16:04:30.828035+00:00",
          "node": "plan_task",
          "active": ""
        },
        {
          "step": "llm_call",
          "seq": 2,
          "ts": "2026-12-16T16:04:35.431837+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 1770,
          "completion_tokens": 482,
          "cost_usd": 0,
          "duration_ms": 4595
        },
        {
          "step": "plan_created",
          "seq": 3,
          "ts": "2026-12-16T16:04:38.170174+00:00",
          "steps": 4
        },
        {
          "step": "feature_step_end",
          "seq": 4,
          "ts": "2026-12-16T16:04:38.171830+00:00",
          "node": "plan_task",
          "duration_ms": 7343
        },
        {
          "step": "feature_step",
          "seq": 5,
          "ts": "2026-12-16T16:04:38.178142+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 6,
          "ts": "2026-12-16T16:04:38.179691+00:00",
          "step_id": "S1",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 7,
          "ts": "2026-12-16T16:04:38.179882+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 8,
          "ts": "2026-12-16T16:04:38.185529+00:00",
          "node": "propose_step",
          "active": "S1"
        },
        {
          "step": "llm_call",
          "seq": 9,
          "ts": "2026-12-16T16:04:43.068070+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3952,
          "completion_tokens": 487,
          "cost_usd": 0,
          "duration_ms": 4865
        },
        {
          "step": "step_patch_recorded",
          "seq": 10,
          "ts": "2026-12-16T16:04:43.078894+00:00",
          "step_id": "S1",
          "chars": 2274
        },
        {
          "step": "feature_step_end",
          "seq": 11,
          "ts": "2026-12-16T16:04:43.079039+00:00",
          "node": "propose_step",
          "duration_ms": 4893
        },
        {
          "step": "feature_step",
          "seq": 12,
          "ts": "2026-12-16T16:04:43.089617+00:00",
          "node": "apply_step",
          "active": "S1"
        },
        {
          "step": "step_patch_applied",
          "seq": 13,
          "ts": "2026-12-16T16:04:43.712224+00:00",
          "step_id": "S1",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 14,
          "ts": "2026-12-16T16:04:43.715014+00:00",
          "node": "apply_step",
          "duration_ms": 625
        },
        {
          "step": "feature_step",
          "seq": 15,
          "ts": "2026-12-16T16:04:43.722294+00:00",
          "node": "verify_step",
          "active": "S1"
        },
        {
          "step": "step_tested",
          "seq": 16,
          "ts": "2026-12-16T16:04:46.584873+00:00",
          "step_id": "S1",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 17,
          "ts": "2026-12-16T16:04:46.589277+00:00",
          "step_id": "S1"
        },
        {
          "step": "feature_step_end",
          "seq": 18,
          "ts": "2026-12-16T16:04:46.589618+00:00",
          "node": "verify_step",
          "duration_ms": 2867
        },
        {
          "step": "feature_step",
          "seq": 19,
          "ts": "2026-12-16T16:04:46.605018+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 20,
          "ts": "2026-12-16T16:04:46.607183+00:00",
          "step_id": "S2",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 21,
          "ts": "2026-12-16T16:04:46.607402+00:00",
          "node": "select_step",
          "duration_ms": 2
        },
        {
          "step": "feature_step",
          "seq": 22,
          "ts": "2026-12-16T16:04:46.615823+00:00",
          "node": "propose_step",
          "active": "S2"
        },
        {
          "step": "llm_call",
          "seq": 23,
          "ts": "2026-12-16T16:04:48.472447+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3424,
          "completion_tokens": 168,
          "cost_usd": 0,
          "duration_ms": 1850
        },
        {
          "step": "step_proposal_rejected",
          "seq": 24,
          "ts": "2026-12-16T16:04:48.472722+00:00",
          "step_id": "S2",
          "attempt": 1,
          "error": "Invalid Python edit for sqlparse/__init__.py: export requires unique Python identifiers"
        },
        {
          "step": "llm_call",
          "seq": 25,
          "ts": "2026-12-16T16:04:50.153704+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3447,
          "completion_tokens": 151,
          "cost_usd": 0,
          "duration_ms": 1673
        },
        {
          "step": "step_patch_recorded",
          "seq": 26,
          "ts": "2026-12-16T16:04:50.155898+00:00",
          "step_id": "S2",
          "chars": 1056
        },
        {
          "step": "feature_step_end",
          "seq": 27,
          "ts": "2026-12-16T16:04:50.155994+00:00",
          "node": "propose_step",
          "duration_ms": 3540
        },
        {
          "step": "feature_step",
          "seq": 28,
          "ts": "2026-12-16T16:04:50.163928+00:00",
          "node": "apply_step",
          "active": "S2"
        },
        {
          "step": "step_patch_applied",
          "seq": 29,
          "ts": "2026-12-16T16:04:50.889045+00:00",
          "step_id": "S2",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 30,
          "ts": "2026-12-16T16:04:50.890788+00:00",
          "node": "apply_step",
          "duration_ms": 726
        },
        {
          "step": "feature_step",
          "seq": 31,
          "ts": "2026-12-16T16:04:50.896226+00:00",
          "node": "verify_step",
          "active": "S2"
        },
        {
          "step": "step_tested",
          "seq": 32,
          "ts": "2026-12-16T16:04:53.492287+00:00",
          "step_id": "S2",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 33,
          "ts": "2026-12-16T16:04:53.493527+00:00",
          "step_id": "S2"
        },
        {
          "step": "feature_step_end",
          "seq": 34,
          "ts": "2026-12-16T16:04:53.493654+00:00",
          "node": "verify_step",
          "duration_ms": 2597
        },
        {
          "step": "feature_step",
          "seq": 35,
          "ts": "2026-12-16T16:04:53.498499+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 36,
          "ts": "2026-12-16T16:04:53.499947+00:00",
          "step_id": "S3",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 37,
          "ts": "2026-12-16T16:04:53.500072+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 38,
          "ts": "2026-12-16T16:04:53.505524+00:00",
          "node": "propose_step",
          "active": "S3"
        },
        {
          "step": "llm_call",
          "seq": 39,
          "ts": "2026-12-16T16:05:00.221317+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 4725,
          "completion_tokens": 672,
          "cost_usd": 0,
          "duration_ms": 6710
        },
        {
          "step": "step_patch_recorded",
          "seq": 40,
          "ts": "2026-12-16T16:05:00.225644+00:00",
          "step_id": "S3",
          "chars": 1264
        },
        {
          "step": "feature_step_end",
          "seq": 41,
          "ts": "2026-12-16T16:05:00.225860+00:00",
          "node": "propose_step",
          "duration_ms": 6720
        },
        {
          "step": "feature_step",
          "seq": 42,
          "ts": "2026-12-16T16:05:00.235755+00:00",
          "node": "apply_step",
          "active": "S3"
        },
        {
          "step": "step_patch_applied",
          "seq": 43,
          "ts": "2026-12-16T16:05:00.908632+00:00",
          "step_id": "S3",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 44,
          "ts": "2026-12-16T16:05:00.909803+00:00",
          "node": "apply_step",
          "duration_ms": 674
        },
        {
          "step": "feature_step",
          "seq": 45,
          "ts": "2026-12-16T16:05:00.915368+00:00",
          "node": "verify_step",
          "active": "S3"
        },
        {
          "step": "step_tested",
          "seq": 46,
          "ts": "2026-12-16T16:05:03.629764+00:00",
          "step_id": "S3",
          "status": "completed",
          "tests": 540
        },
        {
          "step": "step_done",
          "seq": 47,
          "ts": "2026-12-16T16:05:03.631513+00:00",
          "step_id": "S3"
        },
        {
          "step": "feature_step_end",
          "seq": 48,
          "ts": "2026-12-16T16:05:03.631690+00:00",
          "node": "verify_step",
          "duration_ms": 2716
        },
        {
          "step": "feature_step",
          "seq": 49,
          "ts": "2026-12-16T16:05:03.638054+00:00",
          "node": "select_step",
          "active": ""
        },
        {
          "step": "step_selected",
          "seq": 50,
          "ts": "2026-12-16T16:05:03.639475+00:00",
          "step_id": "S4",
          "status": "doing"
        },
        {
          "step": "feature_step_end",
          "seq": 51,
          "ts": "2026-12-16T16:05:03.639620+00:00",
          "node": "select_step",
          "duration_ms": 1
        },
        {
          "step": "feature_step",
          "seq": 52,
          "ts": "2026-12-16T16:05:03.645788+00:00",
          "node": "propose_step",
          "active": "S4"
        },
        {
          "step": "llm_call",
          "seq": 53,
          "ts": "2026-12-16T16:05:07.266241+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 2963,
          "completion_tokens": 362,
          "cost_usd": 0,
          "duration_ms": 3617
        },
        {
          "step": "step_patch_recorded",
          "seq": 54,
          "ts": "2026-12-16T16:05:07.268730+00:00",
          "step_id": "S4",
          "chars": 1240
        },
        {
          "step": "feature_step_end",
          "seq": 55,
          "ts": "2026-12-16T16:05:07.268887+00:00",
          "node": "propose_step",
          "duration_ms": 3623
        },
        {
          "step": "feature_step",
          "seq": 56,
          "ts": "2026-12-16T16:05:07.284821+00:00",
          "node": "apply_step",
          "active": "S4"
        },
        {
          "step": "step_patch_applied",
          "seq": 57,
          "ts": "2026-12-16T16:05:07.914298+00:00",
          "step_id": "S4",
          "applied": true
        },
        {
          "step": "feature_step_end",
          "seq": 58,
          "ts": "2026-12-16T16:05:07.915690+00:00",
          "node": "apply_step",
          "duration_ms": 630
        },
        {
          "step": "feature_step",
          "seq": 59,
          "ts": "2026-12-16T16:05:07.922182+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 60,
          "ts": "2026-12-16T16:05:10.678014+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 544
        },
        {
          "step": "correction_target",
          "seq": 61,
          "ts": "2026-12-16T16:05:10.689674+00:00",
          "file": "sqlparse/sql.py",
          "symbol": "Statement.get_tables",
          "tests": 1,
          "regenerate": false
        },
        {
          "step": "llm_call",
          "seq": 62,
          "ts": "2026-12-16T16:05:15.810134+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3574,
          "completion_tokens": 515,
          "cost_usd": 0,
          "duration_ms": 5117
        },
        {
          "step": "correction_planned",
          "seq": 63,
          "ts": "2026-12-16T16:05:15.830232+00:00",
          "step_id": "S4",
          "file": "sqlparse/sql.py",
          "charged": "S4"
        },
        {
          "step": "feature_step_end",
          "seq": 64,
          "ts": "2026-12-16T16:05:15.830790+00:00",
          "node": "verify_step",
          "duration_ms": 7908
        },
        {
          "step": "feature_step",
          "seq": 65,
          "ts": "2026-12-16T16:05:15.842430+00:00",
          "node": "correct_step",
          "active": "S4"
        },
        {
          "step": "correction_applied",
          "seq": 66,
          "ts": "2026-12-16T16:05:16.575960+00:00",
          "step_id": "S4",
          "file": "sqlparse/sql.py"
        },
        {
          "step": "feature_step_end",
          "seq": 67,
          "ts": "2026-12-16T16:05:16.577526+00:00",
          "node": "correct_step",
          "duration_ms": 734
        },
        {
          "step": "feature_step",
          "seq": 68,
          "ts": "2026-12-16T16:05:16.582468+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 69,
          "ts": "2026-12-16T16:05:19.366978+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 544
        },
        {
          "step": "correction_target",
          "seq": 70,
          "ts": "2026-12-16T16:05:19.379617+00:00",
          "file": "sqlparse/sql.py",
          "symbol": "Statement.get_tables",
          "tests": 1,
          "regenerate": false
        },
        {
          "step": "llm_call",
          "seq": 71,
          "ts": "2026-12-16T16:05:24.375967+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 3599,
          "completion_tokens": 502,
          "cost_usd": 0,
          "duration_ms": 4992
        },
        {
          "step": "correction_planned",
          "seq": 72,
          "ts": "2026-12-16T16:05:24.389483+00:00",
          "step_id": "S4",
          "file": "sqlparse/sql.py",
          "charged": "S1"
        },
        {
          "step": "feature_step_end",
          "seq": 73,
          "ts": "2026-12-16T16:05:24.389789+00:00",
          "node": "verify_step",
          "duration_ms": 7807
        },
        {
          "step": "feature_step",
          "seq": 74,
          "ts": "2026-12-16T16:05:24.399620+00:00",
          "node": "correct_step",
          "active": "S4"
        },
        {
          "step": "correction_applied",
          "seq": 75,
          "ts": "2026-12-16T16:05:25.046175+00:00",
          "step_id": "S4",
          "file": "sqlparse/sql.py"
        },
        {
          "step": "feature_step_end",
          "seq": 76,
          "ts": "2026-12-16T16:05:25.048097+00:00",
          "node": "correct_step",
          "duration_ms": 648
        },
        {
          "step": "feature_step",
          "seq": 77,
          "ts": "2026-12-16T16:05:25.053679+00:00",
          "node": "verify_step",
          "active": "S4"
        },
        {
          "step": "step_tested",
          "seq": 78,
          "ts": "2026-12-16T16:05:27.800028+00:00",
          "step_id": "S4",
          "status": "completed",
          "tests": 544
        },
        {
          "step": "feature_step_end",
          "seq": 79,
          "ts": "2026-12-16T16:05:27.810538+00:00",
          "node": "verify_step",
          "duration_ms": 2756
        },
        {
          "step": "run_summary",
          "seq": 80,
          "ts": "2026-12-16T16:05:27.810538+00:00",
          "duration_ms": 56982,
          "tokens": {
            "prompt": 27454,
            "completion": 3339,
            "total": 30793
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
    "regressions": [],
    "tests_passed": 539,
    "tests_failed": 3,
    "issue_id": "feature-003",
    "type": "feature",
    "status": "failed",
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "timed_out": false,
    "duration_seconds": 3.11,
    "integrity_violations": [],
    "candidate_import_verified": true,
    "pytest_exit_code": 1,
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
          "test_id": "hidden_tests.test_feature_003::test_extract_tables_handles_ctes_subqueries_and_quotes",
          "kind": "failure",
          "message": "AssertionError: assert ['active_users', 'al'] == ['auth.users', 'audit_logs']"
        },
        {
          "test_id": "hidden_tests.test_feature_003::test_extract_tables_multi_statement_dml_deduplicated",
          "kind": "failure",
          "message": "AssertionError: assert ['user_sessio...'temp_tokens'] == ['events', 'u...'temp_tokens']"
        },
        {
          "test_id": "hidden_tests.test_feature_003::test_cli_list_tables_flag",
          "kind": "failure",
          "message": "AssertionError: assert ['users', 'audit_trail'] == ['users', 'ro...'audit_trail']"
        }
      ]
    }
  },
  "agent_status": "failed",
  "stop_reason": "verification_failed",
  "changed_files": [
    "sqlparse/__init__.py",
    "sqlparse/cli.py",
    "sqlparse/sql.py"
  ],
  "diff_present": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: .

Thứ tự step: feature_step → plan_created → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_proposal_rejected → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → step_done → feature_step_end → feature_step → step_selected → feature_step_end → feature_step → step_patch_recorded → feature_step_end → feature_step → step_patch_applied → feature_step_end → feature_step → step_tested → correction_target → correction_planned → feature_step_end → feature_step → correction_applied → feature_step_end → feature_step → step_tested → correction_target → correction_planned → feature_step_end → feature_step → correction_applied → feature_step_end → feature_step → step_tested → feature_step_end → run_summary.

### Diff thực từ sandbox

````diff
--- a/sqlparse/sql.py
+++ b/sqlparse/sql.py
@@ -447,6 +447,51 @@
         # Hmm, probably invalid syntax, so return unknown.
         return 'UNKNOWN'
 
+    def get_tables(self):
+                tables = []
+                cte_aliases = set()
+                def _add(name):
+                    if name and name not in tables and name not in cte_aliases:
+                        tables.append(name)
+                def _get_name(ident):
+                    if isinstance(ident, IdentifierList):
+                        for i in ident.get_identifiers(): _get_name(i)
+                        return
+                    if isinstance(ident, Identifier):
+                        p, r = ident.get_parent_name(), ident.get_real_name()
+                        _add(f"{p}.{r}" if p else r)
+                    elif ident.ttype is None or not ident.is_group:
+                        _add(ident.value)
+                def _walk(tokens):
+                    pending = False
+                    for i, t in enumerate(tokens):
+                        if t.is_whitespace: continue
+                        if pending:
+                            if isinstance(t, (Identifier, IdentifierList, Parenthesis)):
+                                if isinstance(t, Parenthesis):
+                                    is_subselect = False
+                                    for sub in t.tokens:
+                                        if not sub.is_whitespace and sub.ttype is not None and sub.value.upper() == 'SELECT':
+                                            is_subselect = True
+                                            break
+                                    if is_subselect:
+                                        _walk(t.tokens)
+                                else:
+                                    _get_name(t)
+                            pending = False
+                            continue
+                        val = t.value.upper()
+                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
+                            pending = True
+                        elif val == 'WITH':
+                            for j in range(i, len(tokens)):
+                                if tokens[j].ttype is not None and tokens[j].value.upper() == 'AS':
+                                    if j+1 < len(tokens) and isinstance(tokens[j+1], Identifier):
+                                        cte_aliases.add(tokens[j+1].get_real_name())
+                                    break
+                _walk(self.tokens)
+                return tables
+
 
 class Identifier(NameAliasMixin, TokenList):
     """Represents an identifier.
--- a/sqlparse/__init__.py
+++ b/sqlparse/__init__.py
@@ -14,7 +14,7 @@
 from sqlparse import cli, engine, filters, formatter, sql, tokens
 
 __version__ = "0.6.1"
-__all__ = ["cli", "engine", "filters", "formatter", "sql", "tokens"]
+__all__ = ["cli", "engine", "filters", "formatter", "sql", "tokens", 'extract_tables']
 
 
 def parse(
@@ -73,3 +73,20 @@
     """
     stack = engine.FilterStack(strip_semicolon=strip_semicolon)
     return [str(stmt).strip() for stmt in stack.run(sql, encoding)]
+
+
+def extract_tables(sql: str, encoding: str | None = None) -> list[str]:
+    """Extract table names from SQL.
+
+    :param sql: A string containing one or more SQL statements.
+    :param encoding: The encoding of the statement (optional).
+    :returns: A deduplicated list of table names.
+    """
+    tables = []
+    seen = set()
+    for statement in parse(sql, encoding):
+        for table in statement.get_tables():
+            if table not in seen:
+                tables.append(table)
+                seen.add(table)
+    return tables
--- a/sqlparse/cli.py
+++ b/sqlparse/cli.py
@@ -160,6 +160,14 @@
         default='utf-8',
         help='Specify the input encoding (default utf-8)')
 
+    group = parser.add_argument_group('Table Extraction Options')
+
+    group.add_argument(
+        '--list-tables',
+        dest='list_tables',
+        action='store_true',
+        default=False,
+        help='list all tables referenced in the SQL')
     return parser
 
 
@@ -192,6 +200,23 @@
         except OSError as e:
             return _error(f'Failed to read {filename}: {e}')
 
+    if args.list_tables:
+        tables = sqlparse.extract_tables(data)
+        output = '\n'.join(tables)
+        if output:
+            output += '\n'
+
+        if args.outfile:
+            try:
+                with open(args.outfile, 'w', encoding=args.encoding) as stream:
+                    stream.write(output)
+            except OSError as e:
+                return _error(f'Failed to open {args.outfile}: {e}')
+        else:
+            sys.stdout.write(output)
+            sys.stdout.flush()
+        return 0
+
     # Format the SQL before opening the destination. Opening it truncates
     # the file, so a formatting error would otherwise leave it empty.
     formatter_opts = vars(args)

````

### Chạy test ẩn riêng trên đúng diff UI

[hidden-grade.json](hidden-grade.json). Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_feature-003_g_3xa156/candidate"
  ],
  "cwd": "/tmp/grade_feature-003_g_3xa156/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-003_g_3xa156/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.022
}
````

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_feature-003_g_3xa156/candidate",
    "-c",
    "/tmp/grade_feature-003_g_3xa156/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_feature-003_g_3xa156/junit.xml",
    "--basetemp=/tmp/grade_feature-003_g_3xa156/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_feature-003_g_3xa156/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_feature-003_g_3xa156/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_feature-003_g_3xa156/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 1,
  "timed_out": false,
  "elapsed": 3.11
}
````

### Bộ nhớ sau đúng task UI

[memory-after-task.json](memory-after-task.json). Quan sát GET chỉ đọc, không tạo task/model call mới. Không coi cơ chế learning đã xảy ra nếu entries rỗng.

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_feature-003](../../archive/20261216-before-rerun/usecase_04/testcase_feature-003).
