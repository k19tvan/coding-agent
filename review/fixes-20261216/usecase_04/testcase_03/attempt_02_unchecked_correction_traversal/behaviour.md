# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-1b1a8db609ab3dc2557bbc81`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-1b1a8db609ab3dc2557bbc81
New task

Implement table extraction functionality in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_comma_separated, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_extract_tables_multiple_statements, tests.test_table_extraction_regressions::test_extract_tables_quoted_identifiers, tests.test_table_extraction_regressions::test_statement_get_tables

Constraints
Return deduplicated list of table names preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the result).
Handle multiple statements and complex clauses (FROM, JOIN, INTO, UPDATE).
New tests must be in new files under `tests/`.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs and schema qualification.
sqlparse.extract_tables() returns deduplicated table names across multiple statements and handles CTEs correctly.
The `--list-tables` CLI option correctly outputs table names to stdout/outfile.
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

Regressions against the baseline: tests.test_table_extraction_regressions::test_cli_list_tables, tests.test_table_extraction_regressions::test_extract_tables_comma_separated, tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery, tests.test_table_extraction_regressions::test_extract_tables_multiple_statements, tests.test_table_extraction_regressions::test_extract_tables_quoted_identifiers, tests.test_table_extraction_regressions::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-1b1a8db609ab3dc2557bbc81/agent-ws-wq656bp1/repo-17-feature-003/.agent_memory/tasks/task-1b1a8db609ab3dc2557bbc81 and fix manually; unfinished steps: S4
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
            def _get_name(token):
454
+
                if isinstance(token, IdentifierList):
455
+
                    return [token.get_name() for token in token.get_identifiers()]
456
+
                if isinstance(token, Identifier):
457
+
                    name = token.get_real_name()
458
+
                    parent = token.get_parent_name()
459
+
                    return [f"{parent}.{name}" if parent else name]
460
+
                return [token.value]
461
+
            def _walk(token_list):
462
+
                pending = False
463
+
                i = 0
464
+
                while i < len(token_list):
465
+
                    t = token_list[i]
466
+
                    if t.is_whitespace or t.is_newline:
467
+
                        i += 1
468
+
                        continue
469
+
                    if t.ttype is None:
470
+
                        i += 1
471
+
                        continue
472
+
                    val = t.value.upper()
473
+
                    if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
474
+
                        pending = True
475
+
                    elif pending:
476
+
                        if t.is_group:
477
+
                            if isinstance(t, Parenthesis):
478
+
                                _walk(t.tokens)
479
+
                            elif t.get_type() and t.get_type().startswith('WITH'):
480
+
                                pass
481
+
                            else:
482
+
                                for name in _get_name(t):
483
+
                                    if name not in cte_aliases and name not in tables:
484
+
                                        tables.append(name)
485
+
                        elif isinstance(t, IdentifierList):
486
+
                            for name in t.get_identifiers():
487
+
                                name_str = name.get_real_name()
488
+
                                if name_str and name_str not in cte_aliases and name_str not in tables:
489
+
                                    p = name.get_parent_name()
490
+
                                    tables.append(f"{p}.{name_str}" if p else name_str)
491
+
                        elif isinstance(t, Identifier):
492
+
                            name_str = t.get_real_name()
493
+
                            if name_str and name_str not in cte_aliases and name_str not in tables:
494
+
                                p = t.get_parent_name()
495
+
                                tables.append(f"{p}.{name_str}" if p else name_str)
496
+
                        elif t.ttype is not None:
497
+
                            name_str = t.value
498
+
                            if name_str not in cte_aliases and name_str not in tables:
499
+
                                tables.append(name_str)
500
+
                        pending = False
501
+
                    elif t.is_group and t.get_type() and t.get_type().startswith('WITH'):
502
+
                        for sub in t.tokens:
503
+
                            if sub.ttype is not None and sub.value.upper() == 'AS':
504
+
                                next_t = sub.token_next()
505
+
                                while next_t and next_t.is_whitespace: next_t = next_t.token_next()
506
+
                                if next_t and isinstance(next_t, Identifier):
507
+
                                    cte_aliases.add(next_t.get_real_name())
508
+
                                if next_t and isinstance(next_t, Parenthesis):
509
+
                                    _walk(next_t.tokens)
510
+
                                break
511
+
                    elif t.is_group:
512
+
                        _walk(t.tokens)
513
+
                    i += 1
514
+
            _walk(self.tokens)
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
@@ -73,3 +73,21 @@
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
    statements = parse(sql, encoding)
86
+
    tables = []
87
+
    seen = set()
88
+
    for stmt in statements:
89
+
        for table in stmt.get_tables():
90
+
            if table not in seen:
91
+
                tables.append(table)
92
+
                seen.add(table)
93
+
    return tables
sqlparse/cli.py
@@ -159,6 +159,13 @@
159
159
        dest='encoding',
160
160
        default='utf-8',
161
161
        help='Specify the input encoding (default utf-8)')
162
+
 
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
        help='list tables in the SQL')
162
169
 
163
170
    return parser
164
171
 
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
