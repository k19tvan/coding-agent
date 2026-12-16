# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-5ddfd16fcbb4907700916ae9`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-5ddfd16fcbb4907700916ae9
New task

Implement table extraction functionality in `Statement`, a top-level `extract_tables` function, and a `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Constraints
Deduplicate table names while preserving order of first appearance.
Exclude CTE aliases and subquery aliases from the results.
Support schema-qualified and quoted identifiers (unquote them in the output).
Handle multiple statements and complex joins/subqueries/CTEs.
New tests must be in `tests/` and not modify existing test files.
Acceptance criteria
Statement.get_tables() returns correct table names for joins, schema-qualified names, and quoted identifiers.
Statement.get_tables() correctly handles subqueries and CTEs by excluding aliases.
sqlparse.extract_tables() returns deduplicated tables across multiple statements.
sqlparse.extract_tables() is exported in __all__.
The CLI --list-tables option prints extracted tables one per line to stdout/outfile.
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

Regressions against the baseline: tests.test_table_extraction::test_cli_list_tables, tests.test_table_extraction::test_extract_tables_cte_and_subquery, tests.test_table_extraction::test_statement_get_tables

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5ddfd16fcbb4907700916ae9/agent-ws-dnkolnss/repo-17-feature-003/.agent_memory/tasks/task-5ddfd16fcbb4907700916ae9 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,56 @@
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
                    if name and name not in tables and name not in cte_aliases:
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
                    i = 0
460
+
                    while i < len(group.tokens):
461
+
                        tok = group.tokens[i]
462
+
                        if tok.is_whitespace:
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
                            val = tok.value.upper()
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
                                idx = i
471
+
                                while idx < len(group.tokens) and group.tokens[idx].value.upper() != 'AS':
472
+
                                    idx += 1
473
+
                                if idx < len(group.tokens):
474
+
                                    cte_name = group.tokens[idx-1].value.replace('"', '')
475
+
                                    cte_aliases.add(cte_name)
476
+
                            i += 1
477
+
                            continue
478
+
                        if isinstance(tok, Parenthesis):
479
+
                            walk(tok)
480
+
                            pending = False
481
+
                        elif isinstance(tok, IdentifierList):
482
+
                            for ident in tok.get_identifiers():
483
+
                                if isinstance(ident, Identifier):
484
+
                                    add_table(ident.get_name())
485
+
                                else:
486
+
                                    add_table(ident.value.replace('"', ''))
487
+
                            pending = False
488
+
                        elif isinstance(tok, Identifier):
489
+
                            add_table(tok.get_name())
490
+
                            pending = False
491
+
                        elif tok.ttype in T.Keyword or tok.ttype in T.Name:
492
+
                            add_table(tok.value.replace('"', ''))
493
+
                            pending = False
494
+
                        else:
495
+
                            pending = False
496
+
                        i += 1
497
+
                walk(self)
498
+
                return tables
499
+
 
450
500
 
451
501
class Identifier(NameAliasMixin, TokenList):
452
502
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
    for stmt in parse(sql, encoding):
89
+
        for table in stmt.get_tables():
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
