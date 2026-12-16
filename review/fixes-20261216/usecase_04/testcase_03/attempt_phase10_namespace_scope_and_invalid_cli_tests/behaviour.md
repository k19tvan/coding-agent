# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-cd68f956b3312003550f4d76`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-cd68f956b3312003550f4d76
New task

Implement table extraction functionality in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_complex, tests.test_table_extraction::test_extract_tables_multi_statement, tests.test_table_extraction::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Handle schema-qualified, quoted, and comma-separated tables.
Exclude CTE aliases and subquery aliases from the results.
Recurse into subqueries and CTE bodies.
CLI output should be one table per line with a trailing newline.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns deduplicated table names across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout or a file.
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

Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_complex, tests.test_table_extraction::test_extract_tables_multi_statement, tests.test_table_extraction::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-cd68f956b3312003550f4d76/agent-ws-gdc6c56l/repo-17-feature-003/.agent_memory/tasks/task-cd68f956b3312003550f4d76 and fix manually; unfinished steps: S4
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
        seen = []
452
+
        cte_aliases = set()
453
+
        def _collect(tokens):
454
+
            nonlocal cte_aliases
455
+
            idx = 0
456
+
            while idx < len(tokens):
457
+
                t = tokens[idx]
458
+
                if t.is_whitespace or isinstance(t, (Comment, Comment.Multiline)):
459
+
                    idx += 1
460
+
                    continue
461
+
                val_up = t.value.upper()
462
+
                if val_up == 'WITH':
463
+
                    idx += 1
464
+
                    while idx < len(tokens) and not (tokens[idx].is_whitespace or isinstance(tokens[idx], (Comment, Comment.Multiline))):
465
+
                        if tokens[idx].ttype in T.Keyword:
466
+
                            cte_name = tokens[idx].value
467
+
                            cte_aliases.add(cte_name)
468
+
                            idx += 1
469
+
                            while idx < len(tokens) and not (tokens[idx].is_whitespace or isinstance(tokens[idx], (Comment, Comment.Multiline))):
470
+
                                if tokens[idx].value.upper() == 'AS':
471
+
                                    idx += 1
472
+
                                    break
473
+
                                idx += 1
474
+
                            paren_idx = idx
475
+
                            while idx < len(tokens) and not (tokens[idx].is_whitespace or isinstance(tokens[idx], (Comment, Comment.Multiline))):
476
+
                                if tokens[idx].value == '(': 
477
+
                                    idx += 1
478
+
                                    depth = 1
479
+
                                    while idx < len(tokens) and depth > 0:
480
+
                                        if tokens[idx].value == '(': depth += 1
481
+
                                        elif tokens[idx].value == ')': depth -= 1
482
+
                                        idx += 1
483
+
                                    _collect(tokens[paren_idx:idx])
484
+
                                    break
485
+
                                idx += 1
486
+
                            continue
487
+
                        idx += 1
488
+
                elif val_up in ('FROM', 'JOIN', 'INTO', 'UPDATE') or t.value.endswith('JOIN'):
489
+
                    idx += 1
490
+
                    while idx < len(tokens) and tokens[idx].is_whitespace:
491
+
                        idx += 1
492
+
                    if idx < len(tokens):
493
+
                        t = tokens[idx]
494
+
                        if isinstance(t, IdentifierList):
495
+
                            for ident in t.get_identifiers():
496
+
                                name = ident.get_name()
497
+
                                if name not in cte_aliases and name not in seen:
498
+
                                    seen.append(name)
499
+
                            for sub in t.get_sublists():
500
+
                                if isinstance(sub, Parenthesis):
501
+
                                    _collect(sub.tokens)
502
+
                        elif isinstance(t, Identifier):
503
+
                            name = t.get_name()
504
+
                            if name not in cte_aliases and name not in seen:
505
+
                                seen.append(name)
506
+
                            for sub in t.get_sublists():
507
+
                                if isinstance(sub, Parenthesis):
508
+
                                    _collect(sub.tokens)
509
+
                        elif isinstance(t, Parenthesis):
510
+
                            _collect(t.tokens)
511
+
                elif isinstance(t, Parenthesis):
512
+
                    _collect(t.tokens)
513
+
                idx += 1
514
+
        _collect(self.tokens)
515
+
        return seen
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
    """Extract table names from SQL.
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
        help='list tables referenced in the SQL')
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
