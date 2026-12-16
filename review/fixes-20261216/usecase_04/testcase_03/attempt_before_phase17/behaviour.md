# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-87503a3a47cbd687a32c215b`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-87503a3a47cbd687a32c215b
New task

Implement table extraction functionality in `Statement`, provide a top-level `extract_tables` function, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery

Constraints
Preserve order of first appearance in table lists.
Deduplicate table names.
Handle schema-qualified and quoted identifiers (e.g., "sales"."invoices" -> sales.invoices).
Exclude CTE aliases and subquery aliases from the results.
Include tables from within CTE bodies and subqueries.
Support FROM, JOIN, INTO, and UPDATE clauses.
CLI output should be one table per line with a trailing newline.
Acceptance criteria
Statement.get_tables() returns correct tables for complex queries including JOINs, schema-qualified names, and subqueries.
sqlparse.extract_tables() returns deduplicated tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout.
CTE aliases are not included in the extracted table list, but tables inside the CTE are.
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

Regressions against the baseline: tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-87503a3a47cbd687a32c215b/agent-ws-u21obmv0/repo-17-feature-003/.agent_memory/tasks/task-87503a3a47cbd687a32c215b and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,97 @@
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
                ctes = {}
454
+
 
455
+
                def _get_name(ident):
456
+
                    if hasattr(ident, 'get_real_name'):
457
+
                        p, r = ident.get_parent_name(), ident.get_real_name()
458
+
                        if p and r:
459
+
                            return f"{p}.{r}"
460
+
                        return r or p
461
+
                    return ident.value
462
+
 
463
+
                def _find_ctes(tokens):
464
+
                    it = iter(tokens)
465
+
                    in_with = False
466
+
                    for i, t in enumerate(tokens):
467
+
                        if t.is_whitespace: continue
468
+
                        val = t.value.upper()
469
+
                        if val == 'WITH':
470
+
                            in_with = True
471
+
                            continue
472
+
                        if in_with:
473
+
                            if isinstance(t, Identifier):
474
+
                                name = t.get_real_name()
475
+
                                if name:
476
+
                                    name_lower = name.lower()
477
+
                                    cte_aliases.add(name_lower)
478
+
                                    next_idx = tokens.token_index(t) + 1
479
+
                                    next_t = tokens.token_next(next_idx)
480
+
                                    while next_t and next_t.is_whitespace:
481
+
                                        next_idx = tokens.token_index(next_t) + 1
482
+
                                        next_t = tokens.token_next(next_idx)
483
+
                                    if next_t and next_t.value.upper() == 'AS':
484
+
                                        next_idx = tokens.token_index(next_t) + 1
485
+
                                        next_t = tokens.token_next(next_idx)
486
+
                                        while next_t and next_t.is_whitespace:
487
+
                                            next_idx = tokens.token_index(next_t) + 1
488
+
                                            next_t = tokens.token_next(next_idx)
489
+
                                        if next_t and isinstance(next_t, Parenthesis):
490
+
                                            ctes[name_lower] = next_t.tokens
491
+
                            if val in ('SELECT', 'INSERT', 'UPDATE', 'DELETE'):
492
+
                                in_with = False
493
+
 
494
+
                def _walk(tokens):
495
+
                    pending = False
496
+
                    for t in tokens:
497
+
                        if t.is_whitespace: continue
498
+
                        val = t.value.upper()
499
+
                        if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
500
+
                            pending = True
501
+
                            continue
502
+
                        if pending:
503
+
                            pending = False
504
+
                            if isinstance(t, Parenthesis):
505
+
                                _walk(t.tokens)
506
+
                            elif isinstance(t, IdentifierList):
507
+
                                for i in t.get_identifiers():
508
+
                                    if isinstance(i, Identifier):
509
+
                                        name = _get_name(i)
510
+
                                        if name.lower() in cte_aliases:
511
+
                                            real_name = i.get_real_name()
512
+
                                            if real_name and real_name.lower() in ctes:
513
+
                                                _walk(ctes[real_name.lower()])
514
+
                                        else:
515
+
                                            if name not in tables: tables.append(name)
516
+
                                    elif isinstance(i, Parenthesis):
517
+
                                        _walk(i.tokens)
518
+
                            elif isinstance(t, Identifier):
519
+
                                name = _get_name(t)
520
+
                                if name.lower() in cte_aliases:
521
+
                                    real_name = t.get_real_name()
522
+
                                    if real_name and real_name.lower() in ctes:
523
+
                                        _walk(ctes[real_name.lower()])
524
+
                                else:
525
+
                                    if name not in tables: tables.append(name)
526
+
                            elif t.is_group:
527
+
                                _walk(t.tokens)
528
+
                            else:
529
+
                                name = _get_name(t)
530
+
                                if name.lower() not in cte_aliases:
531
+
                                    if name not in tables: tables.append(name)
532
+
                        elif isinstance(t, Identifier):
533
+
                            name = t.get_real_name()
534
+
                            if name and name.lower() in ctes:
535
+
                                _walk(ctes[name.lower()])
536
+
 
537
+
                _find_ctes(self.tokens)
538
+
                _walk(self.tokens)
539
+
                return [t for t in tables if t.lower() not in cte_aliases]
540
+
 
450
541
 
451
542
class Identifier(NameAliasMixin, TokenList):
452
543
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
@@ -73,3 +73,22 @@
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
    :returns: A list of deduplicated table names.
86
+
    """
87
+
    tables = []
88
+
    seen = set()
89
+
    for statement in parse(sql, encoding):
90
+
        for table in statement.get_tables():
91
+
            if table not in seen:
92
+
                tables.append(table)
93
+
                seen.add(table)
94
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
 
@@ -192,6 +198,20 @@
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
        output = '\n'.join(tables) + ('\n' if tables else '')
204
+
        if args.outfile:
205
+
            try:
206
+
                with open(args.outfile, 'w', encoding=args.encoding) as stream:
207
+
                    stream.write(output)
208
+
            except OSError as e:
209
+
                return _error(f'Failed to open {args.outfile}: {e}')
210
+
        else:
211
+
            sys.stdout.write(output)
212
+
            sys.stdout.flush()
213
+
        return 0
214
+
 
195
215
    # Format the SQL before opening the destination. Opening it truncates
196
216
    # the file, so a formatting error would otherwise leave it empty.
197
217
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
