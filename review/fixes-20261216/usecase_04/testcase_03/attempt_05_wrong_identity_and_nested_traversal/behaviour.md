# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-950ff71bff79e822ed8458ac`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-950ff71bff79e822ed8458ac
New task

Implement table extraction functionality in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Handle schema-qualified, quoted, and comma-separated table names.
Exclude CTE aliases and subquery aliases from the results.
Recurse into subqueries and CTE bodies.
CLI output should be one table per line with a trailing newline.
Acceptance criteria
Statement.get_tables() returns correct tables for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns a deduplicated list of tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout/outfile.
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

Add regression tests for table extraction and CLI
Failed

tests/test_table_extraction_regressions.py

Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-950ff71bff79e822ed8458ac/agent-ws-mzpx974r/repo-17-feature-003/.agent_memory/tasks/task-950ff71bff79e822ed8458ac and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,73 @@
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
 
454
+
            def add_table(name):
455
+
                clean = name.replace('"', '').replace('`', '')
456
+
                if clean and clean not in tables and clean not in cte_aliases:
457
+
                    tables.append(clean)
458
+
 
459
+
            def walk(tokens):
460
+
                i = 0
461
+
                while i < len(tokens):
462
+
                    t = tokens[i]
463
+
                    if t.is_whitespace:
464
+
                        i += 1
465
+
                        continue
466
+
 
467
+
                    val = t.value.upper()
468
+
                    if val == 'WITH':
469
+
                        idx = i + 1
470
+
                        while idx < len(tokens) and not tokens[idx].is_whitespace:
471
+
                            idx += 1
472
+
                        if idx < len(tokens):
473
+
                            cte_aliases.add(tokens[idx - 1].value.upper())
474
+
                    elif val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
475
+
                        i += 1
476
+
                        while i < len(tokens) and tokens[i].is_whitespace:
477
+
                            i += 1
478
+
                        if i < len(tokens):
479
+
                            t = tokens[i]
480
+
                            if t.is_group:
481
+
                                # Check if it's a subquery (contains SELECT)
482
+
                                is_subquery = False
483
+
                                for sub_t in t.flatten():
484
+
                                    if sub_t.ttype is T.Keyword and sub_t.value.upper() == 'SELECT':
485
+
                                        is_subquery = True
486
+
                                        break
487
+
                                if is_subquery:
488
+
                                    walk(t.tokens)
489
+
                                else:
490
+
                                    # It's an identifier or identifier list
491
+
                                    if isinstance(t, IdentifierList):
492
+
                                        for ident in t.get_identifiers():
493
+
                                            if isinstance(ident, Identifier):
494
+
                                                name = ident.get_name()
495
+
                                                add_table(name)
496
+
                                            else:
497
+
                                                add_table(ident.value)
498
+
                                    elif isinstance(t, Identifier):
499
+
                                        add_table(t.get_name())
500
+
                                    else:
501
+
                                        add_table(t.value)
502
+
                            elif isinstance(t, IdentifierList):
503
+
                                for ident in t.get_identifiers():
504
+
                                    if isinstance(ident, Identifier):
505
+
                                        add_table(ident.get_name())
506
+
                                    else:
507
+
                                        add_table(ident.value)
508
+
                            elif isinstance(t, Identifier):
509
+
                                add_table(t.get_name())
510
+
                            else:
511
+
                                add_table(t.value)
512
+
                    i += 1
513
+
 
514
+
            walk(self.tokens)
515
+
            return tables
516
+
 
450
517
 
451
518
class Identifier(NameAliasMixin, TokenList):
452
519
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
def extract_tables(
79
+
    sql: str, encoding: str | None = None
80
+
) -> list[str]:
81
+
    """Extract table names from a SQL string.
82
+
 
83
+
    :param sql: A string containing one or more SQL statements.
84
+
    :param encoding: The encoding of the statement (optional).
85
+
    :returns: A list of table names.
86
+
    """
87
+
    tables = []
88
+
    for statement in parse(sql, encoding):
89
+
        for table in statement.get_tables():
90
+
            if table not in tables:
91
+
                tables.append(table)
92
+
    return tables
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
        '--list-tables',
165
+
        dest='list_tables',
166
+
        action='store_true',
167
+
        default=False,
168
+
        help='list all tables referenced in the SQL')
163
169
    return parser
164
170
 
165
171
 
@@ -192,6 +198,23 @@
192
198
        except OSError as e:
193
199
            return _error(f'Failed to read {filename}: {e}')
194
200
 
201
+
    if args.list_tables:
202
+
        tables = sqlparse.extract_tables(data)
203
+
        if tables:
204
+
            output = '\n'.join(tables) + '\n'
205
+
            if args.outfile:
206
+
                try:
207
+
                    with open(args.outfile, 'w', encoding=args.encoding) as stream:
208
+
                        stream.write(output)
209
+
                except OSError as e:
210
+
                    return _error(f'Failed to open {args.outfile}: {e}')
211
+
            else:
212
+
                sys.stdout.write(output)
213
+
                sys.stdout.flush()
214
+
            return 0
215
+
        else:
216
+
            return 0
217
+
 
195
218
    # Format the SQL before opening the destination. Opening it truncates
196
219
    # the file, so a formatting error would otherwise leave it empty.
197
220
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
