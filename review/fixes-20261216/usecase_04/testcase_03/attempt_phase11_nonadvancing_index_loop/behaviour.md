# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-5be63f2bf05f875376a4664f`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-5be63f2bf05f875376a4664f
New task

Implement table extraction functionality in `Statement`, `sqlparse.extract_tables`, and add a `--list-tables` CLI option.
Failed

Step S4: Test run did not complete (timeout): Tests exceeded the 120.0s timeout and were killed.

Constraints
Deduplicate table names while preserving order of first appearance.
Handle schema-qualified, quoted, and comma-separated table names.
Exclude CTE aliases and subquery aliases from the results.
Recurse into subqueries and CTE bodies.
CLI output should be one table per line with a trailing newline.
Acceptance criteria
Statement.get_tables() returns correct table names for complex queries including JOINs, subqueries, and CTEs.
sqlparse.extract_tables() returns deduplicated table names across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout/outfile.
CTE names are not included in the results, but tables inside CTEs are.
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

Test run did not complete (timeout): Tests exceeded the 120.0s timeout and were killed.

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-5be63f2bf05f875376a4664f/agent-ws-bnh3p89i/repo-17-feature-003/.agent_memory/tasks/task-5be63f2bf05f875376a4664f and fix manually; unfinished steps: S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,61 @@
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
            if hasattr(ident, 'get_real_name'):
455
+
                p, r = ident.get_parent_name(), ident.get_real_name()
456
+
                return f"{p}.{r}" if p else r
457
+
            return ident.value
458
+
        def _walk(tokens):
459
+
            pending = False
460
+
            i = 0
461
+
            while i < len(tokens):
462
+
                t = tokens[i]
463
+
                if t.is_whitespace:
464
+
                    i += 1
465
+
                    continue
466
+
                val_up = t.value.upper()
467
+
                if val_up in ('FROM', 'JOIN', 'INTO', 'UPDATE') or (t.ttype and t.ttype.name == 'Keyword' and val_up.endswith('JOIN')):
468
+
                    pending = True
469
+
                elif pending:
470
+
                    if t.is_group:
471
+
                        if isinstance(t, Parenthesis):
472
+
                            for sub in t.tokens:
473
+
                                if not sub.is_whitespace:
474
+
                                    if hasattr(sub, 'get_real_name'):
475
+
                                        cte_aliases.add(sub.get_real_name())
476
+
                                    elif sub.ttype and sub.ttype.name == 'Keyword' and sub.value.upper() == 'AS':
477
+
                                        pass
478
+
                                    _walk(sub.tokens)
479
+
                                    break
480
+
                        else: _walk(t.tokens)
481
+
                        pending = False
482
+
                    elif isinstance(t, IdentifierList):
483
+
                        for ident in t.get_identifiers():
484
+
                            name = _get_name(ident)
485
+
                            if name not in cte_aliases and name not in tables: tables.append(name)
486
+
                        pending = False
487
+
                    elif isinstance(t, Identifier):
488
+
                        name = _get_name(t)
489
+
                        if name not in cte_aliases and name not in tables: tables.append(name)
490
+
                        pending = False
491
+
                    elif t.ttype and t.ttype.name == 'Keyword':
492
+
                        pending = False
493
+
                    i += 1
494
+
                else:
495
+
                    if t.is_group and t.ttype and t.ttype.name == 'Keyword' and val_up == 'WITH':
496
+
                        for sub in t.tokens:
497
+
                            if isinstance(sub, IdentifierList) or isinstance(sub, Identifier):
498
+
                                cte_aliases.add(sub.get_real_name())
499
+
                            elif isinstance(sub, Parenthesis):
500
+
                                _walk(sub.tokens)
501
+
                    i += 1
502
+
        _walk(self.tokens)
503
+
        return tables
504
+
 
450
505
 
451
506
class Identifier(NameAliasMixin, TokenList):
452
507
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
    :returns: A list of deduplicated table names.
84
+
    """
85
+
    tables = []
86
+
    seen = set()
87
+
    for statement in parse(sql, encoding):
88
+
        for table in statement.get_tables():
89
+
            if table not in seen:
90
+
                tables.append(table)
91
+
                seen.add(table)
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
