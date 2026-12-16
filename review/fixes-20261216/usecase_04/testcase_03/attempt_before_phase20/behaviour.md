# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-1c0d0f4af0aec8460f36ae9d`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-1c0d0f4af0aec8460f36ae9d
New task

Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables` function, and a new `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_extract_tables_multiple_statements

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the output).
Handle multiple statements and complex clauses (FROM, JOIN, INTO, UPDATE).
The CLI option must output table names separated by newlines to stdout or an outfile.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns a deduplicated list of tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout/outfile.
CTE names are not included in the extracted tables list, but tables inside the CTE are.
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

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-1c0d0f4af0aec8460f36ae9d/agent-ws-9bfkxlk0/repo-17-feature-003/.agent_memory/tasks/task-1c0d0f4af0aec8460f36ae9d and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,70 @@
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
        def _get_name(ident):
454
+
            name = ident.get_real_name() or ""
455
+
            parent = ident.get_parent_name() or ""
456
+
            return f"{parent}.{name}" if parent else name
457
+
        def _walk(tokens, is_cte_body=False):
458
+
            pending = False
459
+
            idx = 0
460
+
            while idx < len(tokens):
461
+
                t = tokens[idx]
462
+
                if t.is_whitespace:
463
+
                    idx += 1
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
                        idx += 1
471
+
                        while idx < len(tokens) and not tokens[idx].is_whitespace:
472
+
                            if tokens[idx].is_group:
473
+
                                for sub in tokens[idx].get_sublists():
474
+
                                    if isinstance(sub, Identifier):
475
+
                                        cte_aliases.add(sub.get_real_name())
476
+
                                    elif sub.ttype is T.Keyword and sub.value.upper() == 'AS':
477
+
                                        pass
478
+
                            idx += 1
479
+
                    idx += 1
480
+
                    continue
481
+
                if pending:
482
+
                    if t.is_group:
483
+
                        if isinstance(t, (Parenthesis,)):
484
+
                            for sub in t.get_sublists():
485
+
                                if isinstance(sub, Statement):
486
+
                                    _walk(sub.tokens, True)
487
+
                            pending = False
488
+
                        elif isinstance(t, IdentifierList):
489
+
                            for ident in t.get_identifiers():
490
+
                                name = _get_name(ident)
491
+
                                if name not in cte_aliases and name not in tables:
492
+
                                    tables.append(name)
493
+
                            pending = False
494
+
                        elif isinstance(t, Identifier):
495
+
                            name = _get_name(t)
496
+
                            if name not in cte_aliases and name not in tables:
497
+
                                tables.append(name)
498
+
                            pending = False
499
+
                        else:
500
+
                            pending = False
501
+
                    elif t.ttype is T.Keyword:
502
+
                        pending = False
503
+
                    elif not t.is_whitespace:
504
+
                        name = t.value
505
+
                        if name not in cte_aliases and name not in tables:
506
+
                            tables.append(name)
507
+
                        pending = False
508
+
                    idx += 1
509
+
                else:
510
+
                    idx += 1
511
+
        _walk(self.tokens)
512
+
        return tables
513
+
 
450
514
 
451
515
class Identifier(NameAliasMixin, TokenList):
452
516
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
    :returns: A deduplicated list of table names.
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
