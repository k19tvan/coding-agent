# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-5bff9f6d1ccb22ba405222ff`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-5bff9f6d1ccb22ba405222ff
New task

Implement table extraction capabilities in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery

Constraints
Preserve order of first appearance in table lists.
Deduplicate table names.
Handle schema-qualified, quoted, and comma-separated tables.
Handle subqueries and CTEs correctly (exclude CTE aliases, include CTE contents).
New tests must be in `tests/` and not edit existing test files.
The CLI option must output table names separated by newlines.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns a deduplicated list of tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout/outfile.
CTE aliases are excluded from the results, but tables inside CTEs are included.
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

Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5bff9f6d1ccb22ba405222ff/agent-ws-ugrpx7z4/repo-17-feature-003/.agent_memory/tasks/task-5bff9f6d1ccb22ba405222ff and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,98 @@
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
                            if name not in tables:
456
+
                                tables.append(name)
457
+
                        def walk(group):
458
+
                            pending = False
459
+
                            it = iter(group.tokens)
460
+
                            for tok in it:
461
+
                                if tok.is_whitespace:
462
+
                                    continue
463
+
                                val = tok.value.upper()
464
+
                                if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
465
+
                                    pending = True
466
+
                                    continue
467
+
                                if pending:
468
+
                                    pending = False
469
+
                                    if isinstance(tok, IdentifierList):
470
+
                                        for iden in tok.get_identifiers():
471
+
                                            process_id(iden)
472
+
                                    elif isinstance(tok, Identifier):
473
+
                                        process_id(tok)
474
+
                                    elif isinstance(tok, Parenthesis):
475
+
                                        process_group(tok)
476
+
                                        try:
477
+
                                            next_tok = next(it)
478
+
                                            while next_tok.is_whitespace:
479
+
                                                next_tok = next(it)
480
+
                                            if next_tok.is_group or next_tok.ttype in T.Name:
481
+
                                                pass
482
+
                                        except StopIteration:
483
+
                                            pass
484
+
                                    elif tok.is_group:
485
+
                                        process_group(tok)
486
+
                                        try:
487
+
                                            next_tok = next(it)
488
+
                                            while next_tok.is_whitespace:
489
+
                                                next_tok = next(it)
490
+
                                            if next_tok.is_group or next_tok.ttype in T.Name:
491
+
                                                pass
492
+
                                        except StopIteration:
493
+
                                            pass
494
+
                                    else:
495
+
                                        if tok.value.upper() not in cte_aliases:
496
+
                                            add_table(tok.value)
497
+
                                elif val == 'WITH':
498
+
                                    pass
499
+
                                elif val == 'AS':
500
+
                                    pass
501
+
                                elif tok.is_group:
502
+
                                    process_group(tok)
503
+
                        def process_id(iden):
504
+
                            if isinstance(iden, Identifier):
505
+
                                real = iden.get_real_name()
506
+
                                parent = iden.get_parent_name()
507
+
                                if real:
508
+
                                    name = f"{parent}.{real}" if parent else real
509
+
                                    if name not in cte_aliases:
510
+
                                        add_table(name)
511
+
                                if iden.is_group:
512
+
                                    for t in iden.tokens:
513
+
                                        if t.is_group and t.value.upper() == 'SELECT':
514
+
                                            walk(t)
515
+
                            elif iden.ttype in T.Name:
516
+
                                if iden.value not in cte_aliases:
517
+
                                    add_table(iden.value)
518
+
                        def process_group(group):
519
+
                            if isinstance(group, Parenthesis):
520
+
                                for t in group.tokens:
521
+
                                    if t.is_group:
522
+
                                        if t.value.upper() == 'SELECT':
523
+
                                            walk(t)
524
+
                                        else:
525
+
                                            process_group(t)
526
+
                            else:
527
+
                                walk(group)
528
+
                        # Initial pass to find CTE aliases
529
+
                        it = iter(self.tokens)
530
+
                        for tok in self.tokens:
531
+
                            if tok.value.upper() == 'WITH':
532
+
                                idx = self.token_index(tok)
533
+
                                next_idx, next_tok = self.token_next(idx, skip_ws=True)
534
+
                                if next_tok:
535
+
                                    if isinstance(next_tok, Identifier):
536
+
                                        cte_aliases.add(next_tok.get_real_name())
537
+
                                    elif next_tok.ttype in T.Name:
538
+
                                        cte_aliases.add(next_tok.value)
539
+
                        walk(self)
540
+
                        return tables
541
+
 
450
542
 
451
543
class Identifier(NameAliasMixin, TokenList):
452
544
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
    """Extract all table names from a SQL string.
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
        if tables:
206
+
            output = '\n'.join(tables) + '\n'
207
+
            if args.outfile:
208
+
                try:
209
+
                    with open(args.outfile, 'w', encoding=args.encoding) as stream:
210
+
                        stream.write(output)
211
+
                except OSError as e:
212
+
                    return _error(f'Failed to open {args.outfile}: {e}')
213
+
            else:
214
+
                sys.stdout.write(output)
215
+
                sys.stdout.flush()
216
+
            return 0
217
+
        else:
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
