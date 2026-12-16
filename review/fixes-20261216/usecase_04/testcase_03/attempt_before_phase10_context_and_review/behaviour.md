# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-54d8abf08d406d014b635dff`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-54d8abf08d406d014b635dff
New task

Implement table extraction logic in `Statement.get_tables()` and `sqlparse.extract_tables()`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_multiple_statements, tests.test_table_extraction::test_extract_tables_with_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the returned list.
Support schema-qualified and quoted identifiers (unquote them in the output).
Handle multiple statements in `extract_tables`.
New tests must be in `tests/` and not edit existing test files.
Acceptance criteria
Statement.get_tables() returns correct tables for JOINs, schema-qualified names, and quoted identifiers.
Statement.get_tables() correctly handles subqueries and CTEs by extracting inner tables and ignoring aliases.
sqlparse.extract_tables() returns a deduplicated list of tables across multiple statements.
The --list-tables CLI option prints extracted tables one per line to stdout/outfile.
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

Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_multiple_statements, tests.test_table_extraction::test_extract_tables_with_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-54d8abf08d406d014b635dff/agent-ws-lqazzsit/repo-17-feature-003/.agent_memory/tasks/task-54d8abf08d406d014b635dff and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,62 @@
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
            def add_table(name):
454
+
                name = name.replace('"', '')
455
+
                if name and name not in cte_aliases and name not in tables:
456
+
                    tables.append(name)
457
+
            def walk(tokens):
458
+
                pending = False
459
+
                i = 0
460
+
                while i < len(tokens):
461
+
                    t = tokens[i]
462
+
                    if t.is_whitespace:
463
+
                        i += 1
464
+
                        continue
465
+
                    if t.is_keyword or t.ttype is None:
466
+
                        val = t.value.upper()
467
+
                        if val == 'WITH':
468
+
                            idx = i + 1
469
+
                            while idx < len(tokens):
470
+
                                if tokens[idx].is_keyword and tokens[idx].value.upper() == 'SELECT':
471
+
                                    break
472
+
                                if isinstance(tokens[idx], Identifier):
473
+
                                    cte_aliases.add(tokens[idx].get_real_name() or tokens[idx].value)
474
+
                                idx += 1
475
+
                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
476
+
                            pending = True
477
+
                        else:
478
+
                            pending = False
479
+
                    elif pending:
480
+
                        pending = False
481
+
                        if isinstance(t, IdentifierList):
482
+
                            for ident in t.get_identifiers():
483
+
                                if isinstance(ident, Parenthesis):
484
+
                                    walk(ident.tokens)
485
+
                                else:
486
+
                                    parent = ident.get_parent_name()
487
+
                                    real = ident.get_real_name()
488
+
                                    name = f"{parent}.{real}" if parent and real else (real or ident.value)
489
+
                                    add_table(name)
490
+
                        elif isinstance(t, Identifier):
491
+
                            if isinstance(t, Parenthesis):
492
+
                                walk(t.tokens)
493
+
                            else:
494
+
                                parent = t.get_parent_name()
495
+
                                real = t.get_real_name()
496
+
                                name = f"{parent}.{real}" if parent and real else (real or t.value)
497
+
                                add_table(name)
498
+
                        elif isinstance(t, Parenthesis):
499
+
                            walk(t.tokens)
500
+
                        elif t.ttype is None:
501
+
                            pass
502
+
                    i += 1
503
+
            walk(self.tokens)
504
+
            return tables
505
+
 
450
506
 
451
507
class Identifier(NameAliasMixin, TokenList):
452
508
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
@@ -73,3 +73,18 @@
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
    """Extract table names from a SQL string.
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
    :returns: A deduplicated list of table names across all statements.
84
+
    """
85
+
    tables = []
86
+
    for statement in parse(sql, encoding):
87
+
        for table in statement.get_tables():
88
+
            if table not in tables:
89
+
                tables.append(table)
90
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
    group = parser.add_argument_group('Inspection Options')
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

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
