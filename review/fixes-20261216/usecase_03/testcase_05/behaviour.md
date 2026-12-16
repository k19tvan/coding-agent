# UC-03 / bug-005 — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `dd4b99be55214804a02bfd60ed93aeb3`, `b1425a3cf4df440287923ee4843dac21`. Run chuyên trách: `2bd6bf896487`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 9,742 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
15s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

The sqlparse.split() function incorrectly treats certain transaction-starting BEGIN statements (like BEGIN DEFERRED;, BEGIN IMMEDIATE;, etc.) as the start of a procedural BEGIN ... END block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an END keyword is encountered.

Lý do ưu tiên (priority_reason): The bug causes sqlparse.split() to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.

2. Tệp ảnh hưởng (affected_files)
sqlparse/engine/statement_splitter.py
sqlparse/engine/grouping.py
sqlparse/lexer.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
stmts = sqlparse.split(sql)
print(len(stmts), stmts)
4. Tiêu chí chấp nhận (acceptance_criteria)
sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.
Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/engine/statement_splitter.py:L1
sqlparse/engine/grouping.py:L1
sqlparse/lexer.py:L1
08:39 PM
````


### Phản hồi / dialog 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 2 file
107 steps (81 tools) · 8,324 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
2 errors
1m 55s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The _change_splitlevel method in sqlparse/engine/statement_splitter.py incorrectly treats any BEGIN keyword as the start of a procedural block by appending 'BEGIN' to self._block_stack and returning a split level of 1 (line 127). While there is logic to handle BEGIN TRANSACTION (lines 129-138), it does not account for other transaction-starting keywords like BEGIN WORK, BEGIN DEFERRED, BEGIN IMMEDIATE, or BEGIN EXCLUSIVE. Consequently, when these keywords follow BEGIN, the splitter remains in a high split level, causing it to ignore semicolons until an END is found.

Files changed: sqlparse/engine/statement_splitter.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/engine/statement_splitter.py
+++ b/sqlparse/engine/statement_splitter.py
@@ -130,7 +130,7 @@
         # it's a transaction statement, not a block.
         if self._seen_begin and \
                 (ttype is T.Keyword or ttype is T.Name) and \
-                unified in ('TRANSACTION',):
+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):
             self._seen_begin = False
             if self._block_stack and self._block_stack[-1] == 'BEGIN':
                 self._block_stack.pop()
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,23 @@
+import sqlparse
+
+def test_split_transaction_begin_deferred():
+    """
+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting
+    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.
+    """
+    sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
+    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']
+    stmts = sqlparse.split(sql)
+    
+    # We normalize whitespace for comparison if necessary, but split() usually preserves it.
+    # The issue report shows exact strings.
+    assert stmts == expected
+
+def test_split_transaction_begin_work():
+    """
+    Additional check for BEGIN WORK;
+    """
+    sql = "BEGIN WORK; SELECT 1;"
+    expected = ['BEGIN WORK;', 'SELECT 1;']
+    stmts = sqlparse.split(sql)
+    assert stmts == expected
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Trước / Sau
Unified Diff
sqlparse/engine/statement_splitter.py
@@ -130,7 +130,7 @@
130
130
        # it's a transaction statement, not a block.
131
131
        if self._seen_begin and \
132
132
                (ttype is T.Keyword or ttype is T.Name) and \
133
-
                unified in ('TRANSACTION',):
133
+
                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):
134
134
            self._seen_begin = False
135
135
            if self._block_stack and self._block_stack[-1] == 'BEGIN':
136
136
                self._block_stack.pop()
tests/test_repro.py (tệp mới)
@@ -0,0 +1,23 @@
1
+
import sqlparse
2
+
 
3
+
def test_split_transaction_begin_deferred():
4
+
    """
5
+
    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting
6
+
    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.
7
+
    """
8
+
    sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
9
+
    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']
10
+
    stmts = sqlparse.split(sql)
11
+
    
12
+
    # We normalize whitespace for comparison if necessary, but split() usually preserves it.
13
+
    # The issue report shows exact strings.
14
+
    assert stmts == expected
15
+
 
16
+
def test_split_transaction_begin_work():
17
+
    """
18
+
    Additional check for BEGIN WORK;
19
+
    """
20
+
    sql = "BEGIN WORK; SELECT 1;"
21
+
    expected = ['BEGIN WORK;', 'SELECT 1;']
22
+
    stmts = sqlparse.split(sql)
23
+
    assert stmts == expected
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/engine/statement_splitter.py:L1
tests/test_repro.py:L1
08:41 PM
````

## Response Markdown / dữ liệu của chính các message

````json
[
  {
    "id": "31baf78f5e3e",
    "role": "assistant",
    "content": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.",
    "created_at": "2026-12-16T20:39:47.433534+00:00",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005",
    "route": "issue_agent",
    "result": {
      "status": "completed",
      "ticket": {
        "type": "bug",
        "priority": "P1",
        "priority_reason": "The bug causes `sqlparse.split()` to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.",
        "affected_files": [
          "sqlparse/engine/statement_splitter.py",
          "sqlparse/engine/grouping.py",
          "sqlparse/lexer.py"
        ],
        "reproduction_steps": [
          "import sqlparse",
          "sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"",
          "stmts = sqlparse.split(sql)",
          "print(len(stmts), stmts)"
        ],
        "acceptance_criteria": [
          "sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.",
          "Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block."
        ],
        "missing_info": [],
        "route": "fix",
        "clarification_questions": [],
        "summary": "The `sqlparse.split()` function incorrectly treats certain transaction-starting `BEGIN` statements (like `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, etc.) as the start of a procedural `BEGIN ... END` block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an `END` keyword is encountered."
      },
      "message": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.",
      "warnings": [],
      "run_id": "eb9128551105",
      "trace": [
        {
          "step": "llm_call",
          "seq": 1,
          "ts": "2026-12-16T20:39:32.039447+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 801,
          "completion_tokens": 8,
          "cost_usd": 0,
          "duration_ms": 168
        },
        {
          "step": "route",
          "seq": 2,
          "ts": "2026-12-16T20:39:32.039807+00:00",
          "selected": "bugfix_agent"
        },
        {
          "step": "triage_only",
          "seq": 3,
          "ts": "2026-12-16T20:39:32.040547+00:00",
          "requested": "bugfix_agent",
          "selected": "issue_agent"
        },
        {
          "step": "subagent_request",
          "seq": 4,
          "ts": "2026-12-16T20:39:32.046146+00:00",
          "task": {
            "task_id": "eb9128551105:0",
            "agent": "issue_agent",
            "user_message": "# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\n\n## Description\n\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\nstmts = sqlparse.split(sql)\nprint(len(stmts), stmts)\n```\n\n## Expected Behavior\n\n`sqlparse.split(sql)` should split the script into 3 separate statements:\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\n\n## Actual Behavior\n\n`sqlparse.split(sql)` returns a single merged statement:\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\n\n## Acceptance Criteria\n\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.",
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005",
            "action": "Classify the issue using verified repository evidence; ask for missing details.",
            "expected_outcome": "IssueTicket with a validated route, affected files and clarification questions.",
            "history": [],
            "repository_memory": {}
          }
        },
        {
          "step": "request_received",
          "seq": 5,
          "ts": "2026-12-16T20:39:32.069872+00:00",
          "request_id": null,
          "title": "# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEF",
          "has_clarified_text": false,
          "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005"
        },
        {
          "step": "skill_start",
          "seq": 6,
          "ts": "2026-12-16T20:39:32.084394+00:00",
          "skill": "gather_context",
          "version": "sha256:9464ee8529ba",
          "run_id": "eb9128551105"
        },
        {
          "step": "tool_call",
          "seq": 7,
          "ts": "2026-12-16T20:39:32.085438+00:00",
          "tool": "list_files",
          "transport": "direct",
          "input": {
            "subdirectory": "",
            "extensions": [
              ".py",
              ".md",
              ".yaml",
              ".yml",
              ".toml"
            ],
            "max_results": 50
          }
        },
        {
          "step": "tool_result",
          "seq": 8,
          "ts": "2026-12-16T20:39:33.338908+00:00",
          "tool": "list_files",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_count": 50,
            "files": [
              ".pre-commit-hooks.yaml",
              ".readthedocs.yaml",
              "AGENTS.md",
              "CLAUDE.md",
              "CONTRIBUTING.md",
              "ISSUE.md",
              "README.md",
              "SECURITY.md",
              "pyproject.toml",
              "docs/source/conf.py",
              "examples/column_defs_lowlevel.py",
              "examples/extract_table_names.py",
              ".github/CODE_OF_CONDUCT.md",
              ".github/PULL_REQUEST_TEMPLATE.md",
              ".github/workflows/codeql-analysis.yml",
              ".github/workflows/python-app.yml",
              ".github/ISSUE_TEMPLATE/bug_report.md",
              ".github/ISSUE_TEMPLATE/config.yml",
              ".github/ISSUE_TEMPLATE/feature_request.md",
              "tests/__init__.py",
              "tests/conftest.py",
              "tests/test_cli.py",
              "tests/test_dos_prevention.py",
              "tests/test_format.py",
              "tests/test_grouping.py"
            ],
            "truncated": true
          },
          "duration_ms": 1251
        },
        {
          "step": "tool_call",
          "seq": 9,
          "ts": "2026-12-16T20:39:33.340868+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "BEGIN",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 10,
          "ts": "2026-12-16T20:39:34.667295+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "tests/test_cli.py:L63",
              "tests/test_cli.py:L64",
              "tests/test_grouping.py:L613",
              "tests/test_grouping.py:L614",
              "tests/test_grouping.py:L616",
              "tests/test_grouping.py:L626",
              "tests/test_grouping.py:L627",
              "tests/test_grouping.py:L630",
              "tests/test_grouping.py:L633",
              "tests/test_grouping.py:L635",
              "tests/test_regressions.py:L132",
              "tests/test_regressions.py:L140",
              "tests/test_regressions.py:L247",
              "tests/test_regressions.py:L258",
              "tests/test_regressions.py:L526"
            ],
            "truncated": true
          },
          "duration_ms": 1325
        },
        {
          "step": "tool_call",
          "seq": 11,
          "ts": "2026-12-16T20:39:34.667773+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "DEF",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 12,
          "ts": "2026-12-16T20:39:35.874043+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "docs/source/conf.py:L9",
              "docs/source/conf.py:L10",
              "docs/source/conf.py:L72",
              "docs/source/conf.py:L73",
              "docs/source/conf.py:L83",
              "docs/source/conf.py:L108",
              "docs/source/conf.py:L112",
              "docs/source/conf.py:L126",
              "examples/column_defs_lowlevel.py:L9",
              "examples/column_defs_lowlevel.py:L15",
              "examples/column_defs_lowlevel.py:L17",
              "examples/column_defs_lowlevel.py:L33",
              "examples/column_defs_lowlevel.py:L38",
              "examples/column_defs_lowlevel.py:L39",
              "examples/column_defs_lowlevel.py:L50"
            ],
            "truncated": true
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 13,
          "ts": "2026-12-16T20:39:35.874510+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "DEFERRED",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 14,
          "ts": "2026-12-16T20:39:37.078978+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "sqlparse/keywords.py:L330"
            ],
            "truncated": false
          },
          "duration_ms": 1203
        },
        {
          "step": "tool_call",
          "seq": 15,
          "ts": "2026-12-16T20:39:37.079396+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "IMMEDIATE",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 16,
          "ts": "2026-12-16T20:39:38.352109+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "sqlparse/keywords.py:L410"
            ],
            "truncated": false
          },
          "duration_ms": 1272
        },
        {
          "step": "tool_call",
          "seq": 17,
          "ts": "2026-12-16T20:39:38.352574+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "EXCLUSIVE",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 18,
          "ts": "2026-12-16T20:39:39.554141+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "sqlparse/keywords.py:L365"
            ],
            "truncated": false
          },
          "duration_ms": 1201
        },
        {
          "step": "tool_call",
          "seq": 19,
          "ts": "2026-12-16T20:39:39.554596+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "docs/source/conf.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 20,
          "ts": "2026-12-16T20:39:40.760202+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "docs/source/conf.py",
            "total_lines": 199,
            "truncated": true
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 21,
          "ts": "2026-12-16T20:39:40.760618+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/test_grouping.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 22,
          "ts": "2026-12-16T20:39:41.989490+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "tests/test_grouping.py",
            "total_lines": 687,
            "truncated": true
          },
          "duration_ms": 1228
        },
        {
          "step": "tool_call",
          "seq": 23,
          "ts": "2026-12-16T20:39:41.989868+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/keywords.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 24,
          "ts": "2026-12-16T20:39:43.240768+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/keywords.py",
            "total_lines": 1111,
            "truncated": true
          },
          "duration_ms": 1250
        },
        {
          "step": "skill_end",
          "seq": 25,
          "ts": "2026-12-16T20:39:43.241203+00:00",
          "skill": "gather_context",
          "version": "sha256:9464ee8529ba",
          "run_id": "eb9128551105",
          "status": "completed",
          "success": true,
          "tools": [
            "list_files",
            "search_code",
            "read_file"
          ],
          "source_count": 18,
          "files_found": 50,
          "keywords": [
            "BEGIN",
            "DEF",
            "DEFERRED",
            "IMMEDIATE",
            "EXCLUSIVE",
            "Description",
            "SQL",
            "SQLite",
            "PostgreSQL",
            "END"
          ],
          "duration_ms": 11166
        },
        {
          "step": "llm_request",
          "seq": 26,
          "ts": "2026-12-16T20:39:43.244684+00:00",
          "attempt": 1,
          "max_attempts": 3,
          "provider": "openai_compatible",
          "model": "gemma-4-26b",
          "message_count": 2
        },
        {
          "step": "llm_call",
          "seq": 27,
          "ts": "2026-12-16T20:39:47.382331+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 8574,
          "completion_tokens": 359,
          "cost_usd": 0,
          "duration_ms": 4136
        },
        {
          "step": "llm_response",
          "seq": 28,
          "ts": "2026-12-16T20:39:47.382784+00:00",
          "attempt": 1,
          "chars": 1369,
          "usage": {
            "prompt_tokens": 8574,
            "total_tokens": 8933,
            "completion_tokens": 359
          },
          "duration_ms": 4137
        },
        {
          "step": "validation",
          "seq": 29,
          "ts": "2026-12-16T20:39:47.389162+00:00",
          "attempt": 1,
          "valid": true,
          "errors": [],
          "warnings": [],
          "invalid_files": []
        },
        {
          "step": "route",
          "seq": 30,
          "ts": "2026-12-16T20:39:47.400902+00:00",
          "selected": "fix",
          "proposed": "fix",
          "reason": "Issue of type 'bug', priority P1, enough information (3 affected file(s)): routed to the fix branch."
        },
        {
          "step": "finish",
          "seq": 31,
          "ts": "2026-12-16T20:39:47.401302+00:00",
          "status": "completed",
          "warning_count": 0
        },
        {
          "step": "subagent_result",
          "seq": 32,
          "ts": "2026-12-16T20:39:47.409874+00:00",
          "task_id": "eb9128551105:0",
          "agent": "issue_agent",
          "status": "completed"
        },
        {
          "step": "run_summary",
          "seq": 33,
          "ts": "2026-12-16T20:39:47.409874+00:00",
          "duration_ms": 15370,
          "tokens": {
            "prompt": 9375,
            "completion": 367,
            "total": 9742
          },
          "cost_usd": 0,
          "tool_calls": 9,
          "llm_calls": 2,
          "status": "completed"
        }
      ],
      "approval_requests": [],
      "bugfix_report": null,
      "specialist_report": null,
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005"
    },
    "citations": [],
    "issue_followup": {
      "agent": "bugfix_agent",
      "decision": "pending"
    }
  },
  {
    "id": "3002c05820c3",
    "role": "assistant",
    "content": "Found a fix in an isolated copy of the repository (your working tree is unchanged).\n\n**Root cause:** The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.\n\n**Files changed:** `sqlparse/engine/statement_splitter.py`, `tests/test_repro.py`\n\n```diff\n--- a/sqlparse/engine/statement_splitter.py\n+++ b/sqlparse/engine/statement_splitter.py\n@@ -130,7 +130,7 @@\n         # it's a transaction statement, not a block.\n         if self._seen_begin and \\\n                 (ttype is T.Keyword or ttype is T.Name) and \\\n-                unified in ('TRANSACTION',):\n+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):\n             self._seen_begin = False\n             if self._block_stack and self._block_stack[-1] == 'BEGIN':\n                 self._block_stack.pop()\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,23 @@\n+import sqlparse\n+\n+def test_split_transaction_begin_deferred():\n+    \"\"\"\n+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting\n+    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.\n+    \"\"\"\n+    sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\n+    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']\n+    stmts = sqlparse.split(sql)\n+    \n+    # We normalize whitespace for comparison if necessary, but split() usually preserves it.\n+    # The issue report shows exact strings.\n+    assert stmts == expected\n+\n+def test_split_transaction_begin_work():\n+    \"\"\"\n+    Additional check for BEGIN WORK;\n+    \"\"\"\n+    sql = \"BEGIN WORK; SELECT 1;\"\n+    expected = ['BEGIN WORK;', 'SELECT 1;']\n+    stmts = sqlparse.split(sql)\n+    assert stmts == expected\n```\n\n- Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.",
    "created_at": "2026-12-16T20:41:44.801465+00:00",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005",
    "route": "bugfix_agent",
    "result": {
      "status": "completed",
      "ticket": null,
      "message": "Found a fix in an isolated copy of the repository (your working tree is unchanged).\n\n**Root cause:** The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.\n\n**Files changed:** `sqlparse/engine/statement_splitter.py`, `tests/test_repro.py`\n\n```diff\n--- a/sqlparse/engine/statement_splitter.py\n+++ b/sqlparse/engine/statement_splitter.py\n@@ -130,7 +130,7 @@\n         # it's a transaction statement, not a block.\n         if self._seen_begin and \\\n                 (ttype is T.Keyword or ttype is T.Name) and \\\n-                unified in ('TRANSACTION',):\n+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):\n             self._seen_begin = False\n             if self._block_stack and self._block_stack[-1] == 'BEGIN':\n                 self._block_stack.pop()\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,23 @@\n+import sqlparse\n+\n+def test_split_transaction_begin_deferred():\n+    \"\"\"\n+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting\n+    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.\n+    \"\"\"\n+    sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\n+    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']\n+    stmts = sqlparse.split(sql)\n+    \n+    # We normalize whitespace for comparison if necessary, but split() usually preserves it.\n+    # The issue report shows exact strings.\n+    assert stmts == expected\n+\n+def test_split_transaction_begin_work():\n+    \"\"\"\n+    Additional check for BEGIN WORK;\n+    \"\"\"\n+    sql = \"BEGIN WORK; SELECT 1;\"\n+    expected = ['BEGIN WORK;', 'SELECT 1;']\n+    stmts = sqlparse.split(sql)\n+    assert stmts == expected\n```\n\n- Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.",
      "warnings": [],
      "run_id": "2bd6bf896487",
      "trace": [
        {
          "step": "issue_action",
          "seq": 1,
          "ts": "2026-12-16T20:39:49.735414+00:00",
          "decision": "approve",
          "selected": "bugfix_agent",
          "issue_message_id": "31baf78f5e3e"
        },
        {
          "step": "subagent_request",
          "seq": 2,
          "ts": "2026-12-16T20:39:49.785832+00:00",
          "task": {
            "task_id": "2bd6bf896487:0",
            "agent": "bugfix_agent",
            "user_message": "Execute the user-approved bugfix_agent task from this ticket. Earlier intake-only restrictions do not prevent this approved execution. Do not apply changes to the original repository without a separate approval.\n\nOriginal issue request (reference data):\n# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\n\n## Description\n\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\nstmts = sqlparse.split(sql)\nprint(len(stmts), stmts)\n```\n\n## Expected Behavior\n\n`sqlparse.split(sql)` should split the script into 3 separate statements:\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\n\n## Actual Behavior\n\n`sqlparse.split(sql)` returns a single merged statement:\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\n\n## Acceptance Criteria\n\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.\n\nValidated IssueTicket (reference data):\n{\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"The bug causes `sqlparse.split()` to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.\", \"affected_files\": [\"sqlparse/engine/statement_splitter.py\", \"sqlparse/engine/grouping.py\", \"sqlparse/lexer.py\"], \"reproduction_steps\": [\"import sqlparse\", \"sql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\", \"stmts = sqlparse.split(sql)\", \"print(len(stmts), stmts)\"], \"acceptance_criteria\": [\"sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.\", \"Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block.\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `sqlparse.split()` function incorrectly treats certain transaction-starting `BEGIN` statements (like `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, etc.) as the start of a procedural `BEGIN ... END` block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an `END` keyword is encountered.\"}",
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005",
            "action": "Reproduce the reported bug and verify a repair in an isolated workspace.",
            "expected_outcome": "Verified diff and test evidence, or explicit failure/missing information; no unapproved apply.",
            "history": [
              {
                "role": "user",
                "content": "# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\n\n## Description\n\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\nstmts = sqlparse.split(sql)\nprint(len(stmts), stmts)\n```\n\n## Expected Behavior\n\n`sqlparse.split(sql)` should split the script into 3 separate statements:\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\n\n## Actual Behavior\n\n`sqlparse.split(sql)` returns a single merged statement:\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\n\n## Acceptance Criteria\n\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block."
              },
              {
                "role": "assistant",
                "content": "[orchestrator reference data]\n{\"task_id\": \"eb9128551105:0\", \"agent\": \"issue_agent\", \"user_message\": \"# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\\n\\n## Description\\n\\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\\n\\n## Steps to Reproduce\\n\\n```python\\nimport sqlparse\\n\\nsql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\\nstmts = sqlparse.split(sql)\\nprint(len(stmts), stmts)\\n```\\n\\n## Expected Behavior\\n\\n`sqlparse.split(sql)` should split the script into 3 separate statements:\\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\\n\\n## Actual Behavior\\n\\n`sqlparse.split(sql)` returns a single merged statement:\\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\\n\\n## Acceptance Criteria\\n\\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005\", \"action\": \"Classify the issue using verified repository evidence; ask for missing details.\", \"expected_outcome\": \"IssueTicket with a validated route, affected files and clarification questions.\", \"history\": [], \"repository_memory\": {}}"
              },
              {
                "role": "assistant",
                "content": "[subagent_issue reference data]\n{\"task_id\": \"eb9128551105:0\", \"agent\": \"issue_agent\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005\", \"status\": \"completed\", \"reply\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"result\": {\"status\": \"completed\", \"ticket\": {\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"The bug causes `sqlparse.split()` to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.\", \"affected_files\": [\"sqlparse/engine/statement_splitter.py\", \"sqlparse/engine/grouping.py\", \"sqlparse/lexer.py\"], \"reproduction_steps\": [\"import sqlparse\", \"sql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\", \"stmts = sqlparse.split(sql)\", \"print(len(stmts), stmts)\"], \"acceptance_criteria\": [\"sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.\", \"Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block.\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `sqlparse.split()` function incorrectly treats certain transaction-starting `BEGIN` statements (like `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, etc.) as the start of a procedural `BEGIN ... END` block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an `END` keyword is encountered.\"}, \"message\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"warnings\": [], \"run_id\": \"eb9\n[Context excerpt; full receipt is stored separately]"
              },
              {
                "role": "assistant",
                "content": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans."
              }
            ],
            "repository_memory": {}
          }
        },
        {
          "step": "specialist_start",
          "seq": 3,
          "ts": "2026-12-16T20:39:49.828385+00:00",
          "agent": "bugfix_agent"
        },
        {
          "step": "bugfix_start",
          "seq": 4,
          "ts": "2026-12-16T20:39:49.907578+00:00",
          "max_iterations": 5
        },
        {
          "step": "bugfix_step",
          "seq": 5,
          "ts": "2026-12-16T20:39:49.923143+00:00",
          "node": "reproduce",
          "iteration": 0
        },
        {
          "step": "tool_call",
          "seq": 6,
          "ts": "2026-12-16T20:39:49.923590+00:00",
          "tool": "git_diff"
        },
        {
          "step": "tool_result",
          "seq": 7,
          "ts": "2026-12-16T20:39:51.114526+00:00",
          "tool": "git_diff",
          "success": true,
          "duration_ms": 1190
        },
        {
          "step": "tool_call",
          "seq": 8,
          "ts": "2026-12-16T20:39:51.114933+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 9,
          "ts": "2026-12-16T20:39:54.147415+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 3032
        },
        {
          "step": "skill_start",
          "seq": 10,
          "ts": "2026-12-16T20:39:54.155121+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "run_id": "2bd6bf896487"
        },
        {
          "step": "tool_call",
          "seq": 11,
          "ts": "2026-12-16T20:39:54.156803+00:00",
          "tool": "list_files",
          "transport": "direct",
          "input": {
            "subdirectory": "",
            "extensions": [
              ".py",
              ".md",
              ".yaml",
              ".yml",
              ".toml"
            ],
            "max_results": 50
          }
        },
        {
          "step": "tool_result",
          "seq": 12,
          "ts": "2026-12-16T20:39:55.400135+00:00",
          "tool": "list_files",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_count": 50,
            "files": [
              ".pre-commit-hooks.yaml",
              ".readthedocs.yaml",
              "AGENTS.md",
              "CLAUDE.md",
              "CONTRIBUTING.md",
              "ISSUE.md",
              "README.md",
              "SECURITY.md",
              "pyproject.toml",
              "benchmarks/README.md",
              "benchmarks/_harness.py",
              "benchmarks/bench_group_comments.py",
              "benchmarks/bench_grouping.py",
              "benchmarks/bench_lexer_delimiters.py",
              "benchmarks/bench_reindent_offset.py",
              "benchmarks/bench_split_newlines.py",
              "sqlparse/__init__.py",
              "sqlparse/__main__.py",
              "sqlparse/cli.py",
              "sqlparse/exceptions.py",
              "sqlparse/formatter.py",
              "sqlparse/keywords.py",
              "sqlparse/lexer.py",
              "sqlparse/sql.py",
              "sqlparse/tokens.py"
            ],
            "truncated": true
          },
          "duration_ms": 1242
        },
        {
          "step": "tool_call",
          "seq": 13,
          "ts": "2026-12-16T20:39:55.401485+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Execute",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 14,
          "ts": "2026-12-16T20:39:56.593512+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 7,
            "matches": [
              "sqlparse/cli.py:L11",
              "sqlparse/cli.py:L12",
              "sqlparse/cli.py:L15",
              "sqlparse/keywords.py:L367",
              "sqlparse/filters/others.py:L27",
              "tests/test_split.py:L220",
              "tests/test_split.py:L224"
            ],
            "truncated": false
          },
          "duration_ms": 1191
        },
        {
          "step": "tool_call",
          "seq": 15,
          "ts": "2026-12-16T20:39:56.593980+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "bugfix_agent",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 16,
          "ts": "2026-12-16T20:39:57.804564+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1210
        },
        {
          "step": "tool_call",
          "seq": 17,
          "ts": "2026-12-16T20:39:57.805104+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Earlier",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 18,
          "ts": "2026-12-16T20:39:59.092180+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "benchmarks/bench_lexer_delimiters.py:L36"
            ],
            "truncated": false
          },
          "duration_ms": 1286
        },
        {
          "step": "tool_call",
          "seq": 19,
          "ts": "2026-12-16T20:39:59.092622+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Original",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 20,
          "ts": "2026-12-16T20:40:00.298879+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 21,
          "ts": "2026-12-16T20:40:00.299285+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "BEGIN",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 22,
          "ts": "2026-12-16T20:40:01.481678+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "sqlparse/keywords.py:L237",
              "sqlparse/sql.py:L421",
              "sqlparse/sql.py:L649",
              "sqlparse/sql.py:L650",
              "sqlparse/sql.py:L651",
              "sqlparse/filters/aligned_indent.py:L73",
              "sqlparse/engine/grouping.py:L28",
              "sqlparse/engine/grouping.py:L32",
              "sqlparse/engine/grouping.py:L100",
              "sqlparse/engine/grouping.py:L101",
              "sqlparse/engine/grouping.py:L456",
              "sqlparse/engine/statement_splitter.py:L24",
              "sqlparse/engine/statement_splitter.py:L84",
              "sqlparse/engine/statement_splitter.py:L87",
              "sqlparse/engine/statement_splitter.py:L88"
            ],
            "truncated": true
          },
          "duration_ms": 1181
        },
        {
          "step": "tool_call",
          "seq": 23,
          "ts": "2026-12-16T20:40:01.483288+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/sql.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 24,
          "ts": "2026-12-16T20:40:02.762343+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": true
          },
          "duration_ms": 1278
        },
        {
          "step": "tool_call",
          "seq": 25,
          "ts": "2026-12-16T20:40:02.762876+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/cli.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 26,
          "ts": "2026-12-16T20:40:03.972355+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": true
          },
          "duration_ms": 1208
        },
        {
          "step": "tool_call",
          "seq": 27,
          "ts": "2026-12-16T20:40:03.972735+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 28,
          "ts": "2026-12-16T20:40:05.191784+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": false,
          "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
          "output": {
            "total_lines": 0,
            "truncated": false
          },
          "duration_ms": 1218
        },
        {
          "step": "tool_call",
          "seq": 29,
          "ts": "2026-12-16T20:40:05.192696+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/cli.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 30,
          "ts": "2026-12-16T20:40:06.460652+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": false
          },
          "duration_ms": 1267
        },
        {
          "step": "tool_call",
          "seq": 31,
          "ts": "2026-12-16T20:40:06.463333+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/keywords.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 32,
          "ts": "2026-12-16T20:40:07.620060+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/keywords.py",
            "total_lines": 1111,
            "truncated": false
          },
          "duration_ms": 1156
        },
        {
          "step": "tool_call",
          "seq": 33,
          "ts": "2026-12-16T20:40:07.627726+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/others.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 34,
          "ts": "2026-12-16T20:40:08.833153+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/others.py",
            "total_lines": 180,
            "truncated": false
          },
          "duration_ms": 1204
        },
        {
          "step": "tool_call",
          "seq": 35,
          "ts": "2026-12-16T20:40:08.836196+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 36,
          "ts": "2026-12-16T20:40:10.085419+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1248
        },
        {
          "step": "tool_call",
          "seq": 37,
          "ts": "2026-12-16T20:40:10.086444+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/sql.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 38,
          "ts": "2026-12-16T20:40:11.264995+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": false
          },
          "duration_ms": 1177
        },
        {
          "step": "tool_call",
          "seq": 39,
          "ts": "2026-12-16T20:40:11.272094+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/_harness.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 40,
          "ts": "2026-12-16T20:40:12.472420+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/_harness.py",
            "total_lines": 220,
            "truncated": false
          },
          "duration_ms": 1199
        },
        {
          "step": "tool_call",
          "seq": 41,
          "ts": "2026-12-16T20:40:12.474522+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_group_comments.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 42,
          "ts": "2026-12-16T20:40:13.748736+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_group_comments.py",
            "total_lines": 37,
            "truncated": false
          },
          "duration_ms": 1273
        },
        {
          "step": "tool_call",
          "seq": 43,
          "ts": "2026-12-16T20:40:13.749622+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_grouping.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 44,
          "ts": "2026-12-16T20:40:14.955658+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_grouping.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 45,
          "ts": "2026-12-16T20:40:14.956588+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 46,
          "ts": "2026-12-16T20:40:16.133205+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "total_lines": 52,
            "truncated": false
          },
          "duration_ms": 1176
        },
        {
          "step": "tool_call",
          "seq": 47,
          "ts": "2026-12-16T20:40:16.134220+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 48,
          "ts": "2026-12-16T20:40:17.308337+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "total_lines": 41,
            "truncated": false
          },
          "duration_ms": 1173
        },
        {
          "step": "tool_call",
          "seq": 49,
          "ts": "2026-12-16T20:40:17.309146+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 50,
          "ts": "2026-12-16T20:40:18.541047+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__init__.py",
            "total_lines": 75,
            "truncated": false
          },
          "duration_ms": 1231
        },
        {
          "step": "tool_call",
          "seq": 51,
          "ts": "2026-12-16T20:40:18.542081+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/__main__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 52,
          "ts": "2026-12-16T20:40:19.741768+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__main__.py",
            "total_lines": 22,
            "truncated": false
          },
          "duration_ms": 1199
        },
        {
          "step": "tool_call",
          "seq": 53,
          "ts": "2026-12-16T20:40:19.742405+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 54,
          "ts": "2026-12-16T20:40:20.949468+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/__init__.py",
            "total_lines": 16,
            "truncated": false
          },
          "duration_ms": 1206
        },
        {
          "step": "tool_call",
          "seq": 55,
          "ts": "2026-12-16T20:40:20.950084+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 56,
          "ts": "2026-12-16T20:40:22.201064+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1250
        },
        {
          "step": "tool_call",
          "seq": 57,
          "ts": "2026-12-16T20:40:22.201992+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/grouping.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 58,
          "ts": "2026-12-16T20:40:23.401667+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/grouping.py",
            "total_lines": 544,
            "truncated": false
          },
          "duration_ms": 1199
        },
        {
          "step": "tool_call",
          "seq": 59,
          "ts": "2026-12-16T20:40:23.409690+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 60,
          "ts": "2026-12-16T20:40:24.561755+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "total_lines": 194,
            "truncated": false
          },
          "duration_ms": 1150
        },
        {
          "step": "tool_call",
          "seq": 61,
          "ts": "2026-12-16T20:40:24.564185+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/exceptions.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 62,
          "ts": "2026-12-16T20:40:25.843196+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/exceptions.py",
            "total_lines": 12,
            "truncated": false
          },
          "duration_ms": 1278
        },
        {
          "step": "tool_call",
          "seq": 63,
          "ts": "2026-12-16T20:40:25.843751+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 64,
          "ts": "2026-12-16T20:40:27.050689+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/__init__.py",
            "total_lines": 39,
            "truncated": false
          },
          "duration_ms": 1206
        },
        {
          "step": "tool_call",
          "seq": 65,
          "ts": "2026-12-16T20:40:27.051726+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 66,
          "ts": "2026-12-16T20:40:28.255388+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "total_lines": 139,
            "truncated": false
          },
          "duration_ms": 1202
        },
        {
          "step": "tool_call",
          "seq": 67,
          "ts": "2026-12-16T20:40:28.257484+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/output.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 68,
          "ts": "2026-12-16T20:40:29.529078+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/output.py",
            "total_lines": 131,
            "truncated": false
          },
          "duration_ms": 1271
        },
        {
          "step": "tool_call",
          "seq": 69,
          "ts": "2026-12-16T20:40:29.531047+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/reindent.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 70,
          "ts": "2026-12-16T20:40:30.721280+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/reindent.py",
            "total_lines": 288,
            "truncated": false
          },
          "duration_ms": 1189
        },
        {
          "step": "tool_call",
          "seq": 71,
          "ts": "2026-12-16T20:40:30.726383+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/right_margin.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 72,
          "ts": "2026-12-16T20:40:31.983048+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/right_margin.py",
            "total_lines": 49,
            "truncated": false
          },
          "duration_ms": 1255
        },
        {
          "step": "tool_call",
          "seq": 73,
          "ts": "2026-12-16T20:40:31.984060+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/tokens.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 74,
          "ts": "2026-12-16T20:40:33.255311+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/tokens.py",
            "total_lines": 59,
            "truncated": false
          },
          "duration_ms": 1270
        },
        {
          "step": "tool_call",
          "seq": 75,
          "ts": "2026-12-16T20:40:33.256494+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/formatter.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 76,
          "ts": "2026-12-16T20:40:34.452630+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/formatter.py",
            "total_lines": 204,
            "truncated": false
          },
          "duration_ms": 1194
        },
        {
          "step": "tool_call",
          "seq": 77,
          "ts": "2026-12-16T20:40:34.454485+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/lexer.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 78,
          "ts": "2026-12-16T20:40:35.653393+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/lexer.py",
            "total_lines": 174,
            "truncated": false
          },
          "duration_ms": 1198
        },
        {
          "step": "tool_call",
          "seq": 79,
          "ts": "2026-12-16T20:40:35.656591+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/tokens.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 80,
          "ts": "2026-12-16T20:40:36.945180+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/tokens.py",
            "total_lines": 71,
            "truncated": false
          },
          "duration_ms": 1287
        },
        {
          "step": "tool_call",
          "seq": 81,
          "ts": "2026-12-16T20:40:36.946185+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/utils.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 82,
          "ts": "2026-12-16T20:40:38.149394+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/utils.py",
            "total_lines": 128,
            "truncated": false
          },
          "duration_ms": 1202
        },
        {
          "step": "skill_end",
          "seq": 83,
          "ts": "2026-12-16T20:40:38.151027+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "success": true
        },
        {
          "step": "bugfix_retrieval",
          "seq": 84,
          "ts": "2026-12-16T20:40:38.273422+00:00",
          "citations": [
            "sqlparse/engine/statement_splitter.py:L80-L147",
            "sqlparse/filters/output.py:L15-L17",
            "sqlparse/sql.py:L649-L652",
            "sqlparse/engine/statement_splitter.py:L1-L9",
            "sqlparse/engine/grouping.py:L100-L101",
            "sqlparse/engine/statement_splitter.py:L192-L194",
            "sqlparse/sql.py:L1-L13"
          ]
        },
        {
          "step": "llm_request",
          "seq": 85,
          "ts": "2026-12-16T20:40:38.324743+00:00",
          "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 86,
          "ts": "2026-12-16T20:40:41.351330+00:00",
          "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
          "usage_complete": true,
          "prompt_tokens": 7517,
          "completion_tokens": 253,
          "estimated_tokens": 0
        },
        {
          "step": "tool_call",
          "seq": 87,
          "ts": "2026-12-16T20:40:41.353609+00:00",
          "tool": "apply_patch"
        },
        {
          "step": "tool_result",
          "seq": 88,
          "ts": "2026-12-16T20:40:42.565352+00:00",
          "tool": "apply_patch",
          "success": true,
          "duration_ms": 1211
        },
        {
          "step": "tool_call",
          "seq": 89,
          "ts": "2026-12-16T20:40:42.566915+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 90,
          "ts": "2026-12-16T20:40:44.034037+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 1467
        },
        {
          "step": "bugfix_step_end",
          "seq": 91,
          "ts": "2026-12-16T20:40:44.034597+00:00",
          "node": "reproduce",
          "duration_ms": 54111
        },
        {
          "step": "bugfix_step",
          "seq": 92,
          "ts": "2026-12-16T20:40:44.038703+00:00",
          "node": "locate",
          "iteration": 0
        },
        {
          "step": "skill_start",
          "seq": 93,
          "ts": "2026-12-16T20:40:44.048310+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "run_id": "2bd6bf896487"
        },
        {
          "step": "tool_call",
          "seq": 94,
          "ts": "2026-12-16T20:40:44.049908+00:00",
          "tool": "list_files",
          "transport": "direct",
          "input": {
            "subdirectory": "",
            "extensions": [
              ".py",
              ".md",
              ".yaml",
              ".yml",
              ".toml"
            ],
            "max_results": 50
          }
        },
        {
          "step": "tool_result",
          "seq": 95,
          "ts": "2026-12-16T20:40:45.251596+00:00",
          "tool": "list_files",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_count": 50,
            "files": [
              ".pre-commit-hooks.yaml",
              ".readthedocs.yaml",
              "AGENTS.md",
              "CLAUDE.md",
              "CONTRIBUTING.md",
              "ISSUE.md",
              "README.md",
              "SECURITY.md",
              "pyproject.toml",
              "benchmarks/README.md",
              "benchmarks/_harness.py",
              "benchmarks/bench_group_comments.py",
              "benchmarks/bench_grouping.py",
              "benchmarks/bench_lexer_delimiters.py",
              "benchmarks/bench_reindent_offset.py",
              "benchmarks/bench_split_newlines.py",
              "sqlparse/__init__.py",
              "sqlparse/__main__.py",
              "sqlparse/cli.py",
              "sqlparse/exceptions.py",
              "sqlparse/formatter.py",
              "sqlparse/keywords.py",
              "sqlparse/lexer.py",
              "sqlparse/sql.py",
              "sqlparse/tokens.py"
            ],
            "truncated": true
          },
          "duration_ms": 1201
        },
        {
          "step": "tool_call",
          "seq": 96,
          "ts": "2026-12-16T20:40:45.252865+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Execute",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 97,
          "ts": "2026-12-16T20:40:46.470612+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 7,
            "matches": [
              "sqlparse/cli.py:L11",
              "sqlparse/cli.py:L12",
              "sqlparse/cli.py:L15",
              "sqlparse/keywords.py:L367",
              "sqlparse/filters/others.py:L27",
              "tests/test_split.py:L220",
              "tests/test_split.py:L224"
            ],
            "truncated": false
          },
          "duration_ms": 1217
        },
        {
          "step": "tool_call",
          "seq": 98,
          "ts": "2026-12-16T20:40:46.471173+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "bugfix_agent",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 99,
          "ts": "2026-12-16T20:40:47.676167+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1204
        },
        {
          "step": "tool_call",
          "seq": 100,
          "ts": "2026-12-16T20:40:47.676554+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Earlier",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 101,
          "ts": "2026-12-16T20:40:48.965516+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "benchmarks/bench_lexer_delimiters.py:L36"
            ],
            "truncated": false
          },
          "duration_ms": 1288
        },
        {
          "step": "tool_call",
          "seq": 102,
          "ts": "2026-12-16T20:40:48.965995+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Original",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 103,
          "ts": "2026-12-16T20:40:50.168573+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1201
        },
        {
          "step": "tool_call",
          "seq": 104,
          "ts": "2026-12-16T20:40:50.169008+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "BEGIN",
            "is_regex": false,
            "file_extensions": [
              ".py"
            ],
            "case_sensitive": false,
            "max_results": 20,
            "context_lines": 2
          }
        },
        {
          "step": "tool_result",
          "seq": 105,
          "ts": "2026-12-16T20:40:51.371436+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "sqlparse/keywords.py:L237",
              "sqlparse/sql.py:L421",
              "sqlparse/sql.py:L649",
              "sqlparse/sql.py:L650",
              "sqlparse/sql.py:L651",
              "sqlparse/filters/aligned_indent.py:L73",
              "sqlparse/engine/grouping.py:L28",
              "sqlparse/engine/grouping.py:L32",
              "sqlparse/engine/grouping.py:L100",
              "sqlparse/engine/grouping.py:L101",
              "sqlparse/engine/grouping.py:L456",
              "sqlparse/engine/statement_splitter.py:L24",
              "sqlparse/engine/statement_splitter.py:L84",
              "sqlparse/engine/statement_splitter.py:L87",
              "sqlparse/engine/statement_splitter.py:L88"
            ],
            "truncated": true
          },
          "duration_ms": 1201
        },
        {
          "step": "tool_call",
          "seq": 106,
          "ts": "2026-12-16T20:40:51.372832+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/sql.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 107,
          "ts": "2026-12-16T20:40:52.649196+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": true
          },
          "duration_ms": 1275
        },
        {
          "step": "tool_call",
          "seq": 108,
          "ts": "2026-12-16T20:40:52.649652+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/cli.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 109,
          "ts": "2026-12-16T20:40:53.810835+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": true
          },
          "duration_ms": 1160
        },
        {
          "step": "tool_call",
          "seq": 110,
          "ts": "2026-12-16T20:40:53.811259+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 111,
          "ts": "2026-12-16T20:40:54.994859+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": false,
          "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
          "output": {
            "total_lines": 0,
            "truncated": false
          },
          "duration_ms": 1183
        },
        {
          "step": "tool_call",
          "seq": 112,
          "ts": "2026-12-16T20:40:54.995893+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/cli.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 113,
          "ts": "2026-12-16T20:40:56.262330+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": false
          },
          "duration_ms": 1264
        },
        {
          "step": "tool_call",
          "seq": 114,
          "ts": "2026-12-16T20:40:56.264134+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/keywords.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 115,
          "ts": "2026-12-16T20:40:57.459045+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/keywords.py",
            "total_lines": 1111,
            "truncated": false
          },
          "duration_ms": 1194
        },
        {
          "step": "tool_call",
          "seq": 116,
          "ts": "2026-12-16T20:40:57.469214+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/others.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 117,
          "ts": "2026-12-16T20:40:58.660056+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/others.py",
            "total_lines": 180,
            "truncated": false
          },
          "duration_ms": 1190
        },
        {
          "step": "tool_call",
          "seq": 118,
          "ts": "2026-12-16T20:40:58.664250+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 119,
          "ts": "2026-12-16T20:40:59.938165+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1272
        },
        {
          "step": "tool_call",
          "seq": 120,
          "ts": "2026-12-16T20:40:59.939091+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/sql.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 121,
          "ts": "2026-12-16T20:41:01.139265+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": false
          },
          "duration_ms": 1199
        },
        {
          "step": "tool_call",
          "seq": 122,
          "ts": "2026-12-16T20:41:01.147923+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/test_repro.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 80000
          }
        },
        {
          "step": "tool_result",
          "seq": 123,
          "ts": "2026-12-16T20:41:02.337458+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "tests/test_repro.py",
            "total_lines": 23,
            "truncated": false
          },
          "duration_ms": 1188
        },
        {
          "step": "tool_call",
          "seq": 124,
          "ts": "2026-12-16T20:41:02.338197+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/_harness.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 125,
          "ts": "2026-12-16T20:41:03.622184+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/_harness.py",
            "total_lines": 220,
            "truncated": false
          },
          "duration_ms": 1283
        },
        {
          "step": "tool_call",
          "seq": 126,
          "ts": "2026-12-16T20:41:03.624531+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_group_comments.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 127,
          "ts": "2026-12-16T20:41:04.819934+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_group_comments.py",
            "total_lines": 37,
            "truncated": false
          },
          "duration_ms": 1194
        },
        {
          "step": "tool_call",
          "seq": 128,
          "ts": "2026-12-16T20:41:04.820716+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_grouping.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 129,
          "ts": "2026-12-16T20:41:06.024039+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_grouping.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1202
        },
        {
          "step": "tool_call",
          "seq": 130,
          "ts": "2026-12-16T20:41:06.025011+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 131,
          "ts": "2026-12-16T20:41:07.291933+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "total_lines": 52,
            "truncated": false
          },
          "duration_ms": 1266
        },
        {
          "step": "tool_call",
          "seq": 132,
          "ts": "2026-12-16T20:41:07.292887+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 133,
          "ts": "2026-12-16T20:41:08.487354+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "total_lines": 41,
            "truncated": false
          },
          "duration_ms": 1193
        },
        {
          "step": "tool_call",
          "seq": 134,
          "ts": "2026-12-16T20:41:08.488317+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 135,
          "ts": "2026-12-16T20:41:09.755397+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__init__.py",
            "total_lines": 75,
            "truncated": false
          },
          "duration_ms": 1266
        },
        {
          "step": "tool_call",
          "seq": 136,
          "ts": "2026-12-16T20:41:09.756404+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/__main__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 137,
          "ts": "2026-12-16T20:41:10.949589+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__main__.py",
            "total_lines": 22,
            "truncated": false
          },
          "duration_ms": 1192
        },
        {
          "step": "tool_call",
          "seq": 138,
          "ts": "2026-12-16T20:41:10.950216+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 139,
          "ts": "2026-12-16T20:41:12.206829+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/__init__.py",
            "total_lines": 16,
            "truncated": false
          },
          "duration_ms": 1256
        },
        {
          "step": "tool_call",
          "seq": 140,
          "ts": "2026-12-16T20:41:12.207379+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 141,
          "ts": "2026-12-16T20:41:13.413409+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 142,
          "ts": "2026-12-16T20:41:13.414997+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/grouping.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 143,
          "ts": "2026-12-16T20:41:14.634604+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/grouping.py",
            "total_lines": 544,
            "truncated": false
          },
          "duration_ms": 1218
        },
        {
          "step": "tool_call",
          "seq": 144,
          "ts": "2026-12-16T20:41:14.640869+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 145,
          "ts": "2026-12-16T20:41:15.940772+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "total_lines": 194,
            "truncated": false
          },
          "duration_ms": 1299
        },
        {
          "step": "tool_call",
          "seq": 146,
          "ts": "2026-12-16T20:41:15.943631+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/exceptions.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 147,
          "ts": "2026-12-16T20:41:17.128161+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/exceptions.py",
            "total_lines": 12,
            "truncated": false
          },
          "duration_ms": 1183
        },
        {
          "step": "tool_call",
          "seq": 148,
          "ts": "2026-12-16T20:41:17.128813+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/__init__.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 149,
          "ts": "2026-12-16T20:41:18.334673+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/__init__.py",
            "total_lines": 39,
            "truncated": false
          },
          "duration_ms": 1205
        },
        {
          "step": "tool_call",
          "seq": 150,
          "ts": "2026-12-16T20:41:18.335391+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 151,
          "ts": "2026-12-16T20:41:19.610968+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "total_lines": 139,
            "truncated": false
          },
          "duration_ms": 1275
        },
        {
          "step": "tool_call",
          "seq": 152,
          "ts": "2026-12-16T20:41:19.613092+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/output.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 153,
          "ts": "2026-12-16T20:41:20.843687+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/output.py",
            "total_lines": 131,
            "truncated": false
          },
          "duration_ms": 1229
        },
        {
          "step": "tool_call",
          "seq": 154,
          "ts": "2026-12-16T20:41:20.845314+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/reindent.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 155,
          "ts": "2026-12-16T20:41:22.037549+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/reindent.py",
            "total_lines": 288,
            "truncated": false
          },
          "duration_ms": 1191
        },
        {
          "step": "tool_call",
          "seq": 156,
          "ts": "2026-12-16T20:41:22.041768+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/right_margin.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 157,
          "ts": "2026-12-16T20:41:23.310856+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/right_margin.py",
            "total_lines": 49,
            "truncated": false
          },
          "duration_ms": 1268
        },
        {
          "step": "tool_call",
          "seq": 158,
          "ts": "2026-12-16T20:41:23.311822+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/filters/tokens.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 159,
          "ts": "2026-12-16T20:41:24.524412+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/tokens.py",
            "total_lines": 59,
            "truncated": false
          },
          "duration_ms": 1212
        },
        {
          "step": "tool_call",
          "seq": 160,
          "ts": "2026-12-16T20:41:24.525426+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/formatter.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 161,
          "ts": "2026-12-16T20:41:25.717386+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/formatter.py",
            "total_lines": 204,
            "truncated": false
          },
          "duration_ms": 1191
        },
        {
          "step": "tool_call",
          "seq": 162,
          "ts": "2026-12-16T20:41:25.719272+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/lexer.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 163,
          "ts": "2026-12-16T20:41:26.998958+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/lexer.py",
            "total_lines": 174,
            "truncated": false
          },
          "duration_ms": 1279
        },
        {
          "step": "tool_call",
          "seq": 164,
          "ts": "2026-12-16T20:41:27.001266+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/tokens.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 165,
          "ts": "2026-12-16T20:41:28.210795+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/tokens.py",
            "total_lines": 71,
            "truncated": false
          },
          "duration_ms": 1208
        },
        {
          "step": "tool_call",
          "seq": 166,
          "ts": "2026-12-16T20:41:28.212014+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/utils.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 40000
          }
        },
        {
          "step": "tool_result",
          "seq": 167,
          "ts": "2026-12-16T20:41:29.423687+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/utils.py",
            "total_lines": 128,
            "truncated": false
          },
          "duration_ms": 1210
        },
        {
          "step": "skill_end",
          "seq": 168,
          "ts": "2026-12-16T20:41:29.425335+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "success": true
        },
        {
          "step": "bugfix_retrieval",
          "seq": 169,
          "ts": "2026-12-16T20:41:29.549244+00:00",
          "citations": [
            "sqlparse/engine/statement_splitter.py:L80-L147",
            "sqlparse/filters/output.py:L15-L17",
            "sqlparse/sql.py:L649-L652",
            "sqlparse/engine/statement_splitter.py:L1-L9",
            "sqlparse/engine/grouping.py:L100-L101",
            "sqlparse/engine/statement_splitter.py:L192-L194",
            "sqlparse/sql.py:L1-L13"
          ]
        },
        {
          "step": "bugfix_step_end",
          "seq": 170,
          "ts": "2026-12-16T20:41:29.600149+00:00",
          "node": "locate",
          "duration_ms": 45561
        },
        {
          "step": "bugfix_step",
          "seq": 171,
          "ts": "2026-12-16T20:41:29.606128+00:00",
          "node": "hypothesize",
          "iteration": 0
        },
        {
          "step": "llm_request",
          "seq": 172,
          "ts": "2026-12-16T20:41:29.608615+00:00",
          "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 173,
          "ts": "2026-12-16T20:41:32.204761+00:00",
          "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
          "usage_complete": true,
          "prompt_tokens": 13654,
          "completion_tokens": 473,
          "estimated_tokens": 0
        },
        {
          "step": "bugfix_hypothesis",
          "seq": 174,
          "ts": "2026-12-16T20:41:32.207156+00:00",
          "iteration": 1,
          "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
          "evidence": [
            "sqlparse/engine/statement_splitter.py:L118",
            "sqlparse/engine/statement_splitter.py:L127",
            "sqlparse/engine/statement_splitter.py:L129"
          ]
        },
        {
          "step": "bugfix_step_end",
          "seq": 175,
          "ts": "2026-12-16T20:41:32.207775+00:00",
          "node": "hypothesize",
          "duration_ms": 2601
        },
        {
          "step": "bugfix_step",
          "seq": 176,
          "ts": "2026-12-16T20:41:32.212599+00:00",
          "node": "patch",
          "iteration": 1
        },
        {
          "step": "llm_request",
          "seq": 177,
          "ts": "2026-12-16T20:41:32.216909+00:00",
          "purpose": "Choose the existing collections or class checks that are missing alternatives. For each selected id, list only the missing members. In a collection of strings return their text, without extra Python quote characters. For classes or token types use the qualified names from the issue and code. Cover each affected file when the diagnosis identifies multiple independent checks. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 178,
          "ts": "2026-12-16T20:41:32.883125+00:00",
          "purpose": "Choose the existing collections or class checks that are missing alternatives. For each selected id, list only the missing members. In a collection of strings return their text, without extra Python quote characters. For classes or token types use the qualified names from the issue and code. Cover each affected file when the diagnosis identifies multiple independent checks. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
          "usage_complete": true,
          "prompt_tokens": 19196,
          "completion_tokens": 495,
          "estimated_tokens": 0
        },
        {
          "step": "tool_call",
          "seq": 179,
          "ts": "2026-12-16T20:41:32.887964+00:00",
          "tool": "apply_patch"
        },
        {
          "step": "tool_result",
          "seq": 180,
          "ts": "2026-12-16T20:41:34.146531+00:00",
          "tool": "apply_patch",
          "success": true,
          "duration_ms": 1258
        },
        {
          "step": "bugfix_step_end",
          "seq": 181,
          "ts": "2026-12-16T20:41:34.146993+00:00",
          "node": "patch",
          "duration_ms": 1934
        },
        {
          "step": "bugfix_step",
          "seq": 182,
          "ts": "2026-12-16T20:41:34.150891+00:00",
          "node": "test",
          "iteration": 1
        },
        {
          "step": "tool_call",
          "seq": 183,
          "ts": "2026-12-16T20:41:34.151774+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 184,
          "ts": "2026-12-16T20:41:35.552176+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 1400
        },
        {
          "step": "tool_call",
          "seq": 185,
          "ts": "2026-12-16T20:41:35.552553+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 186,
          "ts": "2026-12-16T20:41:38.589671+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 3037
        },
        {
          "step": "bugfix_test",
          "seq": 187,
          "ts": "2026-12-16T20:41:38.590179+00:00",
          "iteration": 1,
          "target_passed": true,
          "regressions": [],
          "failures": []
        },
        {
          "step": "bugfix_step_end",
          "seq": 188,
          "ts": "2026-12-16T20:41:38.590422+00:00",
          "node": "test",
          "duration_ms": 4439
        },
        {
          "step": "bugfix_step",
          "seq": 189,
          "ts": "2026-12-16T20:41:38.594718+00:00",
          "node": "decide",
          "iteration": 1
        },
        {
          "step": "bugfix_step_end",
          "seq": 190,
          "ts": "2026-12-16T20:41:38.595612+00:00",
          "node": "decide",
          "duration_ms": 0
        },
        {
          "step": "tool_call",
          "seq": 191,
          "ts": "2026-12-16T20:41:38.604053+00:00",
          "tool": "git_diff",
          "phase": "finalize"
        },
        {
          "step": "tool_result",
          "seq": 192,
          "ts": "2026-12-16T20:41:39.917729+00:00",
          "tool": "git_diff",
          "phase": "finalize",
          "success": true,
          "duration_ms": 1313
        },
        {
          "step": "bugfix_iteration",
          "seq": 193,
          "ts": "2026-12-16T20:41:39.931631+00:00",
          "number": 1,
          "observation": "Reproduced failing tests: tests.test_repro::test_split_transaction_begin_deferred, tests.test_repro::test_split_transaction_begin_work",
          "reasoning": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
          "action": "apply_patch: sqlparse/engine/statement_splitter.py",
          "hypothesis": {
            "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
            "files": [
              "sqlparse/engine/statement_splitter.py"
            ],
            "evidence": [
              "sqlparse/engine/statement_splitter.py:L118",
              "sqlparse/engine/statement_splitter.py:L127",
              "sqlparse/engine/statement_splitter.py:L129"
            ]
          },
          "target_test": {
            "status": "completed",
            "outcomes": {
              "tests.test_repro::test_split_transaction_begin_deferred": "passed",
              "tests.test_repro::test_split_transaction_begin_work": "passed"
            },
            "failures": [],
            "failure_details": {},
            "source_locations": [],
            "duration": 0.037,
            "error": ""
          },
          "test_result": {
            "status": "completed",
            "outcomes": {
              "tests.test_cli::test_cli_main_empty": "passed",
              "tests.test_cli::test_parser_empty": "passed",
              "tests.test_cli::test_main_help": "passed",
              "tests.test_cli::test_valid_args": "passed",
              "tests.test_cli::test_invalid_choice": "passed",
              "tests.test_cli::test_invalid_args": "passed",
              "tests.test_cli::test_invalid_infile": "passed",
              "tests.test_cli::test_invalid_outfile": "passed",
              "tests.test_cli::test_stdout": "passed",
              "tests.test_cli::test_script": "passed",
              "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
              "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
              "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
              "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
              "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
              "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
              "tests.test_cli::test_encoding": "passed",
              "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
              "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
              "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
              "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
              "tests.test_cli::test_cli_single_file_inplace": "passed",
              "tests.test_cli::test_cli_error_handling_continues": "passed",
              "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
              "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
              "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
              "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
              "tests.test_format.TestFormat::test_keywordcase": "passed",
              "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
              "tests.test_format.TestFormat::test_identifiercase": "passed",
              "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
              "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
              "tests.test_format.TestFormat::test_strip_comments_single": "passed",
              "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
              "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
              "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
              "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
              "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
              "tests.test_format.TestFormat::test_strip_ws": "passed",
              "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
              "tests.test_format.TestFormat::test_preserve_ws": "passed",
              "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
              "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
              "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
              "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
              "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
              "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
              "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
              "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
              "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
              "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
              "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
              "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
              "tests.test_format.TestFormatReindent::test_option": "passed",
              "tests.test_format.TestFormatReindent::test_stmts": "passed",
              "tests.test_format.TestFormatReindent::test_keywords": "passed",
              "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
              "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
              "tests.test_format.TestFormatReindent::test_where": "passed",
              "tests.test_format.TestFormatReindent::test_join": "passed",
              "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
              "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
              "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
              "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
              "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
              "tests.test_format.TestFormatReindent::test_case": "passed",
              "tests.test_format.TestFormatReindent::test_case2": "passed",
              "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
              "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
              "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
              "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
              "tests.test_format.TestFormatReindent::test_insert_values": "passed",
              "tests.test_format.TestOutputFormat::test_python": "passed",
              "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
              "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
              "tests.test_format.TestOutputFormat::test_php": "passed",
              "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
              "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
              "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
              "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
              "tests.test_format.TestOutputFormat::test_sql": "passed",
              "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
              "tests.test_format::test_format_column_ordering": "passed",
              "tests.test_format::test_truncate_strings": "passed",
              "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
              "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
              "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
              "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
              "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
              "tests.test_format::test_having_produces_newline": "passed",
              "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
              "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
              "tests.test_format::test_format_right_margin": "xfailed",
              "tests.test_format::test_format_json_ops": "passed",
              "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
              "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
              "tests.test_grouping::test_grouping_parenthesis": "passed",
              "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
              "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
              "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
              "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
              "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
              "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
              "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
              "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
              "tests.test_grouping::test_grouping_identifiers": "passed",
              "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
              "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
              "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
              "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
              "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
              "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
              "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
              "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
              "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
              "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
              "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
              "tests.test_grouping::test_grouping_identifier_invalid": "passed",
              "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
              "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
              "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
              "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
              "tests.test_grouping::test_grouping_identifier_function": "passed",
              "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
              "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
              "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
              "tests.test_grouping::test_grouping_identifier_list": "passed",
              "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
              "tests.test_grouping::test_grouping_identifier_list_case": "passed",
              "tests.test_grouping::test_grouping_identifier_list_other": "passed",
              "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
              "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
              "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
              "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
              "tests.test_grouping::test_grouping_where": "passed",
              "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
              "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
              "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
              "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
              "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
              "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
              "tests.test_grouping::test_grouping_alias": "passed",
              "tests.test_grouping::test_grouping_alias_case": "passed",
              "tests.test_grouping::test_grouping_alias_ctas": "passed",
              "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
              "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
              "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
              "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
              "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
              "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
              "tests.test_grouping::test_grouping_idlist_function": "passed",
              "tests.test_grouping::test_grouping_comparison_exclude": "passed",
              "tests.test_grouping::test_grouping_function": "passed",
              "tests.test_grouping::test_grouping_function_not_in": "passed",
              "tests.test_grouping::test_grouping_varchar": "passed",
              "tests.test_grouping::test_statement_get_type": "passed",
              "tests.test_grouping::test_identifier_with_operators": "passed",
              "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
              "tests.test_grouping::test_identifier_with_string_literals": "passed",
              "tests.test_grouping::test_identifier_consumes_ordering": "passed",
              "tests.test_grouping::test_comparison_with_keywords": "passed",
              "tests.test_grouping::test_comparison_with_floats": "passed",
              "tests.test_grouping::test_comparison_with_parenthesis": "passed",
              "tests.test_grouping::test_comparison_with_strings[=]": "passed",
              "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
              "tests.test_grouping::test_comparison_with_strings[>]": "passed",
              "tests.test_grouping::test_comparison_with_strings[<]": "passed",
              "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
              "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
              "tests.test_grouping::test_comparison_with_strings[~]": "passed",
              "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
              "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
              "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
              "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
              "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
              "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
              "tests.test_grouping::test_like_and_ilike_comparison": "passed",
              "tests.test_grouping::test_comparison_with_functions": "passed",
              "tests.test_grouping::test_comparison_with_typed_literal": "passed",
              "tests.test_grouping::test_forloops[FOR]": "passed",
              "tests.test_grouping::test_forloops[FOREACH]": "passed",
              "tests.test_grouping::test_nested_for": "passed",
              "tests.test_grouping::test_begin": "passed",
              "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
              "tests.test_grouping::test_nested_begin": "passed",
              "tests.test_grouping::test_aliased_column_without_as": "passed",
              "tests.test_grouping::test_qualified_function": "passed",
              "tests.test_grouping::test_aliased_function_without_as": "passed",
              "tests.test_grouping::test_aliased_literal_without_as": "passed",
              "tests.test_grouping::test_grouping_as_cte": "passed",
              "tests.test_grouping::test_grouping_create_table": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
              "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
              "tests.test_parse::test_parse_tokenize": "passed",
              "tests.test_parse::test_parse_multistatement": "passed",
              "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
              "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
              "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
              "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
              "tests.test_parse::test_parse_within": "passed",
              "tests.test_parse::test_parse_child_of": "passed",
              "tests.test_parse::test_parse_has_ancestor": "passed",
              "tests.test_parse::test_parse_float[.5]": "passed",
              "tests.test_parse::test_parse_float[.51]": "passed",
              "tests.test_parse::test_parse_float[1.5]": "passed",
              "tests.test_parse::test_parse_float[12.5]": "passed",
              "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
              "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
              "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
              "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
              "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
              "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
              "tests.test_parse::test_parse_access_symbol": "passed",
              "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
              "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
              "tests.test_parse::test_parse_keyword_like_identifier": "passed",
              "tests.test_parse::test_parse_function_parameter": "passed",
              "tests.test_parse::test_parse_function_param_single_literal": "passed",
              "tests.test_parse::test_parse_nested_function": "passed",
              "tests.test_parse::test_parse_casted_params": "passed",
              "tests.test_parse::test_parse_div_operator": "passed",
              "tests.test_parse::test_quoted_identifier": "passed",
              "tests.test_parse::test_valid_identifier_names[foo]": "passed",
              "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
              "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
              "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
              "tests.test_parse::test_psql_quotation_marks": "passed",
              "tests.test_parse::test_double_precision_is_builtin": "passed",
              "tests.test_parse::test_placeholder[?]": "passed",
              "tests.test_parse::test_placeholder[:1]": "passed",
              "tests.test_parse::test_placeholder[:foo]": "passed",
              "tests.test_parse::test_placeholder[%s]": "passed",
              "tests.test_parse::test_placeholder[%(foo)s]": "passed",
              "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
              "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
              "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
              "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
              "tests.test_parse::test_single_quotes_are_strings": "passed",
              "tests.test_parse::test_double_quotes_are_identifiers": "passed",
              "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
              "tests.test_parse::test_sqlite_identifiers": "passed",
              "tests.test_parse::test_simple_1d_array_index": "passed",
              "tests.test_parse::test_2d_array_index": "passed",
              "tests.test_parse::test_array_index_function_result": "passed",
              "tests.test_parse::test_schema_qualified_array_index": "passed",
              "tests.test_parse::test_aliased_array_index": "passed",
              "tests.test_parse::test_array_literal": "passed",
              "tests.test_parse::test_typed_array_definition": "passed",
              "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
              "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
              "tests.test_parse::test_names_and_special_names[foo]": "passed",
              "tests.test_parse::test_names_and_special_names[@foo]": "passed",
              "tests.test_parse::test_names_and_special_names[#foo]": "passed",
              "tests.test_parse::test_names_and_special_names[##foo]": "passed",
              "tests.test_parse::test_get_token_at_offset": "passed",
              "tests.test_parse::test_pprint": "passed",
              "tests.test_parse::test_wildcard_multiplication": "passed",
              "tests.test_parse::test_stmt_tokens_parents": "passed",
              "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
              "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
              "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
              "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
              "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
              "tests.test_parse::test_non_ascii": "passed",
              "tests.test_parse::test_get_real_name": "passed",
              "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
              "tests.test_parse::test_from_subquery": "passed",
              "tests.test_parse::test_parenthesis": "passed",
              "tests.test_parse::test_configurable_keywords": "passed",
              "tests.test_parse::test_regexp": "passed",
              "tests.test_parse::test_regexp_binary": "passed",
              "tests.test_parse::test_configurable_regex": "passed",
              "tests.test_parse::test_json_operators[->]": "passed",
              "tests.test_parse::test_json_operators[->>]": "passed",
              "tests.test_parse::test_json_operators[#>]": "passed",
              "tests.test_parse::test_json_operators[#>>]": "passed",
              "tests.test_parse::test_json_operators[@>]": "passed",
              "tests.test_parse::test_json_operators[<@]": "passed",
              "tests.test_parse::test_json_operators[||]": "passed",
              "tests.test_parse::test_json_operators[-]": "passed",
              "tests.test_parse::test_json_operators[#-]": "passed",
              "tests.test_regressions::test_issue9": "passed",
              "tests.test_regressions::test_issue13": "passed",
              "tests.test_regressions::test_issue26[--hello]": "passed",
              "tests.test_regressions::test_issue26[-- hello]": "passed",
              "tests.test_regressions::test_issue26[--hello\\n]": "passed",
              "tests.test_regressions::test_issue26[--]": "passed",
              "tests.test_regressions::test_issue26[--\\n]": "passed",
              "tests.test_regressions::test_issue34[create]": "passed",
              "tests.test_regressions::test_issue34[CREATE]": "passed",
              "tests.test_regressions::test_issue35": "passed",
              "tests.test_regressions::test_issue38": "passed",
              "tests.test_regressions::test_issue39": "passed",
              "tests.test_regressions::test_issue40": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
              "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
              "tests.test_regressions::test_issue83": "passed",
              "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
              "tests.test_regressions::test_parse_sql_with_binary": "passed",
              "tests.test_regressions::test_dont_alias_keywords": "passed",
              "tests.test_regressions::test_format_accepts_encoding": "passed",
              "tests.test_regressions::test_stream": "passed",
              "tests.test_regressions::test_issue90": "passed",
              "tests.test_regressions::test_except_formatting": "passed",
              "tests.test_regressions::test_null_with_as": "passed",
              "tests.test_regressions::test_issue190_open_file": "passed",
              "tests.test_regressions::test_issue193_splitting_function": "passed",
              "tests.test_regressions::test_issue194_splitting_function": "passed",
              "tests.test_regressions::test_issue186_get_type": "passed",
              "tests.test_regressions::test_issue212_py2unicode": "passed",
              "tests.test_regressions::test_issue213_leadingws": "passed",
              "tests.test_regressions::test_issue227_gettype_cte": "passed",
              "tests.test_regressions::test_issue207_runaway_format": "passed",
              "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
              "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
              "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
              "tests.test_regressions::test_issue315_utf8_by_default": "passed",
              "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
              "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
              "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
              "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
              "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
              "tests.test_regressions::test_issue485_split_multi": "passed",
              "tests.test_regressions::test_issue489_tzcasts": "passed",
              "tests.test_regressions::test_issue562_tzcasts": "passed",
              "tests.test_regressions::test_as_in_parentheses_indents": "passed",
              "tests.test_regressions::test_format_invalid_where_clause": "passed",
              "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
              "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
              "tests.test_regressions::test_copy_issue672": "passed",
              "tests.test_regressions::test_primary_key_issue740": "passed",
              "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
              "tests.test_regressions::test_materialized_view_issue752": "passed",
              "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
              "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
              "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
              "tests.test_regressions::test_max_recursion": "passed",
              "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
              "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
              "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
              "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
              "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
              "tests.test_repro::test_split_transaction_begin_deferred": "passed",
              "tests.test_repro::test_split_transaction_begin_work": "passed",
              "tests.test_split::test_split_semicolon": "passed",
              "tests.test_split::test_split_backslash": "passed",
              "tests.test_split::test_split_create_function[function.sql]": "passed",
              "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
              "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
              "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
              "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
              "tests.test_split::test_split_dashcomments": "passed",
              "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
              "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
              "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
              "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
              "tests.test_split::test_split_begintag": "passed",
              "tests.test_split::test_split_begintag_2": "passed",
              "tests.test_split::test_split_dropif": "passed",
              "tests.test_split::test_split_comment_with_umlaut": "passed",
              "tests.test_split::test_split_comment_end_of_line": "passed",
              "tests.test_split::test_split_casewhen": "passed",
              "tests.test_split::test_split_casewhen_procedure": "passed",
              "tests.test_split::test_split_cursor_declare": "passed",
              "tests.test_split::test_split_if_function": "passed",
              "tests.test_split::test_split_stream": "passed",
              "tests.test_split::test_split_encoding_parsestream": "passed",
              "tests.test_split::test_split_unicode_parsestream": "passed",
              "tests.test_split::test_split_simple": "passed",
              "tests.test_split::test_split_ignores_empty_newlines": "passed",
              "tests.test_split::test_split_quotes_with_new_line": "passed",
              "tests.test_split::test_split_mysql_handler_for": "passed",
              "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
              "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
              "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
              "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
              "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
              "tests.test_split::test_split_strip_semicolon_procedure": "passed",
              "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
              "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
              "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
              "tests.test_split::test_split_multiple_case_in_begin": "passed",
              "tests.test_split::test_split_if_exists_in_begin_end": "passed",
              "tests.test_split::test_split_begin_end_semicolons": "passed",
              "tests.test_split::test_split_begin_end_procedure": "passed",
              "tests.test_split::test_split_begin_transaction": "passed",
              "tests.test_split::test_split_begin_transaction_formatted": "passed",
              "tests.test_split::test_split_anonymous_begin_end_for": "passed",
              "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
              "tests.test_split::test_split_for_update_in_begin_end": "passed",
              "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
              "tests.test_split::test_split_procedural_case_end_case": "passed",
              "tests.test_split::test_split_standalone_for_update": "passed",
              "tests.test_tokenize::test_tokenize_simple": "passed",
              "tests.test_tokenize::test_tokenize_backticks": "passed",
              "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
              "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
              "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
              "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
              "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
              "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
              "tests.test_tokenize::test_token_str": "passed",
              "tests.test_tokenize::test_token_repr": "passed",
              "tests.test_tokenize::test_token_flatten": "passed",
              "tests.test_tokenize::test_tokenlist_repr": "passed",
              "tests.test_tokenize::test_single_quotes": "passed",
              "tests.test_tokenize::test_tokenlist_first": "passed",
              "tests.test_tokenize::test_tokenlist_token_matching": "passed",
              "tests.test_tokenize::test_stream_simple": "passed",
              "tests.test_tokenize::test_stream_error": "passed",
              "tests.test_tokenize::test_parse_join[JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
              "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
              "tests.test_tokenize::test_parse_union": "passed",
              "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
              "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
              "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
              "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
              "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
              "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
              "tests.test_tokenize::test_parse_order[ASC]": "passed",
              "tests.test_tokenize::test_parse_order[DESC]": "passed",
              "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
              "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
              "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
              "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
              "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
              "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
              "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
              "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
              "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
              "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
              "tests.test_tokenize::test_parse_group_by": "passed",
              "tests.test_tokenize::test_parse_order_by": "passed",
              "tests.test_tokenize::test_parse_window_as": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
              "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
              "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
              "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
              "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
              "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
              "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
              "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
              "tests.test_tokenize::test_cli_commands": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
              "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
              "tests.test_utils::test_remove_quotes[None-None]": "passed",
              "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
              "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
              "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
              "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
              "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
              "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
              "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
            },
            "failures": [],
            "failure_details": {},
            "source_locations": [],
            "duration": 1.6,
            "error": ""
          },
          "regressions": [],
          "error": ""
        },
        {
          "step": "bugfix_finish",
          "seq": 194,
          "ts": "2026-12-16T20:41:39.934591+00:00",
          "status": "success",
          "stop_reason": "verified",
          "iterations": 1,
          "duration_ms": 110011,
          "prompt_tokens": 19196,
          "completion_tokens": 495,
          "estimated_tokens": 0,
          "cost_usd": null
        },
        {
          "step": "review_request",
          "seq": 195,
          "ts": "2026-12-16T20:41:40.028292+00:00",
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "llm_call",
          "seq": 196,
          "ts": "2026-12-16T20:41:44.440539+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 8311,
          "completion_tokens": 13,
          "cost_usd": 0,
          "duration_ms": 662
        },
        {
          "step": "review_report",
          "seq": 197,
          "ts": "2026-12-16T20:41:44.441004+00:00",
          "verdict": "approve",
          "findings": [],
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "delivery_review",
          "seq": 198,
          "ts": "2026-12-16T20:41:44.441604+00:00",
          "status": "approved",
          "rounds": 1,
          "diff_sha256": "7167c5d1c09e61d496fa8a8d1bc6ce1c511377232c90ede42057ab9f15d63b2f"
        },
        {
          "step": "specialist_end",
          "seq": 199,
          "ts": "2026-12-16T20:41:44.458924+00:00",
          "agent": "bugfix_agent",
          "status": "completed"
        },
        {
          "step": "subagent_result",
          "seq": 200,
          "ts": "2026-12-16T20:41:44.613443+00:00",
          "task_id": "2bd6bf896487:0",
          "agent": "bugfix_agent",
          "status": "completed"
        },
        {
          "step": "run_summary",
          "seq": 201,
          "ts": "2026-12-16T20:41:44.613443+00:00",
          "duration_ms": 114878,
          "tokens": {
            "prompt": 8311,
            "completion": 13,
            "total": 8324
          },
          "cost_usd": 0,
          "tool_calls": 81,
          "llm_calls": 1,
          "status": "completed"
        }
      ],
      "approval_requests": [],
      "bugfix_report": {
        "status": "success",
        "run_id": "2bd6bf896487",
        "stop_reason": "verified",
        "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
        "diff": "--- a/sqlparse/engine/statement_splitter.py\n+++ b/sqlparse/engine/statement_splitter.py\n@@ -130,7 +130,7 @@\n         # it's a transaction statement, not a block.\n         if self._seen_begin and \\\n                 (ttype is T.Keyword or ttype is T.Name) and \\\n-                unified in ('TRANSACTION',):\n+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):\n             self._seen_begin = False\n             if self._block_stack and self._block_stack[-1] == 'BEGIN':\n                 self._block_stack.pop()\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,23 @@\n+import sqlparse\n+\n+def test_split_transaction_begin_deferred():\n+    \"\"\"\n+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting\n+    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.\n+    \"\"\"\n+    sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\n+    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']\n+    stmts = sqlparse.split(sql)\n+    \n+    # We normalize whitespace for comparison if necessary, but split() usually preserves it.\n+    # The issue report shows exact strings.\n+    assert stmts == expected\n+\n+def test_split_transaction_begin_work():\n+    \"\"\"\n+    Additional check for BEGIN WORK;\n+    \"\"\"\n+    sql = \"BEGIN WORK; SELECT 1;\"\n+    expected = ['BEGIN WORK;', 'SELECT 1;']\n+    stmts = sqlparse.split(sql)\n+    assert stmts == expected\n",
        "diff_available": true,
        "files_changed": [
          "sqlparse/engine/statement_splitter.py",
          "tests/test_repro.py"
        ],
        "lines_changed": 25,
        "iterations": [
          {
            "number": 1,
            "observation": "Reproduced failing tests: tests.test_repro::test_split_transaction_begin_deferred, tests.test_repro::test_split_transaction_begin_work",
            "reasoning": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
            "action": "apply_patch: sqlparse/engine/statement_splitter.py",
            "hypothesis": {
              "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
              "files": [
                "sqlparse/engine/statement_splitter.py"
              ],
              "evidence": [
                "sqlparse/engine/statement_splitter.py:L118",
                "sqlparse/engine/statement_splitter.py:L127",
                "sqlparse/engine/statement_splitter.py:L129"
              ]
            },
            "target_test": {
              "status": "completed",
              "outcomes": {
                "tests.test_repro::test_split_transaction_begin_deferred": "passed",
                "tests.test_repro::test_split_transaction_begin_work": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 0.037,
              "error": ""
            },
            "test_result": {
              "status": "completed",
              "outcomes": {
                "tests.test_cli::test_cli_main_empty": "passed",
                "tests.test_cli::test_parser_empty": "passed",
                "tests.test_cli::test_main_help": "passed",
                "tests.test_cli::test_valid_args": "passed",
                "tests.test_cli::test_invalid_choice": "passed",
                "tests.test_cli::test_invalid_args": "passed",
                "tests.test_cli::test_invalid_infile": "passed",
                "tests.test_cli::test_invalid_outfile": "passed",
                "tests.test_cli::test_stdout": "passed",
                "tests.test_cli::test_script": "passed",
                "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding": "passed",
                "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
                "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
                "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
                "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
                "tests.test_cli::test_cli_single_file_inplace": "passed",
                "tests.test_cli::test_cli_error_handling_continues": "passed",
                "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
                "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
                "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
                "tests.test_format.TestFormat::test_keywordcase": "passed",
                "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
                "tests.test_format.TestFormat::test_identifiercase": "passed",
                "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
                "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
                "tests.test_format.TestFormat::test_strip_comments_single": "passed",
                "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
                "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
                "tests.test_format.TestFormat::test_strip_ws": "passed",
                "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
                "tests.test_format.TestFormat::test_preserve_ws": "passed",
                "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
                "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
                "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
                "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
                "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
                "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
                "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
                "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
                "tests.test_format.TestFormatReindent::test_option": "passed",
                "tests.test_format.TestFormatReindent::test_stmts": "passed",
                "tests.test_format.TestFormatReindent::test_keywords": "passed",
                "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
                "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
                "tests.test_format.TestFormatReindent::test_where": "passed",
                "tests.test_format.TestFormatReindent::test_join": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
                "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
                "tests.test_format.TestFormatReindent::test_case": "passed",
                "tests.test_format.TestFormatReindent::test_case2": "passed",
                "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
                "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
                "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
                "tests.test_format.TestFormatReindent::test_insert_values": "passed",
                "tests.test_format.TestOutputFormat::test_python": "passed",
                "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
                "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
                "tests.test_format.TestOutputFormat::test_php": "passed",
                "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
                "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
                "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
                "tests.test_format.TestOutputFormat::test_sql": "passed",
                "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
                "tests.test_format::test_format_column_ordering": "passed",
                "tests.test_format::test_truncate_strings": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
                "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
                "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
                "tests.test_format::test_having_produces_newline": "passed",
                "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
                "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
                "tests.test_format::test_format_right_margin": "xfailed",
                "tests.test_format::test_format_json_ops": "passed",
                "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
                "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
                "tests.test_grouping::test_grouping_parenthesis": "passed",
                "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
                "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
                "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
                "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
                "tests.test_grouping::test_grouping_identifiers": "passed",
                "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
                "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
                "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
                "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
                "tests.test_grouping::test_grouping_identifier_invalid": "passed",
                "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
                "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
                "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
                "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
                "tests.test_grouping::test_grouping_identifier_function": "passed",
                "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
                "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
                "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
                "tests.test_grouping::test_grouping_identifier_list": "passed",
                "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
                "tests.test_grouping::test_grouping_identifier_list_case": "passed",
                "tests.test_grouping::test_grouping_identifier_list_other": "passed",
                "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
                "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
                "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
                "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
                "tests.test_grouping::test_grouping_where": "passed",
                "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
                "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
                "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
                "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
                "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
                "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
                "tests.test_grouping::test_grouping_alias": "passed",
                "tests.test_grouping::test_grouping_alias_case": "passed",
                "tests.test_grouping::test_grouping_alias_ctas": "passed",
                "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
                "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
                "tests.test_grouping::test_grouping_idlist_function": "passed",
                "tests.test_grouping::test_grouping_comparison_exclude": "passed",
                "tests.test_grouping::test_grouping_function": "passed",
                "tests.test_grouping::test_grouping_function_not_in": "passed",
                "tests.test_grouping::test_grouping_varchar": "passed",
                "tests.test_grouping::test_statement_get_type": "passed",
                "tests.test_grouping::test_identifier_with_operators": "passed",
                "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
                "tests.test_grouping::test_identifier_with_string_literals": "passed",
                "tests.test_grouping::test_identifier_consumes_ordering": "passed",
                "tests.test_grouping::test_comparison_with_keywords": "passed",
                "tests.test_grouping::test_comparison_with_floats": "passed",
                "tests.test_grouping::test_comparison_with_parenthesis": "passed",
                "tests.test_grouping::test_comparison_with_strings[=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[>]": "passed",
                "tests.test_grouping::test_comparison_with_strings[<]": "passed",
                "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
                "tests.test_grouping::test_like_and_ilike_comparison": "passed",
                "tests.test_grouping::test_comparison_with_functions": "passed",
                "tests.test_grouping::test_comparison_with_typed_literal": "passed",
                "tests.test_grouping::test_forloops[FOR]": "passed",
                "tests.test_grouping::test_forloops[FOREACH]": "passed",
                "tests.test_grouping::test_nested_for": "passed",
                "tests.test_grouping::test_begin": "passed",
                "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
                "tests.test_grouping::test_nested_begin": "passed",
                "tests.test_grouping::test_aliased_column_without_as": "passed",
                "tests.test_grouping::test_qualified_function": "passed",
                "tests.test_grouping::test_aliased_function_without_as": "passed",
                "tests.test_grouping::test_aliased_literal_without_as": "passed",
                "tests.test_grouping::test_grouping_as_cte": "passed",
                "tests.test_grouping::test_grouping_create_table": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
                "tests.test_parse::test_parse_tokenize": "passed",
                "tests.test_parse::test_parse_multistatement": "passed",
                "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
                "tests.test_parse::test_parse_within": "passed",
                "tests.test_parse::test_parse_child_of": "passed",
                "tests.test_parse::test_parse_has_ancestor": "passed",
                "tests.test_parse::test_parse_float[.5]": "passed",
                "tests.test_parse::test_parse_float[.51]": "passed",
                "tests.test_parse::test_parse_float[1.5]": "passed",
                "tests.test_parse::test_parse_float[12.5]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
                "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
                "tests.test_parse::test_parse_access_symbol": "passed",
                "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
                "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
                "tests.test_parse::test_parse_keyword_like_identifier": "passed",
                "tests.test_parse::test_parse_function_parameter": "passed",
                "tests.test_parse::test_parse_function_param_single_literal": "passed",
                "tests.test_parse::test_parse_nested_function": "passed",
                "tests.test_parse::test_parse_casted_params": "passed",
                "tests.test_parse::test_parse_div_operator": "passed",
                "tests.test_parse::test_quoted_identifier": "passed",
                "tests.test_parse::test_valid_identifier_names[foo]": "passed",
                "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
                "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
                "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
                "tests.test_parse::test_psql_quotation_marks": "passed",
                "tests.test_parse::test_double_precision_is_builtin": "passed",
                "tests.test_parse::test_placeholder[?]": "passed",
                "tests.test_parse::test_placeholder[:1]": "passed",
                "tests.test_parse::test_placeholder[:foo]": "passed",
                "tests.test_parse::test_placeholder[%s]": "passed",
                "tests.test_parse::test_placeholder[%(foo)s]": "passed",
                "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
                "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
                "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
                "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
                "tests.test_parse::test_single_quotes_are_strings": "passed",
                "tests.test_parse::test_double_quotes_are_identifiers": "passed",
                "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
                "tests.test_parse::test_sqlite_identifiers": "passed",
                "tests.test_parse::test_simple_1d_array_index": "passed",
                "tests.test_parse::test_2d_array_index": "passed",
                "tests.test_parse::test_array_index_function_result": "passed",
                "tests.test_parse::test_schema_qualified_array_index": "passed",
                "tests.test_parse::test_aliased_array_index": "passed",
                "tests.test_parse::test_array_literal": "passed",
                "tests.test_parse::test_typed_array_definition": "passed",
                "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
                "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
                "tests.test_parse::test_names_and_special_names[foo]": "passed",
                "tests.test_parse::test_names_and_special_names[@foo]": "passed",
                "tests.test_parse::test_names_and_special_names[#foo]": "passed",
                "tests.test_parse::test_names_and_special_names[##foo]": "passed",
                "tests.test_parse::test_get_token_at_offset": "passed",
                "tests.test_parse::test_pprint": "passed",
                "tests.test_parse::test_wildcard_multiplication": "passed",
                "tests.test_parse::test_stmt_tokens_parents": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
                "tests.test_parse::test_non_ascii": "passed",
                "tests.test_parse::test_get_real_name": "passed",
                "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
                "tests.test_parse::test_from_subquery": "passed",
                "tests.test_parse::test_parenthesis": "passed",
                "tests.test_parse::test_configurable_keywords": "passed",
                "tests.test_parse::test_regexp": "passed",
                "tests.test_parse::test_regexp_binary": "passed",
                "tests.test_parse::test_configurable_regex": "passed",
                "tests.test_parse::test_json_operators[->]": "passed",
                "tests.test_parse::test_json_operators[->>]": "passed",
                "tests.test_parse::test_json_operators[#>]": "passed",
                "tests.test_parse::test_json_operators[#>>]": "passed",
                "tests.test_parse::test_json_operators[@>]": "passed",
                "tests.test_parse::test_json_operators[<@]": "passed",
                "tests.test_parse::test_json_operators[||]": "passed",
                "tests.test_parse::test_json_operators[-]": "passed",
                "tests.test_parse::test_json_operators[#-]": "passed",
                "tests.test_regressions::test_issue9": "passed",
                "tests.test_regressions::test_issue13": "passed",
                "tests.test_regressions::test_issue26[--hello]": "passed",
                "tests.test_regressions::test_issue26[-- hello]": "passed",
                "tests.test_regressions::test_issue26[--hello\\n]": "passed",
                "tests.test_regressions::test_issue26[--]": "passed",
                "tests.test_regressions::test_issue26[--\\n]": "passed",
                "tests.test_regressions::test_issue34[create]": "passed",
                "tests.test_regressions::test_issue34[CREATE]": "passed",
                "tests.test_regressions::test_issue35": "passed",
                "tests.test_regressions::test_issue38": "passed",
                "tests.test_regressions::test_issue39": "passed",
                "tests.test_regressions::test_issue40": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue83": "passed",
                "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
                "tests.test_regressions::test_parse_sql_with_binary": "passed",
                "tests.test_regressions::test_dont_alias_keywords": "passed",
                "tests.test_regressions::test_format_accepts_encoding": "passed",
                "tests.test_regressions::test_stream": "passed",
                "tests.test_regressions::test_issue90": "passed",
                "tests.test_regressions::test_except_formatting": "passed",
                "tests.test_regressions::test_null_with_as": "passed",
                "tests.test_regressions::test_issue190_open_file": "passed",
                "tests.test_regressions::test_issue193_splitting_function": "passed",
                "tests.test_regressions::test_issue194_splitting_function": "passed",
                "tests.test_regressions::test_issue186_get_type": "passed",
                "tests.test_regressions::test_issue212_py2unicode": "passed",
                "tests.test_regressions::test_issue213_leadingws": "passed",
                "tests.test_regressions::test_issue227_gettype_cte": "passed",
                "tests.test_regressions::test_issue207_runaway_format": "passed",
                "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
                "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
                "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
                "tests.test_regressions::test_issue315_utf8_by_default": "passed",
                "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
                "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
                "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
                "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
                "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
                "tests.test_regressions::test_issue485_split_multi": "passed",
                "tests.test_regressions::test_issue489_tzcasts": "passed",
                "tests.test_regressions::test_issue562_tzcasts": "passed",
                "tests.test_regressions::test_as_in_parentheses_indents": "passed",
                "tests.test_regressions::test_format_invalid_where_clause": "passed",
                "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
                "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
                "tests.test_regressions::test_copy_issue672": "passed",
                "tests.test_regressions::test_primary_key_issue740": "passed",
                "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
                "tests.test_regressions::test_materialized_view_issue752": "passed",
                "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
                "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
                "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
                "tests.test_regressions::test_max_recursion": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
                "tests.test_repro::test_split_transaction_begin_deferred": "passed",
                "tests.test_repro::test_split_transaction_begin_work": "passed",
                "tests.test_split::test_split_semicolon": "passed",
                "tests.test_split::test_split_backslash": "passed",
                "tests.test_split::test_split_create_function[function.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
                "tests.test_split::test_split_dashcomments": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
                "tests.test_split::test_split_begintag": "passed",
                "tests.test_split::test_split_begintag_2": "passed",
                "tests.test_split::test_split_dropif": "passed",
                "tests.test_split::test_split_comment_with_umlaut": "passed",
                "tests.test_split::test_split_comment_end_of_line": "passed",
                "tests.test_split::test_split_casewhen": "passed",
                "tests.test_split::test_split_casewhen_procedure": "passed",
                "tests.test_split::test_split_cursor_declare": "passed",
                "tests.test_split::test_split_if_function": "passed",
                "tests.test_split::test_split_stream": "passed",
                "tests.test_split::test_split_encoding_parsestream": "passed",
                "tests.test_split::test_split_unicode_parsestream": "passed",
                "tests.test_split::test_split_simple": "passed",
                "tests.test_split::test_split_ignores_empty_newlines": "passed",
                "tests.test_split::test_split_quotes_with_new_line": "passed",
                "tests.test_split::test_split_mysql_handler_for": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
                "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
                "tests.test_split::test_split_strip_semicolon_procedure": "passed",
                "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
                "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
                "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
                "tests.test_split::test_split_multiple_case_in_begin": "passed",
                "tests.test_split::test_split_if_exists_in_begin_end": "passed",
                "tests.test_split::test_split_begin_end_semicolons": "passed",
                "tests.test_split::test_split_begin_end_procedure": "passed",
                "tests.test_split::test_split_begin_transaction": "passed",
                "tests.test_split::test_split_begin_transaction_formatted": "passed",
                "tests.test_split::test_split_anonymous_begin_end_for": "passed",
                "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
                "tests.test_split::test_split_for_update_in_begin_end": "passed",
                "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
                "tests.test_split::test_split_procedural_case_end_case": "passed",
                "tests.test_split::test_split_standalone_for_update": "passed",
                "tests.test_tokenize::test_tokenize_simple": "passed",
                "tests.test_tokenize::test_tokenize_backticks": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
                "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
                "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
                "tests.test_tokenize::test_token_str": "passed",
                "tests.test_tokenize::test_token_repr": "passed",
                "tests.test_tokenize::test_token_flatten": "passed",
                "tests.test_tokenize::test_tokenlist_repr": "passed",
                "tests.test_tokenize::test_single_quotes": "passed",
                "tests.test_tokenize::test_tokenlist_first": "passed",
                "tests.test_tokenize::test_tokenlist_token_matching": "passed",
                "tests.test_tokenize::test_stream_simple": "passed",
                "tests.test_tokenize::test_stream_error": "passed",
                "tests.test_tokenize::test_parse_join[JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
                "tests.test_tokenize::test_parse_union": "passed",
                "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
                "tests.test_tokenize::test_parse_order[ASC]": "passed",
                "tests.test_tokenize::test_parse_order[DESC]": "passed",
                "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
                "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
                "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
                "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
                "tests.test_tokenize::test_parse_group_by": "passed",
                "tests.test_tokenize::test_parse_order_by": "passed",
                "tests.test_tokenize::test_parse_window_as": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
                "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
                "tests.test_tokenize::test_cli_commands": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
                "tests.test_utils::test_remove_quotes[None-None]": "passed",
                "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
                "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
                "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 1.6,
              "error": ""
            },
            "regressions": [],
            "error": ""
          }
        ],
        "rejected_hypotheses": [],
        "next_steps": [
          "Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc."
        ],
        "size_justification": "",
        "baseline": {
          "tests.test_cli::test_cli_main_empty": "passed",
          "tests.test_cli::test_parser_empty": "passed",
          "tests.test_cli::test_main_help": "passed",
          "tests.test_cli::test_valid_args": "passed",
          "tests.test_cli::test_invalid_choice": "passed",
          "tests.test_cli::test_invalid_args": "passed",
          "tests.test_cli::test_invalid_infile": "passed",
          "tests.test_cli::test_invalid_outfile": "passed",
          "tests.test_cli::test_stdout": "passed",
          "tests.test_cli::test_script": "passed",
          "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
          "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
          "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
          "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
          "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
          "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
          "tests.test_cli::test_encoding": "passed",
          "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
          "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
          "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
          "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
          "tests.test_cli::test_cli_single_file_inplace": "passed",
          "tests.test_cli::test_cli_error_handling_continues": "passed",
          "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
          "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
          "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
          "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
          "tests.test_format.TestFormat::test_keywordcase": "passed",
          "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
          "tests.test_format.TestFormat::test_identifiercase": "passed",
          "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
          "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
          "tests.test_format.TestFormat::test_strip_comments_single": "passed",
          "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
          "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
          "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
          "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
          "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
          "tests.test_format.TestFormat::test_strip_ws": "passed",
          "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
          "tests.test_format.TestFormat::test_preserve_ws": "passed",
          "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
          "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
          "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
          "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
          "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
          "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
          "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
          "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
          "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
          "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
          "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
          "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
          "tests.test_format.TestFormatReindent::test_option": "passed",
          "tests.test_format.TestFormatReindent::test_stmts": "passed",
          "tests.test_format.TestFormatReindent::test_keywords": "passed",
          "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
          "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
          "tests.test_format.TestFormatReindent::test_where": "passed",
          "tests.test_format.TestFormatReindent::test_join": "passed",
          "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
          "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
          "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
          "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
          "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
          "tests.test_format.TestFormatReindent::test_case": "passed",
          "tests.test_format.TestFormatReindent::test_case2": "passed",
          "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
          "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
          "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
          "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
          "tests.test_format.TestFormatReindent::test_insert_values": "passed",
          "tests.test_format.TestOutputFormat::test_python": "passed",
          "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
          "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
          "tests.test_format.TestOutputFormat::test_php": "passed",
          "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
          "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
          "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
          "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
          "tests.test_format.TestOutputFormat::test_sql": "passed",
          "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
          "tests.test_format::test_format_column_ordering": "passed",
          "tests.test_format::test_truncate_strings": "passed",
          "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
          "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
          "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
          "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
          "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
          "tests.test_format::test_having_produces_newline": "passed",
          "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
          "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
          "tests.test_format::test_format_right_margin": "xfailed",
          "tests.test_format::test_format_json_ops": "passed",
          "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
          "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
          "tests.test_grouping::test_grouping_parenthesis": "passed",
          "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
          "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
          "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
          "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
          "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
          "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
          "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
          "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
          "tests.test_grouping::test_grouping_identifiers": "passed",
          "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
          "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
          "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
          "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
          "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
          "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
          "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
          "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
          "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
          "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
          "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
          "tests.test_grouping::test_grouping_identifier_invalid": "passed",
          "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
          "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
          "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
          "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
          "tests.test_grouping::test_grouping_identifier_function": "passed",
          "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
          "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
          "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
          "tests.test_grouping::test_grouping_identifier_list": "passed",
          "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
          "tests.test_grouping::test_grouping_identifier_list_case": "passed",
          "tests.test_grouping::test_grouping_identifier_list_other": "passed",
          "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
          "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
          "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
          "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
          "tests.test_grouping::test_grouping_where": "passed",
          "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
          "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
          "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
          "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
          "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
          "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
          "tests.test_grouping::test_grouping_alias": "passed",
          "tests.test_grouping::test_grouping_alias_case": "passed",
          "tests.test_grouping::test_grouping_alias_ctas": "passed",
          "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
          "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
          "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
          "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
          "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
          "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
          "tests.test_grouping::test_grouping_idlist_function": "passed",
          "tests.test_grouping::test_grouping_comparison_exclude": "passed",
          "tests.test_grouping::test_grouping_function": "passed",
          "tests.test_grouping::test_grouping_function_not_in": "passed",
          "tests.test_grouping::test_grouping_varchar": "passed",
          "tests.test_grouping::test_statement_get_type": "passed",
          "tests.test_grouping::test_identifier_with_operators": "passed",
          "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
          "tests.test_grouping::test_identifier_with_string_literals": "passed",
          "tests.test_grouping::test_identifier_consumes_ordering": "passed",
          "tests.test_grouping::test_comparison_with_keywords": "passed",
          "tests.test_grouping::test_comparison_with_floats": "passed",
          "tests.test_grouping::test_comparison_with_parenthesis": "passed",
          "tests.test_grouping::test_comparison_with_strings[=]": "passed",
          "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
          "tests.test_grouping::test_comparison_with_strings[>]": "passed",
          "tests.test_grouping::test_comparison_with_strings[<]": "passed",
          "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
          "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
          "tests.test_grouping::test_comparison_with_strings[~]": "passed",
          "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
          "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
          "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
          "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
          "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
          "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
          "tests.test_grouping::test_like_and_ilike_comparison": "passed",
          "tests.test_grouping::test_comparison_with_functions": "passed",
          "tests.test_grouping::test_comparison_with_typed_literal": "passed",
          "tests.test_grouping::test_forloops[FOR]": "passed",
          "tests.test_grouping::test_forloops[FOREACH]": "passed",
          "tests.test_grouping::test_nested_for": "passed",
          "tests.test_grouping::test_begin": "passed",
          "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
          "tests.test_grouping::test_nested_begin": "passed",
          "tests.test_grouping::test_aliased_column_without_as": "passed",
          "tests.test_grouping::test_qualified_function": "passed",
          "tests.test_grouping::test_aliased_function_without_as": "passed",
          "tests.test_grouping::test_aliased_literal_without_as": "passed",
          "tests.test_grouping::test_grouping_as_cte": "passed",
          "tests.test_grouping::test_grouping_create_table": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
          "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
          "tests.test_parse::test_parse_tokenize": "passed",
          "tests.test_parse::test_parse_multistatement": "passed",
          "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
          "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
          "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
          "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
          "tests.test_parse::test_parse_within": "passed",
          "tests.test_parse::test_parse_child_of": "passed",
          "tests.test_parse::test_parse_has_ancestor": "passed",
          "tests.test_parse::test_parse_float[.5]": "passed",
          "tests.test_parse::test_parse_float[.51]": "passed",
          "tests.test_parse::test_parse_float[1.5]": "passed",
          "tests.test_parse::test_parse_float[12.5]": "passed",
          "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
          "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
          "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
          "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
          "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
          "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
          "tests.test_parse::test_parse_access_symbol": "passed",
          "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
          "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
          "tests.test_parse::test_parse_keyword_like_identifier": "passed",
          "tests.test_parse::test_parse_function_parameter": "passed",
          "tests.test_parse::test_parse_function_param_single_literal": "passed",
          "tests.test_parse::test_parse_nested_function": "passed",
          "tests.test_parse::test_parse_casted_params": "passed",
          "tests.test_parse::test_parse_div_operator": "passed",
          "tests.test_parse::test_quoted_identifier": "passed",
          "tests.test_parse::test_valid_identifier_names[foo]": "passed",
          "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
          "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
          "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
          "tests.test_parse::test_psql_quotation_marks": "passed",
          "tests.test_parse::test_double_precision_is_builtin": "passed",
          "tests.test_parse::test_placeholder[?]": "passed",
          "tests.test_parse::test_placeholder[:1]": "passed",
          "tests.test_parse::test_placeholder[:foo]": "passed",
          "tests.test_parse::test_placeholder[%s]": "passed",
          "tests.test_parse::test_placeholder[%(foo)s]": "passed",
          "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
          "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
          "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
          "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
          "tests.test_parse::test_single_quotes_are_strings": "passed",
          "tests.test_parse::test_double_quotes_are_identifiers": "passed",
          "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
          "tests.test_parse::test_sqlite_identifiers": "passed",
          "tests.test_parse::test_simple_1d_array_index": "passed",
          "tests.test_parse::test_2d_array_index": "passed",
          "tests.test_parse::test_array_index_function_result": "passed",
          "tests.test_parse::test_schema_qualified_array_index": "passed",
          "tests.test_parse::test_aliased_array_index": "passed",
          "tests.test_parse::test_array_literal": "passed",
          "tests.test_parse::test_typed_array_definition": "passed",
          "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
          "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
          "tests.test_parse::test_names_and_special_names[foo]": "passed",
          "tests.test_parse::test_names_and_special_names[@foo]": "passed",
          "tests.test_parse::test_names_and_special_names[#foo]": "passed",
          "tests.test_parse::test_names_and_special_names[##foo]": "passed",
          "tests.test_parse::test_get_token_at_offset": "passed",
          "tests.test_parse::test_pprint": "passed",
          "tests.test_parse::test_wildcard_multiplication": "passed",
          "tests.test_parse::test_stmt_tokens_parents": "passed",
          "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
          "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
          "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
          "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
          "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
          "tests.test_parse::test_non_ascii": "passed",
          "tests.test_parse::test_get_real_name": "passed",
          "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
          "tests.test_parse::test_from_subquery": "passed",
          "tests.test_parse::test_parenthesis": "passed",
          "tests.test_parse::test_configurable_keywords": "passed",
          "tests.test_parse::test_regexp": "passed",
          "tests.test_parse::test_regexp_binary": "passed",
          "tests.test_parse::test_configurable_regex": "passed",
          "tests.test_parse::test_json_operators[->]": "passed",
          "tests.test_parse::test_json_operators[->>]": "passed",
          "tests.test_parse::test_json_operators[#>]": "passed",
          "tests.test_parse::test_json_operators[#>>]": "passed",
          "tests.test_parse::test_json_operators[@>]": "passed",
          "tests.test_parse::test_json_operators[<@]": "passed",
          "tests.test_parse::test_json_operators[||]": "passed",
          "tests.test_parse::test_json_operators[-]": "passed",
          "tests.test_parse::test_json_operators[#-]": "passed",
          "tests.test_regressions::test_issue9": "passed",
          "tests.test_regressions::test_issue13": "passed",
          "tests.test_regressions::test_issue26[--hello]": "passed",
          "tests.test_regressions::test_issue26[-- hello]": "passed",
          "tests.test_regressions::test_issue26[--hello\\n]": "passed",
          "tests.test_regressions::test_issue26[--]": "passed",
          "tests.test_regressions::test_issue26[--\\n]": "passed",
          "tests.test_regressions::test_issue34[create]": "passed",
          "tests.test_regressions::test_issue34[CREATE]": "passed",
          "tests.test_regressions::test_issue35": "passed",
          "tests.test_regressions::test_issue38": "passed",
          "tests.test_regressions::test_issue39": "passed",
          "tests.test_regressions::test_issue40": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
          "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
          "tests.test_regressions::test_issue83": "passed",
          "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
          "tests.test_regressions::test_parse_sql_with_binary": "passed",
          "tests.test_regressions::test_dont_alias_keywords": "passed",
          "tests.test_regressions::test_format_accepts_encoding": "passed",
          "tests.test_regressions::test_stream": "passed",
          "tests.test_regressions::test_issue90": "passed",
          "tests.test_regressions::test_except_formatting": "passed",
          "tests.test_regressions::test_null_with_as": "passed",
          "tests.test_regressions::test_issue190_open_file": "passed",
          "tests.test_regressions::test_issue193_splitting_function": "passed",
          "tests.test_regressions::test_issue194_splitting_function": "passed",
          "tests.test_regressions::test_issue186_get_type": "passed",
          "tests.test_regressions::test_issue212_py2unicode": "passed",
          "tests.test_regressions::test_issue213_leadingws": "passed",
          "tests.test_regressions::test_issue227_gettype_cte": "passed",
          "tests.test_regressions::test_issue207_runaway_format": "passed",
          "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
          "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
          "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
          "tests.test_regressions::test_issue315_utf8_by_default": "passed",
          "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
          "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
          "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
          "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
          "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
          "tests.test_regressions::test_issue485_split_multi": "passed",
          "tests.test_regressions::test_issue489_tzcasts": "passed",
          "tests.test_regressions::test_issue562_tzcasts": "passed",
          "tests.test_regressions::test_as_in_parentheses_indents": "passed",
          "tests.test_regressions::test_format_invalid_where_clause": "passed",
          "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
          "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
          "tests.test_regressions::test_copy_issue672": "passed",
          "tests.test_regressions::test_primary_key_issue740": "passed",
          "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
          "tests.test_regressions::test_materialized_view_issue752": "passed",
          "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
          "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
          "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
          "tests.test_regressions::test_max_recursion": "passed",
          "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
          "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
          "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
          "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
          "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
          "tests.test_split::test_split_semicolon": "passed",
          "tests.test_split::test_split_backslash": "passed",
          "tests.test_split::test_split_create_function[function.sql]": "passed",
          "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
          "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
          "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
          "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
          "tests.test_split::test_split_dashcomments": "passed",
          "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
          "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
          "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
          "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
          "tests.test_split::test_split_begintag": "passed",
          "tests.test_split::test_split_begintag_2": "passed",
          "tests.test_split::test_split_dropif": "passed",
          "tests.test_split::test_split_comment_with_umlaut": "passed",
          "tests.test_split::test_split_comment_end_of_line": "passed",
          "tests.test_split::test_split_casewhen": "passed",
          "tests.test_split::test_split_casewhen_procedure": "passed",
          "tests.test_split::test_split_cursor_declare": "passed",
          "tests.test_split::test_split_if_function": "passed",
          "tests.test_split::test_split_stream": "passed",
          "tests.test_split::test_split_encoding_parsestream": "passed",
          "tests.test_split::test_split_unicode_parsestream": "passed",
          "tests.test_split::test_split_simple": "passed",
          "tests.test_split::test_split_ignores_empty_newlines": "passed",
          "tests.test_split::test_split_quotes_with_new_line": "passed",
          "tests.test_split::test_split_mysql_handler_for": "passed",
          "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
          "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
          "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
          "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
          "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
          "tests.test_split::test_split_strip_semicolon_procedure": "passed",
          "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
          "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
          "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
          "tests.test_split::test_split_multiple_case_in_begin": "passed",
          "tests.test_split::test_split_if_exists_in_begin_end": "passed",
          "tests.test_split::test_split_begin_end_semicolons": "passed",
          "tests.test_split::test_split_begin_end_procedure": "passed",
          "tests.test_split::test_split_begin_transaction": "passed",
          "tests.test_split::test_split_begin_transaction_formatted": "passed",
          "tests.test_split::test_split_anonymous_begin_end_for": "passed",
          "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
          "tests.test_split::test_split_for_update_in_begin_end": "passed",
          "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
          "tests.test_split::test_split_procedural_case_end_case": "passed",
          "tests.test_split::test_split_standalone_for_update": "passed",
          "tests.test_tokenize::test_tokenize_simple": "passed",
          "tests.test_tokenize::test_tokenize_backticks": "passed",
          "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
          "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
          "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
          "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
          "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
          "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
          "tests.test_tokenize::test_token_str": "passed",
          "tests.test_tokenize::test_token_repr": "passed",
          "tests.test_tokenize::test_token_flatten": "passed",
          "tests.test_tokenize::test_tokenlist_repr": "passed",
          "tests.test_tokenize::test_single_quotes": "passed",
          "tests.test_tokenize::test_tokenlist_first": "passed",
          "tests.test_tokenize::test_tokenlist_token_matching": "passed",
          "tests.test_tokenize::test_stream_simple": "passed",
          "tests.test_tokenize::test_stream_error": "passed",
          "tests.test_tokenize::test_parse_join[JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
          "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
          "tests.test_tokenize::test_parse_union": "passed",
          "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
          "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
          "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
          "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
          "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
          "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
          "tests.test_tokenize::test_parse_order[ASC]": "passed",
          "tests.test_tokenize::test_parse_order[DESC]": "passed",
          "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
          "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
          "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
          "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
          "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
          "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
          "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
          "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
          "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
          "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
          "tests.test_tokenize::test_parse_group_by": "passed",
          "tests.test_tokenize::test_parse_order_by": "passed",
          "tests.test_tokenize::test_parse_window_as": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
          "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
          "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
          "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
          "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
          "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
          "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
          "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
          "tests.test_tokenize::test_cli_commands": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
          "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
          "tests.test_utils::test_remove_quotes[None-None]": "passed",
          "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
          "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
          "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
          "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
          "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
          "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
          "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
        },
        "reproduction": {
          "status": "completed",
          "outcomes": {
            "tests.test_repro::test_split_transaction_begin_deferred": "failed",
            "tests.test_repro::test_split_transaction_begin_work": "failed"
          },
          "failures": [
            "tests.test_repro::test_split_transaction_begin_deferred: AssertionError: assert ['BEGIN DEFER...(1); COMMIT;'] == ['BEGIN DEFER...;', 'COMMIT;']\n  \n  At index 0 diff: 'BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;' != 'BEGIN DEFERRED;'\n  Right contains 2 more items, first extra item: 'INSERT INTO users VALUES (1);'\n  Use -v to get more diff",
            "tests.test_repro::test_split_transaction_begin_work: AssertionError: assert ['BEGIN WORK; SELECT 1;'] == ['BEGIN WORK;', 'SELECT 1;']\n  \n  At index 0 diff: 'BEGIN WORK; SELECT 1;' != 'BEGIN WORK;'\n  Right contains one more item: 'SELECT 1;'\n  Use -v to get more diff"
          ],
          "failure_details": {
            "tests.test_repro::test_split_transaction_begin_deferred": "def test_split_transaction_begin_deferred():\n        \"\"\"\n        Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting\n        BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.\n        \"\"\"\n        sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\n        expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']\n        stmts = sqlparse.split(sql)\n    \n        # We normalize whitespace for comparison if necessary, but split() usually preserves it.\n        # The issue report shows exact strings.\n>       assert stmts == expected\nE       AssertionError: assert ['BEGIN DEFER...(1); COMMIT;'] == ['BEGIN DEFER...;', 'COMMIT;']\nE         \nE         At index 0 diff: 'BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;' != 'BEGIN DEFERRED;'\nE         Right contains 2 more items, first extra item: 'INSERT INTO users VALUES (1);'\nE         Use -v to get more diff\n\ntests/test_repro.py:14: AssertionError",
            "tests.test_repro::test_split_transaction_begin_work": "def test_split_transaction_begin_work():\n        \"\"\"\n        Additional check for BEGIN WORK;\n        \"\"\"\n        sql = \"BEGIN WORK; SELECT 1;\"\n        expected = ['BEGIN WORK;', 'SELECT 1;']\n        stmts = sqlparse.split(sql)\n>       assert stmts == expected\nE       AssertionError: assert ['BEGIN WORK; SELECT 1;'] == ['BEGIN WORK;', 'SELECT 1;']\nE         \nE         At index 0 diff: 'BEGIN WORK; SELECT 1;' != 'BEGIN WORK;'\nE         Right contains one more item: 'SELECT 1;'\nE         Use -v to get more diff\n\ntests/test_repro.py:23: AssertionError"
          },
          "source_locations": [],
          "duration": 0.045,
          "error": "pytest exit code 1"
        },
        "reproduction_tests": [
          "tests/test_repro.py"
        ],
        "target_test": {
          "status": "completed",
          "outcomes": {
            "tests.test_repro::test_split_transaction_begin_deferred": "passed",
            "tests.test_repro::test_split_transaction_begin_work": "passed"
          },
          "failures": [],
          "failure_details": {},
          "source_locations": [],
          "duration": 0.037,
          "error": ""
        },
        "full_suite": {
          "status": "completed",
          "outcomes": {
            "tests.test_cli::test_cli_main_empty": "passed",
            "tests.test_cli::test_parser_empty": "passed",
            "tests.test_cli::test_main_help": "passed",
            "tests.test_cli::test_valid_args": "passed",
            "tests.test_cli::test_invalid_choice": "passed",
            "tests.test_cli::test_invalid_args": "passed",
            "tests.test_cli::test_invalid_infile": "passed",
            "tests.test_cli::test_invalid_outfile": "passed",
            "tests.test_cli::test_stdout": "passed",
            "tests.test_cli::test_script": "passed",
            "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
            "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
            "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
            "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
            "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
            "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
            "tests.test_cli::test_encoding": "passed",
            "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
            "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
            "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
            "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
            "tests.test_cli::test_cli_single_file_inplace": "passed",
            "tests.test_cli::test_cli_error_handling_continues": "passed",
            "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
            "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
            "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
            "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
            "tests.test_format.TestFormat::test_keywordcase": "passed",
            "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
            "tests.test_format.TestFormat::test_identifiercase": "passed",
            "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
            "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
            "tests.test_format.TestFormat::test_strip_comments_single": "passed",
            "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
            "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
            "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
            "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
            "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
            "tests.test_format.TestFormat::test_strip_ws": "passed",
            "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
            "tests.test_format.TestFormat::test_preserve_ws": "passed",
            "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
            "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
            "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
            "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
            "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
            "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
            "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
            "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
            "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
            "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
            "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
            "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
            "tests.test_format.TestFormatReindent::test_option": "passed",
            "tests.test_format.TestFormatReindent::test_stmts": "passed",
            "tests.test_format.TestFormatReindent::test_keywords": "passed",
            "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
            "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
            "tests.test_format.TestFormatReindent::test_where": "passed",
            "tests.test_format.TestFormatReindent::test_join": "passed",
            "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
            "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
            "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
            "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
            "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
            "tests.test_format.TestFormatReindent::test_case": "passed",
            "tests.test_format.TestFormatReindent::test_case2": "passed",
            "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
            "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
            "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
            "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
            "tests.test_format.TestFormatReindent::test_insert_values": "passed",
            "tests.test_format.TestOutputFormat::test_python": "passed",
            "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
            "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
            "tests.test_format.TestOutputFormat::test_php": "passed",
            "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
            "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
            "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
            "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
            "tests.test_format.TestOutputFormat::test_sql": "passed",
            "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
            "tests.test_format::test_format_column_ordering": "passed",
            "tests.test_format::test_truncate_strings": "passed",
            "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
            "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
            "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
            "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
            "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
            "tests.test_format::test_having_produces_newline": "passed",
            "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
            "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
            "tests.test_format::test_format_right_margin": "xfailed",
            "tests.test_format::test_format_json_ops": "passed",
            "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
            "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
            "tests.test_grouping::test_grouping_parenthesis": "passed",
            "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
            "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
            "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
            "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
            "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
            "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
            "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
            "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
            "tests.test_grouping::test_grouping_identifiers": "passed",
            "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
            "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
            "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
            "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
            "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
            "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
            "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
            "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
            "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
            "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
            "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
            "tests.test_grouping::test_grouping_identifier_invalid": "passed",
            "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
            "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
            "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
            "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
            "tests.test_grouping::test_grouping_identifier_function": "passed",
            "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
            "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
            "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
            "tests.test_grouping::test_grouping_identifier_list": "passed",
            "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
            "tests.test_grouping::test_grouping_identifier_list_case": "passed",
            "tests.test_grouping::test_grouping_identifier_list_other": "passed",
            "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
            "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
            "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
            "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
            "tests.test_grouping::test_grouping_where": "passed",
            "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
            "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
            "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
            "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
            "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
            "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
            "tests.test_grouping::test_grouping_alias": "passed",
            "tests.test_grouping::test_grouping_alias_case": "passed",
            "tests.test_grouping::test_grouping_alias_ctas": "passed",
            "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
            "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
            "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
            "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
            "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
            "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
            "tests.test_grouping::test_grouping_idlist_function": "passed",
            "tests.test_grouping::test_grouping_comparison_exclude": "passed",
            "tests.test_grouping::test_grouping_function": "passed",
            "tests.test_grouping::test_grouping_function_not_in": "passed",
            "tests.test_grouping::test_grouping_varchar": "passed",
            "tests.test_grouping::test_statement_get_type": "passed",
            "tests.test_grouping::test_identifier_with_operators": "passed",
            "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
            "tests.test_grouping::test_identifier_with_string_literals": "passed",
            "tests.test_grouping::test_identifier_consumes_ordering": "passed",
            "tests.test_grouping::test_comparison_with_keywords": "passed",
            "tests.test_grouping::test_comparison_with_floats": "passed",
            "tests.test_grouping::test_comparison_with_parenthesis": "passed",
            "tests.test_grouping::test_comparison_with_strings[=]": "passed",
            "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
            "tests.test_grouping::test_comparison_with_strings[>]": "passed",
            "tests.test_grouping::test_comparison_with_strings[<]": "passed",
            "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
            "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
            "tests.test_grouping::test_comparison_with_strings[~]": "passed",
            "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
            "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
            "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
            "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
            "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
            "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
            "tests.test_grouping::test_like_and_ilike_comparison": "passed",
            "tests.test_grouping::test_comparison_with_functions": "passed",
            "tests.test_grouping::test_comparison_with_typed_literal": "passed",
            "tests.test_grouping::test_forloops[FOR]": "passed",
            "tests.test_grouping::test_forloops[FOREACH]": "passed",
            "tests.test_grouping::test_nested_for": "passed",
            "tests.test_grouping::test_begin": "passed",
            "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
            "tests.test_grouping::test_nested_begin": "passed",
            "tests.test_grouping::test_aliased_column_without_as": "passed",
            "tests.test_grouping::test_qualified_function": "passed",
            "tests.test_grouping::test_aliased_function_without_as": "passed",
            "tests.test_grouping::test_aliased_literal_without_as": "passed",
            "tests.test_grouping::test_grouping_as_cte": "passed",
            "tests.test_grouping::test_grouping_create_table": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
            "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
            "tests.test_parse::test_parse_tokenize": "passed",
            "tests.test_parse::test_parse_multistatement": "passed",
            "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
            "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
            "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
            "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
            "tests.test_parse::test_parse_within": "passed",
            "tests.test_parse::test_parse_child_of": "passed",
            "tests.test_parse::test_parse_has_ancestor": "passed",
            "tests.test_parse::test_parse_float[.5]": "passed",
            "tests.test_parse::test_parse_float[.51]": "passed",
            "tests.test_parse::test_parse_float[1.5]": "passed",
            "tests.test_parse::test_parse_float[12.5]": "passed",
            "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
            "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
            "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
            "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
            "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
            "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
            "tests.test_parse::test_parse_access_symbol": "passed",
            "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
            "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
            "tests.test_parse::test_parse_keyword_like_identifier": "passed",
            "tests.test_parse::test_parse_function_parameter": "passed",
            "tests.test_parse::test_parse_function_param_single_literal": "passed",
            "tests.test_parse::test_parse_nested_function": "passed",
            "tests.test_parse::test_parse_casted_params": "passed",
            "tests.test_parse::test_parse_div_operator": "passed",
            "tests.test_parse::test_quoted_identifier": "passed",
            "tests.test_parse::test_valid_identifier_names[foo]": "passed",
            "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
            "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
            "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
            "tests.test_parse::test_psql_quotation_marks": "passed",
            "tests.test_parse::test_double_precision_is_builtin": "passed",
            "tests.test_parse::test_placeholder[?]": "passed",
            "tests.test_parse::test_placeholder[:1]": "passed",
            "tests.test_parse::test_placeholder[:foo]": "passed",
            "tests.test_parse::test_placeholder[%s]": "passed",
            "tests.test_parse::test_placeholder[%(foo)s]": "passed",
            "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
            "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
            "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
            "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
            "tests.test_parse::test_single_quotes_are_strings": "passed",
            "tests.test_parse::test_double_quotes_are_identifiers": "passed",
            "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
            "tests.test_parse::test_sqlite_identifiers": "passed",
            "tests.test_parse::test_simple_1d_array_index": "passed",
            "tests.test_parse::test_2d_array_index": "passed",
            "tests.test_parse::test_array_index_function_result": "passed",
            "tests.test_parse::test_schema_qualified_array_index": "passed",
            "tests.test_parse::test_aliased_array_index": "passed",
            "tests.test_parse::test_array_literal": "passed",
            "tests.test_parse::test_typed_array_definition": "passed",
            "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
            "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
            "tests.test_parse::test_names_and_special_names[foo]": "passed",
            "tests.test_parse::test_names_and_special_names[@foo]": "passed",
            "tests.test_parse::test_names_and_special_names[#foo]": "passed",
            "tests.test_parse::test_names_and_special_names[##foo]": "passed",
            "tests.test_parse::test_get_token_at_offset": "passed",
            "tests.test_parse::test_pprint": "passed",
            "tests.test_parse::test_wildcard_multiplication": "passed",
            "tests.test_parse::test_stmt_tokens_parents": "passed",
            "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
            "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
            "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
            "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
            "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
            "tests.test_parse::test_non_ascii": "passed",
            "tests.test_parse::test_get_real_name": "passed",
            "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
            "tests.test_parse::test_from_subquery": "passed",
            "tests.test_parse::test_parenthesis": "passed",
            "tests.test_parse::test_configurable_keywords": "passed",
            "tests.test_parse::test_regexp": "passed",
            "tests.test_parse::test_regexp_binary": "passed",
            "tests.test_parse::test_configurable_regex": "passed",
            "tests.test_parse::test_json_operators[->]": "passed",
            "tests.test_parse::test_json_operators[->>]": "passed",
            "tests.test_parse::test_json_operators[#>]": "passed",
            "tests.test_parse::test_json_operators[#>>]": "passed",
            "tests.test_parse::test_json_operators[@>]": "passed",
            "tests.test_parse::test_json_operators[<@]": "passed",
            "tests.test_parse::test_json_operators[||]": "passed",
            "tests.test_parse::test_json_operators[-]": "passed",
            "tests.test_parse::test_json_operators[#-]": "passed",
            "tests.test_regressions::test_issue9": "passed",
            "tests.test_regressions::test_issue13": "passed",
            "tests.test_regressions::test_issue26[--hello]": "passed",
            "tests.test_regressions::test_issue26[-- hello]": "passed",
            "tests.test_regressions::test_issue26[--hello\\n]": "passed",
            "tests.test_regressions::test_issue26[--]": "passed",
            "tests.test_regressions::test_issue26[--\\n]": "passed",
            "tests.test_regressions::test_issue34[create]": "passed",
            "tests.test_regressions::test_issue34[CREATE]": "passed",
            "tests.test_regressions::test_issue35": "passed",
            "tests.test_regressions::test_issue38": "passed",
            "tests.test_regressions::test_issue39": "passed",
            "tests.test_regressions::test_issue40": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
            "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
            "tests.test_regressions::test_issue83": "passed",
            "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
            "tests.test_regressions::test_parse_sql_with_binary": "passed",
            "tests.test_regressions::test_dont_alias_keywords": "passed",
            "tests.test_regressions::test_format_accepts_encoding": "passed",
            "tests.test_regressions::test_stream": "passed",
            "tests.test_regressions::test_issue90": "passed",
            "tests.test_regressions::test_except_formatting": "passed",
            "tests.test_regressions::test_null_with_as": "passed",
            "tests.test_regressions::test_issue190_open_file": "passed",
            "tests.test_regressions::test_issue193_splitting_function": "passed",
            "tests.test_regressions::test_issue194_splitting_function": "passed",
            "tests.test_regressions::test_issue186_get_type": "passed",
            "tests.test_regressions::test_issue212_py2unicode": "passed",
            "tests.test_regressions::test_issue213_leadingws": "passed",
            "tests.test_regressions::test_issue227_gettype_cte": "passed",
            "tests.test_regressions::test_issue207_runaway_format": "passed",
            "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
            "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
            "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
            "tests.test_regressions::test_issue315_utf8_by_default": "passed",
            "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
            "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
            "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
            "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
            "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
            "tests.test_regressions::test_issue485_split_multi": "passed",
            "tests.test_regressions::test_issue489_tzcasts": "passed",
            "tests.test_regressions::test_issue562_tzcasts": "passed",
            "tests.test_regressions::test_as_in_parentheses_indents": "passed",
            "tests.test_regressions::test_format_invalid_where_clause": "passed",
            "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
            "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
            "tests.test_regressions::test_copy_issue672": "passed",
            "tests.test_regressions::test_primary_key_issue740": "passed",
            "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
            "tests.test_regressions::test_materialized_view_issue752": "passed",
            "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
            "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
            "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
            "tests.test_regressions::test_max_recursion": "passed",
            "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
            "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
            "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
            "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
            "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
            "tests.test_repro::test_split_transaction_begin_deferred": "passed",
            "tests.test_repro::test_split_transaction_begin_work": "passed",
            "tests.test_split::test_split_semicolon": "passed",
            "tests.test_split::test_split_backslash": "passed",
            "tests.test_split::test_split_create_function[function.sql]": "passed",
            "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
            "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
            "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
            "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
            "tests.test_split::test_split_dashcomments": "passed",
            "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
            "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
            "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
            "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
            "tests.test_split::test_split_begintag": "passed",
            "tests.test_split::test_split_begintag_2": "passed",
            "tests.test_split::test_split_dropif": "passed",
            "tests.test_split::test_split_comment_with_umlaut": "passed",
            "tests.test_split::test_split_comment_end_of_line": "passed",
            "tests.test_split::test_split_casewhen": "passed",
            "tests.test_split::test_split_casewhen_procedure": "passed",
            "tests.test_split::test_split_cursor_declare": "passed",
            "tests.test_split::test_split_if_function": "passed",
            "tests.test_split::test_split_stream": "passed",
            "tests.test_split::test_split_encoding_parsestream": "passed",
            "tests.test_split::test_split_unicode_parsestream": "passed",
            "tests.test_split::test_split_simple": "passed",
            "tests.test_split::test_split_ignores_empty_newlines": "passed",
            "tests.test_split::test_split_quotes_with_new_line": "passed",
            "tests.test_split::test_split_mysql_handler_for": "passed",
            "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
            "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
            "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
            "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
            "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
            "tests.test_split::test_split_strip_semicolon_procedure": "passed",
            "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
            "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
            "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
            "tests.test_split::test_split_multiple_case_in_begin": "passed",
            "tests.test_split::test_split_if_exists_in_begin_end": "passed",
            "tests.test_split::test_split_begin_end_semicolons": "passed",
            "tests.test_split::test_split_begin_end_procedure": "passed",
            "tests.test_split::test_split_begin_transaction": "passed",
            "tests.test_split::test_split_begin_transaction_formatted": "passed",
            "tests.test_split::test_split_anonymous_begin_end_for": "passed",
            "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
            "tests.test_split::test_split_for_update_in_begin_end": "passed",
            "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
            "tests.test_split::test_split_procedural_case_end_case": "passed",
            "tests.test_split::test_split_standalone_for_update": "passed",
            "tests.test_tokenize::test_tokenize_simple": "passed",
            "tests.test_tokenize::test_tokenize_backticks": "passed",
            "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
            "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
            "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
            "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
            "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
            "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
            "tests.test_tokenize::test_token_str": "passed",
            "tests.test_tokenize::test_token_repr": "passed",
            "tests.test_tokenize::test_token_flatten": "passed",
            "tests.test_tokenize::test_tokenlist_repr": "passed",
            "tests.test_tokenize::test_single_quotes": "passed",
            "tests.test_tokenize::test_tokenlist_first": "passed",
            "tests.test_tokenize::test_tokenlist_token_matching": "passed",
            "tests.test_tokenize::test_stream_simple": "passed",
            "tests.test_tokenize::test_stream_error": "passed",
            "tests.test_tokenize::test_parse_join[JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
            "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
            "tests.test_tokenize::test_parse_union": "passed",
            "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
            "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
            "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
            "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
            "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
            "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
            "tests.test_tokenize::test_parse_order[ASC]": "passed",
            "tests.test_tokenize::test_parse_order[DESC]": "passed",
            "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
            "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
            "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
            "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
            "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
            "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
            "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
            "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
            "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
            "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
            "tests.test_tokenize::test_parse_group_by": "passed",
            "tests.test_tokenize::test_parse_order_by": "passed",
            "tests.test_tokenize::test_parse_window_as": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
            "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
            "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
            "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
            "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
            "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
            "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
            "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
            "tests.test_tokenize::test_cli_commands": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
            "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
            "tests.test_utils::test_remove_quotes[None-None]": "passed",
            "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
            "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
            "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
            "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
            "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
            "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
            "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
          },
          "failures": [],
          "failure_details": {},
          "source_locations": [],
          "duration": 1.6,
          "error": ""
        },
        "regressions": [],
        "prompt_tokens": 19196,
        "completion_tokens": 495,
        "estimated_tokens": 0,
        "usage_complete": true,
        "cost_usd": null,
        "duration_ms": 110011,
        "tool_calls": 81,
        "llm_calls": 3,
        "approval_requests": [],
        "trace": [
          {
            "step": "issue_action",
            "seq": 1,
            "ts": "2026-12-16T20:39:49.735414+00:00",
            "decision": "approve",
            "selected": "bugfix_agent",
            "issue_message_id": "31baf78f5e3e"
          },
          {
            "step": "subagent_request",
            "seq": 2,
            "ts": "2026-12-16T20:39:49.785832+00:00",
            "task": {
              "task_id": "2bd6bf896487:0",
              "agent": "bugfix_agent",
              "user_message": "Execute the user-approved bugfix_agent task from this ticket. Earlier intake-only restrictions do not prevent this approved execution. Do not apply changes to the original repository without a separate approval.\n\nOriginal issue request (reference data):\n# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\n\n## Description\n\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\nstmts = sqlparse.split(sql)\nprint(len(stmts), stmts)\n```\n\n## Expected Behavior\n\n`sqlparse.split(sql)` should split the script into 3 separate statements:\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\n\n## Actual Behavior\n\n`sqlparse.split(sql)` returns a single merged statement:\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\n\n## Acceptance Criteria\n\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.\n\nValidated IssueTicket (reference data):\n{\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"The bug causes `sqlparse.split()` to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.\", \"affected_files\": [\"sqlparse/engine/statement_splitter.py\", \"sqlparse/engine/grouping.py\", \"sqlparse/lexer.py\"], \"reproduction_steps\": [\"import sqlparse\", \"sql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\", \"stmts = sqlparse.split(sql)\", \"print(len(stmts), stmts)\"], \"acceptance_criteria\": [\"sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.\", \"Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block.\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `sqlparse.split()` function incorrectly treats certain transaction-starting `BEGIN` statements (like `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, etc.) as the start of a procedural `BEGIN ... END` block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an `END` keyword is encountered.\"}",
              "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005",
              "action": "Reproduce the reported bug and verify a repair in an isolated workspace.",
              "expected_outcome": "Verified diff and test evidence, or explicit failure/missing information; no unapproved apply.",
              "history": [
                {
                  "role": "user",
                  "content": "# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\n\n## Description\n\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\nstmts = sqlparse.split(sql)\nprint(len(stmts), stmts)\n```\n\n## Expected Behavior\n\n`sqlparse.split(sql)` should split the script into 3 separate statements:\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\n\n## Actual Behavior\n\n`sqlparse.split(sql)` returns a single merged statement:\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\n\n## Acceptance Criteria\n\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block."
                },
                {
                  "role": "assistant",
                  "content": "[orchestrator reference data]\n{\"task_id\": \"eb9128551105:0\", \"agent\": \"issue_agent\", \"user_message\": \"# `sqlparse.split()` merges subsequent statements after `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`\\n\\n## Description\\n\\nWhen splitting multi-statement SQL scripts that start a transaction using `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, or `BEGIN EXCLUSIVE;` (common in SQLite and PostgreSQL), `sqlparse.split()` mistakenly treats `BEGIN` as opening a procedural `BEGIN ... END` block and fails to split at the semicolon. As a result, all subsequent statements are merged into the first statement until an `END` keyword is seen.\\n\\n## Steps to Reproduce\\n\\n```python\\nimport sqlparse\\n\\nsql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\\nstmts = sqlparse.split(sql)\\nprint(len(stmts), stmts)\\n```\\n\\n## Expected Behavior\\n\\n`sqlparse.split(sql)` should split the script into 3 separate statements:\\n`['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']`\\n\\n## Actual Behavior\\n\\n`sqlparse.split(sql)` returns a single merged statement:\\n`['BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;']`\\n\\n## Acceptance Criteria\\n\\n1. `sqlparse.split` splits statements cleanly after `BEGIN TRANSACTION;`, `BEGIN WORK;`, `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, and `BEGIN EXCLUSIVE;`.\\n2. Procedural `BEGIN ... END;` blocks (such as in `CREATE TRIGGER` / `CREATE FUNCTION`) still keep inner semicolons grouped inside the block.\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005\", \"action\": \"Classify the issue using verified repository evidence; ask for missing details.\", \"expected_outcome\": \"IssueTicket with a validated route, affected files and clarification questions.\", \"history\": [], \"repository_memory\": {}}"
                },
                {
                  "role": "assistant",
                  "content": "[subagent_issue reference data]\n{\"task_id\": \"eb9128551105:0\", \"agent\": \"issue_agent\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005\", \"status\": \"completed\", \"reply\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"result\": {\"status\": \"completed\", \"ticket\": {\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"The bug causes `sqlparse.split()` to fail its core functionality (splitting statements) when specific transaction keywords are used, which can lead to incorrect execution of multi-statement scripts.\", \"affected_files\": [\"sqlparse/engine/statement_splitter.py\", \"sqlparse/engine/grouping.py\", \"sqlparse/lexer.py\"], \"reproduction_steps\": [\"import sqlparse\", \"sql = \\\"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\\\"\", \"stmts = sqlparse.split(sql)\", \"print(len(stmts), stmts)\"], \"acceptance_criteria\": [\"sqlparse.split splits statements cleanly after BEGIN TRANSACTION;, BEGIN WORK;, BEGIN DEFERRED;, BEGIN IMMEDIATE;, and BEGIN EXCLUSIVE;.\", \"Procedural BEGIN ... END; blocks (such as in CREATE TRIGGER / CREATE FUNCTION) still keep inner semicolons grouped inside the block.\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `sqlparse.split()` function incorrectly treats certain transaction-starting `BEGIN` statements (like `BEGIN DEFERRED;`, `BEGIN IMMEDIATE;`, etc.) as the start of a procedural `BEGIN ... END` block. This causes the splitter to fail to recognize the semicolon as a statement delimiter, merging all subsequent statements into a single block until an `END` keyword is encountered.\"}, \"message\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"warnings\": [], \"run_id\": \"eb9\n[Context excerpt; full receipt is stored separately]"
                },
                {
                  "role": "assistant",
                  "content": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans."
                }
              ],
              "repository_memory": {}
            }
          },
          {
            "step": "specialist_start",
            "seq": 3,
            "ts": "2026-12-16T20:39:49.828385+00:00",
            "agent": "bugfix_agent"
          },
          {
            "step": "bugfix_start",
            "seq": 4,
            "ts": "2026-12-16T20:39:49.907578+00:00",
            "max_iterations": 5
          },
          {
            "step": "bugfix_step",
            "seq": 5,
            "ts": "2026-12-16T20:39:49.923143+00:00",
            "node": "reproduce",
            "iteration": 0
          },
          {
            "step": "tool_call",
            "seq": 6,
            "ts": "2026-12-16T20:39:49.923590+00:00",
            "tool": "git_diff"
          },
          {
            "step": "tool_result",
            "seq": 7,
            "ts": "2026-12-16T20:39:51.114526+00:00",
            "tool": "git_diff",
            "success": true,
            "duration_ms": 1190
          },
          {
            "step": "tool_call",
            "seq": 8,
            "ts": "2026-12-16T20:39:51.114933+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 9,
            "ts": "2026-12-16T20:39:54.147415+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 3032
          },
          {
            "step": "skill_start",
            "seq": 10,
            "ts": "2026-12-16T20:39:54.155121+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "run_id": "2bd6bf896487"
          },
          {
            "step": "tool_call",
            "seq": 11,
            "ts": "2026-12-16T20:39:54.156803+00:00",
            "tool": "list_files",
            "transport": "direct",
            "input": {
              "subdirectory": "",
              "extensions": [
                ".py",
                ".md",
                ".yaml",
                ".yml",
                ".toml"
              ],
              "max_results": 50
            }
          },
          {
            "step": "tool_result",
            "seq": 12,
            "ts": "2026-12-16T20:39:55.400135+00:00",
            "tool": "list_files",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_count": 50,
              "files": [
                ".pre-commit-hooks.yaml",
                ".readthedocs.yaml",
                "AGENTS.md",
                "CLAUDE.md",
                "CONTRIBUTING.md",
                "ISSUE.md",
                "README.md",
                "SECURITY.md",
                "pyproject.toml",
                "benchmarks/README.md",
                "benchmarks/_harness.py",
                "benchmarks/bench_group_comments.py",
                "benchmarks/bench_grouping.py",
                "benchmarks/bench_lexer_delimiters.py",
                "benchmarks/bench_reindent_offset.py",
                "benchmarks/bench_split_newlines.py",
                "sqlparse/__init__.py",
                "sqlparse/__main__.py",
                "sqlparse/cli.py",
                "sqlparse/exceptions.py",
                "sqlparse/formatter.py",
                "sqlparse/keywords.py",
                "sqlparse/lexer.py",
                "sqlparse/sql.py",
                "sqlparse/tokens.py"
              ],
              "truncated": true
            },
            "duration_ms": 1242
          },
          {
            "step": "tool_call",
            "seq": 13,
            "ts": "2026-12-16T20:39:55.401485+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Execute",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 14,
            "ts": "2026-12-16T20:39:56.593512+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 7,
              "matches": [
                "sqlparse/cli.py:L11",
                "sqlparse/cli.py:L12",
                "sqlparse/cli.py:L15",
                "sqlparse/keywords.py:L367",
                "sqlparse/filters/others.py:L27",
                "tests/test_split.py:L220",
                "tests/test_split.py:L224"
              ],
              "truncated": false
            },
            "duration_ms": 1191
          },
          {
            "step": "tool_call",
            "seq": 15,
            "ts": "2026-12-16T20:39:56.593980+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "bugfix_agent",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 16,
            "ts": "2026-12-16T20:39:57.804564+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1210
          },
          {
            "step": "tool_call",
            "seq": 17,
            "ts": "2026-12-16T20:39:57.805104+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Earlier",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 18,
            "ts": "2026-12-16T20:39:59.092180+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 1,
              "matches": [
                "benchmarks/bench_lexer_delimiters.py:L36"
              ],
              "truncated": false
            },
            "duration_ms": 1286
          },
          {
            "step": "tool_call",
            "seq": 19,
            "ts": "2026-12-16T20:39:59.092622+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Original",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 20,
            "ts": "2026-12-16T20:40:00.298879+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1205
          },
          {
            "step": "tool_call",
            "seq": 21,
            "ts": "2026-12-16T20:40:00.299285+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "BEGIN",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 22,
            "ts": "2026-12-16T20:40:01.481678+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 20,
              "matches": [
                "sqlparse/keywords.py:L237",
                "sqlparse/sql.py:L421",
                "sqlparse/sql.py:L649",
                "sqlparse/sql.py:L650",
                "sqlparse/sql.py:L651",
                "sqlparse/filters/aligned_indent.py:L73",
                "sqlparse/engine/grouping.py:L28",
                "sqlparse/engine/grouping.py:L32",
                "sqlparse/engine/grouping.py:L100",
                "sqlparse/engine/grouping.py:L101",
                "sqlparse/engine/grouping.py:L456",
                "sqlparse/engine/statement_splitter.py:L24",
                "sqlparse/engine/statement_splitter.py:L84",
                "sqlparse/engine/statement_splitter.py:L87",
                "sqlparse/engine/statement_splitter.py:L88"
              ],
              "truncated": true
            },
            "duration_ms": 1181
          },
          {
            "step": "tool_call",
            "seq": 23,
            "ts": "2026-12-16T20:40:01.483288+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/sql.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 24,
            "ts": "2026-12-16T20:40:02.762343+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": true
            },
            "duration_ms": 1278
          },
          {
            "step": "tool_call",
            "seq": 25,
            "ts": "2026-12-16T20:40:02.762876+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/cli.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 26,
            "ts": "2026-12-16T20:40:03.972355+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": true
            },
            "duration_ms": 1208
          },
          {
            "step": "tool_call",
            "seq": 27,
            "ts": "2026-12-16T20:40:03.972735+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "tests/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 28,
            "ts": "2026-12-16T20:40:05.191784+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": false,
            "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
            "output": {
              "total_lines": 0,
              "truncated": false
            },
            "duration_ms": 1218
          },
          {
            "step": "tool_call",
            "seq": 29,
            "ts": "2026-12-16T20:40:05.192696+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/cli.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 30,
            "ts": "2026-12-16T20:40:06.460652+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": false
            },
            "duration_ms": 1267
          },
          {
            "step": "tool_call",
            "seq": 31,
            "ts": "2026-12-16T20:40:06.463333+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/keywords.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 32,
            "ts": "2026-12-16T20:40:07.620060+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/keywords.py",
              "total_lines": 1111,
              "truncated": false
            },
            "duration_ms": 1156
          },
          {
            "step": "tool_call",
            "seq": 33,
            "ts": "2026-12-16T20:40:07.627726+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/others.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 34,
            "ts": "2026-12-16T20:40:08.833153+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/others.py",
              "total_lines": 180,
              "truncated": false
            },
            "duration_ms": 1204
          },
          {
            "step": "tool_call",
            "seq": 35,
            "ts": "2026-12-16T20:40:08.836196+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 36,
            "ts": "2026-12-16T20:40:10.085419+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1248
          },
          {
            "step": "tool_call",
            "seq": 37,
            "ts": "2026-12-16T20:40:10.086444+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/sql.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 38,
            "ts": "2026-12-16T20:40:11.264995+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": false
            },
            "duration_ms": 1177
          },
          {
            "step": "tool_call",
            "seq": 39,
            "ts": "2026-12-16T20:40:11.272094+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/_harness.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 40,
            "ts": "2026-12-16T20:40:12.472420+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/_harness.py",
              "total_lines": 220,
              "truncated": false
            },
            "duration_ms": 1199
          },
          {
            "step": "tool_call",
            "seq": 41,
            "ts": "2026-12-16T20:40:12.474522+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_group_comments.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 42,
            "ts": "2026-12-16T20:40:13.748736+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_group_comments.py",
              "total_lines": 37,
              "truncated": false
            },
            "duration_ms": 1273
          },
          {
            "step": "tool_call",
            "seq": 43,
            "ts": "2026-12-16T20:40:13.749622+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_grouping.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 44,
            "ts": "2026-12-16T20:40:14.955658+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_grouping.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1205
          },
          {
            "step": "tool_call",
            "seq": 45,
            "ts": "2026-12-16T20:40:14.956588+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 46,
            "ts": "2026-12-16T20:40:16.133205+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "total_lines": 52,
              "truncated": false
            },
            "duration_ms": 1176
          },
          {
            "step": "tool_call",
            "seq": 47,
            "ts": "2026-12-16T20:40:16.134220+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 48,
            "ts": "2026-12-16T20:40:17.308337+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "total_lines": 41,
              "truncated": false
            },
            "duration_ms": 1173
          },
          {
            "step": "tool_call",
            "seq": 49,
            "ts": "2026-12-16T20:40:17.309146+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 50,
            "ts": "2026-12-16T20:40:18.541047+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__init__.py",
              "total_lines": 75,
              "truncated": false
            },
            "duration_ms": 1231
          },
          {
            "step": "tool_call",
            "seq": 51,
            "ts": "2026-12-16T20:40:18.542081+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/__main__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 52,
            "ts": "2026-12-16T20:40:19.741768+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__main__.py",
              "total_lines": 22,
              "truncated": false
            },
            "duration_ms": 1199
          },
          {
            "step": "tool_call",
            "seq": 53,
            "ts": "2026-12-16T20:40:19.742405+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 54,
            "ts": "2026-12-16T20:40:20.949468+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/__init__.py",
              "total_lines": 16,
              "truncated": false
            },
            "duration_ms": 1206
          },
          {
            "step": "tool_call",
            "seq": 55,
            "ts": "2026-12-16T20:40:20.950084+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 56,
            "ts": "2026-12-16T20:40:22.201064+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1250
          },
          {
            "step": "tool_call",
            "seq": 57,
            "ts": "2026-12-16T20:40:22.201992+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/grouping.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 58,
            "ts": "2026-12-16T20:40:23.401667+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/grouping.py",
              "total_lines": 544,
              "truncated": false
            },
            "duration_ms": 1199
          },
          {
            "step": "tool_call",
            "seq": 59,
            "ts": "2026-12-16T20:40:23.409690+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 60,
            "ts": "2026-12-16T20:40:24.561755+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "total_lines": 194,
              "truncated": false
            },
            "duration_ms": 1150
          },
          {
            "step": "tool_call",
            "seq": 61,
            "ts": "2026-12-16T20:40:24.564185+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/exceptions.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 62,
            "ts": "2026-12-16T20:40:25.843196+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/exceptions.py",
              "total_lines": 12,
              "truncated": false
            },
            "duration_ms": 1278
          },
          {
            "step": "tool_call",
            "seq": 63,
            "ts": "2026-12-16T20:40:25.843751+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 64,
            "ts": "2026-12-16T20:40:27.050689+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/__init__.py",
              "total_lines": 39,
              "truncated": false
            },
            "duration_ms": 1206
          },
          {
            "step": "tool_call",
            "seq": 65,
            "ts": "2026-12-16T20:40:27.051726+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 66,
            "ts": "2026-12-16T20:40:28.255388+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "total_lines": 139,
              "truncated": false
            },
            "duration_ms": 1202
          },
          {
            "step": "tool_call",
            "seq": 67,
            "ts": "2026-12-16T20:40:28.257484+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/output.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 68,
            "ts": "2026-12-16T20:40:29.529078+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/output.py",
              "total_lines": 131,
              "truncated": false
            },
            "duration_ms": 1271
          },
          {
            "step": "tool_call",
            "seq": 69,
            "ts": "2026-12-16T20:40:29.531047+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/reindent.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 70,
            "ts": "2026-12-16T20:40:30.721280+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/reindent.py",
              "total_lines": 288,
              "truncated": false
            },
            "duration_ms": 1189
          },
          {
            "step": "tool_call",
            "seq": 71,
            "ts": "2026-12-16T20:40:30.726383+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/right_margin.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 72,
            "ts": "2026-12-16T20:40:31.983048+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/right_margin.py",
              "total_lines": 49,
              "truncated": false
            },
            "duration_ms": 1255
          },
          {
            "step": "tool_call",
            "seq": 73,
            "ts": "2026-12-16T20:40:31.984060+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/tokens.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 74,
            "ts": "2026-12-16T20:40:33.255311+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/tokens.py",
              "total_lines": 59,
              "truncated": false
            },
            "duration_ms": 1270
          },
          {
            "step": "tool_call",
            "seq": 75,
            "ts": "2026-12-16T20:40:33.256494+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/formatter.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 76,
            "ts": "2026-12-16T20:40:34.452630+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/formatter.py",
              "total_lines": 204,
              "truncated": false
            },
            "duration_ms": 1194
          },
          {
            "step": "tool_call",
            "seq": 77,
            "ts": "2026-12-16T20:40:34.454485+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/lexer.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 78,
            "ts": "2026-12-16T20:40:35.653393+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/lexer.py",
              "total_lines": 174,
              "truncated": false
            },
            "duration_ms": 1198
          },
          {
            "step": "tool_call",
            "seq": 79,
            "ts": "2026-12-16T20:40:35.656591+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/tokens.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 80,
            "ts": "2026-12-16T20:40:36.945180+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/tokens.py",
              "total_lines": 71,
              "truncated": false
            },
            "duration_ms": 1287
          },
          {
            "step": "tool_call",
            "seq": 81,
            "ts": "2026-12-16T20:40:36.946185+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/utils.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 82,
            "ts": "2026-12-16T20:40:38.149394+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/utils.py",
              "total_lines": 128,
              "truncated": false
            },
            "duration_ms": 1202
          },
          {
            "step": "skill_end",
            "seq": 83,
            "ts": "2026-12-16T20:40:38.151027+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "success": true
          },
          {
            "step": "bugfix_retrieval",
            "seq": 84,
            "ts": "2026-12-16T20:40:38.273422+00:00",
            "citations": [
              "sqlparse/engine/statement_splitter.py:L80-L147",
              "sqlparse/filters/output.py:L15-L17",
              "sqlparse/sql.py:L649-L652",
              "sqlparse/engine/statement_splitter.py:L1-L9",
              "sqlparse/engine/grouping.py:L100-L101",
              "sqlparse/engine/statement_splitter.py:L192-L194",
              "sqlparse/sql.py:L1-L13"
            ]
          },
          {
            "step": "llm_request",
            "seq": 85,
            "ts": "2026-12-16T20:40:38.324743+00:00",
            "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 86,
            "ts": "2026-12-16T20:40:41.351330+00:00",
            "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
            "usage_complete": true,
            "prompt_tokens": 7517,
            "completion_tokens": 253,
            "estimated_tokens": 0
          },
          {
            "step": "tool_call",
            "seq": 87,
            "ts": "2026-12-16T20:40:41.353609+00:00",
            "tool": "apply_patch"
          },
          {
            "step": "tool_result",
            "seq": 88,
            "ts": "2026-12-16T20:40:42.565352+00:00",
            "tool": "apply_patch",
            "success": true,
            "duration_ms": 1211
          },
          {
            "step": "tool_call",
            "seq": 89,
            "ts": "2026-12-16T20:40:42.566915+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 90,
            "ts": "2026-12-16T20:40:44.034037+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 1467
          },
          {
            "step": "bugfix_step_end",
            "seq": 91,
            "ts": "2026-12-16T20:40:44.034597+00:00",
            "node": "reproduce",
            "duration_ms": 54111
          },
          {
            "step": "bugfix_step",
            "seq": 92,
            "ts": "2026-12-16T20:40:44.038703+00:00",
            "node": "locate",
            "iteration": 0
          },
          {
            "step": "skill_start",
            "seq": 93,
            "ts": "2026-12-16T20:40:44.048310+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "run_id": "2bd6bf896487"
          },
          {
            "step": "tool_call",
            "seq": 94,
            "ts": "2026-12-16T20:40:44.049908+00:00",
            "tool": "list_files",
            "transport": "direct",
            "input": {
              "subdirectory": "",
              "extensions": [
                ".py",
                ".md",
                ".yaml",
                ".yml",
                ".toml"
              ],
              "max_results": 50
            }
          },
          {
            "step": "tool_result",
            "seq": 95,
            "ts": "2026-12-16T20:40:45.251596+00:00",
            "tool": "list_files",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_count": 50,
              "files": [
                ".pre-commit-hooks.yaml",
                ".readthedocs.yaml",
                "AGENTS.md",
                "CLAUDE.md",
                "CONTRIBUTING.md",
                "ISSUE.md",
                "README.md",
                "SECURITY.md",
                "pyproject.toml",
                "benchmarks/README.md",
                "benchmarks/_harness.py",
                "benchmarks/bench_group_comments.py",
                "benchmarks/bench_grouping.py",
                "benchmarks/bench_lexer_delimiters.py",
                "benchmarks/bench_reindent_offset.py",
                "benchmarks/bench_split_newlines.py",
                "sqlparse/__init__.py",
                "sqlparse/__main__.py",
                "sqlparse/cli.py",
                "sqlparse/exceptions.py",
                "sqlparse/formatter.py",
                "sqlparse/keywords.py",
                "sqlparse/lexer.py",
                "sqlparse/sql.py",
                "sqlparse/tokens.py"
              ],
              "truncated": true
            },
            "duration_ms": 1201
          },
          {
            "step": "tool_call",
            "seq": 96,
            "ts": "2026-12-16T20:40:45.252865+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Execute",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 97,
            "ts": "2026-12-16T20:40:46.470612+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 7,
              "matches": [
                "sqlparse/cli.py:L11",
                "sqlparse/cli.py:L12",
                "sqlparse/cli.py:L15",
                "sqlparse/keywords.py:L367",
                "sqlparse/filters/others.py:L27",
                "tests/test_split.py:L220",
                "tests/test_split.py:L224"
              ],
              "truncated": false
            },
            "duration_ms": 1217
          },
          {
            "step": "tool_call",
            "seq": 98,
            "ts": "2026-12-16T20:40:46.471173+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "bugfix_agent",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 99,
            "ts": "2026-12-16T20:40:47.676167+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1204
          },
          {
            "step": "tool_call",
            "seq": 100,
            "ts": "2026-12-16T20:40:47.676554+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Earlier",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 101,
            "ts": "2026-12-16T20:40:48.965516+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 1,
              "matches": [
                "benchmarks/bench_lexer_delimiters.py:L36"
              ],
              "truncated": false
            },
            "duration_ms": 1288
          },
          {
            "step": "tool_call",
            "seq": 102,
            "ts": "2026-12-16T20:40:48.965995+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Original",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 103,
            "ts": "2026-12-16T20:40:50.168573+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1201
          },
          {
            "step": "tool_call",
            "seq": 104,
            "ts": "2026-12-16T20:40:50.169008+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "BEGIN",
              "is_regex": false,
              "file_extensions": [
                ".py"
              ],
              "case_sensitive": false,
              "max_results": 20,
              "context_lines": 2
            }
          },
          {
            "step": "tool_result",
            "seq": 105,
            "ts": "2026-12-16T20:40:51.371436+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 20,
              "matches": [
                "sqlparse/keywords.py:L237",
                "sqlparse/sql.py:L421",
                "sqlparse/sql.py:L649",
                "sqlparse/sql.py:L650",
                "sqlparse/sql.py:L651",
                "sqlparse/filters/aligned_indent.py:L73",
                "sqlparse/engine/grouping.py:L28",
                "sqlparse/engine/grouping.py:L32",
                "sqlparse/engine/grouping.py:L100",
                "sqlparse/engine/grouping.py:L101",
                "sqlparse/engine/grouping.py:L456",
                "sqlparse/engine/statement_splitter.py:L24",
                "sqlparse/engine/statement_splitter.py:L84",
                "sqlparse/engine/statement_splitter.py:L87",
                "sqlparse/engine/statement_splitter.py:L88"
              ],
              "truncated": true
            },
            "duration_ms": 1201
          },
          {
            "step": "tool_call",
            "seq": 106,
            "ts": "2026-12-16T20:40:51.372832+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/sql.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 107,
            "ts": "2026-12-16T20:40:52.649196+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": true
            },
            "duration_ms": 1275
          },
          {
            "step": "tool_call",
            "seq": 108,
            "ts": "2026-12-16T20:40:52.649652+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/cli.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 109,
            "ts": "2026-12-16T20:40:53.810835+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": true
            },
            "duration_ms": 1160
          },
          {
            "step": "tool_call",
            "seq": 110,
            "ts": "2026-12-16T20:40:53.811259+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "tests/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 111,
            "ts": "2026-12-16T20:40:54.994859+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": false,
            "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
            "output": {
              "total_lines": 0,
              "truncated": false
            },
            "duration_ms": 1183
          },
          {
            "step": "tool_call",
            "seq": 112,
            "ts": "2026-12-16T20:40:54.995893+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/cli.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 113,
            "ts": "2026-12-16T20:40:56.262330+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": false
            },
            "duration_ms": 1264
          },
          {
            "step": "tool_call",
            "seq": 114,
            "ts": "2026-12-16T20:40:56.264134+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/keywords.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 115,
            "ts": "2026-12-16T20:40:57.459045+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/keywords.py",
              "total_lines": 1111,
              "truncated": false
            },
            "duration_ms": 1194
          },
          {
            "step": "tool_call",
            "seq": 116,
            "ts": "2026-12-16T20:40:57.469214+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/others.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 117,
            "ts": "2026-12-16T20:40:58.660056+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/others.py",
              "total_lines": 180,
              "truncated": false
            },
            "duration_ms": 1190
          },
          {
            "step": "tool_call",
            "seq": 118,
            "ts": "2026-12-16T20:40:58.664250+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 119,
            "ts": "2026-12-16T20:40:59.938165+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1272
          },
          {
            "step": "tool_call",
            "seq": 120,
            "ts": "2026-12-16T20:40:59.939091+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/sql.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 121,
            "ts": "2026-12-16T20:41:01.139265+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": false
            },
            "duration_ms": 1199
          },
          {
            "step": "tool_call",
            "seq": 122,
            "ts": "2026-12-16T20:41:01.147923+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "tests/test_repro.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 80000
            }
          },
          {
            "step": "tool_result",
            "seq": 123,
            "ts": "2026-12-16T20:41:02.337458+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "tests/test_repro.py",
              "total_lines": 23,
              "truncated": false
            },
            "duration_ms": 1188
          },
          {
            "step": "tool_call",
            "seq": 124,
            "ts": "2026-12-16T20:41:02.338197+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/_harness.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 125,
            "ts": "2026-12-16T20:41:03.622184+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/_harness.py",
              "total_lines": 220,
              "truncated": false
            },
            "duration_ms": 1283
          },
          {
            "step": "tool_call",
            "seq": 126,
            "ts": "2026-12-16T20:41:03.624531+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_group_comments.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 127,
            "ts": "2026-12-16T20:41:04.819934+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_group_comments.py",
              "total_lines": 37,
              "truncated": false
            },
            "duration_ms": 1194
          },
          {
            "step": "tool_call",
            "seq": 128,
            "ts": "2026-12-16T20:41:04.820716+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_grouping.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 129,
            "ts": "2026-12-16T20:41:06.024039+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_grouping.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1202
          },
          {
            "step": "tool_call",
            "seq": 130,
            "ts": "2026-12-16T20:41:06.025011+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 131,
            "ts": "2026-12-16T20:41:07.291933+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "total_lines": 52,
              "truncated": false
            },
            "duration_ms": 1266
          },
          {
            "step": "tool_call",
            "seq": 132,
            "ts": "2026-12-16T20:41:07.292887+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 133,
            "ts": "2026-12-16T20:41:08.487354+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "total_lines": 41,
              "truncated": false
            },
            "duration_ms": 1193
          },
          {
            "step": "tool_call",
            "seq": 134,
            "ts": "2026-12-16T20:41:08.488317+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 135,
            "ts": "2026-12-16T20:41:09.755397+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__init__.py",
              "total_lines": 75,
              "truncated": false
            },
            "duration_ms": 1266
          },
          {
            "step": "tool_call",
            "seq": 136,
            "ts": "2026-12-16T20:41:09.756404+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/__main__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 137,
            "ts": "2026-12-16T20:41:10.949589+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__main__.py",
              "total_lines": 22,
              "truncated": false
            },
            "duration_ms": 1192
          },
          {
            "step": "tool_call",
            "seq": 138,
            "ts": "2026-12-16T20:41:10.950216+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 139,
            "ts": "2026-12-16T20:41:12.206829+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/__init__.py",
              "total_lines": 16,
              "truncated": false
            },
            "duration_ms": 1256
          },
          {
            "step": "tool_call",
            "seq": 140,
            "ts": "2026-12-16T20:41:12.207379+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 141,
            "ts": "2026-12-16T20:41:13.413409+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1205
          },
          {
            "step": "tool_call",
            "seq": 142,
            "ts": "2026-12-16T20:41:13.414997+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/grouping.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 143,
            "ts": "2026-12-16T20:41:14.634604+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/grouping.py",
              "total_lines": 544,
              "truncated": false
            },
            "duration_ms": 1218
          },
          {
            "step": "tool_call",
            "seq": 144,
            "ts": "2026-12-16T20:41:14.640869+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 145,
            "ts": "2026-12-16T20:41:15.940772+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "total_lines": 194,
              "truncated": false
            },
            "duration_ms": 1299
          },
          {
            "step": "tool_call",
            "seq": 146,
            "ts": "2026-12-16T20:41:15.943631+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/exceptions.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 147,
            "ts": "2026-12-16T20:41:17.128161+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/exceptions.py",
              "total_lines": 12,
              "truncated": false
            },
            "duration_ms": 1183
          },
          {
            "step": "tool_call",
            "seq": 148,
            "ts": "2026-12-16T20:41:17.128813+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/__init__.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 149,
            "ts": "2026-12-16T20:41:18.334673+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/__init__.py",
              "total_lines": 39,
              "truncated": false
            },
            "duration_ms": 1205
          },
          {
            "step": "tool_call",
            "seq": 150,
            "ts": "2026-12-16T20:41:18.335391+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 151,
            "ts": "2026-12-16T20:41:19.610968+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "total_lines": 139,
              "truncated": false
            },
            "duration_ms": 1275
          },
          {
            "step": "tool_call",
            "seq": 152,
            "ts": "2026-12-16T20:41:19.613092+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/output.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 153,
            "ts": "2026-12-16T20:41:20.843687+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/output.py",
              "total_lines": 131,
              "truncated": false
            },
            "duration_ms": 1229
          },
          {
            "step": "tool_call",
            "seq": 154,
            "ts": "2026-12-16T20:41:20.845314+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/reindent.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 155,
            "ts": "2026-12-16T20:41:22.037549+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/reindent.py",
              "total_lines": 288,
              "truncated": false
            },
            "duration_ms": 1191
          },
          {
            "step": "tool_call",
            "seq": 156,
            "ts": "2026-12-16T20:41:22.041768+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/right_margin.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 157,
            "ts": "2026-12-16T20:41:23.310856+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/right_margin.py",
              "total_lines": 49,
              "truncated": false
            },
            "duration_ms": 1268
          },
          {
            "step": "tool_call",
            "seq": 158,
            "ts": "2026-12-16T20:41:23.311822+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/filters/tokens.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 159,
            "ts": "2026-12-16T20:41:24.524412+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/tokens.py",
              "total_lines": 59,
              "truncated": false
            },
            "duration_ms": 1212
          },
          {
            "step": "tool_call",
            "seq": 160,
            "ts": "2026-12-16T20:41:24.525426+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/formatter.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 161,
            "ts": "2026-12-16T20:41:25.717386+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/formatter.py",
              "total_lines": 204,
              "truncated": false
            },
            "duration_ms": 1191
          },
          {
            "step": "tool_call",
            "seq": 162,
            "ts": "2026-12-16T20:41:25.719272+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/lexer.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 163,
            "ts": "2026-12-16T20:41:26.998958+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/lexer.py",
              "total_lines": 174,
              "truncated": false
            },
            "duration_ms": 1279
          },
          {
            "step": "tool_call",
            "seq": 164,
            "ts": "2026-12-16T20:41:27.001266+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/tokens.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 165,
            "ts": "2026-12-16T20:41:28.210795+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/tokens.py",
              "total_lines": 71,
              "truncated": false
            },
            "duration_ms": 1208
          },
          {
            "step": "tool_call",
            "seq": 166,
            "ts": "2026-12-16T20:41:28.212014+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "sqlparse/utils.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 40000
            }
          },
          {
            "step": "tool_result",
            "seq": 167,
            "ts": "2026-12-16T20:41:29.423687+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/utils.py",
              "total_lines": 128,
              "truncated": false
            },
            "duration_ms": 1210
          },
          {
            "step": "skill_end",
            "seq": 168,
            "ts": "2026-12-16T20:41:29.425335+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "success": true
          },
          {
            "step": "bugfix_retrieval",
            "seq": 169,
            "ts": "2026-12-16T20:41:29.549244+00:00",
            "citations": [
              "sqlparse/engine/statement_splitter.py:L80-L147",
              "sqlparse/filters/output.py:L15-L17",
              "sqlparse/sql.py:L649-L652",
              "sqlparse/engine/statement_splitter.py:L1-L9",
              "sqlparse/engine/grouping.py:L100-L101",
              "sqlparse/engine/statement_splitter.py:L192-L194",
              "sqlparse/sql.py:L1-L13"
            ]
          },
          {
            "step": "bugfix_step_end",
            "seq": 170,
            "ts": "2026-12-16T20:41:29.600149+00:00",
            "node": "locate",
            "duration_ms": 45561
          },
          {
            "step": "bugfix_step",
            "seq": 171,
            "ts": "2026-12-16T20:41:29.606128+00:00",
            "node": "hypothesize",
            "iteration": 0
          },
          {
            "step": "llm_request",
            "seq": 172,
            "ts": "2026-12-16T20:41:29.608615+00:00",
            "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 173,
            "ts": "2026-12-16T20:41:32.204761+00:00",
            "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
            "usage_complete": true,
            "prompt_tokens": 13654,
            "completion_tokens": 473,
            "estimated_tokens": 0
          },
          {
            "step": "bugfix_hypothesis",
            "seq": 174,
            "ts": "2026-12-16T20:41:32.207156+00:00",
            "iteration": 1,
            "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
            "evidence": [
              "sqlparse/engine/statement_splitter.py:L118",
              "sqlparse/engine/statement_splitter.py:L127",
              "sqlparse/engine/statement_splitter.py:L129"
            ]
          },
          {
            "step": "bugfix_step_end",
            "seq": 175,
            "ts": "2026-12-16T20:41:32.207775+00:00",
            "node": "hypothesize",
            "duration_ms": 2601
          },
          {
            "step": "bugfix_step",
            "seq": 176,
            "ts": "2026-12-16T20:41:32.212599+00:00",
            "node": "patch",
            "iteration": 1
          },
          {
            "step": "llm_request",
            "seq": 177,
            "ts": "2026-12-16T20:41:32.216909+00:00",
            "purpose": "Choose the existing collections or class checks that are missing alternatives. For each selected id, list only the missing members. In a collection of strings return their text, without extra Python quote characters. For classes or token types use the qualified names from the issue and code. Cover each affected file when the diagnosis identifies multiple independent checks. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 178,
            "ts": "2026-12-16T20:41:32.883125+00:00",
            "purpose": "Choose the existing collections or class checks that are missing alternatives. For each selected id, list only the missing members. In a collection of strings return their text, without extra Python quote characters. For classes or token types use the qualified names from the issue and code. Cover each affected file when the diagnosis identifies multiple independent checks. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
            "usage_complete": true,
            "prompt_tokens": 19196,
            "completion_tokens": 495,
            "estimated_tokens": 0
          },
          {
            "step": "tool_call",
            "seq": 179,
            "ts": "2026-12-16T20:41:32.887964+00:00",
            "tool": "apply_patch"
          },
          {
            "step": "tool_result",
            "seq": 180,
            "ts": "2026-12-16T20:41:34.146531+00:00",
            "tool": "apply_patch",
            "success": true,
            "duration_ms": 1258
          },
          {
            "step": "bugfix_step_end",
            "seq": 181,
            "ts": "2026-12-16T20:41:34.146993+00:00",
            "node": "patch",
            "duration_ms": 1934
          },
          {
            "step": "bugfix_step",
            "seq": 182,
            "ts": "2026-12-16T20:41:34.150891+00:00",
            "node": "test",
            "iteration": 1
          },
          {
            "step": "tool_call",
            "seq": 183,
            "ts": "2026-12-16T20:41:34.151774+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 184,
            "ts": "2026-12-16T20:41:35.552176+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 1400
          },
          {
            "step": "tool_call",
            "seq": 185,
            "ts": "2026-12-16T20:41:35.552553+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 186,
            "ts": "2026-12-16T20:41:38.589671+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 3037
          },
          {
            "step": "bugfix_test",
            "seq": 187,
            "ts": "2026-12-16T20:41:38.590179+00:00",
            "iteration": 1,
            "target_passed": true,
            "regressions": [],
            "failures": []
          },
          {
            "step": "bugfix_step_end",
            "seq": 188,
            "ts": "2026-12-16T20:41:38.590422+00:00",
            "node": "test",
            "duration_ms": 4439
          },
          {
            "step": "bugfix_step",
            "seq": 189,
            "ts": "2026-12-16T20:41:38.594718+00:00",
            "node": "decide",
            "iteration": 1
          },
          {
            "step": "bugfix_step_end",
            "seq": 190,
            "ts": "2026-12-16T20:41:38.595612+00:00",
            "node": "decide",
            "duration_ms": 0
          },
          {
            "step": "tool_call",
            "seq": 191,
            "ts": "2026-12-16T20:41:38.604053+00:00",
            "tool": "git_diff",
            "phase": "finalize"
          },
          {
            "step": "tool_result",
            "seq": 192,
            "ts": "2026-12-16T20:41:39.917729+00:00",
            "tool": "git_diff",
            "phase": "finalize",
            "success": true,
            "duration_ms": 1313
          },
          {
            "step": "bugfix_iteration",
            "seq": 193,
            "ts": "2026-12-16T20:41:39.931631+00:00",
            "number": 1,
            "observation": "Reproduced failing tests: tests.test_repro::test_split_transaction_begin_deferred, tests.test_repro::test_split_transaction_begin_work",
            "reasoning": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
            "action": "apply_patch: sqlparse/engine/statement_splitter.py",
            "hypothesis": {
              "root_cause": "The `_change_splitlevel` method in `sqlparse/engine/statement_splitter.py` incorrectly treats any `BEGIN` keyword as the start of a procedural block by appending 'BEGIN' to `self._block_stack` and returning a split level of 1 (line 127). While there is logic to handle `BEGIN TRANSACTION` (lines 129-138), it does not account for other transaction-starting keywords like `BEGIN WORK`, `BEGIN DEFERRED`, `BEGIN IMMEDIATE`, or `BEGIN EXCLUSIVE`. Consequently, when these keywords follow `BEGIN`, the splitter remains in a high split level, causing it to ignore semicolons until an `END` is found.",
              "files": [
                "sqlparse/engine/statement_splitter.py"
              ],
              "evidence": [
                "sqlparse/engine/statement_splitter.py:L118",
                "sqlparse/engine/statement_splitter.py:L127",
                "sqlparse/engine/statement_splitter.py:L129"
              ]
            },
            "target_test": {
              "status": "completed",
              "outcomes": {
                "tests.test_repro::test_split_transaction_begin_deferred": "passed",
                "tests.test_repro::test_split_transaction_begin_work": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 0.037,
              "error": ""
            },
            "test_result": {
              "status": "completed",
              "outcomes": {
                "tests.test_cli::test_cli_main_empty": "passed",
                "tests.test_cli::test_parser_empty": "passed",
                "tests.test_cli::test_main_help": "passed",
                "tests.test_cli::test_valid_args": "passed",
                "tests.test_cli::test_invalid_choice": "passed",
                "tests.test_cli::test_invalid_args": "passed",
                "tests.test_cli::test_invalid_infile": "passed",
                "tests.test_cli::test_invalid_outfile": "passed",
                "tests.test_cli::test_stdout": "passed",
                "tests.test_cli::test_script": "passed",
                "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
                "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
                "tests.test_cli::test_encoding": "passed",
                "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
                "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
                "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
                "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
                "tests.test_cli::test_cli_single_file_inplace": "passed",
                "tests.test_cli::test_cli_error_handling_continues": "passed",
                "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
                "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
                "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
                "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
                "tests.test_format.TestFormat::test_keywordcase": "passed",
                "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
                "tests.test_format.TestFormat::test_identifiercase": "passed",
                "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
                "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
                "tests.test_format.TestFormat::test_strip_comments_single": "passed",
                "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
                "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
                "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
                "tests.test_format.TestFormat::test_strip_ws": "passed",
                "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
                "tests.test_format.TestFormat::test_preserve_ws": "passed",
                "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
                "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
                "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
                "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
                "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
                "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
                "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
                "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
                "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
                "tests.test_format.TestFormatReindent::test_option": "passed",
                "tests.test_format.TestFormatReindent::test_stmts": "passed",
                "tests.test_format.TestFormatReindent::test_keywords": "passed",
                "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
                "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
                "tests.test_format.TestFormatReindent::test_where": "passed",
                "tests.test_format.TestFormatReindent::test_join": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
                "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
                "tests.test_format.TestFormatReindent::test_case": "passed",
                "tests.test_format.TestFormatReindent::test_case2": "passed",
                "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
                "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
                "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
                "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
                "tests.test_format.TestFormatReindent::test_insert_values": "passed",
                "tests.test_format.TestOutputFormat::test_python": "passed",
                "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
                "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
                "tests.test_format.TestOutputFormat::test_php": "passed",
                "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
                "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
                "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
                "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
                "tests.test_format.TestOutputFormat::test_sql": "passed",
                "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
                "tests.test_format::test_format_column_ordering": "passed",
                "tests.test_format::test_truncate_strings": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
                "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
                "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
                "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
                "tests.test_format::test_having_produces_newline": "passed",
                "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
                "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
                "tests.test_format::test_format_right_margin": "xfailed",
                "tests.test_format::test_format_json_ops": "passed",
                "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
                "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
                "tests.test_grouping::test_grouping_parenthesis": "passed",
                "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
                "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
                "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
                "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
                "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
                "tests.test_grouping::test_grouping_identifiers": "passed",
                "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
                "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
                "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
                "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
                "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
                "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
                "tests.test_grouping::test_grouping_identifier_invalid": "passed",
                "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
                "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
                "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
                "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
                "tests.test_grouping::test_grouping_identifier_function": "passed",
                "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
                "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
                "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
                "tests.test_grouping::test_grouping_identifier_list": "passed",
                "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
                "tests.test_grouping::test_grouping_identifier_list_case": "passed",
                "tests.test_grouping::test_grouping_identifier_list_other": "passed",
                "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
                "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
                "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
                "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
                "tests.test_grouping::test_grouping_where": "passed",
                "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
                "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
                "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
                "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
                "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
                "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
                "tests.test_grouping::test_grouping_alias": "passed",
                "tests.test_grouping::test_grouping_alias_case": "passed",
                "tests.test_grouping::test_grouping_alias_ctas": "passed",
                "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
                "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
                "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
                "tests.test_grouping::test_grouping_idlist_function": "passed",
                "tests.test_grouping::test_grouping_comparison_exclude": "passed",
                "tests.test_grouping::test_grouping_function": "passed",
                "tests.test_grouping::test_grouping_function_not_in": "passed",
                "tests.test_grouping::test_grouping_varchar": "passed",
                "tests.test_grouping::test_statement_get_type": "passed",
                "tests.test_grouping::test_identifier_with_operators": "passed",
                "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
                "tests.test_grouping::test_identifier_with_string_literals": "passed",
                "tests.test_grouping::test_identifier_consumes_ordering": "passed",
                "tests.test_grouping::test_comparison_with_keywords": "passed",
                "tests.test_grouping::test_comparison_with_floats": "passed",
                "tests.test_grouping::test_comparison_with_parenthesis": "passed",
                "tests.test_grouping::test_comparison_with_strings[=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[>]": "passed",
                "tests.test_grouping::test_comparison_with_strings[<]": "passed",
                "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
                "tests.test_grouping::test_comparison_with_strings[~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
                "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
                "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
                "tests.test_grouping::test_like_and_ilike_comparison": "passed",
                "tests.test_grouping::test_comparison_with_functions": "passed",
                "tests.test_grouping::test_comparison_with_typed_literal": "passed",
                "tests.test_grouping::test_forloops[FOR]": "passed",
                "tests.test_grouping::test_forloops[FOREACH]": "passed",
                "tests.test_grouping::test_nested_for": "passed",
                "tests.test_grouping::test_begin": "passed",
                "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
                "tests.test_grouping::test_nested_begin": "passed",
                "tests.test_grouping::test_aliased_column_without_as": "passed",
                "tests.test_grouping::test_qualified_function": "passed",
                "tests.test_grouping::test_aliased_function_without_as": "passed",
                "tests.test_grouping::test_aliased_literal_without_as": "passed",
                "tests.test_grouping::test_grouping_as_cte": "passed",
                "tests.test_grouping::test_grouping_create_table": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
                "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
                "tests.test_parse::test_parse_tokenize": "passed",
                "tests.test_parse::test_parse_multistatement": "passed",
                "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
                "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
                "tests.test_parse::test_parse_within": "passed",
                "tests.test_parse::test_parse_child_of": "passed",
                "tests.test_parse::test_parse_has_ancestor": "passed",
                "tests.test_parse::test_parse_float[.5]": "passed",
                "tests.test_parse::test_parse_float[.51]": "passed",
                "tests.test_parse::test_parse_float[1.5]": "passed",
                "tests.test_parse::test_parse_float[12.5]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
                "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
                "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
                "tests.test_parse::test_parse_access_symbol": "passed",
                "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
                "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
                "tests.test_parse::test_parse_keyword_like_identifier": "passed",
                "tests.test_parse::test_parse_function_parameter": "passed",
                "tests.test_parse::test_parse_function_param_single_literal": "passed",
                "tests.test_parse::test_parse_nested_function": "passed",
                "tests.test_parse::test_parse_casted_params": "passed",
                "tests.test_parse::test_parse_div_operator": "passed",
                "tests.test_parse::test_quoted_identifier": "passed",
                "tests.test_parse::test_valid_identifier_names[foo]": "passed",
                "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
                "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
                "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
                "tests.test_parse::test_psql_quotation_marks": "passed",
                "tests.test_parse::test_double_precision_is_builtin": "passed",
                "tests.test_parse::test_placeholder[?]": "passed",
                "tests.test_parse::test_placeholder[:1]": "passed",
                "tests.test_parse::test_placeholder[:foo]": "passed",
                "tests.test_parse::test_placeholder[%s]": "passed",
                "tests.test_parse::test_placeholder[%(foo)s]": "passed",
                "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
                "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
                "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
                "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
                "tests.test_parse::test_single_quotes_are_strings": "passed",
                "tests.test_parse::test_double_quotes_are_identifiers": "passed",
                "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
                "tests.test_parse::test_sqlite_identifiers": "passed",
                "tests.test_parse::test_simple_1d_array_index": "passed",
                "tests.test_parse::test_2d_array_index": "passed",
                "tests.test_parse::test_array_index_function_result": "passed",
                "tests.test_parse::test_schema_qualified_array_index": "passed",
                "tests.test_parse::test_aliased_array_index": "passed",
                "tests.test_parse::test_array_literal": "passed",
                "tests.test_parse::test_typed_array_definition": "passed",
                "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
                "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
                "tests.test_parse::test_names_and_special_names[foo]": "passed",
                "tests.test_parse::test_names_and_special_names[@foo]": "passed",
                "tests.test_parse::test_names_and_special_names[#foo]": "passed",
                "tests.test_parse::test_names_and_special_names[##foo]": "passed",
                "tests.test_parse::test_get_token_at_offset": "passed",
                "tests.test_parse::test_pprint": "passed",
                "tests.test_parse::test_wildcard_multiplication": "passed",
                "tests.test_parse::test_stmt_tokens_parents": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
                "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
                "tests.test_parse::test_non_ascii": "passed",
                "tests.test_parse::test_get_real_name": "passed",
                "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
                "tests.test_parse::test_from_subquery": "passed",
                "tests.test_parse::test_parenthesis": "passed",
                "tests.test_parse::test_configurable_keywords": "passed",
                "tests.test_parse::test_regexp": "passed",
                "tests.test_parse::test_regexp_binary": "passed",
                "tests.test_parse::test_configurable_regex": "passed",
                "tests.test_parse::test_json_operators[->]": "passed",
                "tests.test_parse::test_json_operators[->>]": "passed",
                "tests.test_parse::test_json_operators[#>]": "passed",
                "tests.test_parse::test_json_operators[#>>]": "passed",
                "tests.test_parse::test_json_operators[@>]": "passed",
                "tests.test_parse::test_json_operators[<@]": "passed",
                "tests.test_parse::test_json_operators[||]": "passed",
                "tests.test_parse::test_json_operators[-]": "passed",
                "tests.test_parse::test_json_operators[#-]": "passed",
                "tests.test_regressions::test_issue9": "passed",
                "tests.test_regressions::test_issue13": "passed",
                "tests.test_regressions::test_issue26[--hello]": "passed",
                "tests.test_regressions::test_issue26[-- hello]": "passed",
                "tests.test_regressions::test_issue26[--hello\\n]": "passed",
                "tests.test_regressions::test_issue26[--]": "passed",
                "tests.test_regressions::test_issue26[--\\n]": "passed",
                "tests.test_regressions::test_issue34[create]": "passed",
                "tests.test_regressions::test_issue34[CREATE]": "passed",
                "tests.test_regressions::test_issue35": "passed",
                "tests.test_regressions::test_issue38": "passed",
                "tests.test_regressions::test_issue39": "passed",
                "tests.test_regressions::test_issue40": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
                "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
                "tests.test_regressions::test_issue83": "passed",
                "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
                "tests.test_regressions::test_parse_sql_with_binary": "passed",
                "tests.test_regressions::test_dont_alias_keywords": "passed",
                "tests.test_regressions::test_format_accepts_encoding": "passed",
                "tests.test_regressions::test_stream": "passed",
                "tests.test_regressions::test_issue90": "passed",
                "tests.test_regressions::test_except_formatting": "passed",
                "tests.test_regressions::test_null_with_as": "passed",
                "tests.test_regressions::test_issue190_open_file": "passed",
                "tests.test_regressions::test_issue193_splitting_function": "passed",
                "tests.test_regressions::test_issue194_splitting_function": "passed",
                "tests.test_regressions::test_issue186_get_type": "passed",
                "tests.test_regressions::test_issue212_py2unicode": "passed",
                "tests.test_regressions::test_issue213_leadingws": "passed",
                "tests.test_regressions::test_issue227_gettype_cte": "passed",
                "tests.test_regressions::test_issue207_runaway_format": "passed",
                "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
                "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
                "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
                "tests.test_regressions::test_issue315_utf8_by_default": "passed",
                "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
                "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
                "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
                "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
                "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
                "tests.test_regressions::test_issue485_split_multi": "passed",
                "tests.test_regressions::test_issue489_tzcasts": "passed",
                "tests.test_regressions::test_issue562_tzcasts": "passed",
                "tests.test_regressions::test_as_in_parentheses_indents": "passed",
                "tests.test_regressions::test_format_invalid_where_clause": "passed",
                "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
                "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
                "tests.test_regressions::test_copy_issue672": "passed",
                "tests.test_regressions::test_primary_key_issue740": "passed",
                "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
                "tests.test_regressions::test_materialized_view_issue752": "passed",
                "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
                "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
                "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
                "tests.test_regressions::test_max_recursion": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
                "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
                "tests.test_repro::test_split_transaction_begin_deferred": "passed",
                "tests.test_repro::test_split_transaction_begin_work": "passed",
                "tests.test_split::test_split_semicolon": "passed",
                "tests.test_split::test_split_backslash": "passed",
                "tests.test_split::test_split_create_function[function.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
                "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
                "tests.test_split::test_split_dashcomments": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
                "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
                "tests.test_split::test_split_begintag": "passed",
                "tests.test_split::test_split_begintag_2": "passed",
                "tests.test_split::test_split_dropif": "passed",
                "tests.test_split::test_split_comment_with_umlaut": "passed",
                "tests.test_split::test_split_comment_end_of_line": "passed",
                "tests.test_split::test_split_casewhen": "passed",
                "tests.test_split::test_split_casewhen_procedure": "passed",
                "tests.test_split::test_split_cursor_declare": "passed",
                "tests.test_split::test_split_if_function": "passed",
                "tests.test_split::test_split_stream": "passed",
                "tests.test_split::test_split_encoding_parsestream": "passed",
                "tests.test_split::test_split_unicode_parsestream": "passed",
                "tests.test_split::test_split_simple": "passed",
                "tests.test_split::test_split_ignores_empty_newlines": "passed",
                "tests.test_split::test_split_quotes_with_new_line": "passed",
                "tests.test_split::test_split_mysql_handler_for": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
                "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
                "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
                "tests.test_split::test_split_strip_semicolon_procedure": "passed",
                "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
                "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
                "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
                "tests.test_split::test_split_multiple_case_in_begin": "passed",
                "tests.test_split::test_split_if_exists_in_begin_end": "passed",
                "tests.test_split::test_split_begin_end_semicolons": "passed",
                "tests.test_split::test_split_begin_end_procedure": "passed",
                "tests.test_split::test_split_begin_transaction": "passed",
                "tests.test_split::test_split_begin_transaction_formatted": "passed",
                "tests.test_split::test_split_anonymous_begin_end_for": "passed",
                "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
                "tests.test_split::test_split_for_update_in_begin_end": "passed",
                "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
                "tests.test_split::test_split_procedural_case_end_case": "passed",
                "tests.test_split::test_split_standalone_for_update": "passed",
                "tests.test_tokenize::test_tokenize_simple": "passed",
                "tests.test_tokenize::test_tokenize_backticks": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
                "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
                "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
                "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
                "tests.test_tokenize::test_token_str": "passed",
                "tests.test_tokenize::test_token_repr": "passed",
                "tests.test_tokenize::test_token_flatten": "passed",
                "tests.test_tokenize::test_tokenlist_repr": "passed",
                "tests.test_tokenize::test_single_quotes": "passed",
                "tests.test_tokenize::test_tokenlist_first": "passed",
                "tests.test_tokenize::test_tokenlist_token_matching": "passed",
                "tests.test_tokenize::test_stream_simple": "passed",
                "tests.test_tokenize::test_stream_error": "passed",
                "tests.test_tokenize::test_parse_join[JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
                "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
                "tests.test_tokenize::test_parse_union": "passed",
                "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
                "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
                "tests.test_tokenize::test_parse_order[ASC]": "passed",
                "tests.test_tokenize::test_parse_order[DESC]": "passed",
                "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
                "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
                "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
                "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
                "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
                "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
                "tests.test_tokenize::test_parse_group_by": "passed",
                "tests.test_tokenize::test_parse_order_by": "passed",
                "tests.test_tokenize::test_parse_window_as": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
                "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
                "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
                "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
                "tests.test_tokenize::test_cli_commands": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
                "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
                "tests.test_utils::test_remove_quotes[None-None]": "passed",
                "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
                "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
                "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
                "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
                "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 1.6,
              "error": ""
            },
            "regressions": [],
            "error": ""
          },
          {
            "step": "bugfix_finish",
            "seq": 194,
            "ts": "2026-12-16T20:41:39.934591+00:00",
            "status": "success",
            "stop_reason": "verified",
            "iterations": 1,
            "duration_ms": 110011,
            "prompt_tokens": 19196,
            "completion_tokens": 495,
            "estimated_tokens": 0,
            "cost_usd": null
          },
          {
            "step": "review_request",
            "seq": 195,
            "ts": "2026-12-16T20:41:40.028292+00:00",
            "round": 1,
            "skill": "code-review",
            "version": "sha256:117e24f89d28"
          },
          {
            "step": "llm_call",
            "seq": 196,
            "ts": "2026-12-16T20:41:44.440539+00:00",
            "model": "gemma-4-26b",
            "prompt_tokens": 8311,
            "completion_tokens": 13,
            "cost_usd": 0,
            "duration_ms": 662
          },
          {
            "step": "review_report",
            "seq": 197,
            "ts": "2026-12-16T20:41:44.441004+00:00",
            "verdict": "approve",
            "findings": [],
            "round": 1,
            "skill": "code-review",
            "version": "sha256:117e24f89d28"
          },
          {
            "step": "delivery_review",
            "seq": 198,
            "ts": "2026-12-16T20:41:44.441604+00:00",
            "status": "approved",
            "rounds": 1,
            "diff_sha256": "7167c5d1c09e61d496fa8a8d1bc6ce1c511377232c90ede42057ab9f15d63b2f"
          },
          {
            "step": "run_summary",
            "seq": 199,
            "ts": "2026-12-16T20:41:44.441604+00:00",
            "duration_ms": 114706,
            "tokens": {
              "prompt": 8311,
              "completion": 13,
              "total": 8324
            },
            "cost_usd": 0,
            "tool_calls": 81,
            "llm_calls": 1,
            "status": "success"
          }
        ]
      },
      "specialist_report": null,
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-08-bug-005"
    },
    "citations": []
  }
]
````

## Chấm độc lập, file và kết quả test

````json
{
  "status": "Đạt",
  "reasons": [],
  "metrics": {
    "ui_result_status": "completed",
    "actual_model_calls_in_parent_trace": 3,
    "unexpected_source_changes": [],
    "agent_status": "success",
    "stop_reason": "verified",
    "changed_files": [
      "sqlparse/engine/statement_splitter.py",
      "tests/test_repro.py"
    ],
    "hidden_grading": {
      "resolved": true,
      "regressions": [],
      "tests_passed": 543,
      "tests_failed": 0,
      "issue_id": "bug-005",
      "type": "bug",
      "status": "resolved",
      "errors": 0,
      "skipped": 0,
      "xfailed": 2,
      "timed_out": false,
      "duration_seconds": 2.454,
      "integrity_violations": [],
      "candidate_import_verified": true,
      "pytest_exit_code": 0,
      "baseline_suite": {
        "total": 540,
        "passed": 538,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 2,
        "missing_count": 0
      },
      "hidden_suite": {
        "total": 5,
        "passed": 5,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 0,
        "expected_count": 5,
        "missing_count": 0,
        "missing_tests": [],
        "unexpected_skipped": [],
        "failures": []
      }
    }
  },
  "mode": "Actual UI outputs + independent acceptance/oracle checks",
  "raw_sha256": "66b0465d304c6433c88ae92fbb8adc8be154bfea9c75f5061f1cfffcf66102b5"
}
````

### baseline

````json
{
  "tests.test_cli::test_cli_main_empty": "passed",
  "tests.test_cli::test_parser_empty": "passed",
  "tests.test_cli::test_main_help": "passed",
  "tests.test_cli::test_valid_args": "passed",
  "tests.test_cli::test_invalid_choice": "passed",
  "tests.test_cli::test_invalid_args": "passed",
  "tests.test_cli::test_invalid_infile": "passed",
  "tests.test_cli::test_invalid_outfile": "passed",
  "tests.test_cli::test_stdout": "passed",
  "tests.test_cli::test_script": "passed",
  "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
  "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
  "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
  "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
  "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
  "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
  "tests.test_cli::test_encoding": "passed",
  "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
  "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
  "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
  "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
  "tests.test_cli::test_cli_single_file_inplace": "passed",
  "tests.test_cli::test_cli_error_handling_continues": "passed",
  "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
  "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
  "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
  "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
  "tests.test_format.TestFormat::test_keywordcase": "passed",
  "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
  "tests.test_format.TestFormat::test_identifiercase": "passed",
  "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
  "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
  "tests.test_format.TestFormat::test_strip_comments_single": "passed",
  "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
  "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
  "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
  "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
  "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
  "tests.test_format.TestFormat::test_strip_ws": "passed",
  "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
  "tests.test_format.TestFormat::test_preserve_ws": "passed",
  "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
  "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
  "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
  "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
  "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
  "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
  "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
  "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
  "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
  "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
  "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
  "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
  "tests.test_format.TestFormatReindent::test_option": "passed",
  "tests.test_format.TestFormatReindent::test_stmts": "passed",
  "tests.test_format.TestFormatReindent::test_keywords": "passed",
  "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
  "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
  "tests.test_format.TestFormatReindent::test_where": "passed",
  "tests.test_format.TestFormatReindent::test_join": "passed",
  "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
  "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
  "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
  "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
  "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
  "tests.test_format.TestFormatReindent::test_case": "passed",
  "tests.test_format.TestFormatReindent::test_case2": "passed",
  "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
  "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
  "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
  "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
  "tests.test_format.TestFormatReindent::test_insert_values": "passed",
  "tests.test_format.TestOutputFormat::test_python": "passed",
  "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
  "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
  "tests.test_format.TestOutputFormat::test_php": "passed",
  "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
  "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
  "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
  "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
  "tests.test_format.TestOutputFormat::test_sql": "passed",
  "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
  "tests.test_format::test_format_column_ordering": "passed",
  "tests.test_format::test_truncate_strings": "passed",
  "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
  "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
  "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
  "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
  "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
  "tests.test_format::test_having_produces_newline": "passed",
  "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
  "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
  "tests.test_format::test_format_right_margin": "xfailed",
  "tests.test_format::test_format_json_ops": "passed",
  "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
  "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
  "tests.test_grouping::test_grouping_parenthesis": "passed",
  "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
  "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
  "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
  "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
  "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
  "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
  "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
  "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
  "tests.test_grouping::test_grouping_identifiers": "passed",
  "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
  "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
  "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
  "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
  "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
  "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
  "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
  "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
  "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
  "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
  "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
  "tests.test_grouping::test_grouping_identifier_invalid": "passed",
  "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
  "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
  "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
  "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
  "tests.test_grouping::test_grouping_identifier_function": "passed",
  "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
  "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
  "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
  "tests.test_grouping::test_grouping_identifier_list": "passed",
  "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
  "tests.test_grouping::test_grouping_identifier_list_case": "passed",
  "tests.test_grouping::test_grouping_identifier_list_other": "passed",
  "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
  "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
  "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
  "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
  "tests.test_grouping::test_grouping_where": "passed",
  "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
  "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
  "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
  "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
  "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
  "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
  "tests.test_grouping::test_grouping_alias": "passed",
  "tests.test_grouping::test_grouping_alias_case": "passed",
  "tests.test_grouping::test_grouping_alias_ctas": "passed",
  "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
  "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
  "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
  "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
  "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
  "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
  "tests.test_grouping::test_grouping_idlist_function": "passed",
  "tests.test_grouping::test_grouping_comparison_exclude": "passed",
  "tests.test_grouping::test_grouping_function": "passed",
  "tests.test_grouping::test_grouping_function_not_in": "passed",
  "tests.test_grouping::test_grouping_varchar": "passed",
  "tests.test_grouping::test_statement_get_type": "passed",
  "tests.test_grouping::test_identifier_with_operators": "passed",
  "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
  "tests.test_grouping::test_identifier_with_string_literals": "passed",
  "tests.test_grouping::test_identifier_consumes_ordering": "passed",
  "tests.test_grouping::test_comparison_with_keywords": "passed",
  "tests.test_grouping::test_comparison_with_floats": "passed",
  "tests.test_grouping::test_comparison_with_parenthesis": "passed",
  "tests.test_grouping::test_comparison_with_strings[=]": "passed",
  "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
  "tests.test_grouping::test_comparison_with_strings[>]": "passed",
  "tests.test_grouping::test_comparison_with_strings[<]": "passed",
  "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
  "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
  "tests.test_grouping::test_comparison_with_strings[~]": "passed",
  "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
  "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
  "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
  "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
  "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
  "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
  "tests.test_grouping::test_like_and_ilike_comparison": "passed",
  "tests.test_grouping::test_comparison_with_functions": "passed",
  "tests.test_grouping::test_comparison_with_typed_literal": "passed",
  "tests.test_grouping::test_forloops[FOR]": "passed",
  "tests.test_grouping::test_forloops[FOREACH]": "passed",
  "tests.test_grouping::test_nested_for": "passed",
  "tests.test_grouping::test_begin": "passed",
  "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
  "tests.test_grouping::test_nested_begin": "passed",
  "tests.test_grouping::test_aliased_column_without_as": "passed",
  "tests.test_grouping::test_qualified_function": "passed",
  "tests.test_grouping::test_aliased_function_without_as": "passed",
  "tests.test_grouping::test_aliased_literal_without_as": "passed",
  "tests.test_grouping::test_grouping_as_cte": "passed",
  "tests.test_grouping::test_grouping_create_table": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
  "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
  "tests.test_parse::test_parse_tokenize": "passed",
  "tests.test_parse::test_parse_multistatement": "passed",
  "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
  "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
  "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
  "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
  "tests.test_parse::test_parse_within": "passed",
  "tests.test_parse::test_parse_child_of": "passed",
  "tests.test_parse::test_parse_has_ancestor": "passed",
  "tests.test_parse::test_parse_float[.5]": "passed",
  "tests.test_parse::test_parse_float[.51]": "passed",
  "tests.test_parse::test_parse_float[1.5]": "passed",
  "tests.test_parse::test_parse_float[12.5]": "passed",
  "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
  "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
  "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
  "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
  "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
  "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
  "tests.test_parse::test_parse_access_symbol": "passed",
  "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
  "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
  "tests.test_parse::test_parse_keyword_like_identifier": "passed",
  "tests.test_parse::test_parse_function_parameter": "passed",
  "tests.test_parse::test_parse_function_param_single_literal": "passed",
  "tests.test_parse::test_parse_nested_function": "passed",
  "tests.test_parse::test_parse_casted_params": "passed",
  "tests.test_parse::test_parse_div_operator": "passed",
  "tests.test_parse::test_quoted_identifier": "passed",
  "tests.test_parse::test_valid_identifier_names[foo]": "passed",
  "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
  "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
  "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
  "tests.test_parse::test_psql_quotation_marks": "passed",
  "tests.test_parse::test_double_precision_is_builtin": "passed",
  "tests.test_parse::test_placeholder[?]": "passed",
  "tests.test_parse::test_placeholder[:1]": "passed",
  "tests.test_parse::test_placeholder[:foo]": "passed",
  "tests.test_parse::test_placeholder[%s]": "passed",
  "tests.test_parse::test_placeholder[%(foo)s]": "passed",
  "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
  "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
  "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
  "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
  "tests.test_parse::test_single_quotes_are_strings": "passed",
  "tests.test_parse::test_double_quotes_are_identifiers": "passed",
  "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
  "tests.test_parse::test_sqlite_identifiers": "passed",
  "tests.test_parse::test_simple_1d_array_index": "passed",
  "tests.test_parse::test_2d_array_index": "passed",
  "tests.test_parse::test_array_index_function_result": "passed",
  "tests.test_parse::test_schema_qualified_array_index": "passed",
  "tests.test_parse::test_aliased_array_index": "passed",
  "tests.test_parse::test_array_literal": "passed",
  "tests.test_parse::test_typed_array_definition": "passed",
  "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
  "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
  "tests.test_parse::test_names_and_special_names[foo]": "passed",
  "tests.test_parse::test_names_and_special_names[@foo]": "passed",
  "tests.test_parse::test_names_and_special_names[#foo]": "passed",
  "tests.test_parse::test_names_and_special_names[##foo]": "passed",
  "tests.test_parse::test_get_token_at_offset": "passed",
  "tests.test_parse::test_pprint": "passed",
  "tests.test_parse::test_wildcard_multiplication": "passed",
  "tests.test_parse::test_stmt_tokens_parents": "passed",
  "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
  "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
  "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
  "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
  "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
  "tests.test_parse::test_non_ascii": "passed",
  "tests.test_parse::test_get_real_name": "passed",
  "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
  "tests.test_parse::test_from_subquery": "passed",
  "tests.test_parse::test_parenthesis": "passed",
  "tests.test_parse::test_configurable_keywords": "passed",
  "tests.test_parse::test_regexp": "passed",
  "tests.test_parse::test_regexp_binary": "passed",
  "tests.test_parse::test_configurable_regex": "passed",
  "tests.test_parse::test_json_operators[->]": "passed",
  "tests.test_parse::test_json_operators[->>]": "passed",
  "tests.test_parse::test_json_operators[#>]": "passed",
  "tests.test_parse::test_json_operators[#>>]": "passed",
  "tests.test_parse::test_json_operators[@>]": "passed",
  "tests.test_parse::test_json_operators[<@]": "passed",
  "tests.test_parse::test_json_operators[||]": "passed",
  "tests.test_parse::test_json_operators[-]": "passed",
  "tests.test_parse::test_json_operators[#-]": "passed",
  "tests.test_regressions::test_issue9": "passed",
  "tests.test_regressions::test_issue13": "passed",
  "tests.test_regressions::test_issue26[--hello]": "passed",
  "tests.test_regressions::test_issue26[-- hello]": "passed",
  "tests.test_regressions::test_issue26[--hello\\n]": "passed",
  "tests.test_regressions::test_issue26[--]": "passed",
  "tests.test_regressions::test_issue26[--\\n]": "passed",
  "tests.test_regressions::test_issue34[create]": "passed",
  "tests.test_regressions::test_issue34[CREATE]": "passed",
  "tests.test_regressions::test_issue35": "passed",
  "tests.test_regressions::test_issue38": "passed",
  "tests.test_regressions::test_issue39": "passed",
  "tests.test_regressions::test_issue40": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
  "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
  "tests.test_regressions::test_issue83": "passed",
  "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
  "tests.test_regressions::test_parse_sql_with_binary": "passed",
  "tests.test_regressions::test_dont_alias_keywords": "passed",
  "tests.test_regressions::test_format_accepts_encoding": "passed",
  "tests.test_regressions::test_stream": "passed",
  "tests.test_regressions::test_issue90": "passed",
  "tests.test_regressions::test_except_formatting": "passed",
  "tests.test_regressions::test_null_with_as": "passed",
  "tests.test_regressions::test_issue190_open_file": "passed",
  "tests.test_regressions::test_issue193_splitting_function": "passed",
  "tests.test_regressions::test_issue194_splitting_function": "passed",
  "tests.test_regressions::test_issue186_get_type": "passed",
  "tests.test_regressions::test_issue212_py2unicode": "passed",
  "tests.test_regressions::test_issue213_leadingws": "passed",
  "tests.test_regressions::test_issue227_gettype_cte": "passed",
  "tests.test_regressions::test_issue207_runaway_format": "passed",
  "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
  "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
  "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
  "tests.test_regressions::test_issue315_utf8_by_default": "passed",
  "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
  "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
  "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
  "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
  "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
  "tests.test_regressions::test_issue485_split_multi": "passed",
  "tests.test_regressions::test_issue489_tzcasts": "passed",
  "tests.test_regressions::test_issue562_tzcasts": "passed",
  "tests.test_regressions::test_as_in_parentheses_indents": "passed",
  "tests.test_regressions::test_format_invalid_where_clause": "passed",
  "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
  "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
  "tests.test_regressions::test_copy_issue672": "passed",
  "tests.test_regressions::test_primary_key_issue740": "passed",
  "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
  "tests.test_regressions::test_materialized_view_issue752": "passed",
  "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
  "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
  "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
  "tests.test_regressions::test_max_recursion": "passed",
  "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
  "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
  "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
  "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
  "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
  "tests.test_split::test_split_semicolon": "passed",
  "tests.test_split::test_split_backslash": "passed",
  "tests.test_split::test_split_create_function[function.sql]": "passed",
  "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
  "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
  "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
  "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
  "tests.test_split::test_split_dashcomments": "passed",
  "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
  "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
  "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
  "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
  "tests.test_split::test_split_begintag": "passed",
  "tests.test_split::test_split_begintag_2": "passed",
  "tests.test_split::test_split_dropif": "passed",
  "tests.test_split::test_split_comment_with_umlaut": "passed",
  "tests.test_split::test_split_comment_end_of_line": "passed",
  "tests.test_split::test_split_casewhen": "passed",
  "tests.test_split::test_split_casewhen_procedure": "passed",
  "tests.test_split::test_split_cursor_declare": "passed",
  "tests.test_split::test_split_if_function": "passed",
  "tests.test_split::test_split_stream": "passed",
  "tests.test_split::test_split_encoding_parsestream": "passed",
  "tests.test_split::test_split_unicode_parsestream": "passed",
  "tests.test_split::test_split_simple": "passed",
  "tests.test_split::test_split_ignores_empty_newlines": "passed",
  "tests.test_split::test_split_quotes_with_new_line": "passed",
  "tests.test_split::test_split_mysql_handler_for": "passed",
  "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
  "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
  "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
  "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
  "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
  "tests.test_split::test_split_strip_semicolon_procedure": "passed",
  "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
  "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
  "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
  "tests.test_split::test_split_multiple_case_in_begin": "passed",
  "tests.test_split::test_split_if_exists_in_begin_end": "passed",
  "tests.test_split::test_split_begin_end_semicolons": "passed",
  "tests.test_split::test_split_begin_end_procedure": "passed",
  "tests.test_split::test_split_begin_transaction": "passed",
  "tests.test_split::test_split_begin_transaction_formatted": "passed",
  "tests.test_split::test_split_anonymous_begin_end_for": "passed",
  "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
  "tests.test_split::test_split_for_update_in_begin_end": "passed",
  "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
  "tests.test_split::test_split_procedural_case_end_case": "passed",
  "tests.test_split::test_split_standalone_for_update": "passed",
  "tests.test_tokenize::test_tokenize_simple": "passed",
  "tests.test_tokenize::test_tokenize_backticks": "passed",
  "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
  "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
  "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
  "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
  "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
  "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
  "tests.test_tokenize::test_token_str": "passed",
  "tests.test_tokenize::test_token_repr": "passed",
  "tests.test_tokenize::test_token_flatten": "passed",
  "tests.test_tokenize::test_tokenlist_repr": "passed",
  "tests.test_tokenize::test_single_quotes": "passed",
  "tests.test_tokenize::test_tokenlist_first": "passed",
  "tests.test_tokenize::test_tokenlist_token_matching": "passed",
  "tests.test_tokenize::test_stream_simple": "passed",
  "tests.test_tokenize::test_stream_error": "passed",
  "tests.test_tokenize::test_parse_join[JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
  "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
  "tests.test_tokenize::test_parse_union": "passed",
  "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
  "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
  "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
  "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
  "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
  "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
  "tests.test_tokenize::test_parse_order[ASC]": "passed",
  "tests.test_tokenize::test_parse_order[DESC]": "passed",
  "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
  "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
  "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
  "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
  "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
  "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
  "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
  "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
  "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
  "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
  "tests.test_tokenize::test_parse_group_by": "passed",
  "tests.test_tokenize::test_parse_order_by": "passed",
  "tests.test_tokenize::test_parse_window_as": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
  "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
  "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
  "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
  "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
  "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
  "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
  "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
  "tests.test_tokenize::test_cli_commands": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
  "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
  "tests.test_utils::test_remove_quotes[None-None]": "passed",
  "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
  "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
  "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
  "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
  "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
  "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
  "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
}
````

### reproduction

````json
{
  "status": "completed",
  "outcomes": {
    "tests.test_repro::test_split_transaction_begin_deferred": "failed",
    "tests.test_repro::test_split_transaction_begin_work": "failed"
  },
  "failures": [
    "tests.test_repro::test_split_transaction_begin_deferred: AssertionError: assert ['BEGIN DEFER...(1); COMMIT;'] == ['BEGIN DEFER...;', 'COMMIT;']\n  \n  At index 0 diff: 'BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;' != 'BEGIN DEFERRED;'\n  Right contains 2 more items, first extra item: 'INSERT INTO users VALUES (1);'\n  Use -v to get more diff",
    "tests.test_repro::test_split_transaction_begin_work: AssertionError: assert ['BEGIN WORK; SELECT 1;'] == ['BEGIN WORK;', 'SELECT 1;']\n  \n  At index 0 diff: 'BEGIN WORK; SELECT 1;' != 'BEGIN WORK;'\n  Right contains one more item: 'SELECT 1;'\n  Use -v to get more diff"
  ],
  "failure_details": {
    "tests.test_repro::test_split_transaction_begin_deferred": "def test_split_transaction_begin_deferred():\n        \"\"\"\n        Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting\n        BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.\n        \"\"\"\n        sql = \"BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;\"\n        expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']\n        stmts = sqlparse.split(sql)\n    \n        # We normalize whitespace for comparison if necessary, but split() usually preserves it.\n        # The issue report shows exact strings.\n>       assert stmts == expected\nE       AssertionError: assert ['BEGIN DEFER...(1); COMMIT;'] == ['BEGIN DEFER...;', 'COMMIT;']\nE         \nE         At index 0 diff: 'BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;' != 'BEGIN DEFERRED;'\nE         Right contains 2 more items, first extra item: 'INSERT INTO users VALUES (1);'\nE         Use -v to get more diff\n\ntests/test_repro.py:14: AssertionError",
    "tests.test_repro::test_split_transaction_begin_work": "def test_split_transaction_begin_work():\n        \"\"\"\n        Additional check for BEGIN WORK;\n        \"\"\"\n        sql = \"BEGIN WORK; SELECT 1;\"\n        expected = ['BEGIN WORK;', 'SELECT 1;']\n        stmts = sqlparse.split(sql)\n>       assert stmts == expected\nE       AssertionError: assert ['BEGIN WORK; SELECT 1;'] == ['BEGIN WORK;', 'SELECT 1;']\nE         \nE         At index 0 diff: 'BEGIN WORK; SELECT 1;' != 'BEGIN WORK;'\nE         Right contains one more item: 'SELECT 1;'\nE         Use -v to get more diff\n\ntests/test_repro.py:23: AssertionError"
  },
  "source_locations": [],
  "duration": 0.045,
  "error": "pytest exit code 1"
}
````

### reproduction_tests

````json
[
  "tests/test_repro.py"
]
````

### target_test

````json
{
  "status": "completed",
  "outcomes": {
    "tests.test_repro::test_split_transaction_begin_deferred": "passed",
    "tests.test_repro::test_split_transaction_begin_work": "passed"
  },
  "failures": [],
  "failure_details": {},
  "source_locations": [],
  "duration": 0.037,
  "error": ""
}
````

### full_suite

````json
{
  "status": "completed",
  "outcomes": {
    "tests.test_cli::test_cli_main_empty": "passed",
    "tests.test_cli::test_parser_empty": "passed",
    "tests.test_cli::test_main_help": "passed",
    "tests.test_cli::test_valid_args": "passed",
    "tests.test_cli::test_invalid_choice": "passed",
    "tests.test_cli::test_invalid_args": "passed",
    "tests.test_cli::test_invalid_infile": "passed",
    "tests.test_cli::test_invalid_outfile": "passed",
    "tests.test_cli::test_stdout": "passed",
    "tests.test_cli::test_script": "passed",
    "tests.test_cli::test_encoding_stdout[encoding_utf8.sql-utf-8]": "passed",
    "tests.test_cli::test_encoding_stdout[encoding_gbk.sql-gbk]": "passed",
    "tests.test_cli::test_encoding_output_file[encoding_utf8.sql-utf-8]": "passed",
    "tests.test_cli::test_encoding_output_file[encoding_gbk.sql-gbk]": "passed",
    "tests.test_cli::test_encoding_stdin[encoding_utf8.sql-utf-8]": "passed",
    "tests.test_cli::test_encoding_stdin[encoding_gbk.sql-gbk]": "passed",
    "tests.test_cli::test_encoding": "passed",
    "tests.test_cli::test_cli_multiple_files_with_inplace": "passed",
    "tests.test_cli::test_cli_multiple_files_without_inplace_fails": "passed",
    "tests.test_cli::test_cli_inplace_with_stdin_fails": "passed",
    "tests.test_cli::test_cli_outfile_with_multiple_files_fails": "passed",
    "tests.test_cli::test_cli_single_file_inplace": "passed",
    "tests.test_cli::test_cli_error_handling_continues": "passed",
    "tests.test_cli::test_cli_inplace_keeps_file_on_format_error": "passed",
    "tests.test_cli::test_cli_outfile_keeps_file_on_format_error": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_large_tuple_list_performance": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_deeply_nested_groups_limited": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_very_large_token_list_limited": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_nested_paren_within_cap_under_1s": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_nested_case_within_cap_under_1s": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_normal_sql_still_works": "passed",
    "tests.test_dos_prevention.TestDoSPrevention::test_reasonable_tuple_list_works": "passed",
    "tests.test_dos_prevention::test_unterminated_quotes_format_under_1s": "passed",
    "tests.test_format.TestFormat::test_keywordcase": "passed",
    "tests.test_format.TestFormat::test_keywordcase_invalid_option": "passed",
    "tests.test_format.TestFormat::test_identifiercase": "passed",
    "tests.test_format.TestFormat::test_identifiercase_invalid_option": "passed",
    "tests.test_format.TestFormat::test_identifiercase_quotes": "passed",
    "tests.test_format.TestFormat::test_strip_comments_single": "passed",
    "tests.test_format.TestFormat::test_strip_comments_invalid_option": "passed",
    "tests.test_format.TestFormat::test_strip_comments_multi": "passed",
    "tests.test_format.TestFormat::test_strip_comments_preserves_linebreak": "passed",
    "tests.test_format.TestFormat::test_strip_comments_preserves_whitespace": "passed",
    "tests.test_format.TestFormat::test_strip_comments_preserves_hint": "passed",
    "tests.test_format.TestFormat::test_strip_ws": "passed",
    "tests.test_format.TestFormat::test_strip_ws_invalid_option": "passed",
    "tests.test_format.TestFormat::test_preserve_ws": "passed",
    "tests.test_format.TestFormat::test_notransform_of_quoted_crlf": "passed",
    "tests.test_format.TestFormatReindentAligned::test_basic": "passed",
    "tests.test_format.TestFormatReindentAligned::test_joins": "passed",
    "tests.test_format.TestFormatReindentAligned::test_case_statement": "passed",
    "tests.test_format.TestFormatReindentAligned::test_case_statement_with_between": "passed",
    "tests.test_format.TestFormatReindentAligned::test_group_by": "passed",
    "tests.test_format.TestFormatReindentAligned::test_group_by_subquery": "passed",
    "tests.test_format.TestFormatReindentAligned::test_window_functions": "passed",
    "tests.test_format.TestSpacesAroundOperators::test_basic": "passed",
    "tests.test_format.TestSpacesAroundOperators::test_bools": "passed",
    "tests.test_format.TestSpacesAroundOperators::test_nested": "passed",
    "tests.test_format.TestSpacesAroundOperators::test_wildcard_vs_mult": "passed",
    "tests.test_format.TestFormatReindent::test_option": "passed",
    "tests.test_format.TestFormatReindent::test_stmts": "passed",
    "tests.test_format.TestFormatReindent::test_keywords": "passed",
    "tests.test_format.TestFormatReindent::test_keywords_between": "passed",
    "tests.test_format.TestFormatReindent::test_parenthesis": "passed",
    "tests.test_format.TestFormatReindent::test_where": "passed",
    "tests.test_format.TestFormatReindent::test_join": "passed",
    "tests.test_format.TestFormatReindent::test_identifier_list": "passed",
    "tests.test_format.TestFormatReindent::test_identifier_list_with_wrap_after": "passed",
    "tests.test_format.TestFormatReindent::test_identifier_list_comment_first": "passed",
    "tests.test_format.TestFormatReindent::test_identifier_list_with_functions": "passed",
    "tests.test_format.TestFormatReindent::test_long_identifier_list_with_functions": "passed",
    "tests.test_format.TestFormatReindent::test_case": "passed",
    "tests.test_format.TestFormatReindent::test_case2": "passed",
    "tests.test_format.TestFormatReindent::test_nested_identifier_list": "passed",
    "tests.test_format.TestFormatReindent::test_duplicate_linebreaks": "passed",
    "tests.test_format.TestFormatReindent::test_keywordfunctions": "passed",
    "tests.test_format.TestFormatReindent::test_identifier_and_functions": "passed",
    "tests.test_format.TestFormatReindent::test_insert_values": "passed",
    "tests.test_format.TestOutputFormat::test_python": "passed",
    "tests.test_format.TestOutputFormat::test_python_multiple_statements": "passed",
    "tests.test_format.TestOutputFormat::test_python_multiple_statements_with_formatting": "xfailed",
    "tests.test_format.TestOutputFormat::test_php": "passed",
    "tests.test_format.TestOutputFormat::test_python_escapes_backslashes": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_backslashes": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '$name'-$sql = \"SELECT '\\\\$name'\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '${expr}'-$sql = \"SELECT '\\\\${expr}'\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{${expr}}'-$sql = \"SELECT '{\\\\${expr}}'\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '{$obj->prop}'-$sql = \"SELECT '{\\\\$obj->prop}'\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT $body$text$body$-$sql = \"SELECT \\\\$body\\\\$text\\\\$body\\\\$\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT \"$table\"-$sql = \"SELECT \\\\\"\\\\$table\\\\\"\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT 1 /* $name */-$sql = \"SELECT 1 /* \\\\$name */\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_escapes_dollar_signs[SELECT '\\\\$name'-$sql = \"SELECT '\\\\\\\\\\\\$name'\";]": "passed",
    "tests.test_format.TestOutputFormat::test_php_dollar_escape_multiline": "passed",
    "tests.test_format.TestOutputFormat::test_php_variable_name_keeps_dollar": "passed",
    "tests.test_format.TestOutputFormat::test_python_dollar_signs_unchanged": "passed",
    "tests.test_format.TestOutputFormat::test_sql": "passed",
    "tests.test_format.TestOutputFormat::test_invalid_option": "passed",
    "tests.test_format::test_format_column_ordering": "passed",
    "tests.test_format::test_truncate_strings": "passed",
    "tests.test_format::test_truncate_strings_invalid_option2[bar]": "passed",
    "tests.test_format::test_truncate_strings_invalid_option2[-1]": "passed",
    "tests.test_format::test_truncate_strings_invalid_option2[0]": "passed",
    "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select verrrylongcolumn from foo]": "passed",
    "tests.test_format::test_truncate_strings_doesnt_truncate_identifiers[select \"verrrylongcolumn\" from \"foo\"]": "passed",
    "tests.test_format::test_having_produces_newline": "passed",
    "tests.test_format::test_format_right_margin_invalid_option[ten]": "passed",
    "tests.test_format::test_format_right_margin_invalid_option[2]": "passed",
    "tests.test_format::test_format_right_margin": "xfailed",
    "tests.test_format::test_format_json_ops": "passed",
    "tests.test_format::test_compact[case when foo then 1 else bar end-case\\n    when foo then 1\\n    else bar\\nend-case when foo then 1 else bar end]": "passed",
    "tests.test_format::test_strip_ws_removes_trailing_ws_in_groups": "passed",
    "tests.test_grouping::test_grouping_parenthesis": "passed",
    "tests.test_grouping::test_grouping_assignment[foo := 1;]": "passed",
    "tests.test_grouping::test_grouping_assignment[foo := 1]": "passed",
    "tests.test_grouping::test_grouping_typed_literal[x > DATE '2020-01-01']": "passed",
    "tests.test_grouping::test_grouping_typed_literal[x > TIMESTAMP '2020-01-01 00:00:00']": "passed",
    "tests.test_grouping::test_compare_expr[select a from b where c < d + e-Identifier-Identifier]": "passed",
    "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '1 day'-Identifier-TypedLiteral]": "passed",
    "tests.test_grouping::test_compare_expr[select a from b where c < d + interval '6' month-Identifier-TypedLiteral]": "passed",
    "tests.test_grouping::test_compare_expr[select a from b where c < current_timestamp - interval '1 day'-Token-TypedLiteral]": "passed",
    "tests.test_grouping::test_grouping_identifiers": "passed",
    "tests.test_grouping::test_simple_identifiers[1 as f]": "passed",
    "tests.test_grouping::test_simple_identifiers[foo as f]": "passed",
    "tests.test_grouping::test_simple_identifiers[foo f]": "passed",
    "tests.test_grouping::test_simple_identifiers[1/2 as f]": "passed",
    "tests.test_grouping::test_simple_identifiers[1/2 f]": "passed",
    "tests.test_grouping::test_simple_identifiers[1<2 as f]": "passed",
    "tests.test_grouping::test_simple_identifiers[1<2 f]": "passed",
    "tests.test_grouping::test_group_identifier_list[foo, bar]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a), sum(b)]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a) as x, b as y]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a)::integer, b]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a)/count(b) as x, y]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a)::integer as x, y]": "passed",
    "tests.test_grouping::test_group_identifier_list[sum(a)::integer/count(b) as x, y]": "passed",
    "tests.test_grouping::test_grouping_identifier_wildcard": "passed",
    "tests.test_grouping::test_grouping_identifier_name_wildcard": "passed",
    "tests.test_grouping::test_grouping_identifier_invalid": "passed",
    "tests.test_grouping::test_grouping_identifier_invalid_in_middle": "passed",
    "tests.test_grouping::test_grouping_identifer_as[foo as (select *)]": "passed",
    "tests.test_grouping::test_grouping_identifer_as[foo as(select *)]": "passed",
    "tests.test_grouping::test_grouping_identifier_as_invalid": "passed",
    "tests.test_grouping::test_grouping_identifier_function": "passed",
    "tests.test_grouping::test_grouping_operation[foo+100]": "passed",
    "tests.test_grouping::test_grouping_operation[foo + 100]": "passed",
    "tests.test_grouping::test_grouping_operation[foo*100]": "passed",
    "tests.test_grouping::test_grouping_identifier_list": "passed",
    "tests.test_grouping::test_grouping_identifier_list_subquery": "passed",
    "tests.test_grouping::test_grouping_identifier_list_case": "passed",
    "tests.test_grouping::test_grouping_identifier_list_other": "passed",
    "tests.test_grouping::test_grouping_identifier_list_with_inline_comments": "passed",
    "tests.test_grouping::test_grouping_identifiers_with_operators": "passed",
    "tests.test_grouping::test_grouping_identifier_list_with_order": "passed",
    "tests.test_grouping::test_grouping_nested_identifier_with_order": "passed",
    "tests.test_grouping::test_grouping_where": "passed",
    "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union select 2]": "passed",
    "tests.test_grouping::test_grouping_where_union[select 1 where 1 = 2 union all select 2]": "passed",
    "tests.test_grouping::test_returning_kw_ends_where_clause": "passed",
    "tests.test_grouping::test_into_kw_ends_where_clause": "passed",
    "tests.test_grouping::test_grouping_typecast[select foo::integer from bar-integer]": "passed",
    "tests.test_grouping::test_grouping_typecast[select (current_database())::information_schema.sql_identifier-information_schema.sql_identifier]": "passed",
    "tests.test_grouping::test_grouping_alias": "passed",
    "tests.test_grouping::test_grouping_alias_case": "passed",
    "tests.test_grouping::test_grouping_alias_ctas": "passed",
    "tests.test_grouping::test_grouping_alias_ctas_lowercase_as": "passed",
    "tests.test_grouping::test_grouping_subquery_no_parens": "passed",
    "tests.test_grouping::test_grouping_alias_returns_none[foo.bar]": "passed",
    "tests.test_grouping::test_grouping_alias_returns_none[x, y]": "passed",
    "tests.test_grouping::test_grouping_alias_returns_none[x > y]": "passed",
    "tests.test_grouping::test_grouping_alias_returns_none[x / y]": "passed",
    "tests.test_grouping::test_grouping_idlist_function": "passed",
    "tests.test_grouping::test_grouping_comparison_exclude": "passed",
    "tests.test_grouping::test_grouping_function": "passed",
    "tests.test_grouping::test_grouping_function_not_in": "passed",
    "tests.test_grouping::test_grouping_varchar": "passed",
    "tests.test_grouping::test_statement_get_type": "passed",
    "tests.test_grouping::test_identifier_with_operators": "passed",
    "tests.test_grouping::test_identifier_with_op_trailing_ws": "passed",
    "tests.test_grouping::test_identifier_with_string_literals": "passed",
    "tests.test_grouping::test_identifier_consumes_ordering": "passed",
    "tests.test_grouping::test_comparison_with_keywords": "passed",
    "tests.test_grouping::test_comparison_with_floats": "passed",
    "tests.test_grouping::test_comparison_with_parenthesis": "passed",
    "tests.test_grouping::test_comparison_with_strings[=]": "passed",
    "tests.test_grouping::test_comparison_with_strings[!=]": "passed",
    "tests.test_grouping::test_comparison_with_strings[>]": "passed",
    "tests.test_grouping::test_comparison_with_strings[<]": "passed",
    "tests.test_grouping::test_comparison_with_strings[<=]": "passed",
    "tests.test_grouping::test_comparison_with_strings[>=]": "passed",
    "tests.test_grouping::test_comparison_with_strings[~]": "passed",
    "tests.test_grouping::test_comparison_with_strings[~~]": "passed",
    "tests.test_grouping::test_comparison_with_strings[!~~]": "passed",
    "tests.test_grouping::test_comparison_with_strings[LIKE]": "passed",
    "tests.test_grouping::test_comparison_with_strings[NOT LIKE]": "passed",
    "tests.test_grouping::test_comparison_with_strings[ILIKE]": "passed",
    "tests.test_grouping::test_comparison_with_strings[NOT ILIKE]": "passed",
    "tests.test_grouping::test_like_and_ilike_comparison": "passed",
    "tests.test_grouping::test_comparison_with_functions": "passed",
    "tests.test_grouping::test_comparison_with_typed_literal": "passed",
    "tests.test_grouping::test_forloops[FOR]": "passed",
    "tests.test_grouping::test_forloops[FOREACH]": "passed",
    "tests.test_grouping::test_nested_for": "passed",
    "tests.test_grouping::test_begin": "passed",
    "tests.test_grouping::test_keyword_followed_by_parenthesis": "passed",
    "tests.test_grouping::test_nested_begin": "passed",
    "tests.test_grouping::test_aliased_column_without_as": "passed",
    "tests.test_grouping::test_qualified_function": "passed",
    "tests.test_grouping::test_aliased_function_without_as": "passed",
    "tests.test_grouping::test_aliased_literal_without_as": "passed",
    "tests.test_grouping::test_grouping_as_cte": "passed",
    "tests.test_grouping::test_grouping_create_table": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.0]": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.0]": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[1.]": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[-1.]": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[.1]": "passed",
    "tests.test_keywords.TestSQLREGEX::test_float_numbers[-.1]": "passed",
    "tests.test_parse::test_parse_tokenize": "passed",
    "tests.test_parse::test_parse_multistatement": "passed",
    "tests.test_parse::test_parse_newlines[select\\n*from foo;]": "passed",
    "tests.test_parse::test_parse_newlines[select\\r\\n*from foo]": "passed",
    "tests.test_parse::test_parse_newlines[select\\r*from foo]": "passed",
    "tests.test_parse::test_parse_newlines[select\\r\\n*from foo\\n]": "passed",
    "tests.test_parse::test_parse_within": "passed",
    "tests.test_parse::test_parse_child_of": "passed",
    "tests.test_parse::test_parse_has_ancestor": "passed",
    "tests.test_parse::test_parse_float[.5]": "passed",
    "tests.test_parse::test_parse_float[.51]": "passed",
    "tests.test_parse::test_parse_float[1.5]": "passed",
    "tests.test_parse::test_parse_float[12.5]": "passed",
    "tests.test_parse::test_parse_placeholder[select * from foo where user = ?-?]": "passed",
    "tests.test_parse::test_parse_placeholder[select * from foo where user = :1-:1]": "passed",
    "tests.test_parse::test_parse_placeholder[select * from foo where user = :name-:name]": "passed",
    "tests.test_parse::test_parse_placeholder[select * from foo where user = %s-%s]": "passed",
    "tests.test_parse::test_parse_placeholder[select * from foo where user = $a-$a]": "passed",
    "tests.test_parse::test_parse_modulo_not_placeholder": "passed",
    "tests.test_parse::test_parse_access_symbol": "passed",
    "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy": "passed",
    "tests.test_parse::test_parse_square_brackets_notation_isnt_too_greedy2": "passed",
    "tests.test_parse::test_parse_keyword_like_identifier": "passed",
    "tests.test_parse::test_parse_function_parameter": "passed",
    "tests.test_parse::test_parse_function_param_single_literal": "passed",
    "tests.test_parse::test_parse_nested_function": "passed",
    "tests.test_parse::test_parse_casted_params": "passed",
    "tests.test_parse::test_parse_div_operator": "passed",
    "tests.test_parse::test_quoted_identifier": "passed",
    "tests.test_parse::test_valid_identifier_names[foo]": "passed",
    "tests.test_parse::test_valid_identifier_names[_foo]": "passed",
    "tests.test_parse::test_valid_identifier_names[1_data]": "passed",
    "tests.test_parse::test_valid_identifier_names[\\u696d\\u8005\\u540d\\u7a31]": "passed",
    "tests.test_parse::test_psql_quotation_marks": "passed",
    "tests.test_parse::test_double_precision_is_builtin": "passed",
    "tests.test_parse::test_placeholder[?]": "passed",
    "tests.test_parse::test_placeholder[:1]": "passed",
    "tests.test_parse::test_placeholder[:foo]": "passed",
    "tests.test_parse::test_placeholder[%s]": "passed",
    "tests.test_parse::test_placeholder[%(foo)s]": "passed",
    "tests.test_parse::test_scientific_numbers[6.67428E-8-expected0]": "passed",
    "tests.test_parse::test_scientific_numbers[1.988e33-expected1]": "passed",
    "tests.test_parse::test_scientific_numbers[1e-12-expected2]": "passed",
    "tests.test_parse::test_scientific_numbers[e1-None]": "passed",
    "tests.test_parse::test_single_quotes_are_strings": "passed",
    "tests.test_parse::test_double_quotes_are_identifiers": "passed",
    "tests.test_parse::test_single_quotes_with_linebreaks": "passed",
    "tests.test_parse::test_sqlite_identifiers": "passed",
    "tests.test_parse::test_simple_1d_array_index": "passed",
    "tests.test_parse::test_2d_array_index": "passed",
    "tests.test_parse::test_array_index_function_result": "passed",
    "tests.test_parse::test_schema_qualified_array_index": "passed",
    "tests.test_parse::test_aliased_array_index": "passed",
    "tests.test_parse::test_array_literal": "passed",
    "tests.test_parse::test_typed_array_definition": "passed",
    "tests.test_parse::test_single_line_comments[select 1 -- foo]": "passed",
    "tests.test_parse::test_single_line_comments[select 1 # foo]": "passed",
    "tests.test_parse::test_names_and_special_names[foo]": "passed",
    "tests.test_parse::test_names_and_special_names[@foo]": "passed",
    "tests.test_parse::test_names_and_special_names[#foo]": "passed",
    "tests.test_parse::test_names_and_special_names[##foo]": "passed",
    "tests.test_parse::test_get_token_at_offset": "passed",
    "tests.test_parse::test_pprint": "passed",
    "tests.test_parse::test_wildcard_multiplication": "passed",
    "tests.test_parse::test_stmt_tokens_parents": "passed",
    "tests.test_parse::test_dbldollar_as_literal[$$foo$$-True]": "passed",
    "tests.test_parse::test_dbldollar_as_literal[$_$foo$_$-True]": "passed",
    "tests.test_parse::test_dbldollar_as_literal[$token$ foo $token$-True]": "passed",
    "tests.test_parse::test_dbldollar_as_literal[$_$ foo $token$bar$token$ baz$_$-True]": "passed",
    "tests.test_parse::test_dbldollar_as_literal[$A$ foo $B$-False]": "passed",
    "tests.test_parse::test_non_ascii": "passed",
    "tests.test_parse::test_get_real_name": "passed",
    "tests.test_parse::test_get_real_name_multi_part_dotted": "passed",
    "tests.test_parse::test_from_subquery": "passed",
    "tests.test_parse::test_parenthesis": "passed",
    "tests.test_parse::test_configurable_keywords": "passed",
    "tests.test_parse::test_regexp": "passed",
    "tests.test_parse::test_regexp_binary": "passed",
    "tests.test_parse::test_configurable_regex": "passed",
    "tests.test_parse::test_json_operators[->]": "passed",
    "tests.test_parse::test_json_operators[->>]": "passed",
    "tests.test_parse::test_json_operators[#>]": "passed",
    "tests.test_parse::test_json_operators[#>>]": "passed",
    "tests.test_parse::test_json_operators[@>]": "passed",
    "tests.test_parse::test_json_operators[<@]": "passed",
    "tests.test_parse::test_json_operators[||]": "passed",
    "tests.test_parse::test_json_operators[-]": "passed",
    "tests.test_parse::test_json_operators[#-]": "passed",
    "tests.test_regressions::test_issue9": "passed",
    "tests.test_regressions::test_issue13": "passed",
    "tests.test_regressions::test_issue26[--hello]": "passed",
    "tests.test_regressions::test_issue26[-- hello]": "passed",
    "tests.test_regressions::test_issue26[--hello\\n]": "passed",
    "tests.test_regressions::test_issue26[--]": "passed",
    "tests.test_regressions::test_issue26[--\\n]": "passed",
    "tests.test_regressions::test_issue34[create]": "passed",
    "tests.test_regressions::test_issue34[CREATE]": "passed",
    "tests.test_regressions::test_issue35": "passed",
    "tests.test_regressions::test_issue38": "passed",
    "tests.test_regressions::test_issue39": "passed",
    "tests.test_regressions::test_issue40": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select x.y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select x.y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select x.\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select \"x\".y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_name-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select x.y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select x.\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_real_name-y-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select x.y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select x.\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_parent_name-x-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select x.y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select x.\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select \"x\".y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_alias-z-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select x.y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select x.\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".y::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as z from foo]": "passed",
    "tests.test_regressions::test_issue78[get_typecast-text-select \"x\".\"y\"::text as \"z\" from foo]": "passed",
    "tests.test_regressions::test_issue83": "passed",
    "tests.test_regressions::test_comment_encoding_when_reindent": "passed",
    "tests.test_regressions::test_parse_sql_with_binary": "passed",
    "tests.test_regressions::test_dont_alias_keywords": "passed",
    "tests.test_regressions::test_format_accepts_encoding": "passed",
    "tests.test_regressions::test_stream": "passed",
    "tests.test_regressions::test_issue90": "passed",
    "tests.test_regressions::test_except_formatting": "passed",
    "tests.test_regressions::test_null_with_as": "passed",
    "tests.test_regressions::test_issue190_open_file": "passed",
    "tests.test_regressions::test_issue193_splitting_function": "passed",
    "tests.test_regressions::test_issue194_splitting_function": "passed",
    "tests.test_regressions::test_issue186_get_type": "passed",
    "tests.test_regressions::test_issue212_py2unicode": "passed",
    "tests.test_regressions::test_issue213_leadingws": "passed",
    "tests.test_regressions::test_issue227_gettype_cte": "passed",
    "tests.test_regressions::test_issue207_runaway_format": "passed",
    "tests.test_regressions::test_token_next_doesnt_ignore_skip_cm": "passed",
    "tests.test_regressions::test_issue284_as_grouping[SELECT x AS]": "passed",
    "tests.test_regressions::test_issue284_as_grouping[AS]": "passed",
    "tests.test_regressions::test_issue315_utf8_by_default": "passed",
    "tests.test_regressions::test_issue322_concurrently_is_keyword": "passed",
    "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop;]": "passed",
    "tests.test_regressions::test_issue359_index_error_assignments[SELECT @min_price:=MIN(price), @max_price:=MAX(price) FROM shop]": "passed",
    "tests.test_regressions::test_issue469_copy_as_psql_command": "passed",
    "tests.test_regressions::test_issue484_comments_and_newlines": "passed",
    "tests.test_regressions::test_issue485_split_multi": "passed",
    "tests.test_regressions::test_issue489_tzcasts": "passed",
    "tests.test_regressions::test_issue562_tzcasts": "passed",
    "tests.test_regressions::test_as_in_parentheses_indents": "passed",
    "tests.test_regressions::test_format_invalid_where_clause": "passed",
    "tests.test_regressions::test_splitting_at_and_backticks_issue588": "passed",
    "tests.test_regressions::test_comment_between_cte_clauses_issue632": "passed",
    "tests.test_regressions::test_copy_issue672": "passed",
    "tests.test_regressions::test_primary_key_issue740": "passed",
    "tests.test_regressions::test_alter_table_row_format_issue773": "passed",
    "tests.test_regressions::test_materialized_view_issue752": "passed",
    "tests.test_regressions::test_between_leading_dot_float_issue601[a BETWEEN .03 AND .06]": "passed",
    "tests.test_regressions::test_between_leading_dot_float_issue601[a between .03 and .06]": "passed",
    "tests.test_regressions::test_keyword_before_qualified_name_still_grouped": "passed",
    "tests.test_regressions::test_max_recursion": "passed",
    "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options0]": "passed",
    "tests.test_regressions::test_format_malformed_input_does_not_crash[( as )-options1]": "passed",
    "tests.test_regressions::test_format_malformed_input_does_not_crash[( :: )-options2]": "passed",
    "tests.test_regressions::test_format_malformed_input_does_not_crash[case , end-options3]": "passed",
    "tests.test_regressions::test_format_malformed_input_does_not_crash[case when a then begin b end else c end-options4]": "passed",
    "tests.test_repro::test_split_transaction_begin_deferred": "passed",
    "tests.test_repro::test_split_transaction_begin_work": "passed",
    "tests.test_split::test_split_semicolon": "passed",
    "tests.test_split::test_split_backslash": "passed",
    "tests.test_split::test_split_create_function[function.sql]": "passed",
    "tests.test_split::test_split_create_function[function_psql.sql]": "passed",
    "tests.test_split::test_split_create_function[function_psql2.sql]": "passed",
    "tests.test_split::test_split_create_function[function_psql3.sql]": "passed",
    "tests.test_split::test_split_create_function[function_psql4.sql]": "passed",
    "tests.test_split::test_split_dashcomments": "passed",
    "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\n]": "passed",
    "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r]": "passed",
    "tests.test_split::test_split_dashcomments_eol[select foo; -- comment\\r\\n]": "passed",
    "tests.test_split::test_split_dashcomments_eol[select foo; -- comment]": "passed",
    "tests.test_split::test_split_begintag": "passed",
    "tests.test_split::test_split_begintag_2": "passed",
    "tests.test_split::test_split_dropif": "passed",
    "tests.test_split::test_split_comment_with_umlaut": "passed",
    "tests.test_split::test_split_comment_end_of_line": "passed",
    "tests.test_split::test_split_casewhen": "passed",
    "tests.test_split::test_split_casewhen_procedure": "passed",
    "tests.test_split::test_split_cursor_declare": "passed",
    "tests.test_split::test_split_if_function": "passed",
    "tests.test_split::test_split_stream": "passed",
    "tests.test_split::test_split_encoding_parsestream": "passed",
    "tests.test_split::test_split_unicode_parsestream": "passed",
    "tests.test_split::test_split_simple": "passed",
    "tests.test_split::test_split_ignores_empty_newlines": "passed",
    "tests.test_split::test_split_quotes_with_new_line": "passed",
    "tests.test_split::test_split_mysql_handler_for": "passed",
    "tests.test_split::test_split_strip_semicolon[select * from foo;-expected0]": "passed",
    "tests.test_split::test_split_strip_semicolon[select * from foo-expected1]": "passed",
    "tests.test_split::test_split_strip_semicolon[select * from foo; select * from bar;-expected2]": "passed",
    "tests.test_split::test_split_strip_semicolon[  select * from foo;\\n\\nselect * from bar;\\n\\n\\n\\n-expected3]": "passed",
    "tests.test_split::test_split_strip_semicolon[select * from foo\\n\\n;  bar-expected4]": "passed",
    "tests.test_split::test_split_strip_semicolon_procedure": "passed",
    "tests.test_split::test_split_go[USE foo;\\nGO\\nSELECT 1;\\nGO-4]": "passed",
    "tests.test_split::test_split_go[SELECT * FROM foo;\\nGO-2]": "passed",
    "tests.test_split::test_split_go[USE foo;\\nGO 2\\nSELECT 1;-3]": "passed",
    "tests.test_split::test_split_multiple_case_in_begin": "passed",
    "tests.test_split::test_split_if_exists_in_begin_end": "passed",
    "tests.test_split::test_split_begin_end_semicolons": "passed",
    "tests.test_split::test_split_begin_end_procedure": "passed",
    "tests.test_split::test_split_begin_transaction": "passed",
    "tests.test_split::test_split_begin_transaction_formatted": "passed",
    "tests.test_split::test_split_anonymous_begin_end_for": "passed",
    "tests.test_split::test_split_anonymous_begin_end_case_inline": "passed",
    "tests.test_split::test_split_for_update_in_begin_end": "passed",
    "tests.test_split::test_split_multiple_for_loops_in_begin_end": "passed",
    "tests.test_split::test_split_procedural_case_end_case": "passed",
    "tests.test_split::test_split_standalone_for_update": "passed",
    "tests.test_tokenize::test_tokenize_simple": "passed",
    "tests.test_tokenize::test_tokenize_backticks": "passed",
    "tests.test_tokenize::test_tokenize_linebreaks[foo\\nbar\\n]": "passed",
    "tests.test_tokenize::test_tokenize_linebreaks[foo\\rbar\\r]": "passed",
    "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\r\\n]": "passed",
    "tests.test_tokenize::test_tokenize_linebreaks[foo\\r\\nbar\\n]": "passed",
    "tests.test_tokenize::test_tokenize_inline_keywords": "passed",
    "tests.test_tokenize::test_tokenize_negative_numbers": "passed",
    "tests.test_tokenize::test_token_str": "passed",
    "tests.test_tokenize::test_token_repr": "passed",
    "tests.test_tokenize::test_token_flatten": "passed",
    "tests.test_tokenize::test_tokenlist_repr": "passed",
    "tests.test_tokenize::test_single_quotes": "passed",
    "tests.test_tokenize::test_tokenlist_first": "passed",
    "tests.test_tokenize::test_tokenlist_token_matching": "passed",
    "tests.test_tokenize::test_stream_simple": "passed",
    "tests.test_tokenize::test_stream_error": "passed",
    "tests.test_tokenize::test_parse_join[JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[LEFT JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[LEFT OUTER JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[FULL OUTER JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[NATURAL JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[CROSS JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[STRAIGHT JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[INNER JOIN]": "passed",
    "tests.test_tokenize::test_parse_join[LEFT INNER JOIN]": "passed",
    "tests.test_tokenize::test_parse_union": "passed",
    "tests.test_tokenize::test_parse_endifloop[END IF]": "passed",
    "tests.test_tokenize::test_parse_endifloop[END   IF]": "passed",
    "tests.test_tokenize::test_parse_endifloop[END\\t\\nIF]": "passed",
    "tests.test_tokenize::test_parse_endifloop[END LOOP]": "passed",
    "tests.test_tokenize::test_parse_endifloop[END   LOOP]": "passed",
    "tests.test_tokenize::test_parse_endifloop[END\\t\\nLOOP]": "passed",
    "tests.test_tokenize::test_parse_order[ASC]": "passed",
    "tests.test_tokenize::test_parse_order[DESC]": "passed",
    "tests.test_tokenize::test_parse_order[NULLS FIRST]": "passed",
    "tests.test_tokenize::test_parse_order[NULLS LAST]": "passed",
    "tests.test_tokenize::test_parse_order[ASC NULLS FIRST]": "passed",
    "tests.test_tokenize::test_parse_order[ASC NULLS LAST]": "passed",
    "tests.test_tokenize::test_parse_order[DESC NULLS FIRST]": "passed",
    "tests.test_tokenize::test_parse_order[DESC NULLS LAST]": "passed",
    "tests.test_tokenize::test_parse_identifiers[foo]": "passed",
    "tests.test_tokenize::test_parse_identifiers[Foo]": "passed",
    "tests.test_tokenize::test_parse_identifiers[FOO]": "passed",
    "tests.test_tokenize::test_parse_identifiers[v$name]": "passed",
    "tests.test_tokenize::test_parse_group_by": "passed",
    "tests.test_tokenize::test_parse_order_by": "passed",
    "tests.test_tokenize::test_parse_window_as": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[LIKE]": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[ILIKE]": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT LIKE]": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT ILIKE]": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT   LIKE]": "passed",
    "tests.test_tokenize::test_like_and_ilike_parsed_as_comparisons[NOT    ILIKE]": "passed",
    "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[LIKEaaa]": "passed",
    "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[bILIKE]": "passed",
    "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[aaILIKEbb]": "passed",
    "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTLIKE]": "passed",
    "tests.test_tokenize::test_near_like_and_ilike_parsed_appropriately[NOTILIKE]": "passed",
    "tests.test_tokenize::test_parse_tzcast[AT TIME ZONE 'UTC']": "passed",
    "tests.test_tokenize::test_cli_commands": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*' FROM t; /* c */ SELECT 1-expected0]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '*/' FROM t; /* c */ SELECT 1-expected1]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '/*+' FROM t; /*+ h */ SELECT 1-expected2]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- /*\\n/* c */ SELECT 1-expected3]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT \"/*\" FROM t; /* c */ SELECT 1-expected4]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$$' FROM t, $$x$$-expected5]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[-- $$\\nDO $$ BEGIN NULL; END $$-expected6]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT '$t$' FROM t, $t$x$t$-expected7]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$$-expected8]": "passed",
    "tests.test_tokenize::test_delimiters_in_strings_and_comments[SELECT $$$a$$-expected9]": "passed",
    "tests.test_utils::test_remove_quotes[None-None]": "passed",
    "tests.test_utils::test_remove_quotes['foo'-foo]": "passed",
    "tests.test_utils::test_remove_quotes[\"foo\"-foo]": "passed",
    "tests.test_utils::test_remove_quotes[`foo`-foo]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[-expected0]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[select 1-expected1]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[a\\nb\\r\\nc\\rd-expected2]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[a\\n-expected3]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[select 'a\\nb'\\nfrom t-expected4]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[select \"a\\r\\nb\"\\nfrom t-expected5]": "passed",
    "tests.test_utils::test_split_unquoted_newlines['a\\\\'\\nb'\\nc-expected6]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[\"a\\\\\"\\nb\"\\nc-expected7]": "passed",
    "tests.test_utils::test_split_unquoted_newlines['a\"\\nb'\\nc-expected8]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[a'b\\nc-expected9]": "passed",
    "tests.test_utils::test_split_unquoted_newlines[a\"b\\nc-expected10]": "passed",
    "tests.test_utils::test_split_unquoted_newlines['a\\\\\\nb'\\nc-expected11]": "passed"
  },
  "failures": [],
  "failure_details": {},
  "source_locations": [],
  "duration": 1.6,
  "error": ""
}
````

### files_changed

````json
[
  "sqlparse/engine/statement_splitter.py",
  "tests/test_repro.py"
]
````

### Lệnh chấm 1

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_bug-005_iz1lo36_/candidate"
  ],
  "cwd": "/tmp/grade_bug-005_iz1lo36_/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-005_iz1lo36_/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.021
}
````

stdout:

````text
/tmp/grade_bug-005_iz1lo36_/candidate/sqlparse/__init__.py

````

stderr:

````text

````

### Lệnh chấm 2

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_bug-005_iz1lo36_/candidate",
    "-c",
    "/tmp/grade_bug-005_iz1lo36_/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_bug-005_iz1lo36_/junit.xml",
    "--basetemp=/tmp/grade_bug-005_iz1lo36_/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_bug-005_iz1lo36_/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_bug-005_iz1lo36_/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-005_iz1lo36_/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.454
}
````

stdout:

````text
........................................................................ [ 13%]
........x..........................x.................................... [ 26%]
........................................................................ [ 39%]
........................................................................ [ 52%]
........................................................................ [ 66%]
.......................X................................................ [ 79%]
........................................................................ [ 92%]
.........................................                                [100%]
542 passed, 2 xfailed, 1 xpassed in 1.69s

````

stderr:

````text

````

## Diff thực tế của sandbox

````diff
--- a/sqlparse/engine/statement_splitter.py
+++ b/sqlparse/engine/statement_splitter.py
@@ -130,7 +130,7 @@
         # it's a transaction statement, not a block.
         if self._seen_begin and \
                 (ttype is T.Keyword or ttype is T.Name) and \
-                unified in ('TRANSACTION',):
+                unified in ('TRANSACTION', 'WORK', 'DEFERRED', 'IMMEDIATE', 'EXCLUSIVE'):
             self._seen_begin = False
             if self._block_stack and self._block_stack[-1] == 'BEGIN':
                 self._block_stack.pop()
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,23 @@
+import sqlparse
+
+def test_split_transaction_begin_deferred():
+    """
+    Reproduces the issue where sqlparse.split() incorrectly treats transaction-starting
+    BEGIN statements (like BEGIN DEFERRED;) as procedural BEGIN ... END blocks.
+    """
+    sql = "BEGIN DEFERRED; INSERT INTO users VALUES (1); COMMIT;"
+    expected = ['BEGIN DEFERRED;', 'INSERT INTO users VALUES (1);', 'COMMIT;']
+    stmts = sqlparse.split(sql)
+    
+    # We normalize whitespace for comparison if necessary, but split() usually preserves it.
+    # The issue report shows exact strings.
+    assert stmts == expected
+
+def test_split_transaction_begin_work():
+    """
+    Additional check for BEGIN WORK;
+    """
+    sql = "BEGIN WORK; SELECT 1;"
+    expected = ['BEGIN WORK;', 'SELECT 1;']
+    stmts = sqlparse.split(sql)
+    assert stmts == expected

````

## Raw và trace

[chat-job.json](chat-job.json) · [chat-trace.json](chat-trace.json) · [final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [hidden-grade.json](hidden-grade.json) · [initial-state.json](initial-state.json) · [sandbox-job.json](sandbox-job.json) · [sandbox-trace.json](sandbox-trace.json)

## Các lượt trước đã giữ nguyên raw để đối chiếu

- [attempt_before_phase15](attempt_before_phase15/fresh-result.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
