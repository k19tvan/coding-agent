# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-ec4b82a4646c59bd92ebbc1a`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-ec4b82a4646c59bd92ebbc1a
New task

Implement table extraction capabilities in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction_regressions::test_extract_tables_cte_and_subquery

Constraints
Deduplicate table names while preserving order of first appearance.
Handle schema-qualified, quoted, and comma-separated table names.
Exclude CTE aliases and subquery aliases from the results.
Recurse into subqueries and CTE bodies.
CLI output should be one table per line to stdout or outfile.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns a deduplicated list of tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout/outfile.
CTE names are not included in the extracted tables list, only the tables they reference.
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

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-ec4b82a4646c59bd92ebbc1a/agent-ws-m7vo06i9/repo-17-feature-003/.agent_memory/tasks/task-ec4b82a4646c59bd92ebbc1a and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,60 @@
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
                if name and name not in tables and name not in cte_aliases:
455
+
                    tables.append(name)
456
+
            def walk(tokens):
457
+
                pending = False
458
+
                i = 0
459
+
                while i < len(tokens):
460
+
                    t = tokens[i]
461
+
                    if t.is_whitespace:
462
+
                        i += 1
463
+
                        continue
464
+
                    if not t.is_keyword and not t.ttype and not t.is_group:
465
+
                        i += 1
466
+
                        continue
467
+
                    val = t.value.upper()
468
+
                    if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
469
+
                        pending = True
470
+
                    elif pending:
471
+
                        pending = False
472
+
                        if isinstance(t, IdentifierList):
473
+
                            for ident in t.get_identifiers():
474
+
                                if isinstance(ident, Parenthesis):
475
+
                                    walk(ident.tokens)
476
+
                                else:
477
+
                                    name = f"{ident.get_parent_name()}.{ident.get_real_name()}" if ident.get_parent_name() else ident.get_real_name()
478
+
                                    add_table(name.replace('"', '').replace("'", ""))
479
+
                        elif isinstance(t, Identifier):
480
+
                            if isinstance(t.token_first(), Parenthesis):
481
+
                                walk(t.token_first().tokens)
482
+
                            else:
483
+
                                name = f"{t.get_parent_name()}.{t.get_real_name()}" if t.get_parent_name() else t.get_real_name()
484
+
                                add_table(name.replace('"', '').replace("'", ""))
485
+
                        elif isinstance(t, Parenthesis):
486
+
                            walk(t.tokens)
487
+
                        elif t.ttype and t.ttype.name == 'Keyword' and t.value.upper() == 'SELECT':
488
+
                            walk(t.tokens)
489
+
                        else:
490
+
                            add_table(t.value.replace('"', '').replace("'", ""))
491
+
                    elif t.is_group and t.ttype and t.ttype.name == 'Keyword' and t.value.upper() == 'WITH':
492
+
                        idx = 0
493
+
                        while idx < len(t.tokens):
494
+
                            sub = t.tokens[idx]
495
+
                            if isinstance(sub, Identifier):
496
+
                                name = sub.get_real_name()
497
+
                                if name:
498
+
                                    cte_aliases.add(name.upper())
499
+
                            idx += 1
500
+
                    i += 1
501
+
            walk(self.tokens)
502
+
            return tables
503
+
 
450
504
 
451
505
class Identifier(NameAliasMixin, TokenList):
452
506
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
 
@@ -192,6 +199,20 @@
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
        output = '\n'.join(tables) + ('\n' if tables else '')
205
+
        if args.inplace:
206
+
            with open(filename, 'w', encoding=args.encoding) as f:
207
+
                f.write(output)
208
+
        elif args.outfile:
209
+
            with open(args.outfile, 'w', encoding=args.encoding) as f:
210
+
                f.write(output)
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
 
195
216
    # Format the SQL before opening the destination. Opening it truncates
196
217
    # the file, so a formatting error would otherwise leave it empty.
197
218
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
