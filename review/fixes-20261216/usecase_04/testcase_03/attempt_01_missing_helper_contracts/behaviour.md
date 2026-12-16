# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-494c7b5a8bc9f03dcf90ea4c`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-494c7b5a8bc9f03dcf90ea4c
New task

Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables()` function, and a new `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the result).
Handle multiple statements and complex clauses (FROM, JOIN, INTO, UPDATE).
New tests must be in `tests/` and not modify existing test files.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs and schema qualification.
sqlparse.extract_tables() returns deduplicated table names across multiple statements, excluding CTE aliases.
The --list-tables CLI option correctly outputs table names to stdout/outfile.
The implementation handles subqueries and CTEs correctly by recursing into them but ignoring the aliases.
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

Regressions against the baseline: tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-494c7b5a8bc9f03dcf90ea4c/agent-ws-md0wmvcn/repo-17-feature-003/.agent_memory/tasks/task-494c7b5a8bc9f03dcf90ea4c and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,68 @@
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
                from sqlparse.sql import IdentifierList, Identifier, Parenthesis
452
+
                from sqlparse.tokens import Keyword, DML
453
+
                tables = []
454
+
                cte_aliases = set()
455
+
 
456
+
                def add_table(name):
457
+
                    if not name:
458
+
                        return
459
+
                    name = name.replace('"', '').replace('`', '')
460
+
                    if name not in tables and name not in cte_aliases:
461
+
                        tables.append(name)
462
+
 
463
+
                def walk(tokens):
464
+
                    i = 0
465
+
                    while i < len(tokens):
466
+
                        t = tokens[i]
467
+
                        if t.is_whitespace:
468
+
                            i += 1
469
+
                            continue
470
+
 
471
+
                        if t.ttype in (Keyword, DML):
472
+
                            val = t.value.upper()
473
+
                            if val == 'WITH':
474
+
                                idx = i + 1
475
+
                                while idx < len(tokens):
476
+
                                    if isinstance(tokens[idx], Identifier):
477
+
                                        real_name = tokens[idx].get_real_name()
478
+
                                        if real_name:
479
+
                                            cte_aliases.add(real_name.upper())
480
+
                                    elif tokens[idx].ttype in (Keyword, DML):
481
+
                                        break
482
+
                                    idx += 1
483
+
                            elif val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
484
+
                                i += 1
485
+
                                while i < len(tokens) and tokens[i].is_whitespace:
486
+
                                    i += 1
487
+
                                if i >= len(tokens):
488
+
                                    break
489
+
                                next_t = tokens[i]
490
+
                                if isinstance(next_t, Parenthesis):
491
+
                                    walk(next_t.tokens)
492
+
                                elif isinstance(next_t, IdentifierList):
493
+
                                    for ident in next_t.get_identifiers():
494
+
                                        if isinstance(ident, Identifier):
495
+
                                            add_table(ident.get_parent_name() + '.' + ident.get_name() if ident.get_parent_name() else ident.get_name())
496
+
                                        else:
497
+
                                            add_table(ident.value)
498
+
                                elif isinstance(next_t, Identifier):
499
+
                                    parent = next_t.get_parent_name()
500
+
                                    name = next_t.get_name()
501
+
                                    if parent:
502
+
                                        add_table(f"{parent}.{name}")
503
+
                                    else:
504
+
                                        add_table(name)
505
+
                                elif next_t.ttype is not None:
506
+
                                    add_table(next_t.value)
507
+
                        i += 1
508
+
 
509
+
                walk(self.tokens)
510
+
                return tables
511
+
 
450
512
 
451
513
class Identifier(NameAliasMixin, TokenList):
452
514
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
    """Extract table names from sql.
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
    group = parser.add_argument_group('Extraction Options')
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
 
@@ -192,6 +200,28 @@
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
        output = '\n'.join(tables)
206
+
        if output:
207
+
            output += '\n'
208
+
 
209
+
        if args.inplace:
210
+
            outfile = filename
211
+
        elif args.outfile:
212
+
            outfile = args.outfile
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
 
218
+
        try:
219
+
            with open(outfile, 'w', encoding=args.encoding) as stream:
220
+
                stream.write(output)
221
+
        except OSError as e:
222
+
            return _error(f'Failed to open {outfile}: {e}')
223
+
        return 0
224
+
 
195
225
    # Format the SQL before opening the destination. Opening it truncates
196
226
    # the file, so a formatting error would otherwise leave it empty.
197
227
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
