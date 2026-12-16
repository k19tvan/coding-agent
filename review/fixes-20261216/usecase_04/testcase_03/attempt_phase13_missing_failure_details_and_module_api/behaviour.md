# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-c5881c03d7f47fb12e18a70f`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-c5881c03d7f47fb12e18a70f
New task

Implement table extraction logic in `Statement.get_tables()` and `sqlparse.extract_tables()`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_extract_tables_multiple_statements, tests.test_table_extraction_regressions::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the result).
Handle multiple statements and complex queries (JOINs, subqueries, CTEs).
CLI output must be one table per line with a trailing newline if not empty.
Acceptance criteria
Statement.get_tables() returns correct table names for JOINs, schema-qualified names, and quoted identifiers.
Statement.get_tables() correctly recurses into subqueries and ignores CTE aliases.
sqlparse.extract_tables() returns deduplicated tables across multiple statements.
sqlparse.extract_tables() is exported in __all__.
The --list-tables CLI option prints extracted tables to stdout/outfile.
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

tests/test_table_extraction_regressions.py

Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_extract_tables_multiple_statements, tests.test_table_extraction_regressions::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-c5881c03d7f47fb12e18a70f/agent-ws-2yhx5xt2/repo-17-feature-003/.agent_memory/tasks/task-c5881c03d7f47fb12e18a70f and fix manually; unfinished steps: S4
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
            name = name.replace('"', '').replace('`', '')
456
+
            if name not in tables and name not in cte_aliases:
457
+
                tables.append(name)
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
                if t.is_group:
464
+
                    if isinstance(t, Parenthesis):
465
+
                        walk(t.tokens)
466
+
                    elif isinstance(t, IdentifierList):
467
+
                        for ident in t.get_identifiers():
468
+
                            if isinstance(ident, Identifier):
469
+
                                add_table(ident.get_name())
470
+
                            else:
471
+
                                add_table(ident.value)
472
+
                    elif isinstance(t, Identifier):
473
+
                        add_table(t.get_name())
474
+
                    i += 1
475
+
                    continue
476
+
 
477
+
                if t.is_keyword:
478
+
                    val = t.value.upper()
479
+
                    if val == 'WITH':
480
+
                        idx = i + 1
481
+
                        while idx < len(tokens):
482
+
                            if tokens[idx].is_keyword and tokens[idx].value.upper() == 'AS':
483
+
                                cte_name = None
484
+
                                idx -= 1
485
+
                                while idx >= 0 and tokens[idx].is_whitespace:
486
+
                                    idx -= 1
487
+
                                if idx >= 0:
488
+
                                    cte_name = tokens[idx].value
489
+
                                if cte_name:
490
+
                                    cte_aliases.add(cte_name)
491
+
                                break
492
+
                            idx += 1
493
+
                    elif val in ('FROM', 'JOIN', 'INNER', 'LEFT', 'RIGHT', 'CROSS', 'FULL', 'INTO', 'UPDATE'):
494
+
                        idx = i + 1
495
+
                        while idx < len(tokens) and tokens[idx].is_whitespace:
496
+
                            idx += 1
497
+
                        if idx < len(tokens):
498
+
                            next_t = tokens[idx]
499
+
                            if next_t.is_group:
500
+
                                if isinstance(next_t, Parenthesis):
501
+
                                    walk(next_t.tokens)
502
+
                                elif isinstance(next_t, IdentifierList):
503
+
                                    for ident in next_t.get_identifiers():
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
                                elif isinstance(next_t, Identifier):
509
+
                                    add_table(next_t.get_name())
510
+
                            elif not next_t.is_keyword:
511
+
                                add_table(next_t.value)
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
@@ -73,3 +73,19 @@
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
    """Extract all table names from the given SQL string.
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
    :returns: A list of deduplicated table names.
84
+
    """
85
+
    statements = parse(sql, encoding)
86
+
    tables = []
87
+
    for stmt in statements:
88
+
        for table in stmt.get_tables():
89
+
            if table not in tables:
90
+
                tables.append(table)
91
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
 
@@ -192,6 +198,28 @@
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
        output = '\n'.join(tables)
204
+
        if output:
205
+
            output += '\n'
206
+
 
207
+
        if args.inplace:
208
+
            outfile = filename
209
+
        elif args.outfile:
210
+
            outfile = args.outfile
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
 
216
+
        try:
217
+
            with open(outfile, 'w', encoding=args.encoding) as stream:
218
+
                stream.write(output)
219
+
        except OSError as e:
220
+
            return _error(f'Failed to open {outfile}: {e}')
221
+
        return 0
222
+
 
195
223
    # Format the SQL before opening the destination. Opening it truncates
196
224
    # the file, so a formatting error would otherwise leave it empty.
197
225
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
