# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-ead8b62c6f34967954c937b9`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-ead8b62c6f34967954c937b9
New task

Implement table extraction capabilities in `sqlparse` via `Statement.get_tables()`, a top-level `extract_tables()` function, and a new `--list-tables` CLI option.
Failed

Step S4: Regressions against the baseline: tests.test_table_extraction::test_extract_tables_complex_cte, tests.test_table_extraction::test_extract_tables_multi_statement

Constraints
Table names must be deduplicated and preserve order of first appearance.
Must handle schema-qualified names, quoted identifiers, subqueries, and CTEs.
CTE names themselves must be excluded from the results.
CLI output must be one table per line.
Existing tests must pass.
Acceptance criteria
`Statement.get_tables()` returns correct table names for complex queries including JOINs, subqueries, and CTEs.
`sqlparse.extract_tables()` returns a deduplicated list of tables across multiple statements.
`--list-tables` CLI option correctly prints extracted tables to stdout/outfile.
Plan steps
3 of 4 done
Implement `Statement.get_tables` in `sqlparse/sql.py`
Done

sqlparse/sql.py

Implement `Statement.get_tables` in `sqlparse/sql.py` | tests: 538 passed

Implement `sqlparse.extract_tables` in `sqlparse/__init__.py`
Done

sqlparse/__init__.py

Implement `sqlparse.extract_tables` in `sqlparse/__init__.py` | tests: 538 passed

Add `--list-tables` option to `sqlparse/cli.py`
Done

sqlparse/cli.py

Add `--list-tables` option to `sqlparse/cli.py` | tests: 538 passed

Add regression tests for table extraction and CLI
Failed

tests/test_table_extraction.py

Regressions against the baseline: tests.test_table_extraction::test_extract_tables_complex_cte, tests.test_table_extraction::test_extract_tables_multi_statement

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-ead8b62c6f34967954c937b9/agent-ws-_vodgom4/repo-17-feature-003/.agent_memory/tasks/task-ead8b62c6f34967954c937b9 and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,48 @@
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
            cte_names = set()
453
+
            def _get_name(ident):
454
+
                p, r = ident.get_parent_name(), ident.get_real_name()
455
+
                if not r: return None
456
+
                return f"{p}.{r}" if p else r
457
+
            def _walk(tokens, is_cte_body=False):
458
+
                pending = False
459
+
                for t in tokens:
460
+
                    if t.is_whitespace:
461
+
                        continue
462
+
                    if pending:
463
+
                        if isinstance(t, IdentifierList):
464
+
                            for i in t.get_identifiers():
465
+
                                name = _get_name(i)
466
+
                                if name and name not in cte_names and name not in tables: tables.append(name)
467
+
                        elif isinstance(t, Identifier):
468
+
                            name = _get_name(t)
469
+
                            if name and name not in cte_names and name not in tables: tables.append(name)
470
+
                        elif isinstance(t, Parenthesis):
471
+
                            _walk(t.tokens, is_cte_body)
472
+
                        pending = False
473
+
                        continue
474
+
                    val = t.value.upper()
475
+
                    if val in ('FROM', 'JOIN', 'INTO', 'UPDATE') or val.endswith('JOIN'):
476
+
                        pending = True
477
+
                    elif val == 'WITH':
478
+
                        idx = 0
479
+
                        for i, tok in enumerate(tokens):
480
+
                            if tok.value.upper() == 'AS' and i > 0:
481
+
                                prev = tokens[i-1]
482
+
                                if isinstance(prev, Identifier):
483
+
                                    cte_names.add(prev.get_name())
484
+
                                else:
485
+
                                    cte_names.add(prev.value)
486
+
                                break
487
+
                    elif isinstance(t, Parenthesis):
488
+
                        _walk(t.tokens, is_cte_body)
489
+
            _walk(self.tokens)
490
+
            return tables
491
+
 
450
492
 
451
493
class Identifier(NameAliasMixin, TokenList):
452
494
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
    :returns: A list of table names.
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
    group = parser.add_argument_group('Inspection Options')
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
        help='list tables referenced in the SQL')
163
171
    return parser
164
172
 
165
173
 
@@ -192,6 +200,29 @@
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
        else:
208
+
            output = ''
209
+
 
210
+
        if args.inplace:
211
+
            outfile = filename
212
+
        elif args.outfile:
213
+
            outfile = args.outfile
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
 
219
+
        try:
220
+
            with open(outfile, 'w', encoding=args.encoding) as stream:
221
+
                stream.write(output)
222
+
        except OSError as e:
223
+
            return _error(f'Failed to open {outfile}: {e}')
224
+
        return 0
225
+
 
195
226
    # Format the SQL before opening the destination. Opening it truncates
196
227
    # the file, so a formatting error would otherwise leave it empty.
197
228
    formatter_opts = vars(args)
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
