# UC-04 · feature-003

## Repo và trạng thái ban đầu

Repo `sqlparse @ 09dbe1eec31ed1b3cd05366748865f11ba427d32` trong workspace tạm của bộ chấm. Runner khởi tạo workflow tính năng từ checkout đã ghim.

Nguồn đầu vào [issue.md](../../../backend/evals/issues/feature-003/issue.md).

## Đầu vào thực tế

Trường `title` nguyên văn.

```
Add `Statement.get_tables()`, `sqlparse.extract_tables()`, and `--list-tables` CLI option
```

Toàn bộ trường `description` thực tế nhận bởi agent. Có thể sao chép khối dưới đây để tái hiện khi web khả dụng.

```markdown
# Add `Statement.get_tables()`, `sqlparse.extract_tables()`, and `--list-tables` CLI option

## Overview

Users frequently use `sqlparse` to inspect which database tables a SQL query or multi-statement script reads or modifies. Currently, `Statement` only provides `get_type()` and requires callers to manually walk the token tree to find table identifiers in `FROM`, `JOIN`, `INSERT INTO`, and `UPDATE` clauses.

## Requirements

1. **`Statement.get_tables(self) -> list[str]` (`sqlparse/sql.py`)**:
   - Return a deduplicated `list[str]` of table names referenced in the statement, preserving order of first appearance.
   - Recognize tables following `FROM`, any `JOIN` keyword (`JOIN`, `LEFT JOIN`, `INNER JOIN`, `CROSS JOIN`, etc.), `INTO` (e.g. `INSERT INTO`), and `UPDATE` (DML).
   - Support comma-separated table lists (`FROM users u, orders o`), schema-qualified tables (`public.users AS u` -> `"public.users"`), and quoted identifiers (`"sales"."invoices" inv` -> `"sales.invoices"`).
   - Recurse into subqueries (`FROM (SELECT * FROM raw_events) sub` -> `["raw_events"]`) without returning the subquery alias `"sub"`.
   - For Common Table Expressions (`WITH cte_name AS (SELECT * FROM base_table) SELECT * FROM cte_name JOIN other_table ...`), include tables referenced inside the CTE body (`"base_table"`) and main query (`"other_table"`), while excluding the CTE alias name itself (`"cte_name"`).

2. **`sqlparse.extract_tables(sql: str, encoding: str | None = None) -> list[str]` (`sqlparse/__init__.py`)**:
   - Parse `sql` (which may contain multiple statements) and return a deduplicated `list[str]` of table names across all statements in order of first appearance.
   - Export `"extract_tables"` in `sqlparse.__all__`.

3. **CLI `--list-tables` (`sqlparse/cli.py`)**:
   - Add `--list-tables` (`dest='list_tables'`, `action='store_true'`, `default=False`) to `create_parser()`.
   - When `--list-tables` is passed, `_process_file` extracts tables from the input SQL using `sqlparse.extract_tables` and writes them separated by `\n` (with a trailing newline when non-empty) to stdout or `outfile`.

## Acceptance Criteria

1. `sqlparse.parse("SELECT u.id FROM public.users u LEFT JOIN orders o ON u.id = o.user_id")[0].get_tables()` returns `["public.users", "orders"]`.
2. `sqlparse.extract_tables('WITH active_users AS (SELECT * FROM "auth"."users") SELECT * FROM active_users JOIN (SELECT * FROM audit_logs) l ON active_users.id = l.user_id;')` returns `["auth.users", "audit_logs"]`.
3. `sqlparse.extract_tables("INSERT INTO events VALUES (1); UPDATE accounts SET active = 1; SELECT * FROM events;")` returns `["events", "accounts"]`.
4. `sqlparse.cli.main(["--list-tables", <file>])` prints the extracted table names one per line and exits with code `0`.
```

## Cách chạy

```bash
RAG_EMBEDDER=hash uv run --frozen --env-file .env python -m evals.run --suite uc04 --live --out ../review/evidence --note hidden-feature-bank-live
```

Bộ chấm chạy ca `feature-003` trong workspace riêng. Test ẩn chỉ chạy sau khi agent trả kết quả.

Không ghi nhận thao tác trên web trong lượt này.

## Kỳ vọng

Qua test ẩn và không làm trượt test baseline.
