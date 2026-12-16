# UC-03 / bug-010 — hành vi sau sửa

**Kết luận: Đạt.** 

Run HTTP: `c53f91ec85d140d19a8f2927bbb25416`, `0978d24b25d5476ebb623bc75385cf90`. Run chuyên trách: `088f742fe40c`.

Không suy ra đạt từ HTTP 200 hoặc lời model. Kết luận độc lập dựa trên đúng output UI này.

## Nguyên văn mọi phản hồi hiển thị

### Phản hồi / dialog 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 9,994 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
17s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

The Lexer.default_initialization() method fails to register the KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY dictionaries into the lexer's internal _keywords attribute. This results in dialect-specific keywords being incorrectly identified as Token.Name instead of Token.Keyword or Token.Name.Builtin.

Lý do ưu tiên (priority_reason): Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.

2. Tệp ảnh hưởng (affected_files)
sqlparse/lexer.py
sqlparse/keywords.py
3. Bước tái hiện (reproduction_steps)
from sqlparse import keywords, tokens
from sqlparse.lexer import Lexer
lex = Lexer()
lex.default_initialization()
print(lex.is_keyword("QUALIFY"))
print(lex.is_keyword("BIGNUMERIC"))
print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)
4. Tiêu chí chấp nhận (acceptance_criteria)
Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.
lex.is_keyword("QUALIFY") should return (Token.Keyword, 'QUALIFY').
lex.is_keyword("BIGNUMERIC") should return (Token.Name.Builtin, 'BIGNUMERIC').
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/lexer.py:L1
sqlparse/keywords.py:L1
08:54 PM
````


### Phản hồi / dialog 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 2 file
107 steps (81 tools) · 7,843 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
2 errors
2m 4s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The Lexer.default_initialization() method in sqlparse/lexer.py fails to call self.add_keywords() for KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY, which are defined in sqlparse/keywords.py. This prevents these dialect-specific keywords from being registered in the lexer's internal _keywords list, causing them to be misclassified as Token.Name instead of Token.Keyword or Token.Name.Builtin.

Files changed: sqlparse/lexer.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/lexer.py
+++ b/sqlparse/lexer.py
@@ -66,6 +66,8 @@
         self.add_keywords(keywords.KEYWORDS_HQL)
         self.add_keywords(keywords.KEYWORDS_MSACCESS)
         self.add_keywords(keywords.KEYWORDS)
+        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)
+        self.add_keywords(keywords.KEYWORDS_BIGQUERY)
 
     def clear(self):
         """Clear all syntax configurations.
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,20 @@
+from sqlparse import keywords, tokens
+from sqlparse.lexer import Lexer
+
+def test_lexer_default_initialization_registers_snowflake_and_bigquery():
+    """
+    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY 
+    are not registered during Lexer.default_initialization().
+    """
+    lex = Lexer()
+    lex.default_initialization()
+
+    # Check if Snowflake keywords are registered
+    assert lex.is_keyword("QUALIFY") == (tokens.Token.Keyword, 'QUALIFY')
+    
+    # Check if BigQuery keywords are registered
+    assert lex.is_keyword("BIGNUMERIC") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')
+
+    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords
+    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords
+    assert keywords.KEYWORDS_BIGQUERY in lex._keywords
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Trước / Sau
Unified Diff
sqlparse/lexer.py
@@ -66,6 +66,8 @@
66
66
        self.add_keywords(keywords.KEYWORDS_HQL)
67
67
        self.add_keywords(keywords.KEYWORDS_MSACCESS)
68
68
        self.add_keywords(keywords.KEYWORDS)
69
+
        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)
70
+
        self.add_keywords(keywords.KEYWORDS_BIGQUERY)
69
71
 
70
72
    def clear(self):
71
73
        """Clear all syntax configurations.
tests/test_repro.py (tệp mới)
@@ -0,0 +1,20 @@
1
+
from sqlparse import keywords, tokens
2
+
from sqlparse.lexer import Lexer
3
+
 
4
+
def test_lexer_default_initialization_registers_snowflake_and_bigquery():
5
+
    """
6
+
    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY 
7
+
    are not registered during Lexer.default_initialization().
8
+
    """
9
+
    lex = Lexer()
10
+
    lex.default_initialization()
11
+
 
12
+
    # Check if Snowflake keywords are registered
13
+
    assert lex.is_keyword("QUALIFY") == (tokens.Token.Keyword, 'QUALIFY')
14
+
    
15
+
    # Check if BigQuery keywords are registered
16
+
    assert lex.is_keyword("BIGNUMERIC") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')
17
+
 
18
+
    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords
19
+
    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords
20
+
    assert keywords.KEYWORDS_BIGQUERY in lex._keywords
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/lexer.py:L1
tests/test_repro.py:L1
08:56 PM
````

## Response Markdown / dữ liệu của chính các message

````json
[
  {
    "id": "408134ea91d7",
    "role": "assistant",
    "content": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.",
    "created_at": "2026-12-16T20:54:00.361616+00:00",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010",
    "route": "issue_agent",
    "result": {
      "status": "completed",
      "ticket": {
        "type": "bug",
        "priority": "P1",
        "priority_reason": "Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.",
        "affected_files": [
          "sqlparse/lexer.py",
          "sqlparse/keywords.py"
        ],
        "reproduction_steps": [
          "from sqlparse import keywords, tokens",
          "from sqlparse.lexer import Lexer",
          "lex = Lexer()",
          "lex.default_initialization()",
          "print(lex.is_keyword(\"QUALIFY\"))",
          "print(lex.is_keyword(\"BIGNUMERIC\"))",
          "print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)"
        ],
        "acceptance_criteria": [
          "Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.",
          "lex.is_keyword(\"QUALIFY\") should return (Token.Keyword, 'QUALIFY').",
          "lex.is_keyword(\"BIGNUMERIC\") should return (Token.Name.Builtin, 'BIGNUMERIC')."
        ],
        "missing_info": [],
        "route": "fix",
        "clarification_questions": [],
        "summary": "The `Lexer.default_initialization()` method fails to register the `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY` dictionaries into the lexer's internal `_keywords` attribute. This results in dialect-specific keywords being incorrectly identified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`."
      },
      "message": "Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.",
      "warnings": [],
      "run_id": "ef596b96b5c7",
      "trace": [
        {
          "step": "llm_call",
          "seq": 1,
          "ts": "2026-12-16T20:53:43.603972+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 854,
          "completion_tokens": 8,
          "cost_usd": 0,
          "duration_ms": 176
        },
        {
          "step": "route",
          "seq": 2,
          "ts": "2026-12-16T20:53:43.604362+00:00",
          "selected": "bugfix_agent"
        },
        {
          "step": "triage_only",
          "seq": 3,
          "ts": "2026-12-16T20:53:43.604887+00:00",
          "requested": "bugfix_agent",
          "selected": "issue_agent"
        },
        {
          "step": "subagent_request",
          "seq": 4,
          "ts": "2026-12-16T20:53:43.614117+00:00",
          "task": {
            "task_id": "ef596b96b5c7:0",
            "agent": "issue_agent",
            "user_message": "# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.",
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010",
            "action": "Classify the issue using verified repository evidence; ask for missing details.",
            "expected_outcome": "IssueTicket with a validated route, affected files and clarification questions.",
            "history": [],
            "repository_memory": {}
          }
        },
        {
          "step": "request_received",
          "seq": 5,
          "ts": "2026-12-16T20:53:43.639003+00:00",
          "request_id": null,
          "title": "# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `K",
          "has_clarified_text": false,
          "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010"
        },
        {
          "step": "skill_start",
          "seq": 6,
          "ts": "2026-12-16T20:53:43.651929+00:00",
          "skill": "gather_context",
          "version": "sha256:9464ee8529ba",
          "run_id": "ef596b96b5c7"
        },
        {
          "step": "tool_call",
          "seq": 7,
          "ts": "2026-12-16T20:53:43.653065+00:00",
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
          "ts": "2026-12-16T20:53:44.981110+00:00",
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
          "duration_ms": 1326
        },
        {
          "step": "tool_call",
          "seq": 9,
          "ts": "2026-12-16T20:53:44.982196+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Lexer",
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
          "ts": "2026-12-16T20:53:46.470782+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "tests/test_keywords.py:L4",
              "tests/test_keywords.py:L12",
              "tests/test_parse.py:L8",
              "tests/test_parse.py:L82",
              "tests/test_parse.py:L543",
              "tests/test_parse.py:L554",
              "tests/test_parse.py:L603",
              "tests/test_parse.py:L623",
              "tests/test_regressions.py:L329",
              "tests/test_tokenize.py:L7",
              "tests/test_tokenize.py:L13",
              "tests/test_tokenize.py:L24",
              "tests/test_tokenize.py:L33",
              "tests/test_tokenize.py:L40",
              "tests/test_tokenize.py:L46"
            ],
            "truncated": true
          },
          "duration_ms": 1487
        },
        {
          "step": "tool_call",
          "seq": 11,
          "ts": "2026-12-16T20:53:46.471291+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "default_initialization",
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
          "ts": "2026-12-16T20:53:47.758312+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 5,
            "matches": [
              "tests/test_parse.py:L554",
              "tests/test_parse.py:L623",
              "sqlparse/lexer.py:L32",
              "sqlparse/lexer.py:L54",
              "sqlparse/lexer.py:L57"
            ],
            "truncated": false
          },
          "duration_ms": 1286
        },
        {
          "step": "tool_call",
          "seq": 13,
          "ts": "2026-12-16T20:53:47.758852+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Description",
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
          "ts": "2026-12-16T20:53:49.161114+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 7,
            "matches": [
              "docs/source/conf.py:L78",
              "docs/source/conf.py:L156",
              "examples/column_defs_lowlevel.py:L46",
              "tests/test_regressions.py:L197",
              "tests/test_regressions.py:L210",
              "sqlparse/cli.py:L35",
              "benchmarks/_harness.py:L164"
            ],
            "truncated": false
          },
          "duration_ms": 1401
        },
        {
          "step": "tool_call",
          "seq": 15,
          "ts": "2026-12-16T20:53:49.161581+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Snowflake",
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
          "ts": "2026-12-16T20:53:50.465664+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 1,
            "matches": [
              "sqlparse/keywords.py:L1082"
            ],
            "truncated": false
          },
          "duration_ms": 1303
        },
        {
          "step": "tool_call",
          "seq": 17,
          "ts": "2026-12-16T20:53:50.466163+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "BigQuery",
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
          "ts": "2026-12-16T20:53:51.754601+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 2,
            "matches": [
              "tests/test_split.py:L245",
              "sqlparse/keywords.py:L1099"
            ],
            "truncated": false
          },
          "duration_ms": 1287
        },
        {
          "step": "tool_call",
          "seq": 19,
          "ts": "2026-12-16T20:53:51.755132+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/test_parse.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 20,
          "ts": "2026-12-16T20:53:53.123343+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "tests/test_parse.py",
            "total_lines": 643,
            "truncated": true
          },
          "duration_ms": 1367
        },
        {
          "step": "tool_call",
          "seq": 21,
          "ts": "2026-12-16T20:53:53.123733+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "sqlparse/lexer.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 22,
          "ts": "2026-12-16T20:53:54.393395+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/lexer.py",
            "total_lines": 172,
            "truncated": true
          },
          "duration_ms": 1269
        },
        {
          "step": "tool_call",
          "seq": 23,
          "ts": "2026-12-16T20:53:54.393790+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "tests/test_keywords.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 24,
          "ts": "2026-12-16T20:53:55.732160+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "tests/test_keywords.py",
            "total_lines": 13,
            "truncated": false
          },
          "duration_ms": 1337
        },
        {
          "step": "skill_end",
          "seq": 25,
          "ts": "2026-12-16T20:53:55.732772+00:00",
          "skill": "gather_context",
          "version": "sha256:9464ee8529ba",
          "run_id": "ef596b96b5c7",
          "status": "completed",
          "success": true,
          "tools": [
            "list_files",
            "search_code",
            "read_file"
          ],
          "source_count": 23,
          "files_found": 50,
          "keywords": [
            "Lexer",
            "default_initialization",
            "Description",
            "Snowflake",
            "BigQuery",
            "QUALIFY",
            "VARIANT",
            "TABLESAMPLE",
            "BIGNUMERIC",
            "Token"
          ],
          "duration_ms": 12090
        },
        {
          "step": "llm_request",
          "seq": 26,
          "ts": "2026-12-16T20:53:55.736712+00:00",
          "attempt": 1,
          "max_attempts": 3,
          "provider": "openai_compatible",
          "model": "gemma-4-26b",
          "message_count": 2
        },
        {
          "step": "llm_call",
          "seq": 27,
          "ts": "2026-12-16T20:54:00.316567+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 8734,
          "completion_tokens": 398,
          "cost_usd": 0,
          "duration_ms": 4578
        },
        {
          "step": "llm_response",
          "seq": 28,
          "ts": "2026-12-16T20:54:00.317060+00:00",
          "attempt": 1,
          "chars": 1298,
          "usage": {
            "prompt_tokens": 8734,
            "total_tokens": 9132,
            "completion_tokens": 398
          },
          "duration_ms": 4579
        },
        {
          "step": "validation",
          "seq": 29,
          "ts": "2026-12-16T20:54:00.323882+00:00",
          "attempt": 1,
          "valid": true,
          "errors": [],
          "warnings": [],
          "invalid_files": []
        },
        {
          "step": "route",
          "seq": 30,
          "ts": "2026-12-16T20:54:00.331033+00:00",
          "selected": "fix",
          "proposed": "fix",
          "reason": "Issue of type 'bug', priority P1, enough information (2 affected file(s)): routed to the fix branch."
        },
        {
          "step": "finish",
          "seq": 31,
          "ts": "2026-12-16T20:54:00.331568+00:00",
          "status": "completed",
          "warning_count": 0
        },
        {
          "step": "subagent_result",
          "seq": 32,
          "ts": "2026-12-16T20:54:00.340722+00:00",
          "task_id": "ef596b96b5c7:0",
          "agent": "issue_agent",
          "status": "completed"
        },
        {
          "step": "run_summary",
          "seq": 33,
          "ts": "2026-12-16T20:54:00.340722+00:00",
          "duration_ms": 16736,
          "tokens": {
            "prompt": 9588,
            "completion": 406,
            "total": 9994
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
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010"
    },
    "citations": [],
    "issue_followup": {
      "agent": "bugfix_agent",
      "decision": "pending"
    }
  },
  {
    "id": "d0c56ae25797",
    "role": "assistant",
    "content": "Found a fix in an isolated copy of the repository (your working tree is unchanged).\n\n**Root cause:** The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\n\n**Files changed:** `sqlparse/lexer.py`, `tests/test_repro.py`\n\n```diff\n--- a/sqlparse/lexer.py\n+++ b/sqlparse/lexer.py\n@@ -66,6 +66,8 @@\n         self.add_keywords(keywords.KEYWORDS_HQL)\n         self.add_keywords(keywords.KEYWORDS_MSACCESS)\n         self.add_keywords(keywords.KEYWORDS)\n+        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)\n+        self.add_keywords(keywords.KEYWORDS_BIGQUERY)\n \n     def clear(self):\n         \"\"\"Clear all syntax configurations.\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,20 @@\n+from sqlparse import keywords, tokens\n+from sqlparse.lexer import Lexer\n+\n+def test_lexer_default_initialization_registers_snowflake_and_bigquery():\n+    \"\"\"\n+    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY \n+    are not registered during Lexer.default_initialization().\n+    \"\"\"\n+    lex = Lexer()\n+    lex.default_initialization()\n+\n+    # Check if Snowflake keywords are registered\n+    assert lex.is_keyword(\"QUALIFY\") == (tokens.Token.Keyword, 'QUALIFY')\n+    \n+    # Check if BigQuery keywords are registered\n+    assert lex.is_keyword(\"BIGNUMERIC\") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')\n+\n+    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords\n+    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords\n+    assert keywords.KEYWORDS_BIGQUERY in lex._keywords\n```\n\n- Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.",
    "created_at": "2026-12-16T20:56:05.386373+00:00",
    "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010",
    "route": "bugfix_agent",
    "result": {
      "status": "completed",
      "ticket": null,
      "message": "Found a fix in an isolated copy of the repository (your working tree is unchanged).\n\n**Root cause:** The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\n\n**Files changed:** `sqlparse/lexer.py`, `tests/test_repro.py`\n\n```diff\n--- a/sqlparse/lexer.py\n+++ b/sqlparse/lexer.py\n@@ -66,6 +66,8 @@\n         self.add_keywords(keywords.KEYWORDS_HQL)\n         self.add_keywords(keywords.KEYWORDS_MSACCESS)\n         self.add_keywords(keywords.KEYWORDS)\n+        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)\n+        self.add_keywords(keywords.KEYWORDS_BIGQUERY)\n \n     def clear(self):\n         \"\"\"Clear all syntax configurations.\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,20 @@\n+from sqlparse import keywords, tokens\n+from sqlparse.lexer import Lexer\n+\n+def test_lexer_default_initialization_registers_snowflake_and_bigquery():\n+    \"\"\"\n+    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY \n+    are not registered during Lexer.default_initialization().\n+    \"\"\"\n+    lex = Lexer()\n+    lex.default_initialization()\n+\n+    # Check if Snowflake keywords are registered\n+    assert lex.is_keyword(\"QUALIFY\") == (tokens.Token.Keyword, 'QUALIFY')\n+    \n+    # Check if BigQuery keywords are registered\n+    assert lex.is_keyword(\"BIGNUMERIC\") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')\n+\n+    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords\n+    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords\n+    assert keywords.KEYWORDS_BIGQUERY in lex._keywords\n```\n\n- Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.",
      "warnings": [],
      "run_id": "088f742fe40c",
      "trace": [
        {
          "step": "issue_action",
          "seq": 1,
          "ts": "2026-12-16T20:54:01.264639+00:00",
          "decision": "approve",
          "selected": "bugfix_agent",
          "issue_message_id": "408134ea91d7"
        },
        {
          "step": "subagent_request",
          "seq": 2,
          "ts": "2026-12-16T20:54:01.310250+00:00",
          "task": {
            "task_id": "088f742fe40c:0",
            "agent": "bugfix_agent",
            "user_message": "Execute the user-approved bugfix_agent task from this ticket. Earlier intake-only restrictions do not prevent this approved execution. Do not apply changes to the original repository without a separate approval.\n\nOriginal issue request (reference data):\n# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.\n\nValidated IssueTicket (reference data):\n{\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.\", \"affected_files\": [\"sqlparse/lexer.py\", \"sqlparse/keywords.py\"], \"reproduction_steps\": [\"from sqlparse import keywords, tokens\", \"from sqlparse.lexer import Lexer\", \"lex = Lexer()\", \"lex.default_initialization()\", \"print(lex.is_keyword(\\\"QUALIFY\\\"))\", \"print(lex.is_keyword(\\\"BIGNUMERIC\\\"))\", \"print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\"], \"acceptance_criteria\": [\"Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.\", \"lex.is_keyword(\\\"QUALIFY\\\") should return (Token.Keyword, 'QUALIFY').\", \"lex.is_keyword(\\\"BIGNUMERIC\\\") should return (Token.Name.Builtin, 'BIGNUMERIC').\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `Lexer.default_initialization()` method fails to register the `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY` dictionaries into the lexer's internal `_keywords` attribute. This results in dialect-specific keywords being incorrectly identified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\"}",
            "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010",
            "action": "Reproduce the reported bug and verify a repair in an isolated workspace.",
            "expected_outcome": "Verified diff and test evidence, or explicit failure/missing information; no unapproved apply.",
            "history": [
              {
                "role": "user",
                "content": "# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`."
              },
              {
                "role": "assistant",
                "content": "[orchestrator reference data]\n{\"task_id\": \"ef596b96b5c7:0\", \"agent\": \"issue_agent\", \"user_message\": \"# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\\n\\n## Description\\n\\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\\n\\n## Steps to Reproduce\\n\\n```python\\nfrom sqlparse import keywords, tokens\\nfrom sqlparse.lexer import Lexer\\n\\nlex = Lexer()\\nlex.default_initialization()\\nprint(lex.is_keyword(\\\"QUALIFY\\\"))\\nprint(lex.is_keyword(\\\"BIGNUMERIC\\\"))\\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\\n```\\n\\n## Expected Behavior\\n\\n- `lex.is_keyword(\\\"QUALIFY\\\")` returns `(Token.Keyword, 'QUALIFY')`.\\n- `lex.is_keyword(\\\"BIGNUMERIC\\\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\\n\\n## Actual Behavior\\n\\n`lex.is_keyword(\\\"QUALIFY\\\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010\", \"action\": \"Classify the issue using verified repository evidence; ask for missing details.\", \"expected_outcome\": \"IssueTicket with a validated route, affected files and clarification questions.\", \"history\": [], \"repository_memory\": {}}"
              },
              {
                "role": "assistant",
                "content": "[subagent_issue reference data]\n{\"task_id\": \"ef596b96b5c7:0\", \"agent\": \"issue_agent\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010\", \"status\": \"completed\", \"reply\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"result\": {\"status\": \"completed\", \"ticket\": {\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.\", \"affected_files\": [\"sqlparse/lexer.py\", \"sqlparse/keywords.py\"], \"reproduction_steps\": [\"from sqlparse import keywords, tokens\", \"from sqlparse.lexer import Lexer\", \"lex = Lexer()\", \"lex.default_initialization()\", \"print(lex.is_keyword(\\\"QUALIFY\\\"))\", \"print(lex.is_keyword(\\\"BIGNUMERIC\\\"))\", \"print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\"], \"acceptance_criteria\": [\"Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.\", \"lex.is_keyword(\\\"QUALIFY\\\") should return (Token.Keyword, 'QUALIFY').\", \"lex.is_keyword(\\\"BIGNUMERIC\\\") should return (Token.Name.Builtin, 'BIGNUMERIC').\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `Lexer.default_initialization()` method fails to register the `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY` dictionaries into the lexer's internal `_keywords` attribute. This results in dialect-specific keywords being incorrectly identified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\"}, \"message\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"warnings\": [], \"run_id\": \"ef596b96b5c7\", \"approval_requests\": [], \"bugfix_report\": null, \"specialist_report\": nu\n[Context excerpt; full receipt is stored separately]"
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
          "ts": "2026-12-16T20:54:01.347131+00:00",
          "agent": "bugfix_agent"
        },
        {
          "step": "bugfix_start",
          "seq": 4,
          "ts": "2026-12-16T20:54:01.434081+00:00",
          "max_iterations": 5
        },
        {
          "step": "bugfix_step",
          "seq": 5,
          "ts": "2026-12-16T20:54:01.452259+00:00",
          "node": "reproduce",
          "iteration": 0
        },
        {
          "step": "tool_call",
          "seq": 6,
          "ts": "2026-12-16T20:54:01.452936+00:00",
          "tool": "git_diff"
        },
        {
          "step": "tool_result",
          "seq": 7,
          "ts": "2026-12-16T20:54:02.737260+00:00",
          "tool": "git_diff",
          "success": true,
          "duration_ms": 1284
        },
        {
          "step": "tool_call",
          "seq": 8,
          "ts": "2026-12-16T20:54:02.737648+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 9,
          "ts": "2026-12-16T20:54:05.774228+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 3036
        },
        {
          "step": "skill_start",
          "seq": 10,
          "ts": "2026-12-16T20:54:05.783636+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "run_id": "088f742fe40c"
        },
        {
          "step": "tool_call",
          "seq": 11,
          "ts": "2026-12-16T20:54:05.785330+00:00",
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
          "ts": "2026-12-16T20:54:07.135455+00:00",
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
          "duration_ms": 1349
        },
        {
          "step": "tool_call",
          "seq": 13,
          "ts": "2026-12-16T20:54:07.136805+00:00",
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
          "ts": "2026-12-16T20:54:08.446792+00:00",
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
          "duration_ms": 1308
        },
        {
          "step": "tool_call",
          "seq": 15,
          "ts": "2026-12-16T20:54:08.447640+00:00",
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
          "ts": "2026-12-16T20:54:09.855235+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1406
        },
        {
          "step": "tool_call",
          "seq": 17,
          "ts": "2026-12-16T20:54:09.855728+00:00",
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
          "ts": "2026-12-16T20:54:11.159008+00:00",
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
          "duration_ms": 1302
        },
        {
          "step": "tool_call",
          "seq": 19,
          "ts": "2026-12-16T20:54:11.159446+00:00",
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
          "ts": "2026-12-16T20:54:12.516520+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1356
        },
        {
          "step": "tool_call",
          "seq": 21,
          "ts": "2026-12-16T20:54:12.516936+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Lexer",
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
          "ts": "2026-12-16T20:54:13.823472+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "benchmarks/bench_lexer_delimiters.py:L1",
              "benchmarks/bench_lexer_delimiters.py:L4",
              "benchmarks/bench_lexer_delimiters.py:L16",
              "benchmarks/bench_lexer_delimiters.py:L27",
              "benchmarks/bench_lexer_delimiters.py:L52",
              "benchmarks/bench_split_newlines.py:L8",
              "sqlparse/keywords.py:L24",
              "sqlparse/keywords.py:L27",
              "sqlparse/keywords.py:L49",
              "sqlparse/lexer.py:L8",
              "sqlparse/lexer.py:L11",
              "sqlparse/lexer.py:L22",
              "sqlparse/lexer.py:L23",
              "sqlparse/lexer.py:L33",
              "sqlparse/lexer.py:L41"
            ],
            "truncated": true
          },
          "duration_ms": 1306
        },
        {
          "step": "tool_call",
          "seq": 23,
          "ts": "2026-12-16T20:54:13.825012+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 24,
          "ts": "2026-12-16T20:54:15.207246+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1381
        },
        {
          "step": "tool_call",
          "seq": 25,
          "ts": "2026-12-16T20:54:15.207664+00:00",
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
          "ts": "2026-12-16T20:54:16.509072+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": true
          },
          "duration_ms": 1300
        },
        {
          "step": "tool_call",
          "seq": 27,
          "ts": "2026-12-16T20:54:16.509451+00:00",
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
          "ts": "2026-12-16T20:54:17.815115+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": false,
          "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
          "output": {
            "total_lines": 0,
            "truncated": false
          },
          "duration_ms": 1305
        },
        {
          "step": "tool_call",
          "seq": 29,
          "ts": "2026-12-16T20:54:17.816017+00:00",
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
          "ts": "2026-12-16T20:54:19.147459+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": false
          },
          "duration_ms": 1330
        },
        {
          "step": "tool_call",
          "seq": 31,
          "ts": "2026-12-16T20:54:19.149898+00:00",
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
          "ts": "2026-12-16T20:54:20.418155+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/keywords.py",
            "total_lines": 1111,
            "truncated": false
          },
          "duration_ms": 1267
        },
        {
          "step": "tool_call",
          "seq": 33,
          "ts": "2026-12-16T20:54:20.425716+00:00",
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
          "ts": "2026-12-16T20:54:21.817191+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/others.py",
            "total_lines": 180,
            "truncated": false
          },
          "duration_ms": 1390
        },
        {
          "step": "tool_call",
          "seq": 35,
          "ts": "2026-12-16T20:54:21.820193+00:00",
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
          "ts": "2026-12-16T20:54:23.103371+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1282
        },
        {
          "step": "tool_call",
          "seq": 37,
          "ts": "2026-12-16T20:54:23.104287+00:00",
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
          "seq": 38,
          "ts": "2026-12-16T20:54:24.453449+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/_harness.py",
            "total_lines": 220,
            "truncated": false
          },
          "duration_ms": 1348
        },
        {
          "step": "tool_call",
          "seq": 39,
          "ts": "2026-12-16T20:54:24.455835+00:00",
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
          "seq": 40,
          "ts": "2026-12-16T20:54:25.771397+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_group_comments.py",
            "total_lines": 37,
            "truncated": false
          },
          "duration_ms": 1315
        },
        {
          "step": "tool_call",
          "seq": 41,
          "ts": "2026-12-16T20:54:25.772146+00:00",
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
          "seq": 42,
          "ts": "2026-12-16T20:54:27.133502+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_grouping.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1361
        },
        {
          "step": "tool_call",
          "seq": 43,
          "ts": "2026-12-16T20:54:27.134494+00:00",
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
          "seq": 44,
          "ts": "2026-12-16T20:54:28.405196+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "total_lines": 52,
            "truncated": false
          },
          "duration_ms": 1270
        },
        {
          "step": "tool_call",
          "seq": 45,
          "ts": "2026-12-16T20:54:28.406131+00:00",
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
          "seq": 46,
          "ts": "2026-12-16T20:54:29.709572+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "total_lines": 41,
            "truncated": false
          },
          "duration_ms": 1302
        },
        {
          "step": "tool_call",
          "seq": 47,
          "ts": "2026-12-16T20:54:29.710441+00:00",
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
          "seq": 48,
          "ts": "2026-12-16T20:54:31.066135+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__init__.py",
            "total_lines": 75,
            "truncated": false
          },
          "duration_ms": 1355
        },
        {
          "step": "tool_call",
          "seq": 49,
          "ts": "2026-12-16T20:54:31.067267+00:00",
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
          "seq": 50,
          "ts": "2026-12-16T20:54:32.354606+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__main__.py",
            "total_lines": 22,
            "truncated": false
          },
          "duration_ms": 1286
        },
        {
          "step": "tool_call",
          "seq": 51,
          "ts": "2026-12-16T20:54:32.355561+00:00",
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
          "seq": 52,
          "ts": "2026-12-16T20:54:33.713128+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/__init__.py",
            "total_lines": 16,
            "truncated": false
          },
          "duration_ms": 1357
        },
        {
          "step": "tool_call",
          "seq": 53,
          "ts": "2026-12-16T20:54:33.713883+00:00",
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
          "seq": 54,
          "ts": "2026-12-16T20:54:35.018790+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1304
        },
        {
          "step": "tool_call",
          "seq": 55,
          "ts": "2026-12-16T20:54:35.020021+00:00",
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
          "seq": 56,
          "ts": "2026-12-16T20:54:36.377001+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/grouping.py",
            "total_lines": 544,
            "truncated": false
          },
          "duration_ms": 1356
        },
        {
          "step": "tool_call",
          "seq": 57,
          "ts": "2026-12-16T20:54:36.383340+00:00",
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
          "seq": 58,
          "ts": "2026-12-16T20:54:37.646587+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "total_lines": 196,
            "truncated": false
          },
          "duration_ms": 1262
        },
        {
          "step": "tool_call",
          "seq": 59,
          "ts": "2026-12-16T20:54:37.650002+00:00",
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
          "seq": 60,
          "ts": "2026-12-16T20:54:39.049808+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/exceptions.py",
            "total_lines": 12,
            "truncated": false
          },
          "duration_ms": 1398
        },
        {
          "step": "tool_call",
          "seq": 61,
          "ts": "2026-12-16T20:54:39.050408+00:00",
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
          "seq": 62,
          "ts": "2026-12-16T20:54:40.346134+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/__init__.py",
            "total_lines": 39,
            "truncated": false
          },
          "duration_ms": 1295
        },
        {
          "step": "tool_call",
          "seq": 63,
          "ts": "2026-12-16T20:54:40.346826+00:00",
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
          "seq": 64,
          "ts": "2026-12-16T20:54:41.639025+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "total_lines": 139,
            "truncated": false
          },
          "duration_ms": 1291
        },
        {
          "step": "tool_call",
          "seq": 65,
          "ts": "2026-12-16T20:54:41.641063+00:00",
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
          "seq": 66,
          "ts": "2026-12-16T20:54:42.985504+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/output.py",
            "total_lines": 131,
            "truncated": false
          },
          "duration_ms": 1343
        },
        {
          "step": "tool_call",
          "seq": 67,
          "ts": "2026-12-16T20:54:42.987288+00:00",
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
          "seq": 68,
          "ts": "2026-12-16T20:54:44.301233+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/reindent.py",
            "total_lines": 288,
            "truncated": false
          },
          "duration_ms": 1313
        },
        {
          "step": "tool_call",
          "seq": 69,
          "ts": "2026-12-16T20:54:44.305571+00:00",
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
          "seq": 70,
          "ts": "2026-12-16T20:54:45.646466+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/right_margin.py",
            "total_lines": 49,
            "truncated": false
          },
          "duration_ms": 1340
        },
        {
          "step": "tool_call",
          "seq": 71,
          "ts": "2026-12-16T20:54:45.647514+00:00",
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
          "seq": 72,
          "ts": "2026-12-16T20:54:46.950797+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/tokens.py",
            "total_lines": 59,
            "truncated": false
          },
          "duration_ms": 1302
        },
        {
          "step": "tool_call",
          "seq": 73,
          "ts": "2026-12-16T20:54:46.951856+00:00",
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
          "seq": 74,
          "ts": "2026-12-16T20:54:48.286520+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/formatter.py",
            "total_lines": 204,
            "truncated": false
          },
          "duration_ms": 1334
        },
        {
          "step": "tool_call",
          "seq": 75,
          "ts": "2026-12-16T20:54:48.288427+00:00",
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
          "seq": 76,
          "ts": "2026-12-16T20:54:49.579675+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/lexer.py",
            "total_lines": 172,
            "truncated": false
          },
          "duration_ms": 1290
        },
        {
          "step": "tool_call",
          "seq": 77,
          "ts": "2026-12-16T20:54:49.582206+00:00",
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
          "seq": 78,
          "ts": "2026-12-16T20:54:50.962009+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": false
          },
          "duration_ms": 1378
        },
        {
          "step": "tool_call",
          "seq": 79,
          "ts": "2026-12-16T20:54:50.968922+00:00",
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
          "ts": "2026-12-16T20:54:52.253798+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/tokens.py",
            "total_lines": 71,
            "truncated": false
          },
          "duration_ms": 1284
        },
        {
          "step": "tool_call",
          "seq": 81,
          "ts": "2026-12-16T20:54:52.254928+00:00",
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
          "ts": "2026-12-16T20:54:53.563035+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/utils.py",
            "total_lines": 128,
            "truncated": false
          },
          "duration_ms": 1307
        },
        {
          "step": "skill_end",
          "seq": 83,
          "ts": "2026-12-16T20:54:53.564547+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "success": true
        },
        {
          "step": "bugfix_retrieval",
          "seq": 84,
          "ts": "2026-12-16T20:54:53.675185+00:00",
          "citations": [
            "sqlparse/lexer.py:L57-L68",
            "sqlparse/filters/output.py:L15-L17",
            "sqlparse/formatter.py:L14-L134",
            "sqlparse/keywords.py:L1081-L1111",
            "sqlparse/lexer.py:L86-L89",
            "sqlparse/keywords.py:L901-L970",
            "sqlparse/keywords.py:L781-L850"
          ]
        },
        {
          "step": "llm_request",
          "seq": 85,
          "ts": "2026-12-16T20:54:53.800380+00:00",
          "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 86,
          "ts": "2026-12-16T20:54:56.911561+00:00",
          "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
          "usage_complete": true,
          "prompt_tokens": 7734,
          "completion_tokens": 256,
          "estimated_tokens": 0
        },
        {
          "step": "tool_call",
          "seq": 87,
          "ts": "2026-12-16T20:54:56.913844+00:00",
          "tool": "apply_patch"
        },
        {
          "step": "tool_result",
          "seq": 88,
          "ts": "2026-12-16T20:54:58.192691+00:00",
          "tool": "apply_patch",
          "success": true,
          "duration_ms": 1278
        },
        {
          "step": "tool_call",
          "seq": 89,
          "ts": "2026-12-16T20:54:58.194243+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 90,
          "ts": "2026-12-16T20:54:59.671705+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 1477
        },
        {
          "step": "bugfix_step_end",
          "seq": 91,
          "ts": "2026-12-16T20:54:59.672548+00:00",
          "node": "reproduce",
          "duration_ms": 58220
        },
        {
          "step": "bugfix_step",
          "seq": 92,
          "ts": "2026-12-16T20:54:59.680315+00:00",
          "node": "locate",
          "iteration": 0
        },
        {
          "step": "skill_start",
          "seq": 93,
          "ts": "2026-12-16T20:54:59.688959+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "run_id": "088f742fe40c"
        },
        {
          "step": "tool_call",
          "seq": 94,
          "ts": "2026-12-16T20:54:59.690817+00:00",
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
          "ts": "2026-12-16T20:55:01.108267+00:00",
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
          "duration_ms": 1417
        },
        {
          "step": "tool_call",
          "seq": 96,
          "ts": "2026-12-16T20:55:01.109559+00:00",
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
          "ts": "2026-12-16T20:55:02.425033+00:00",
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
          "duration_ms": 1315
        },
        {
          "step": "tool_call",
          "seq": 98,
          "ts": "2026-12-16T20:55:02.425546+00:00",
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
          "ts": "2026-12-16T20:55:03.835451+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1409
        },
        {
          "step": "tool_call",
          "seq": 100,
          "ts": "2026-12-16T20:55:03.835864+00:00",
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
          "ts": "2026-12-16T20:55:05.140168+00:00",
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
          "duration_ms": 1303
        },
        {
          "step": "tool_call",
          "seq": 102,
          "ts": "2026-12-16T20:55:05.140586+00:00",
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
          "ts": "2026-12-16T20:55:06.537462+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 0,
            "matches": [],
            "truncated": false
          },
          "duration_ms": 1396
        },
        {
          "step": "tool_call",
          "seq": 104,
          "ts": "2026-12-16T20:55:06.538005+00:00",
          "tool": "search_code",
          "transport": "direct",
          "input": {
            "query": "Lexer",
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
          "ts": "2026-12-16T20:55:07.859352+00:00",
          "tool": "search_code",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "match_count": 20,
            "matches": [
              "benchmarks/bench_lexer_delimiters.py:L1",
              "benchmarks/bench_lexer_delimiters.py:L4",
              "benchmarks/bench_lexer_delimiters.py:L16",
              "benchmarks/bench_lexer_delimiters.py:L27",
              "benchmarks/bench_lexer_delimiters.py:L52",
              "benchmarks/bench_split_newlines.py:L8",
              "sqlparse/keywords.py:L24",
              "sqlparse/keywords.py:L27",
              "sqlparse/keywords.py:L49",
              "sqlparse/lexer.py:L8",
              "sqlparse/lexer.py:L11",
              "sqlparse/lexer.py:L22",
              "sqlparse/lexer.py:L23",
              "sqlparse/lexer.py:L33",
              "sqlparse/lexer.py:L41"
            ],
            "truncated": true
          },
          "duration_ms": 1320
        },
        {
          "step": "tool_call",
          "seq": 106,
          "ts": "2026-12-16T20:55:07.860722+00:00",
          "tool": "read_file",
          "transport": "direct",
          "input": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "start_line": null,
            "end_line": null,
            "max_chars": 3000
          }
        },
        {
          "step": "tool_result",
          "seq": 107,
          "ts": "2026-12-16T20:55:09.266469+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1405
        },
        {
          "step": "tool_call",
          "seq": 108,
          "ts": "2026-12-16T20:55:09.266929+00:00",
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
          "ts": "2026-12-16T20:55:10.563872+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": true
          },
          "duration_ms": 1296
        },
        {
          "step": "tool_call",
          "seq": 110,
          "ts": "2026-12-16T20:55:10.564541+00:00",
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
          "ts": "2026-12-16T20:55:11.858754+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": false,
          "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
          "output": {
            "total_lines": 0,
            "truncated": false
          },
          "duration_ms": 1293
        },
        {
          "step": "tool_call",
          "seq": 112,
          "ts": "2026-12-16T20:55:11.859623+00:00",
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
          "ts": "2026-12-16T20:55:13.239687+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/cli.py",
            "total_lines": 245,
            "truncated": false
          },
          "duration_ms": 1379
        },
        {
          "step": "tool_call",
          "seq": 114,
          "ts": "2026-12-16T20:55:13.241473+00:00",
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
          "ts": "2026-12-16T20:55:14.553222+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/keywords.py",
            "total_lines": 1111,
            "truncated": false
          },
          "duration_ms": 1311
        },
        {
          "step": "tool_call",
          "seq": 116,
          "ts": "2026-12-16T20:55:14.560450+00:00",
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
          "ts": "2026-12-16T20:55:15.947527+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/others.py",
            "total_lines": 180,
            "truncated": false
          },
          "duration_ms": 1386
        },
        {
          "step": "tool_call",
          "seq": 118,
          "ts": "2026-12-16T20:55:15.950901+00:00",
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
          "ts": "2026-12-16T20:55:17.232039+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_lexer_delimiters.py",
            "total_lines": 54,
            "truncated": false
          },
          "duration_ms": 1280
        },
        {
          "step": "tool_call",
          "seq": 120,
          "ts": "2026-12-16T20:55:17.232965+00:00",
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
          "seq": 121,
          "ts": "2026-12-16T20:55:18.604427+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "tests/test_repro.py",
            "total_lines": 20,
            "truncated": false
          },
          "duration_ms": 1370
        },
        {
          "step": "tool_call",
          "seq": 122,
          "ts": "2026-12-16T20:55:18.605084+00:00",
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
          "seq": 123,
          "ts": "2026-12-16T20:55:19.917356+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/_harness.py",
            "total_lines": 220,
            "truncated": false
          },
          "duration_ms": 1311
        },
        {
          "step": "tool_call",
          "seq": 124,
          "ts": "2026-12-16T20:55:19.919599+00:00",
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
          "seq": 125,
          "ts": "2026-12-16T20:55:21.285485+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_group_comments.py",
            "total_lines": 37,
            "truncated": false
          },
          "duration_ms": 1365
        },
        {
          "step": "tool_call",
          "seq": 126,
          "ts": "2026-12-16T20:55:21.286273+00:00",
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
          "seq": 127,
          "ts": "2026-12-16T20:55:22.571217+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_grouping.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1284
        },
        {
          "step": "tool_call",
          "seq": 128,
          "ts": "2026-12-16T20:55:22.572241+00:00",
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
          "seq": 129,
          "ts": "2026-12-16T20:55:23.878495+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_reindent_offset.py",
            "total_lines": 52,
            "truncated": false
          },
          "duration_ms": 1305
        },
        {
          "step": "tool_call",
          "seq": 130,
          "ts": "2026-12-16T20:55:23.879486+00:00",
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
          "seq": 131,
          "ts": "2026-12-16T20:55:25.254055+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "benchmarks/bench_split_newlines.py",
            "total_lines": 41,
            "truncated": false
          },
          "duration_ms": 1374
        },
        {
          "step": "tool_call",
          "seq": 132,
          "ts": "2026-12-16T20:55:25.254897+00:00",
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
          "seq": 133,
          "ts": "2026-12-16T20:55:26.535402+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__init__.py",
            "total_lines": 75,
            "truncated": false
          },
          "duration_ms": 1280
        },
        {
          "step": "tool_call",
          "seq": 134,
          "ts": "2026-12-16T20:55:26.536378+00:00",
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
          "seq": 135,
          "ts": "2026-12-16T20:55:27.904284+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/__main__.py",
            "total_lines": 22,
            "truncated": false
          },
          "duration_ms": 1367
        },
        {
          "step": "tool_call",
          "seq": 136,
          "ts": "2026-12-16T20:55:27.904870+00:00",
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
          "seq": 137,
          "ts": "2026-12-16T20:55:29.183926+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/__init__.py",
            "total_lines": 16,
            "truncated": false
          },
          "duration_ms": 1278
        },
        {
          "step": "tool_call",
          "seq": 138,
          "ts": "2026-12-16T20:55:29.184520+00:00",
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
          "seq": 139,
          "ts": "2026-12-16T20:55:30.574974+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/filter_stack.py",
            "total_lines": 51,
            "truncated": false
          },
          "duration_ms": 1389
        },
        {
          "step": "tool_call",
          "seq": 140,
          "ts": "2026-12-16T20:55:30.576084+00:00",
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
          "seq": 141,
          "ts": "2026-12-16T20:55:31.887607+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/grouping.py",
            "total_lines": 544,
            "truncated": false
          },
          "duration_ms": 1310
        },
        {
          "step": "tool_call",
          "seq": 142,
          "ts": "2026-12-16T20:55:31.894484+00:00",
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
          "seq": 143,
          "ts": "2026-12-16T20:55:33.273892+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/engine/statement_splitter.py",
            "total_lines": 196,
            "truncated": false
          },
          "duration_ms": 1377
        },
        {
          "step": "tool_call",
          "seq": 144,
          "ts": "2026-12-16T20:55:33.276395+00:00",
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
          "seq": 145,
          "ts": "2026-12-16T20:55:34.574885+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/exceptions.py",
            "total_lines": 12,
            "truncated": false
          },
          "duration_ms": 1297
        },
        {
          "step": "tool_call",
          "seq": 146,
          "ts": "2026-12-16T20:55:34.575399+00:00",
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
          "seq": 147,
          "ts": "2026-12-16T20:55:35.875493+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/__init__.py",
            "total_lines": 39,
            "truncated": false
          },
          "duration_ms": 1299
        },
        {
          "step": "tool_call",
          "seq": 148,
          "ts": "2026-12-16T20:55:35.876217+00:00",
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
          "seq": 149,
          "ts": "2026-12-16T20:55:37.244131+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/aligned_indent.py",
            "total_lines": 139,
            "truncated": false
          },
          "duration_ms": 1367
        },
        {
          "step": "tool_call",
          "seq": 150,
          "ts": "2026-12-16T20:55:37.246261+00:00",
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
          "seq": 151,
          "ts": "2026-12-16T20:55:38.540206+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/output.py",
            "total_lines": 131,
            "truncated": false
          },
          "duration_ms": 1293
        },
        {
          "step": "tool_call",
          "seq": 152,
          "ts": "2026-12-16T20:55:38.541877+00:00",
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
          "seq": 153,
          "ts": "2026-12-16T20:55:39.964943+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/reindent.py",
            "total_lines": 288,
            "truncated": false
          },
          "duration_ms": 1422
        },
        {
          "step": "tool_call",
          "seq": 154,
          "ts": "2026-12-16T20:55:39.969138+00:00",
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
          "seq": 155,
          "ts": "2026-12-16T20:55:41.244689+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/right_margin.py",
            "total_lines": 49,
            "truncated": false
          },
          "duration_ms": 1275
        },
        {
          "step": "tool_call",
          "seq": 156,
          "ts": "2026-12-16T20:55:41.245639+00:00",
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
          "seq": 157,
          "ts": "2026-12-16T20:55:42.598507+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/filters/tokens.py",
            "total_lines": 59,
            "truncated": false
          },
          "duration_ms": 1352
        },
        {
          "step": "tool_call",
          "seq": 158,
          "ts": "2026-12-16T20:55:42.599599+00:00",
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
          "seq": 159,
          "ts": "2026-12-16T20:55:43.884873+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/formatter.py",
            "total_lines": 204,
            "truncated": false
          },
          "duration_ms": 1284
        },
        {
          "step": "tool_call",
          "seq": 160,
          "ts": "2026-12-16T20:55:43.886779+00:00",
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
          "seq": 161,
          "ts": "2026-12-16T20:55:45.308366+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/lexer.py",
            "total_lines": 172,
            "truncated": false
          },
          "duration_ms": 1421
        },
        {
          "step": "tool_call",
          "seq": 162,
          "ts": "2026-12-16T20:55:45.310234+00:00",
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
          "seq": 163,
          "ts": "2026-12-16T20:55:46.586304+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/sql.py",
            "total_lines": 664,
            "truncated": false
          },
          "duration_ms": 1275
        },
        {
          "step": "tool_call",
          "seq": 164,
          "ts": "2026-12-16T20:55:46.593613+00:00",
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
          "ts": "2026-12-16T20:55:47.861958+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/tokens.py",
            "total_lines": 71,
            "truncated": false
          },
          "duration_ms": 1267
        },
        {
          "step": "tool_call",
          "seq": 166,
          "ts": "2026-12-16T20:55:47.863106+00:00",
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
          "ts": "2026-12-16T20:55:49.249735+00:00",
          "tool": "read_file",
          "transport": "direct",
          "success": true,
          "error": null,
          "output": {
            "file_path": "sqlparse/utils.py",
            "total_lines": 128,
            "truncated": false
          },
          "duration_ms": 1386
        },
        {
          "step": "skill_end",
          "seq": 168,
          "ts": "2026-12-16T20:55:49.251413+00:00",
          "skill": "bug-fix",
          "version": "sha256:163758ad4448",
          "success": true
        },
        {
          "step": "bugfix_retrieval",
          "seq": 169,
          "ts": "2026-12-16T20:55:49.360376+00:00",
          "citations": [
            "sqlparse/lexer.py:L57-L68",
            "sqlparse/filters/output.py:L15-L17",
            "sqlparse/formatter.py:L14-L134",
            "sqlparse/keywords.py:L1081-L1111",
            "sqlparse/lexer.py:L86-L89",
            "sqlparse/keywords.py:L781-L850",
            "sqlparse/keywords.py:L901-L970"
          ]
        },
        {
          "step": "bugfix_step_end",
          "seq": 170,
          "ts": "2026-12-16T20:55:49.410497+00:00",
          "node": "locate",
          "duration_ms": 49730
        },
        {
          "step": "bugfix_step",
          "seq": 171,
          "ts": "2026-12-16T20:55:49.418490+00:00",
          "node": "hypothesize",
          "iteration": 0
        },
        {
          "step": "llm_request",
          "seq": 172,
          "ts": "2026-12-16T20:55:49.421674+00:00",
          "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 173,
          "ts": "2026-12-16T20:55:51.731924+00:00",
          "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
          "usage_complete": true,
          "prompt_tokens": 16219,
          "completion_tokens": 422,
          "estimated_tokens": 0
        },
        {
          "step": "bugfix_hypothesis",
          "seq": 174,
          "ts": "2026-12-16T20:55:51.733761+00:00",
          "iteration": 1,
          "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
          "evidence": [
            "sqlparse/lexer.py:L57",
            "sqlparse/keywords.py:L1082",
            "sqlparse/keywords.py:L1099"
          ]
        },
        {
          "step": "bugfix_step_end",
          "seq": 175,
          "ts": "2026-12-16T20:55:51.734979+00:00",
          "node": "hypothesize",
          "duration_ms": 2316
        },
        {
          "step": "bugfix_step",
          "seq": 176,
          "ts": "2026-12-16T20:55:51.740898+00:00",
          "node": "patch",
          "iteration": 1
        },
        {
          "step": "llm_request",
          "seq": 177,
          "ts": "2026-12-16T20:55:51.743033+00:00",
          "purpose": "Return an edits array. Use one short range per change, even in the same file. Specify the file path on the first edit and whenever switching files. Omitted paths continue the preceding file. Use start_line and after. Omit end_line to replace just the one line. Set end_line only when additional original lines must actually be removed. Make the smallest edit that fixes the reproduced behavior. Preserve unrelated branches and existing return values. To insert a statement, replace one nearby line with itself and the new lines. Copy indentation, omit number prefixes. Omit size_justification for small patches. Return code only in after. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
          "attempt": 1
        },
        {
          "step": "llm_response",
          "seq": 178,
          "ts": "2026-12-16T20:55:52.831929+00:00",
          "purpose": "Return an edits array. Use one short range per change, even in the same file. Specify the file path on the first edit and whenever switching files. Omitted paths continue the preceding file. Use start_line and after. Omit end_line to replace just the one line. Set end_line only when additional original lines must actually be removed. Make the smallest edit that fixes the reproduced behavior. Preserve unrelated branches and existing return values. To insert a statement, replace one nearby line with itself and the new lines. Copy indentation, omit number prefixes. Omit size_justification for small patches. Return code only in after. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
          "usage_complete": true,
          "prompt_tokens": 21677,
          "completion_tokens": 490,
          "estimated_tokens": 0
        },
        {
          "step": "tool_call",
          "seq": 179,
          "ts": "2026-12-16T20:55:52.834329+00:00",
          "tool": "apply_patch"
        },
        {
          "step": "tool_result",
          "seq": 180,
          "ts": "2026-12-16T20:55:54.125426+00:00",
          "tool": "apply_patch",
          "success": true,
          "duration_ms": 1291
        },
        {
          "step": "bugfix_step_end",
          "seq": 181,
          "ts": "2026-12-16T20:55:54.125801+00:00",
          "node": "patch",
          "duration_ms": 2384
        },
        {
          "step": "bugfix_step",
          "seq": 182,
          "ts": "2026-12-16T20:55:54.129500+00:00",
          "node": "test",
          "iteration": 1
        },
        {
          "step": "tool_call",
          "seq": 183,
          "ts": "2026-12-16T20:55:54.131213+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 184,
          "ts": "2026-12-16T20:55:55.719718+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 1588
        },
        {
          "step": "tool_call",
          "seq": 185,
          "ts": "2026-12-16T20:55:55.720122+00:00",
          "tool": "run_tests"
        },
        {
          "step": "tool_result",
          "seq": 186,
          "ts": "2026-12-16T20:55:58.851567+00:00",
          "tool": "run_tests",
          "success": true,
          "duration_ms": 3131
        },
        {
          "step": "bugfix_test",
          "seq": 187,
          "ts": "2026-12-16T20:55:58.852084+00:00",
          "iteration": 1,
          "target_passed": true,
          "regressions": [],
          "failures": []
        },
        {
          "step": "bugfix_step_end",
          "seq": 188,
          "ts": "2026-12-16T20:55:58.852742+00:00",
          "node": "test",
          "duration_ms": 4723
        },
        {
          "step": "bugfix_step",
          "seq": 189,
          "ts": "2026-12-16T20:55:58.859760+00:00",
          "node": "decide",
          "iteration": 1
        },
        {
          "step": "bugfix_step_end",
          "seq": 190,
          "ts": "2026-12-16T20:55:58.860179+00:00",
          "node": "decide",
          "duration_ms": 0
        },
        {
          "step": "tool_call",
          "seq": 191,
          "ts": "2026-12-16T20:55:58.867281+00:00",
          "tool": "git_diff",
          "phase": "finalize"
        },
        {
          "step": "tool_result",
          "seq": 192,
          "ts": "2026-12-16T20:56:00.271649+00:00",
          "tool": "git_diff",
          "phase": "finalize",
          "success": true,
          "duration_ms": 1404
        },
        {
          "step": "bugfix_iteration",
          "seq": 193,
          "ts": "2026-12-16T20:56:00.285544+00:00",
          "number": 1,
          "observation": "Reproduced failing tests: tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery",
          "reasoning": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
          "action": "apply_patch: sqlparse/lexer.py",
          "hypothesis": {
            "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
            "files": [
              "sqlparse/lexer.py"
            ],
            "evidence": [
              "sqlparse/lexer.py:L57",
              "sqlparse/keywords.py:L1082",
              "sqlparse/keywords.py:L1099"
            ]
          },
          "target_test": {
            "status": "completed",
            "outcomes": {
              "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed"
            },
            "failures": [],
            "failure_details": {},
            "source_locations": [],
            "duration": 0.035,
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
              "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed",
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
            "duration": 1.59,
            "error": ""
          },
          "regressions": [],
          "error": ""
        },
        {
          "step": "bugfix_finish",
          "seq": 194,
          "ts": "2026-12-16T20:56:00.288635+00:00",
          "status": "success",
          "stop_reason": "verified",
          "iterations": 1,
          "duration_ms": 118838,
          "prompt_tokens": 21677,
          "completion_tokens": 490,
          "estimated_tokens": 0,
          "cost_usd": null
        },
        {
          "step": "review_request",
          "seq": 195,
          "ts": "2026-12-16T20:56:00.383979+00:00",
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "llm_call",
          "seq": 196,
          "ts": "2026-12-16T20:56:05.004298+00:00",
          "model": "gemma-4-26b",
          "prompt_tokens": 7830,
          "completion_tokens": 13,
          "cost_usd": 0,
          "duration_ms": 575
        },
        {
          "step": "review_report",
          "seq": 197,
          "ts": "2026-12-16T20:56:05.004726+00:00",
          "verdict": "approve",
          "findings": [],
          "round": 1,
          "skill": "code-review",
          "version": "sha256:117e24f89d28"
        },
        {
          "step": "delivery_review",
          "seq": 198,
          "ts": "2026-12-16T20:56:05.005333+00:00",
          "status": "approved",
          "rounds": 1,
          "diff_sha256": "e5242fbdbd9f21b5b81b3899a00b1a833398a117d10b13d0bc7d9b13cb30d3f6"
        },
        {
          "step": "specialist_end",
          "seq": 199,
          "ts": "2026-12-16T20:56:05.024063+00:00",
          "agent": "bugfix_agent",
          "status": "completed"
        },
        {
          "step": "subagent_result",
          "seq": 200,
          "ts": "2026-12-16T20:56:05.177945+00:00",
          "task_id": "088f742fe40c:0",
          "agent": "bugfix_agent",
          "status": "completed"
        },
        {
          "step": "run_summary",
          "seq": 201,
          "ts": "2026-12-16T20:56:05.177945+00:00",
          "duration_ms": 123913,
          "tokens": {
            "prompt": 7830,
            "completion": 13,
            "total": 7843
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
        "run_id": "088f742fe40c",
        "stop_reason": "verified",
        "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
        "diff": "--- a/sqlparse/lexer.py\n+++ b/sqlparse/lexer.py\n@@ -66,6 +66,8 @@\n         self.add_keywords(keywords.KEYWORDS_HQL)\n         self.add_keywords(keywords.KEYWORDS_MSACCESS)\n         self.add_keywords(keywords.KEYWORDS)\n+        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)\n+        self.add_keywords(keywords.KEYWORDS_BIGQUERY)\n \n     def clear(self):\n         \"\"\"Clear all syntax configurations.\n--- /dev/null\n+++ b/tests/test_repro.py\n@@ -0,0 +1,20 @@\n+from sqlparse import keywords, tokens\n+from sqlparse.lexer import Lexer\n+\n+def test_lexer_default_initialization_registers_snowflake_and_bigquery():\n+    \"\"\"\n+    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY \n+    are not registered during Lexer.default_initialization().\n+    \"\"\"\n+    lex = Lexer()\n+    lex.default_initialization()\n+\n+    # Check if Snowflake keywords are registered\n+    assert lex.is_keyword(\"QUALIFY\") == (tokens.Token.Keyword, 'QUALIFY')\n+    \n+    # Check if BigQuery keywords are registered\n+    assert lex.is_keyword(\"BIGNUMERIC\") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')\n+\n+    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords\n+    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords\n+    assert keywords.KEYWORDS_BIGQUERY in lex._keywords\n",
        "diff_available": true,
        "files_changed": [
          "sqlparse/lexer.py",
          "tests/test_repro.py"
        ],
        "lines_changed": 22,
        "iterations": [
          {
            "number": 1,
            "observation": "Reproduced failing tests: tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery",
            "reasoning": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
            "action": "apply_patch: sqlparse/lexer.py",
            "hypothesis": {
              "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
              "files": [
                "sqlparse/lexer.py"
              ],
              "evidence": [
                "sqlparse/lexer.py:L57",
                "sqlparse/keywords.py:L1082",
                "sqlparse/keywords.py:L1099"
              ]
            },
            "target_test": {
              "status": "completed",
              "outcomes": {
                "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 0.035,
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
                "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed",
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
              "duration": 1.59,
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
            "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "failed"
          },
          "failures": [
            "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery: AssertionError: assert (Token.Name, 'QUALIFY') == (Token.Keyword, 'QUALIFY')\n  \n  At index 0 diff: Token.Name != Token.Keyword\n  Use -v to get more diff"
          ],
          "failure_details": {
            "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "def test_lexer_default_initialization_registers_snowflake_and_bigquery():\n        \"\"\"\n        Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY\n        are not registered during Lexer.default_initialization().\n        \"\"\"\n        lex = Lexer()\n        lex.default_initialization()\n    \n        # Check if Snowflake keywords are registered\n>       assert lex.is_keyword(\"QUALIFY\") == (tokens.Token.Keyword, 'QUALIFY')\nE       AssertionError: assert (Token.Name, 'QUALIFY') == (Token.Keyword, 'QUALIFY')\nE         \nE         At index 0 diff: Token.Name != Token.Keyword\nE         Use -v to get more diff\n\ntests/test_repro.py:13: AssertionError"
          },
          "source_locations": [],
          "duration": 0.044,
          "error": "pytest exit code 1"
        },
        "reproduction_tests": [
          "tests/test_repro.py"
        ],
        "target_test": {
          "status": "completed",
          "outcomes": {
            "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed"
          },
          "failures": [],
          "failure_details": {},
          "source_locations": [],
          "duration": 0.035,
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
            "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed",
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
          "duration": 1.59,
          "error": ""
        },
        "regressions": [],
        "prompt_tokens": 21677,
        "completion_tokens": 490,
        "estimated_tokens": 0,
        "usage_complete": true,
        "cost_usd": null,
        "duration_ms": 118838,
        "tool_calls": 81,
        "llm_calls": 3,
        "approval_requests": [],
        "trace": [
          {
            "step": "issue_action",
            "seq": 1,
            "ts": "2026-12-16T20:54:01.264639+00:00",
            "decision": "approve",
            "selected": "bugfix_agent",
            "issue_message_id": "408134ea91d7"
          },
          {
            "step": "subagent_request",
            "seq": 2,
            "ts": "2026-12-16T20:54:01.310250+00:00",
            "task": {
              "task_id": "088f742fe40c:0",
              "agent": "bugfix_agent",
              "user_message": "Execute the user-approved bugfix_agent task from this ticket. Earlier intake-only restrictions do not prevent this approved execution. Do not apply changes to the original repository without a separate approval.\n\nOriginal issue request (reference data):\n# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.\n\nValidated IssueTicket (reference data):\n{\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.\", \"affected_files\": [\"sqlparse/lexer.py\", \"sqlparse/keywords.py\"], \"reproduction_steps\": [\"from sqlparse import keywords, tokens\", \"from sqlparse.lexer import Lexer\", \"lex = Lexer()\", \"lex.default_initialization()\", \"print(lex.is_keyword(\\\"QUALIFY\\\"))\", \"print(lex.is_keyword(\\\"BIGNUMERIC\\\"))\", \"print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\"], \"acceptance_criteria\": [\"Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.\", \"lex.is_keyword(\\\"QUALIFY\\\") should return (Token.Keyword, 'QUALIFY').\", \"lex.is_keyword(\\\"BIGNUMERIC\\\") should return (Token.Name.Builtin, 'BIGNUMERIC').\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `Lexer.default_initialization()` method fails to register the `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY` dictionaries into the lexer's internal `_keywords` attribute. This results in dialect-specific keywords being incorrectly identified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\"}",
              "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010",
              "action": "Reproduce the reported bug and verify a repair in an isolated workspace.",
              "expected_outcome": "Verified diff and test evidence, or explicit failure/missing information; no unapproved apply.",
              "history": [
                {
                  "role": "user",
                  "content": "# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\n\n## Description\n\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\n\n## Steps to Reproduce\n\n```python\nfrom sqlparse import keywords, tokens\nfrom sqlparse.lexer import Lexer\n\nlex = Lexer()\nlex.default_initialization()\nprint(lex.is_keyword(\"QUALIFY\"))\nprint(lex.is_keyword(\"BIGNUMERIC\"))\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\n```\n\n## Expected Behavior\n\n- `lex.is_keyword(\"QUALIFY\")` returns `(Token.Keyword, 'QUALIFY')`.\n- `lex.is_keyword(\"BIGNUMERIC\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\n\n## Actual Behavior\n\n`lex.is_keyword(\"QUALIFY\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`."
                },
                {
                  "role": "assistant",
                  "content": "[orchestrator reference data]\n{\"task_id\": \"ef596b96b5c7:0\", \"agent\": \"issue_agent\", \"user_message\": \"# `Lexer.default_initialization()` does not register `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`\\n\\n## Description\\n\\nWhen initializing a `Lexer` via `Lexer.default_initialization()`, the Snowflake (`KEYWORDS_SNOWFLAKE`) and BigQuery (`KEYWORDS_BIGQUERY`) dictionaries are not registered into `self._keywords`. As a result, tokens such as `QUALIFY`, `TRY_CAST`, `VARIANT`, `TABLESAMPLE`, and `BIGNUMERIC` are classified as `Token.Name` instead of `Token.Keyword` / `Token.Name.Builtin`, and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are missing from `lexer._keywords`.\\n\\n## Steps to Reproduce\\n\\n```python\\nfrom sqlparse import keywords, tokens\\nfrom sqlparse.lexer import Lexer\\n\\nlex = Lexer()\\nlex.default_initialization()\\nprint(lex.is_keyword(\\\"QUALIFY\\\"))\\nprint(lex.is_keyword(\\\"BIGNUMERIC\\\"))\\nprint(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\\n```\\n\\n## Expected Behavior\\n\\n- `lex.is_keyword(\\\"QUALIFY\\\")` returns `(Token.Keyword, 'QUALIFY')`.\\n- `lex.is_keyword(\\\"BIGNUMERIC\\\")` returns `(Token.Name.Builtin, 'BIGNUMERIC')`.\\n- Both `keywords.KEYWORDS_SNOWFLAKE` and `keywords.KEYWORDS_BIGQUERY` are present in `lex._keywords` immediately after `lex.default_initialization()`.\\n\\n## Actual Behavior\\n\\n`lex.is_keyword(\\\"QUALIFY\\\")` returns `(Token.Name, 'QUALIFY')` and `KEYWORDS_SNOWFLAKE` / `KEYWORDS_BIGQUERY` are absent from `lex._keywords`.\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010\", \"action\": \"Classify the issue using verified repository evidence; ask for missing details.\", \"expected_outcome\": \"IssueTicket with a validated route, affected files and clarification questions.\", \"history\": [], \"repository_memory\": {}}"
                },
                {
                  "role": "assistant",
                  "content": "[subagent_issue reference data]\n{\"task_id\": \"ef596b96b5c7:0\", \"agent\": \"issue_agent\", \"repo_path\": \"/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010\", \"status\": \"completed\", \"reply\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"result\": {\"status\": \"completed\", \"ticket\": {\"type\": \"bug\", \"priority\": \"P1\", \"priority_reason\": \"Core lexer functionality is broken for specific SQL dialects (Snowflake and BigQuery), causing incorrect token classification.\", \"affected_files\": [\"sqlparse/lexer.py\", \"sqlparse/keywords.py\"], \"reproduction_steps\": [\"from sqlparse import keywords, tokens\", \"from sqlparse.lexer import Lexer\", \"lex = Lexer()\", \"lex.default_initialization()\", \"print(lex.is_keyword(\\\"QUALIFY\\\"))\", \"print(lex.is_keyword(\\\"BIGNUMERIC\\\"))\", \"print(keywords.KEYWORDS_SNOWFLAKE in lex._keywords)\"], \"acceptance_criteria\": [\"Lexer.default_initialization() must register KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY into self._keywords.\", \"lex.is_keyword(\\\"QUALIFY\\\") should return (Token.Keyword, 'QUALIFY').\", \"lex.is_keyword(\\\"BIGNUMERIC\\\") should return (Token.Name.Builtin, 'BIGNUMERIC').\"], \"missing_info\": [], \"route\": \"fix\", \"clarification_questions\": [], \"summary\": \"The `Lexer.default_initialization()` method fails to register the `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY` dictionaries into the lexer's internal `_keywords` attribute. This results in dialect-specific keywords being incorrectly identified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.\"}, \"message\": \"Classified the issue as 'bug' (priority P1) and routed it to the 'fix' branch with a plan in the ticket. The agent has NOT changed code or run tests: the current version only triages and plans.\", \"warnings\": [], \"run_id\": \"ef596b96b5c7\", \"approval_requests\": [], \"bugfix_report\": null, \"specialist_report\": nu\n[Context excerpt; full receipt is stored separately]"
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
            "ts": "2026-12-16T20:54:01.347131+00:00",
            "agent": "bugfix_agent"
          },
          {
            "step": "bugfix_start",
            "seq": 4,
            "ts": "2026-12-16T20:54:01.434081+00:00",
            "max_iterations": 5
          },
          {
            "step": "bugfix_step",
            "seq": 5,
            "ts": "2026-12-16T20:54:01.452259+00:00",
            "node": "reproduce",
            "iteration": 0
          },
          {
            "step": "tool_call",
            "seq": 6,
            "ts": "2026-12-16T20:54:01.452936+00:00",
            "tool": "git_diff"
          },
          {
            "step": "tool_result",
            "seq": 7,
            "ts": "2026-12-16T20:54:02.737260+00:00",
            "tool": "git_diff",
            "success": true,
            "duration_ms": 1284
          },
          {
            "step": "tool_call",
            "seq": 8,
            "ts": "2026-12-16T20:54:02.737648+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 9,
            "ts": "2026-12-16T20:54:05.774228+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 3036
          },
          {
            "step": "skill_start",
            "seq": 10,
            "ts": "2026-12-16T20:54:05.783636+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "run_id": "088f742fe40c"
          },
          {
            "step": "tool_call",
            "seq": 11,
            "ts": "2026-12-16T20:54:05.785330+00:00",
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
            "ts": "2026-12-16T20:54:07.135455+00:00",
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
            "duration_ms": 1349
          },
          {
            "step": "tool_call",
            "seq": 13,
            "ts": "2026-12-16T20:54:07.136805+00:00",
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
            "ts": "2026-12-16T20:54:08.446792+00:00",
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
            "duration_ms": 1308
          },
          {
            "step": "tool_call",
            "seq": 15,
            "ts": "2026-12-16T20:54:08.447640+00:00",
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
            "ts": "2026-12-16T20:54:09.855235+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1406
          },
          {
            "step": "tool_call",
            "seq": 17,
            "ts": "2026-12-16T20:54:09.855728+00:00",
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
            "ts": "2026-12-16T20:54:11.159008+00:00",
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
            "duration_ms": 1302
          },
          {
            "step": "tool_call",
            "seq": 19,
            "ts": "2026-12-16T20:54:11.159446+00:00",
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
            "ts": "2026-12-16T20:54:12.516520+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1356
          },
          {
            "step": "tool_call",
            "seq": 21,
            "ts": "2026-12-16T20:54:12.516936+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Lexer",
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
            "ts": "2026-12-16T20:54:13.823472+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 20,
              "matches": [
                "benchmarks/bench_lexer_delimiters.py:L1",
                "benchmarks/bench_lexer_delimiters.py:L4",
                "benchmarks/bench_lexer_delimiters.py:L16",
                "benchmarks/bench_lexer_delimiters.py:L27",
                "benchmarks/bench_lexer_delimiters.py:L52",
                "benchmarks/bench_split_newlines.py:L8",
                "sqlparse/keywords.py:L24",
                "sqlparse/keywords.py:L27",
                "sqlparse/keywords.py:L49",
                "sqlparse/lexer.py:L8",
                "sqlparse/lexer.py:L11",
                "sqlparse/lexer.py:L22",
                "sqlparse/lexer.py:L23",
                "sqlparse/lexer.py:L33",
                "sqlparse/lexer.py:L41"
              ],
              "truncated": true
            },
            "duration_ms": 1306
          },
          {
            "step": "tool_call",
            "seq": 23,
            "ts": "2026-12-16T20:54:13.825012+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 24,
            "ts": "2026-12-16T20:54:15.207246+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1381
          },
          {
            "step": "tool_call",
            "seq": 25,
            "ts": "2026-12-16T20:54:15.207664+00:00",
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
            "ts": "2026-12-16T20:54:16.509072+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": true
            },
            "duration_ms": 1300
          },
          {
            "step": "tool_call",
            "seq": 27,
            "ts": "2026-12-16T20:54:16.509451+00:00",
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
            "ts": "2026-12-16T20:54:17.815115+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": false,
            "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
            "output": {
              "total_lines": 0,
              "truncated": false
            },
            "duration_ms": 1305
          },
          {
            "step": "tool_call",
            "seq": 29,
            "ts": "2026-12-16T20:54:17.816017+00:00",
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
            "ts": "2026-12-16T20:54:19.147459+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": false
            },
            "duration_ms": 1330
          },
          {
            "step": "tool_call",
            "seq": 31,
            "ts": "2026-12-16T20:54:19.149898+00:00",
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
            "ts": "2026-12-16T20:54:20.418155+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/keywords.py",
              "total_lines": 1111,
              "truncated": false
            },
            "duration_ms": 1267
          },
          {
            "step": "tool_call",
            "seq": 33,
            "ts": "2026-12-16T20:54:20.425716+00:00",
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
            "ts": "2026-12-16T20:54:21.817191+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/others.py",
              "total_lines": 180,
              "truncated": false
            },
            "duration_ms": 1390
          },
          {
            "step": "tool_call",
            "seq": 35,
            "ts": "2026-12-16T20:54:21.820193+00:00",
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
            "ts": "2026-12-16T20:54:23.103371+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1282
          },
          {
            "step": "tool_call",
            "seq": 37,
            "ts": "2026-12-16T20:54:23.104287+00:00",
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
            "seq": 38,
            "ts": "2026-12-16T20:54:24.453449+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/_harness.py",
              "total_lines": 220,
              "truncated": false
            },
            "duration_ms": 1348
          },
          {
            "step": "tool_call",
            "seq": 39,
            "ts": "2026-12-16T20:54:24.455835+00:00",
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
            "seq": 40,
            "ts": "2026-12-16T20:54:25.771397+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_group_comments.py",
              "total_lines": 37,
              "truncated": false
            },
            "duration_ms": 1315
          },
          {
            "step": "tool_call",
            "seq": 41,
            "ts": "2026-12-16T20:54:25.772146+00:00",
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
            "seq": 42,
            "ts": "2026-12-16T20:54:27.133502+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_grouping.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1361
          },
          {
            "step": "tool_call",
            "seq": 43,
            "ts": "2026-12-16T20:54:27.134494+00:00",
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
            "seq": 44,
            "ts": "2026-12-16T20:54:28.405196+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "total_lines": 52,
              "truncated": false
            },
            "duration_ms": 1270
          },
          {
            "step": "tool_call",
            "seq": 45,
            "ts": "2026-12-16T20:54:28.406131+00:00",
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
            "seq": 46,
            "ts": "2026-12-16T20:54:29.709572+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "total_lines": 41,
              "truncated": false
            },
            "duration_ms": 1302
          },
          {
            "step": "tool_call",
            "seq": 47,
            "ts": "2026-12-16T20:54:29.710441+00:00",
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
            "seq": 48,
            "ts": "2026-12-16T20:54:31.066135+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__init__.py",
              "total_lines": 75,
              "truncated": false
            },
            "duration_ms": 1355
          },
          {
            "step": "tool_call",
            "seq": 49,
            "ts": "2026-12-16T20:54:31.067267+00:00",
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
            "seq": 50,
            "ts": "2026-12-16T20:54:32.354606+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__main__.py",
              "total_lines": 22,
              "truncated": false
            },
            "duration_ms": 1286
          },
          {
            "step": "tool_call",
            "seq": 51,
            "ts": "2026-12-16T20:54:32.355561+00:00",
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
            "seq": 52,
            "ts": "2026-12-16T20:54:33.713128+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/__init__.py",
              "total_lines": 16,
              "truncated": false
            },
            "duration_ms": 1357
          },
          {
            "step": "tool_call",
            "seq": 53,
            "ts": "2026-12-16T20:54:33.713883+00:00",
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
            "seq": 54,
            "ts": "2026-12-16T20:54:35.018790+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1304
          },
          {
            "step": "tool_call",
            "seq": 55,
            "ts": "2026-12-16T20:54:35.020021+00:00",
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
            "seq": 56,
            "ts": "2026-12-16T20:54:36.377001+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/grouping.py",
              "total_lines": 544,
              "truncated": false
            },
            "duration_ms": 1356
          },
          {
            "step": "tool_call",
            "seq": 57,
            "ts": "2026-12-16T20:54:36.383340+00:00",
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
            "seq": 58,
            "ts": "2026-12-16T20:54:37.646587+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "total_lines": 196,
              "truncated": false
            },
            "duration_ms": 1262
          },
          {
            "step": "tool_call",
            "seq": 59,
            "ts": "2026-12-16T20:54:37.650002+00:00",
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
            "seq": 60,
            "ts": "2026-12-16T20:54:39.049808+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/exceptions.py",
              "total_lines": 12,
              "truncated": false
            },
            "duration_ms": 1398
          },
          {
            "step": "tool_call",
            "seq": 61,
            "ts": "2026-12-16T20:54:39.050408+00:00",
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
            "seq": 62,
            "ts": "2026-12-16T20:54:40.346134+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/__init__.py",
              "total_lines": 39,
              "truncated": false
            },
            "duration_ms": 1295
          },
          {
            "step": "tool_call",
            "seq": 63,
            "ts": "2026-12-16T20:54:40.346826+00:00",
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
            "seq": 64,
            "ts": "2026-12-16T20:54:41.639025+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "total_lines": 139,
              "truncated": false
            },
            "duration_ms": 1291
          },
          {
            "step": "tool_call",
            "seq": 65,
            "ts": "2026-12-16T20:54:41.641063+00:00",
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
            "seq": 66,
            "ts": "2026-12-16T20:54:42.985504+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/output.py",
              "total_lines": 131,
              "truncated": false
            },
            "duration_ms": 1343
          },
          {
            "step": "tool_call",
            "seq": 67,
            "ts": "2026-12-16T20:54:42.987288+00:00",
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
            "seq": 68,
            "ts": "2026-12-16T20:54:44.301233+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/reindent.py",
              "total_lines": 288,
              "truncated": false
            },
            "duration_ms": 1313
          },
          {
            "step": "tool_call",
            "seq": 69,
            "ts": "2026-12-16T20:54:44.305571+00:00",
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
            "seq": 70,
            "ts": "2026-12-16T20:54:45.646466+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/right_margin.py",
              "total_lines": 49,
              "truncated": false
            },
            "duration_ms": 1340
          },
          {
            "step": "tool_call",
            "seq": 71,
            "ts": "2026-12-16T20:54:45.647514+00:00",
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
            "seq": 72,
            "ts": "2026-12-16T20:54:46.950797+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/tokens.py",
              "total_lines": 59,
              "truncated": false
            },
            "duration_ms": 1302
          },
          {
            "step": "tool_call",
            "seq": 73,
            "ts": "2026-12-16T20:54:46.951856+00:00",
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
            "seq": 74,
            "ts": "2026-12-16T20:54:48.286520+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/formatter.py",
              "total_lines": 204,
              "truncated": false
            },
            "duration_ms": 1334
          },
          {
            "step": "tool_call",
            "seq": 75,
            "ts": "2026-12-16T20:54:48.288427+00:00",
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
            "seq": 76,
            "ts": "2026-12-16T20:54:49.579675+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/lexer.py",
              "total_lines": 172,
              "truncated": false
            },
            "duration_ms": 1290
          },
          {
            "step": "tool_call",
            "seq": 77,
            "ts": "2026-12-16T20:54:49.582206+00:00",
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
            "seq": 78,
            "ts": "2026-12-16T20:54:50.962009+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": false
            },
            "duration_ms": 1378
          },
          {
            "step": "tool_call",
            "seq": 79,
            "ts": "2026-12-16T20:54:50.968922+00:00",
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
            "ts": "2026-12-16T20:54:52.253798+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/tokens.py",
              "total_lines": 71,
              "truncated": false
            },
            "duration_ms": 1284
          },
          {
            "step": "tool_call",
            "seq": 81,
            "ts": "2026-12-16T20:54:52.254928+00:00",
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
            "ts": "2026-12-16T20:54:53.563035+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/utils.py",
              "total_lines": 128,
              "truncated": false
            },
            "duration_ms": 1307
          },
          {
            "step": "skill_end",
            "seq": 83,
            "ts": "2026-12-16T20:54:53.564547+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "success": true
          },
          {
            "step": "bugfix_retrieval",
            "seq": 84,
            "ts": "2026-12-16T20:54:53.675185+00:00",
            "citations": [
              "sqlparse/lexer.py:L57-L68",
              "sqlparse/filters/output.py:L15-L17",
              "sqlparse/formatter.py:L14-L134",
              "sqlparse/keywords.py:L1081-L1111",
              "sqlparse/lexer.py:L86-L89",
              "sqlparse/keywords.py:L901-L970",
              "sqlparse/keywords.py:L781-L850"
            ]
          },
          {
            "step": "llm_request",
            "seq": 85,
            "ts": "2026-12-16T20:54:53.800380+00:00",
            "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 86,
            "ts": "2026-12-16T20:54:56.911561+00:00",
            "purpose": "Return the path and complete source of ONE new pytest module for the issue, with one focused assertion using the issue's explicit input and expected result. Avoid assumptions outside the report. Keep existing tests and source intact.",
            "usage_complete": true,
            "prompt_tokens": 7734,
            "completion_tokens": 256,
            "estimated_tokens": 0
          },
          {
            "step": "tool_call",
            "seq": 87,
            "ts": "2026-12-16T20:54:56.913844+00:00",
            "tool": "apply_patch"
          },
          {
            "step": "tool_result",
            "seq": 88,
            "ts": "2026-12-16T20:54:58.192691+00:00",
            "tool": "apply_patch",
            "success": true,
            "duration_ms": 1278
          },
          {
            "step": "tool_call",
            "seq": 89,
            "ts": "2026-12-16T20:54:58.194243+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 90,
            "ts": "2026-12-16T20:54:59.671705+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 1477
          },
          {
            "step": "bugfix_step_end",
            "seq": 91,
            "ts": "2026-12-16T20:54:59.672548+00:00",
            "node": "reproduce",
            "duration_ms": 58220
          },
          {
            "step": "bugfix_step",
            "seq": 92,
            "ts": "2026-12-16T20:54:59.680315+00:00",
            "node": "locate",
            "iteration": 0
          },
          {
            "step": "skill_start",
            "seq": 93,
            "ts": "2026-12-16T20:54:59.688959+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "run_id": "088f742fe40c"
          },
          {
            "step": "tool_call",
            "seq": 94,
            "ts": "2026-12-16T20:54:59.690817+00:00",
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
            "ts": "2026-12-16T20:55:01.108267+00:00",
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
            "duration_ms": 1417
          },
          {
            "step": "tool_call",
            "seq": 96,
            "ts": "2026-12-16T20:55:01.109559+00:00",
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
            "ts": "2026-12-16T20:55:02.425033+00:00",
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
            "duration_ms": 1315
          },
          {
            "step": "tool_call",
            "seq": 98,
            "ts": "2026-12-16T20:55:02.425546+00:00",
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
            "ts": "2026-12-16T20:55:03.835451+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1409
          },
          {
            "step": "tool_call",
            "seq": 100,
            "ts": "2026-12-16T20:55:03.835864+00:00",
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
            "ts": "2026-12-16T20:55:05.140168+00:00",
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
            "duration_ms": 1303
          },
          {
            "step": "tool_call",
            "seq": 102,
            "ts": "2026-12-16T20:55:05.140586+00:00",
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
            "ts": "2026-12-16T20:55:06.537462+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 0,
              "matches": [],
              "truncated": false
            },
            "duration_ms": 1396
          },
          {
            "step": "tool_call",
            "seq": 104,
            "ts": "2026-12-16T20:55:06.538005+00:00",
            "tool": "search_code",
            "transport": "direct",
            "input": {
              "query": "Lexer",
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
            "ts": "2026-12-16T20:55:07.859352+00:00",
            "tool": "search_code",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "match_count": 20,
              "matches": [
                "benchmarks/bench_lexer_delimiters.py:L1",
                "benchmarks/bench_lexer_delimiters.py:L4",
                "benchmarks/bench_lexer_delimiters.py:L16",
                "benchmarks/bench_lexer_delimiters.py:L27",
                "benchmarks/bench_lexer_delimiters.py:L52",
                "benchmarks/bench_split_newlines.py:L8",
                "sqlparse/keywords.py:L24",
                "sqlparse/keywords.py:L27",
                "sqlparse/keywords.py:L49",
                "sqlparse/lexer.py:L8",
                "sqlparse/lexer.py:L11",
                "sqlparse/lexer.py:L22",
                "sqlparse/lexer.py:L23",
                "sqlparse/lexer.py:L33",
                "sqlparse/lexer.py:L41"
              ],
              "truncated": true
            },
            "duration_ms": 1320
          },
          {
            "step": "tool_call",
            "seq": 106,
            "ts": "2026-12-16T20:55:07.860722+00:00",
            "tool": "read_file",
            "transport": "direct",
            "input": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "start_line": null,
              "end_line": null,
              "max_chars": 3000
            }
          },
          {
            "step": "tool_result",
            "seq": 107,
            "ts": "2026-12-16T20:55:09.266469+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1405
          },
          {
            "step": "tool_call",
            "seq": 108,
            "ts": "2026-12-16T20:55:09.266929+00:00",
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
            "ts": "2026-12-16T20:55:10.563872+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": true
            },
            "duration_ms": 1296
          },
          {
            "step": "tool_call",
            "seq": 110,
            "ts": "2026-12-16T20:55:10.564541+00:00",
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
            "ts": "2026-12-16T20:55:11.858754+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": false,
            "error": "start_line=1 exceeds the total number of lines (0) in file 'tests/__init__.py'.",
            "output": {
              "total_lines": 0,
              "truncated": false
            },
            "duration_ms": 1293
          },
          {
            "step": "tool_call",
            "seq": 112,
            "ts": "2026-12-16T20:55:11.859623+00:00",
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
            "ts": "2026-12-16T20:55:13.239687+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/cli.py",
              "total_lines": 245,
              "truncated": false
            },
            "duration_ms": 1379
          },
          {
            "step": "tool_call",
            "seq": 114,
            "ts": "2026-12-16T20:55:13.241473+00:00",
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
            "ts": "2026-12-16T20:55:14.553222+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/keywords.py",
              "total_lines": 1111,
              "truncated": false
            },
            "duration_ms": 1311
          },
          {
            "step": "tool_call",
            "seq": 116,
            "ts": "2026-12-16T20:55:14.560450+00:00",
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
            "ts": "2026-12-16T20:55:15.947527+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/others.py",
              "total_lines": 180,
              "truncated": false
            },
            "duration_ms": 1386
          },
          {
            "step": "tool_call",
            "seq": 118,
            "ts": "2026-12-16T20:55:15.950901+00:00",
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
            "ts": "2026-12-16T20:55:17.232039+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_lexer_delimiters.py",
              "total_lines": 54,
              "truncated": false
            },
            "duration_ms": 1280
          },
          {
            "step": "tool_call",
            "seq": 120,
            "ts": "2026-12-16T20:55:17.232965+00:00",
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
            "seq": 121,
            "ts": "2026-12-16T20:55:18.604427+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "tests/test_repro.py",
              "total_lines": 20,
              "truncated": false
            },
            "duration_ms": 1370
          },
          {
            "step": "tool_call",
            "seq": 122,
            "ts": "2026-12-16T20:55:18.605084+00:00",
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
            "seq": 123,
            "ts": "2026-12-16T20:55:19.917356+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/_harness.py",
              "total_lines": 220,
              "truncated": false
            },
            "duration_ms": 1311
          },
          {
            "step": "tool_call",
            "seq": 124,
            "ts": "2026-12-16T20:55:19.919599+00:00",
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
            "seq": 125,
            "ts": "2026-12-16T20:55:21.285485+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_group_comments.py",
              "total_lines": 37,
              "truncated": false
            },
            "duration_ms": 1365
          },
          {
            "step": "tool_call",
            "seq": 126,
            "ts": "2026-12-16T20:55:21.286273+00:00",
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
            "seq": 127,
            "ts": "2026-12-16T20:55:22.571217+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_grouping.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1284
          },
          {
            "step": "tool_call",
            "seq": 128,
            "ts": "2026-12-16T20:55:22.572241+00:00",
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
            "seq": 129,
            "ts": "2026-12-16T20:55:23.878495+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_reindent_offset.py",
              "total_lines": 52,
              "truncated": false
            },
            "duration_ms": 1305
          },
          {
            "step": "tool_call",
            "seq": 130,
            "ts": "2026-12-16T20:55:23.879486+00:00",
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
            "seq": 131,
            "ts": "2026-12-16T20:55:25.254055+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "benchmarks/bench_split_newlines.py",
              "total_lines": 41,
              "truncated": false
            },
            "duration_ms": 1374
          },
          {
            "step": "tool_call",
            "seq": 132,
            "ts": "2026-12-16T20:55:25.254897+00:00",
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
            "seq": 133,
            "ts": "2026-12-16T20:55:26.535402+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__init__.py",
              "total_lines": 75,
              "truncated": false
            },
            "duration_ms": 1280
          },
          {
            "step": "tool_call",
            "seq": 134,
            "ts": "2026-12-16T20:55:26.536378+00:00",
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
            "seq": 135,
            "ts": "2026-12-16T20:55:27.904284+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/__main__.py",
              "total_lines": 22,
              "truncated": false
            },
            "duration_ms": 1367
          },
          {
            "step": "tool_call",
            "seq": 136,
            "ts": "2026-12-16T20:55:27.904870+00:00",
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
            "seq": 137,
            "ts": "2026-12-16T20:55:29.183926+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/__init__.py",
              "total_lines": 16,
              "truncated": false
            },
            "duration_ms": 1278
          },
          {
            "step": "tool_call",
            "seq": 138,
            "ts": "2026-12-16T20:55:29.184520+00:00",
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
            "seq": 139,
            "ts": "2026-12-16T20:55:30.574974+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/filter_stack.py",
              "total_lines": 51,
              "truncated": false
            },
            "duration_ms": 1389
          },
          {
            "step": "tool_call",
            "seq": 140,
            "ts": "2026-12-16T20:55:30.576084+00:00",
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
            "seq": 141,
            "ts": "2026-12-16T20:55:31.887607+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/grouping.py",
              "total_lines": 544,
              "truncated": false
            },
            "duration_ms": 1310
          },
          {
            "step": "tool_call",
            "seq": 142,
            "ts": "2026-12-16T20:55:31.894484+00:00",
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
            "seq": 143,
            "ts": "2026-12-16T20:55:33.273892+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/engine/statement_splitter.py",
              "total_lines": 196,
              "truncated": false
            },
            "duration_ms": 1377
          },
          {
            "step": "tool_call",
            "seq": 144,
            "ts": "2026-12-16T20:55:33.276395+00:00",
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
            "seq": 145,
            "ts": "2026-12-16T20:55:34.574885+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/exceptions.py",
              "total_lines": 12,
              "truncated": false
            },
            "duration_ms": 1297
          },
          {
            "step": "tool_call",
            "seq": 146,
            "ts": "2026-12-16T20:55:34.575399+00:00",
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
            "seq": 147,
            "ts": "2026-12-16T20:55:35.875493+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/__init__.py",
              "total_lines": 39,
              "truncated": false
            },
            "duration_ms": 1299
          },
          {
            "step": "tool_call",
            "seq": 148,
            "ts": "2026-12-16T20:55:35.876217+00:00",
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
            "seq": 149,
            "ts": "2026-12-16T20:55:37.244131+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/aligned_indent.py",
              "total_lines": 139,
              "truncated": false
            },
            "duration_ms": 1367
          },
          {
            "step": "tool_call",
            "seq": 150,
            "ts": "2026-12-16T20:55:37.246261+00:00",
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
            "seq": 151,
            "ts": "2026-12-16T20:55:38.540206+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/output.py",
              "total_lines": 131,
              "truncated": false
            },
            "duration_ms": 1293
          },
          {
            "step": "tool_call",
            "seq": 152,
            "ts": "2026-12-16T20:55:38.541877+00:00",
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
            "seq": 153,
            "ts": "2026-12-16T20:55:39.964943+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/reindent.py",
              "total_lines": 288,
              "truncated": false
            },
            "duration_ms": 1422
          },
          {
            "step": "tool_call",
            "seq": 154,
            "ts": "2026-12-16T20:55:39.969138+00:00",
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
            "seq": 155,
            "ts": "2026-12-16T20:55:41.244689+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/right_margin.py",
              "total_lines": 49,
              "truncated": false
            },
            "duration_ms": 1275
          },
          {
            "step": "tool_call",
            "seq": 156,
            "ts": "2026-12-16T20:55:41.245639+00:00",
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
            "seq": 157,
            "ts": "2026-12-16T20:55:42.598507+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/filters/tokens.py",
              "total_lines": 59,
              "truncated": false
            },
            "duration_ms": 1352
          },
          {
            "step": "tool_call",
            "seq": 158,
            "ts": "2026-12-16T20:55:42.599599+00:00",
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
            "seq": 159,
            "ts": "2026-12-16T20:55:43.884873+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/formatter.py",
              "total_lines": 204,
              "truncated": false
            },
            "duration_ms": 1284
          },
          {
            "step": "tool_call",
            "seq": 160,
            "ts": "2026-12-16T20:55:43.886779+00:00",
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
            "seq": 161,
            "ts": "2026-12-16T20:55:45.308366+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/lexer.py",
              "total_lines": 172,
              "truncated": false
            },
            "duration_ms": 1421
          },
          {
            "step": "tool_call",
            "seq": 162,
            "ts": "2026-12-16T20:55:45.310234+00:00",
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
            "seq": 163,
            "ts": "2026-12-16T20:55:46.586304+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/sql.py",
              "total_lines": 664,
              "truncated": false
            },
            "duration_ms": 1275
          },
          {
            "step": "tool_call",
            "seq": 164,
            "ts": "2026-12-16T20:55:46.593613+00:00",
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
            "ts": "2026-12-16T20:55:47.861958+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/tokens.py",
              "total_lines": 71,
              "truncated": false
            },
            "duration_ms": 1267
          },
          {
            "step": "tool_call",
            "seq": 166,
            "ts": "2026-12-16T20:55:47.863106+00:00",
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
            "ts": "2026-12-16T20:55:49.249735+00:00",
            "tool": "read_file",
            "transport": "direct",
            "success": true,
            "error": null,
            "output": {
              "file_path": "sqlparse/utils.py",
              "total_lines": 128,
              "truncated": false
            },
            "duration_ms": 1386
          },
          {
            "step": "skill_end",
            "seq": 168,
            "ts": "2026-12-16T20:55:49.251413+00:00",
            "skill": "bug-fix",
            "version": "sha256:163758ad4448",
            "success": true
          },
          {
            "step": "bugfix_retrieval",
            "seq": 169,
            "ts": "2026-12-16T20:55:49.360376+00:00",
            "citations": [
              "sqlparse/lexer.py:L57-L68",
              "sqlparse/filters/output.py:L15-L17",
              "sqlparse/formatter.py:L14-L134",
              "sqlparse/keywords.py:L1081-L1111",
              "sqlparse/lexer.py:L86-L89",
              "sqlparse/keywords.py:L781-L850",
              "sqlparse/keywords.py:L901-L970"
            ]
          },
          {
            "step": "bugfix_step_end",
            "seq": 170,
            "ts": "2026-12-16T20:55:49.410497+00:00",
            "node": "locate",
            "duration_ms": 49730
          },
          {
            "step": "bugfix_step",
            "seq": 171,
            "ts": "2026-12-16T20:55:49.418490+00:00",
            "node": "hypothesize",
            "iteration": 0
          },
          {
            "step": "llm_request",
            "seq": 172,
            "ts": "2026-12-16T20:55:49.421674+00:00",
            "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 173,
            "ts": "2026-12-16T20:55:51.731924+00:00",
            "purpose": "Identify the implementation causing the failure and the specific correction. Cite only source shown in context, using exact entries from available_citations. When a helper or implementation is missing, request inspect_files and search_terms from known_files first. A failing test name alone is not source evidence. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria.",
            "usage_complete": true,
            "prompt_tokens": 16219,
            "completion_tokens": 422,
            "estimated_tokens": 0
          },
          {
            "step": "bugfix_hypothesis",
            "seq": 174,
            "ts": "2026-12-16T20:55:51.733761+00:00",
            "iteration": 1,
            "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
            "evidence": [
              "sqlparse/lexer.py:L57",
              "sqlparse/keywords.py:L1082",
              "sqlparse/keywords.py:L1099"
            ]
          },
          {
            "step": "bugfix_step_end",
            "seq": 175,
            "ts": "2026-12-16T20:55:51.734979+00:00",
            "node": "hypothesize",
            "duration_ms": 2316
          },
          {
            "step": "bugfix_step",
            "seq": 176,
            "ts": "2026-12-16T20:55:51.740898+00:00",
            "node": "patch",
            "iteration": 1
          },
          {
            "step": "llm_request",
            "seq": 177,
            "ts": "2026-12-16T20:55:51.743033+00:00",
            "purpose": "Return an edits array. Use one short range per change, even in the same file. Specify the file path on the first edit and whenever switching files. Omitted paths continue the preceding file. Use start_line and after. Omit end_line to replace just the one line. Set end_line only when additional original lines must actually be removed. Make the smallest edit that fixes the reproduced behavior. Preserve unrelated branches and existing return values. To insert a statement, replace one nearby line with itself and the new lines. Copy indentation, omit number prefixes. Omit size_justification for small patches. Return code only in after. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
            "attempt": 1
          },
          {
            "step": "llm_response",
            "seq": 178,
            "ts": "2026-12-16T20:55:52.831929+00:00",
            "purpose": "Return an edits array. Use one short range per change, even in the same file. Specify the file path on the first edit and whenever switching files. Omitted paths continue the preceding file. Use start_line and after. Omit end_line to replace just the one line. Set end_line only when additional original lines must actually be removed. Make the smallest edit that fixes the reproduced behavior. Preserve unrelated branches and existing return values. To insert a statement, replace one nearby line with itself and the new lines. Copy indentation, omit number prefixes. Omit size_justification for small patches. Return code only in after. Trace the reported input from its caller to the failing statement. For option-driven behavior, verify the mapping key, forwarded argument and receiving implementation against all acceptance criteria. Keep replacement blocks syntactically complete. When removing a compound-statement header, include its affected body in the replacement range or before lines and dedent the retained statements. Do not leave an orphaned body or empty suite.",
            "usage_complete": true,
            "prompt_tokens": 21677,
            "completion_tokens": 490,
            "estimated_tokens": 0
          },
          {
            "step": "tool_call",
            "seq": 179,
            "ts": "2026-12-16T20:55:52.834329+00:00",
            "tool": "apply_patch"
          },
          {
            "step": "tool_result",
            "seq": 180,
            "ts": "2026-12-16T20:55:54.125426+00:00",
            "tool": "apply_patch",
            "success": true,
            "duration_ms": 1291
          },
          {
            "step": "bugfix_step_end",
            "seq": 181,
            "ts": "2026-12-16T20:55:54.125801+00:00",
            "node": "patch",
            "duration_ms": 2384
          },
          {
            "step": "bugfix_step",
            "seq": 182,
            "ts": "2026-12-16T20:55:54.129500+00:00",
            "node": "test",
            "iteration": 1
          },
          {
            "step": "tool_call",
            "seq": 183,
            "ts": "2026-12-16T20:55:54.131213+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 184,
            "ts": "2026-12-16T20:55:55.719718+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 1588
          },
          {
            "step": "tool_call",
            "seq": 185,
            "ts": "2026-12-16T20:55:55.720122+00:00",
            "tool": "run_tests"
          },
          {
            "step": "tool_result",
            "seq": 186,
            "ts": "2026-12-16T20:55:58.851567+00:00",
            "tool": "run_tests",
            "success": true,
            "duration_ms": 3131
          },
          {
            "step": "bugfix_test",
            "seq": 187,
            "ts": "2026-12-16T20:55:58.852084+00:00",
            "iteration": 1,
            "target_passed": true,
            "regressions": [],
            "failures": []
          },
          {
            "step": "bugfix_step_end",
            "seq": 188,
            "ts": "2026-12-16T20:55:58.852742+00:00",
            "node": "test",
            "duration_ms": 4723
          },
          {
            "step": "bugfix_step",
            "seq": 189,
            "ts": "2026-12-16T20:55:58.859760+00:00",
            "node": "decide",
            "iteration": 1
          },
          {
            "step": "bugfix_step_end",
            "seq": 190,
            "ts": "2026-12-16T20:55:58.860179+00:00",
            "node": "decide",
            "duration_ms": 0
          },
          {
            "step": "tool_call",
            "seq": 191,
            "ts": "2026-12-16T20:55:58.867281+00:00",
            "tool": "git_diff",
            "phase": "finalize"
          },
          {
            "step": "tool_result",
            "seq": 192,
            "ts": "2026-12-16T20:56:00.271649+00:00",
            "tool": "git_diff",
            "phase": "finalize",
            "success": true,
            "duration_ms": 1404
          },
          {
            "step": "bugfix_iteration",
            "seq": 193,
            "ts": "2026-12-16T20:56:00.285544+00:00",
            "number": 1,
            "observation": "Reproduced failing tests: tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery",
            "reasoning": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
            "action": "apply_patch: sqlparse/lexer.py",
            "hypothesis": {
              "root_cause": "The `Lexer.default_initialization()` method in `sqlparse/lexer.py` fails to call `self.add_keywords()` for `KEYWORDS_SNOWFLAKE` and `KEYWORDS_BIGQUERY`, which are defined in `sqlparse/keywords.py`. This prevents these dialect-specific keywords from being registered in the lexer's internal `_keywords` list, causing them to be misclassified as `Token.Name` instead of `Token.Keyword` or `Token.Name.Builtin`.",
              "files": [
                "sqlparse/lexer.py"
              ],
              "evidence": [
                "sqlparse/lexer.py:L57",
                "sqlparse/keywords.py:L1082",
                "sqlparse/keywords.py:L1099"
              ]
            },
            "target_test": {
              "status": "completed",
              "outcomes": {
                "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed"
              },
              "failures": [],
              "failure_details": {},
              "source_locations": [],
              "duration": 0.035,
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
                "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed",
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
              "duration": 1.59,
              "error": ""
            },
            "regressions": [],
            "error": ""
          },
          {
            "step": "bugfix_finish",
            "seq": 194,
            "ts": "2026-12-16T20:56:00.288635+00:00",
            "status": "success",
            "stop_reason": "verified",
            "iterations": 1,
            "duration_ms": 118838,
            "prompt_tokens": 21677,
            "completion_tokens": 490,
            "estimated_tokens": 0,
            "cost_usd": null
          },
          {
            "step": "review_request",
            "seq": 195,
            "ts": "2026-12-16T20:56:00.383979+00:00",
            "round": 1,
            "skill": "code-review",
            "version": "sha256:117e24f89d28"
          },
          {
            "step": "llm_call",
            "seq": 196,
            "ts": "2026-12-16T20:56:05.004298+00:00",
            "model": "gemma-4-26b",
            "prompt_tokens": 7830,
            "completion_tokens": 13,
            "cost_usd": 0,
            "duration_ms": 575
          },
          {
            "step": "review_report",
            "seq": 197,
            "ts": "2026-12-16T20:56:05.004726+00:00",
            "verdict": "approve",
            "findings": [],
            "round": 1,
            "skill": "code-review",
            "version": "sha256:117e24f89d28"
          },
          {
            "step": "delivery_review",
            "seq": 198,
            "ts": "2026-12-16T20:56:05.005333+00:00",
            "status": "approved",
            "rounds": 1,
            "diff_sha256": "e5242fbdbd9f21b5b81b3899a00b1a833398a117d10b13d0bc7d9b13cb30d3f6"
          },
          {
            "step": "run_summary",
            "seq": 199,
            "ts": "2026-12-16T20:56:05.005333+00:00",
            "duration_ms": 123740,
            "tokens": {
              "prompt": 7830,
              "completion": 13,
              "total": 7843
            },
            "cost_usd": 0,
            "tool_calls": 81,
            "llm_calls": 1,
            "status": "success"
          }
        ]
      },
      "specialist_report": null,
      "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/postfix-review-workspaces/repo-13-bug-010"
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
      "sqlparse/lexer.py",
      "tests/test_repro.py"
    ],
    "hidden_grading": {
      "resolved": true,
      "regressions": [],
      "tests_passed": 539,
      "tests_failed": 0,
      "issue_id": "bug-010",
      "type": "bug",
      "status": "resolved",
      "errors": 0,
      "skipped": 0,
      "xfailed": 2,
      "timed_out": false,
      "duration_seconds": 2.579,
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
        "total": 1,
        "passed": 1,
        "failed": 0,
        "errors": 0,
        "skipped": 0,
        "xfailed": 0,
        "expected_count": 1,
        "missing_count": 0,
        "missing_tests": [],
        "unexpected_skipped": [],
        "failures": []
      }
    }
  },
  "mode": "Actual UI outputs + independent acceptance/oracle checks",
  "raw_sha256": "43c718122de19177c99ac6e7abd1b081da72e83e676377fbc69ef7b4f595cfea"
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
    "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "failed"
  },
  "failures": [
    "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery: AssertionError: assert (Token.Name, 'QUALIFY') == (Token.Keyword, 'QUALIFY')\n  \n  At index 0 diff: Token.Name != Token.Keyword\n  Use -v to get more diff"
  ],
  "failure_details": {
    "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "def test_lexer_default_initialization_registers_snowflake_and_bigquery():\n        \"\"\"\n        Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY\n        are not registered during Lexer.default_initialization().\n        \"\"\"\n        lex = Lexer()\n        lex.default_initialization()\n    \n        # Check if Snowflake keywords are registered\n>       assert lex.is_keyword(\"QUALIFY\") == (tokens.Token.Keyword, 'QUALIFY')\nE       AssertionError: assert (Token.Name, 'QUALIFY') == (Token.Keyword, 'QUALIFY')\nE         \nE         At index 0 diff: Token.Name != Token.Keyword\nE         Use -v to get more diff\n\ntests/test_repro.py:13: AssertionError"
  },
  "source_locations": [],
  "duration": 0.044,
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
    "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed"
  },
  "failures": [],
  "failure_details": {},
  "source_locations": [],
  "duration": 0.035,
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
    "tests.test_repro::test_lexer_default_initialization_registers_snowflake_and_bigquery": "passed",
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
  "duration": 1.59,
  "error": ""
}
````

### files_changed

````json
[
  "sqlparse/lexer.py",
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
    "/tmp/grade_bug-010_ole6z1tz/candidate"
  ],
  "cwd": "/tmp/grade_bug-010_ole6z1tz/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-010_ole6z1tz/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.022
}
````

stdout:

````text
/tmp/grade_bug-010_ole6z1tz/candidate/sqlparse/__init__.py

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
    "--rootdir=/tmp/grade_bug-010_ole6z1tz/candidate",
    "-c",
    "/tmp/grade_bug-010_ole6z1tz/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_bug-010_ole6z1tz/junit.xml",
    "--basetemp=/tmp/grade_bug-010_ole6z1tz/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_bug-010_ole6z1tz/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_bug-010_ole6z1tz/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-010_ole6z1tz/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.579
}
````

stdout:

````text
........................................................................ [ 13%]
........x..........................x.................................... [ 26%]
........................................................................ [ 39%]
........................................................................ [ 53%]
........................................................................ [ 66%]
.......................X................................................ [ 79%]
........................................................................ [ 93%]
.....................................                                    [100%]
538 passed, 2 xfailed, 1 xpassed in 1.73s

````

stderr:

````text

````

## Diff thực tế của sandbox

````diff
--- a/sqlparse/lexer.py
+++ b/sqlparse/lexer.py
@@ -66,6 +66,8 @@
         self.add_keywords(keywords.KEYWORDS_HQL)
         self.add_keywords(keywords.KEYWORDS_MSACCESS)
         self.add_keywords(keywords.KEYWORDS)
+        self.add_keywords(keywords.KEYWORDS_SNOWFLAKE)
+        self.add_keywords(keywords.KEYWORDS_BIGQUERY)
 
     def clear(self):
         """Clear all syntax configurations.
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,20 @@
+from sqlparse import keywords, tokens
+from sqlparse.lexer import Lexer
+
+def test_lexer_default_initialization_registers_snowflake_and_bigquery():
+    """
+    Reproduces the issue where KEYWORDS_SNOWFLAKE and KEYWORDS_BIGQUERY 
+    are not registered during Lexer.default_initialization().
+    """
+    lex = Lexer()
+    lex.default_initialization()
+
+    # Check if Snowflake keywords are registered
+    assert lex.is_keyword("QUALIFY") == (tokens.Token.Keyword, 'QUALIFY')
+    
+    # Check if BigQuery keywords are registered
+    assert lex.is_keyword("BIGNUMERIC") == (tokens.Token.Name.Builtin, 'BIGNUMERIC')
+
+    # Check if the keyword dictionaries themselves are in the lexer's internal _keywords
+    assert keywords.KEYWORDS_SNOWFLAKE in lex._keywords
+    assert keywords.KEYWORDS_BIGQUERY in lex._keywords

````

## Raw và trace

[chat-job.json](chat-job.json) · [chat-trace.json](chat-trace.json) · [final-score.json](final-score.json) · [fresh-result.json](fresh-result.json) · [hidden-grade.json](hidden-grade.json) · [initial-state.json](initial-state.json) · [sandbox-job.json](sandbox-job.json) · [sandbox-trace.json](sandbox-trace.json)

## Các lượt trước đã giữ nguyên raw để đối chiếu

- [attempt_before_phase15](attempt_before_phase15/fresh-result.json)

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)
