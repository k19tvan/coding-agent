# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-1f6a0ff33a7fd19580e87f19`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-1f6a0ff33a7fd19580e87f19
New task

Implement table extraction logic in `Statement.get_tables()`, expose it via `sqlparse.extract_tables()`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_multiple_statements, tests.test_table_extraction::test_extract_tables_with_cte_and_subquery

Constraints
Return deduplicated list of table names preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the result).
Handle multiple statements and complex queries (JOINs, subqueries, CTEs).
CLI output should be one table per line to stdout or outfile.
Acceptance criteria
Statement.get_tables() returns ['public.users', 'orders'] for 'SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id'.
sqlparse.extract_tables() returns ['auth.users', 'audit_logs'] for a query with a CTE and a subquery.
sqlparse.extract_tables() returns ['events', 'accounts'] for multiple statements (INSERT, UPDATE, SELECT).
The --list-tables CLI option correctly prints extracted tables to stdout.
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

Regressions against the baseline: tests.test_table_extraction::test_extract_tables_multiple_statements, tests.test_table_extraction::test_extract_tables_with_cte_and_subquery

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-1f6a0ff33a7fd19580e87f19/agent-ws-m30uulr1/repo-17-feature-003/.agent_memory/tasks/task-1f6a0ff33a7fd19580e87f19 and fix manually; unfinished steps: S4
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
                def add_table(name):
454
+
                    name = name.replace('"', '').replace('`', '')
455
+
                    if name and name not in tables and name not in cte_aliases:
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
                        if not pending:
466
+
                            val = t.value.upper()
467
+
                            if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
468
+
                                pending = True
469
+
                            elif val == 'WITH':
470
+
                                idx = i + 1
471
+
                                while idx < len(tokens) and tokens[idx].is_whitespace:
472
+
                                    idx += 1
473
+
                                if idx < len(tokens):
474
+
                                    cte_name = tokens[idx].value.upper()
475
+
                                    cte_aliases.add(cte_name)
476
+
                                    # Check for AS
477
+
                                    next_idx = idx + 1
478
+
                                    while next_idx < len(tokens) and tokens[next_idx].is_whitespace:
479
+
                                        next_idx += 1
480
+
                                    if next_idx < len(tokens) and tokens[next_idx].value.upper() == 'AS':
481
+
                                        # The CTE body starts after the parenthesis
482
+
                                        body_idx = next_idx + 1
483
+
                                        while body_idx < len(tokens) and tokens[body_idx].is_whitespace:
484
+
                                            body_idx += 1
485
+
                                        if body_idx < len(tokens) and isinstance(tokens[body_idx], Parenthesis):
486
+
                                            walk(tokens[body_idx].tokens)
487
+
                            i += 1
488
+
                            continue
489
+
                        if pending:
490
+
                            if isinstance(t, Parenthesis):
491
+
                                walk(t.tokens)
492
+
                                pending = False
493
+
                            elif isinstance(t, IdentifierList):
494
+
                                for ident in t.get_identifiers():
495
+
                                    if isinstance(ident, Identifier):
496
+
                                        parent = ident.get_parent_name()
497
+
                                        name = ident.get_real_name()
498
+
                                        add_table(f"{parent}.{name}" if parent else name)
499
+
                                pending = False
500
+
                            elif isinstance(t, Identifier):
501
+
                                parent = t.get_parent_name()
502
+
                                name = t.get_real_name()
503
+
                                add_table(f"{parent}.{name}" if parent else name)
504
+
                                pending = False
505
+
                            elif t.ttype is not None and t.ttype.name != 'Keyword' and t.ttype.name != 'Whitespace':
506
+
                                if t.ttype.name == 'Name':
507
+
                                    add_table(t.value)
508
+
                                pending = False
509
+
                            elif t.value.upper() in ('SELECT', 'WHERE', 'GROUP', 'ORDER', 'LIMIT', 'ON'):
510
+
                                pending = False
511
+
                            i += 1
512
+
                        else:
513
+
                            i += 1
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
    :returns: A list of table names.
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
@@ -54,6 +54,13 @@
54
54
        action='store_true',
55
55
        default=False,
56
56
        help='format files in-place (overwrite existing files)')
57
+
 
58
+
    parser.add_argument(
59
+
        '--list-tables',
60
+
        dest='list_tables',
61
+
        action='store_true',
62
+
        default=False,
63
+
        help='list tables in the SQL')
57
64
 
58
65
    parser.add_argument(
59
66
        '--version',
@@ -192,6 +199,23 @@
192
199
        except OSError as e:
193
200
            return _error(f'Failed to read {filename}: {e}')
194
201
 
202
+
    if args.list_tables:
203
+
        tables = sqlparse.extract_tables(data)
204
+
        output = '\n'.join(tables)
205
+
        if output:
206
+
            output += '\n'
207
+
 
208
+
        if args.outfile:
209
+
            try:
210
+
                with open(args.outfile, 'w', encoding=args.encoding) as stream:
211
+
                    stream.write(output)
212
+
            except OSError as e:
213
+
                return _error(f'Failed to open {args.outfile}: {e}')
214
+
        else:
215
+
            sys.stdout.write(output)
216
+
            sys.stdout.flush()
217
+
        return 0
218
+
 
195
219
    # Format the SQL before opening the destination. Opening it truncates
196
220
    # the file, so a formatting error would otherwise leave it empty.
197
221
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
