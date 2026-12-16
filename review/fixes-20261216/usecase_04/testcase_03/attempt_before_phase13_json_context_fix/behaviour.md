# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-df70fe7b9c0881ef8aa4b218`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-df70fe7b9c0881ef8aa4b218
New task

Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables()` function, and a new `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_multi_statement, tests.test_table_extraction::test_extract_tables_with_cte, tests.test_table_extraction::test_statement_get_tables

Constraints
`get_tables()` must return a deduplicated list of table names preserving order of first appearance.
Must handle schema-qualified, quoted, and comma-separated tables.
Must recurse into subqueries and CTEs while excluding CTE aliases.
CLI output must be one table per line.
Acceptance criteria
`sqlparse.parse("SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id")[0].get_tables()` returns `["public.users", "orders"]`.
`sqlparse.extract_tables('WITH active_users AS (SELECT * FROM "auth"."users") SELECT * FROM active_users JOIN (SELECT * FROM audit_logs) l ON active_users.id = l.user_id;')` returns `["auth.users", "audit_logs"]`.
`sqlparse.extract_tables("INSERT INTO events VALUES (1); UPDATE accounts SET active = 1; SELECT * FROM events;")` returns `["events", "accounts"]`.
The `--list-tables` CLI option prints extracted table names one per line.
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

Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_multi_statement, tests.test_table_extraction::test_extract_tables_with_cte, tests.test_table_extraction::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-df70fe7b9c0881ef8aa4b218/agent-ws-fyr_4_df/repo-17-feature-003/.agent_memory/tasks/task-df70fe7b9c0881ef8aa4b218 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,64 @@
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
                if isinstance(ident, IdentifierList):
455
+
                    return [f'{ident.get_parent_name()}.{i.get_real_name()}' if ident.get_parent_name() else i.get_real_name() for i in ident.get_identifiers()]
456
+
                p, r = ident.get_parent_name(), ident.get_real_name()
457
+
                return [f'{p}.{r}' if p else r]
458
+
            def _walk(tokens):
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
                    if t.is_group:
463
+
                        if t.ttype is T.Keyword and t.value.upper() == 'WITH':
464
+
                            idx += 1
465
+
                            while idx < len(tokens) and tokens[idx].ttype is not T.Keyword:
466
+
                                idx += 1
467
+
                            if idx < len(tokens):
468
+
                                cte_name = tokens[idx].get_real_name()
469
+
                                if cte_name:
470
+
                                    cte_aliases.add(cte_name)
471
+
                                idx += 1
472
+
                                while idx < len(tokens) and tokens[idx].ttype is not T.Keyword:
473
+
                                    idx += 1
474
+
                                continue
475
+
                        _walk(t.tokens)
476
+
                    elif t.ttype is T.Keyword and t.value.upper() in ('FROM', 'JOIN', 'INTO', 'UPDATE'):
477
+
                        idx += 1
478
+
                        while idx < len(tokens):
479
+
                            next_t = tokens[idx]
480
+
                            if next_t.is_group:
481
+
                                if isinstance(next_t, Parenthesis):
482
+
                                    sub_tokens = next_t.tokens
483
+
                                    if sub_tokens and sub_tokens[0].ttype is T.Keyword and sub_tokens[0].value.upper() == 'SELECT':
484
+
                                        _walk(sub_tokens)
485
+
                                    else:
486
+
                                        _walk(next_t.tokens)
487
+
                                else:
488
+
                                    _walk(next_t.tokens)
489
+
                            elif isinstance(next_t, IdentifierList):
490
+
                                for ident in next_t.get_identifiers():
491
+
                                    name = ident.get_real_name()
492
+
                                    if name and name not in cte_aliases:
493
+
                                        if name not in tables: tables.append(name)
494
+
                            elif isinstance(next_t, Identifier):
495
+
                                name = next_t.get_real_name()
496
+
                                if name and name not in cte_aliases:
497
+
                                    if name not in tables: tables.append(name)
498
+
                            elif next_t.ttype is T.Punctuation and next_t.value == ',':
499
+
                                pass
500
+
                            else:
501
+
                                break
502
+
                            idx += 1
503
+
                        continue
504
+
                    idx += 1
505
+
            _walk(self.tokens)
506
+
            return tables
507
+
 
450
508
 
451
509
class Identifier(NameAliasMixin, TokenList):
452
510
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
    :returns: A list of table names.
84
+
    """
85
+
    tables = []
86
+
    for stmt in parse(sql, encoding):
87
+
        for table in stmt.get_tables():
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
