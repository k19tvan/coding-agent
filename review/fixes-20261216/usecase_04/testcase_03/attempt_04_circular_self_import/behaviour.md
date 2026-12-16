# Kết quả mới · feature-003

**Chưa chấm test ẩn**. Feature UI report saved; hidden grading pending.

Run ID HTTP: `task-1de5b9350817365bcdc93b56`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
Back to chat
Feature tasks

task-1de5b9350817365bcdc93b56
New task

Implement table extraction functionality in `Statement`, provide a top-level `extract_tables` function, and add a `--list-tables` CLI option.
Failed

Step S2: Regressions against the baseline: tests.test_cli, tests.test_cli::test_cli_error_handling_continues, tests.test_cli::test_cli_inplace_keeps_file_on_format_error, tests.test_cli::test_cli_inplace_with_stdin_fails, tests.test_cli::test_cli_main_empty, tests.test_cli::test_cli_multiple_files_with_inplace, tests.test_cli::test_cli_multiple_files_without_inplace_fails, tests.test_cli::test_cli_outfile_keeps_file_on_format_error, tests.test_cli::test_cli_outfile_with_multiple_files_fails, tests.test_cli::test_cli_single_file_inplace

Constraints
Preserve order of first appearance in table lists.
Deduplicate table names.
Handle schema-qualified and quoted identifiers (e.g., "sales"."invoices" -> sales.invoices).
Exclude CTE aliases and subquery aliases from the results.
Include tables from within CTE bodies and subqueries.
Support FROM, JOIN, INTO, and UPDATE clauses.
CLI output should be one table per line with a trailing newline.
Acceptance criteria
Statement.get_tables() returns correct tables for complex queries including JOINs, schema-qualified names, and subqueries.
sqlparse.extract_tables() returns deduplicated tables across multiple statements.
The --list-tables CLI option correctly prints extracted tables to stdout.
CTE aliases are not included in the extracted table list, but tables inside the CTE are.
Plan steps
1 of 4 done
Implement Statement.get_tables in sqlparse/sql.py
Done

sqlparse/sql.py

Implement Statement.get_tables in sqlparse/sql.py | tests: 538 passed

Implement sqlparse.extract_tables in sqlparse/__init__.py
Failed

sqlparse/__init__.py

Regressions against the baseline: tests.test_cli, tests.test_cli::test_cli_error_handling_continues, tests.test_cli::test_cli_inplace_keeps_file_on_format_error, tests.test_cli::test_cli_inplace_with_stdin_fails, tests.test_cli::test_cli_main_empty, tests.test_cli::test_cli_multiple_files_with_inplace, tests.test_cli::test_cli_multiple_files_without_inplace_fails, tests.test_cli::test_cli_outfile_keeps_file_on_format_error, tests.test_cli::test_cli_outfile_with_multiple_files_fails, tests.test_cli::test_cli_single_file_inplace

Add --list-tables option to sqlparse/cli.py
Pending

sqlparse/cli.py

Add regression tests for table extraction
Pending

tests/test_table_extraction_regressions.py

Review /workspace/uit/nhom-20/backend/.agent_memory/workspaces/task-1de5b9350817365bcdc93b56/agent-ws-ire_kbjz/repo-17-feature-003/.agent_memory/tasks/task-1de5b9350817365bcdc93b56 and fix manually; unfinished steps: S2, S3, S4
Task changes
Trước / Sau
Unified Diff
sqlparse/sql.py
@@ -447,6 +447,53 @@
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
                if name not in tables and name not in cte_aliases:
456
+
                    tables.append(name)
457
+
            def walk(tokens):
458
+
                pending = False
459
+
                i = 0
460
+
                while i < len(tokens):
461
+
                    t = tokens[i]
462
+
                    if t.is_whitespace:
463
+
                        i += 1
464
+
                        continue
465
+
                    if pending:
466
+
                        if isinstance(t, IdentifierList):
467
+
                            for ident in t.get_identifiers():
468
+
                                if isinstance(ident, Identifier):
469
+
                                    name = f"{ident.get_parent_name()}.{ident.get_real_name()}" if ident.get_parent_name() else ident.get_real_name()
470
+
                                    add_table(name)
471
+
                                else:
472
+
                                    add_table(ident.get_name())
473
+
                        elif isinstance(t, Identifier):
474
+
                            name = f"{t.get_parent_name()}.{t.get_real_name()}" if t.get_parent_name() else t.get_real_name()
475
+
                            add_table(name)
476
+
                        elif isinstance(t, Parenthesis):
477
+
                            walk(t.tokens)
478
+
                        pending = False
479
+
                    elif t.ttype is T.Keyword:
480
+
                        val = t.value.upper()
481
+
                        if val == 'WITH':
482
+
                            idx = i + 1
483
+
                            while idx < len(tokens):
484
+
                                if isinstance(tokens[idx], Identifier):
485
+
                                    cte_aliases.add(tokens[idx].get_real_name().lower())
486
+
                                if tokens[idx].ttype is T.Keyword and tokens[idx].value.upper() == 'SELECT':
487
+
                                    break
488
+
                                idx += 1
489
+
                        if val in ('FROM', 'JOIN', 'UPDATE', 'INTO') or val.endswith('JOIN'):
490
+
                            pending = True
491
+
                    elif isinstance(t, Parenthesis):
492
+
                        walk(t.tokens)
493
+
                    i += 1
494
+
            walk(self.tokens)
495
+
            return tables
496
+
 
450
497
 
451
498
class Identifier(NameAliasMixin, TokenList):
452
499
    """Represents an identifier.
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](task-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_04/testcase_03/readme.md); không tính là lượt này.
