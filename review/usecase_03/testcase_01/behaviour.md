# Kết quả mới · bug-001

**Đạt** · UI + test ẩn trên đúng diff.



## Nguyên văn phản hồi hiển thị trên UI

### Phản hồi 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 10,031 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
8.9s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

String literals with a length exactly equal to the truncate_strings value incorrectly have the truncate_char appended. For example, sqlparse.format("SELECT 'abcdef'", truncate_strings=6) returns "SELECT 'abcdef[...]'" instead of the expected "SELECT 'abcdef'".

Lý do ưu tiên (priority_reason): The bug affects a core formatting feature (truncation) and produces incorrect output for valid SQL strings, which can lead to unexpected data representation in formatted SQL.

2. Tệp ảnh hưởng (affected_files)
sqlparse/formatter.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
formatted = sqlparse.format(sql, truncate_strings=6)
print(formatted)
4. Tiêu chí chấp nhận (acceptance_criteria)
sqlparse.format("SELECT 'abcdef'", truncate_strings=6) returns "SELECT 'abcdef'" without appending truncate_char.
sqlparse.format("SELECT 'abcdefg'", truncate_strings=6, truncate_char="...") returns "SELECT 'abcdef...'".
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/formatter.py:L1
03:46 PM
````


### Phản hồi 2

````text
BUGFIX_AGENT
Trạng thái: thành công
Sửa 2 file
107 steps (81 tools) · 3,338 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
2 errors
53s

Found a fix in an isolated copy of the repository (your working tree is unchanged).

Root cause: The TruncateStringFilter.process method in sqlparse/filters/tokens.py uses a non-strict inequality len(inner) >= self.width to determine if a string should be truncated. This causes strings with a length exactly equal to the truncation width to be truncated and appended with the truncate_char, which is incorrect behavior according to the requirements.

Files changed: sqlparse/filters/tokens.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/filters/tokens.py
+++ b/sqlparse/filters/tokens.py
@@ -54,6 +54,6 @@
                 inner = value[1:-1]
                 quote = "'"
 
-            if len(inner) >= self.width:
+            if len(inner) > self.width:
                 value = ''.join((quote, inner[:self.width], self.char, quote))
             yield ttype, value
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,22 @@
+import sqlparse
+
+def test_truncate_strings_exact_length():
+    """
+    Reproduces the issue where string literals of exact length N 
+    receive the truncation suffix when truncate_strings=N.
+    """
+    sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
+    # Expected: 'abcdef' (len 6) stays same, 'abcdefghij' (len 10) gets truncated
+    expected = "SELECT 'abcdef', 'abcdef[...]' FROM users;"
+    formatted = sqlparse.format(sql, truncate_strings=6)
+    assert formatted == expected
+
+def test_truncate_strings_custom_char():
+    """
+    Verifies custom truncate_char with exact length strings.
+    """
+    sql = "SELECT 'abcdefg'"
+    # 'abcdefg' is len 7. truncate_strings=6 should truncate it.
+    expected = "SELECT 'abcdef...'"
+    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
+    assert formatted == expected
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Completed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Trước / Sau
Unified Diff
sqlparse/filters/tokens.py
@@ -54,6 +54,6 @@
54
54
                inner = value[1:-1]
55
55
                quote = "'"
56
56
 
57
-
            if len(inner) >= self.width:
57
+
            if len(inner) > self.width:
58
58
                value = ''.join((quote, inner[:self.width], self.char, quote))
59
59
            yield ttype, value
tests/test_repro.py (tệp mới)
@@ -0,0 +1,22 @@
1
+
import sqlparse
2
+
 
3
+
def test_truncate_strings_exact_length():
4
+
    """
5
+
    Reproduces the issue where string literals of exact length N 
6
+
    receive the truncation suffix when truncate_strings=N.
7
+
    """
8
+
    sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
9
+
    # Expected: 'abcdef' (len 6) stays same, 'abcdefghij' (len 10) gets truncated
10
+
    expected = "SELECT 'abcdef', 'abcdef[...]' FROM users;"
11
+
    formatted = sqlparse.format(sql, truncate_strings=6)
12
+
    assert formatted == expected
13
+
 
14
+
def test_truncate_strings_custom_char():
15
+
    """
16
+
    Verifies custom truncate_char with exact length strings.
17
+
    """
18
+
    sql = "SELECT 'abcdefg'"
19
+
    # 'abcdefg' is len 7. truncate_strings=6 should truncate it.
20
+
    expected = "SELECT 'abcdef...'"
21
+
    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
22
+
    assert formatted == expected
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/filters/tokens.py:L1
tests/test_repro.py:L1
03:46 PM
````

## Run và thao tác HTTP thực

````json
[
  {
    "at": "2026-12-16T15:45:54.882Z",
    "label": "chat",
    "request": {
      "kind": "chat",
      "body": {
        "content": "# String literals of exact length `N` have `truncate_char` appended when `truncate_strings=N`\n\n## Description\n\nWhen formatting SQL statements with `sqlparse.format(..., truncate_strings=N)`, single-quoted string literals whose unquoted content length is **equal to** `N` have the truncation suffix (`[...]` by default, or custom `truncate_char`) appended even though no characters were removed.\n\n## Steps to Reproduce\n\n```python\nimport sqlparse\n\nsql = \"SELECT 'abcdef', 'abcdefghij' FROM users;\"\nformatted = sqlparse.format(sql, truncate_strings=6)\nprint(formatted)\n```\n\n## Expected Behavior\n\n- A string literal whose inner text length is `<= 6` (such as `'abcdef'`) should remain untouched: `'abcdef'`.\n- Only string literals strictly longer than `6` characters (such as `'abcdefghij'`) should be truncated and have the truncation suffix appended: `'abcdef[...]'`.\n- Full output should be:\n  ```sql\n  SELECT 'abcdef', 'abcdef[...]' FROM users;\n  ```\n\n## Actual Behavior\n\nLiterals of exact length `6` also receive the truncation suffix:\n\n```sql\nSELECT 'abcdef[...]', 'abcdef[...]' FROM users;\n```\n\n## Acceptance Criteria\n\n1. `sqlparse.format(\"SELECT 'abcdef'\", truncate_strings=6)` returns `\"SELECT 'abcdef'\"` without appending `truncate_char`.\n2. `sqlparse.format(\"SELECT 'abcdefg'\", truncate_strings=6, truncate_char=\"...\")` returns `\"SELECT 'abcdef...'\"`.\n3. Double single-quoted string tokens (`''abcdef''`) processed by `TruncateStringFilter` also preserve exact-width strings without appending the truncation suffix.\n4. Existing formatting and token filter tests continue to pass without regression.",
        "triage_only": true,
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-001"
      },
      "session_id": "63c779aaf655"
    },
    "response": {
      "run_id": "f3ac6c12e8d3487180495133964ac6d5",
      "status": "running"
    }
  },
  {
    "at": "2026-12-16T15:46:05.187Z",
    "label": "sandbox",
    "request": {
      "kind": "chat",
      "body": {
        "content": "Có, hãy thực hiện nhánh xử lý được đề xuất trong phiếu issue.",
        "issue_action": {
          "message_id": "954583caf81e",
          "decision": "approve"
        },
        "repo_path": "/home/enn/.copilot/session-state/4101adbf-4ace-4ebf-a5ac-68c663d3adc1/files/fresh-review-workspaces/bug-001"
      },
      "session_id": "63c779aaf655"
    },
    "response": {
      "run_id": "afd3032f2ba7456a84bb15bd946680ee",
      "status": "running"
    }
  }
]
````

## Kết quả chấm độc lập

````json
{
  "actual_model_calls": 3,
  "hidden_grading": {
    "resolved": true,
    "regressions": [],
    "tests_passed": 541,
    "tests_failed": 0,
    "issue_id": "bug-001",
    "type": "bug",
    "status": "resolved",
    "errors": 0,
    "skipped": 0,
    "xfailed": 2,
    "timed_out": false,
    "duration_seconds": 2.873,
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
      "total": 3,
      "passed": 3,
      "failed": 0,
      "errors": 0,
      "skipped": 0,
      "xfailed": 0,
      "expected_count": 3,
      "missing_count": 0,
      "missing_tests": [],
      "unexpected_skipped": [],
      "failures": []
    }
  },
  "agent_status": "success",
  "stop_reason": "verified",
  "changed_files": [
    "sqlparse/filters/tokens.py",
    "tests/test_repro.py"
  ],
  "diff_present": true
}
````

## Các bước agent / file / test

Không coi lời model tự nhận là test pass; không apply diff vào repo gốc. Trace nguyên trạng: [chat-trace.json](chat-trace.json) · [sandbox-trace.json](sandbox-trace.json).

Thứ tự step: route → triage_only → subagent_request → request_received → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → validation → route → finish → subagent_result → run_summary → issue_action → subagent_request → specialist_start → bugfix_start → bugfix_step → tool_call → tool_result → tool_call → tool_result → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → bugfix_retrieval → tool_call → tool_result → tool_call → tool_result → bugfix_step_end → bugfix_step → skill_start → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → tool_call → tool_result → skill_end → bugfix_retrieval → bugfix_step_end → bugfix_step → bugfix_hypothesis → bugfix_step_end → bugfix_step → tool_call → tool_result → bugfix_step_end → bugfix_step → tool_call → tool_result → tool_call → tool_result → bugfix_test → bugfix_step_end → bugfix_step → bugfix_step_end → tool_call → tool_result → bugfix_iteration → bugfix_finish → review_request → review_report → delivery_review → specialist_end → subagent_result → run_summary.

### Diff thực từ sandbox

````diff
--- a/sqlparse/filters/tokens.py
+++ b/sqlparse/filters/tokens.py
@@ -54,6 +54,6 @@
                 inner = value[1:-1]
                 quote = "'"
 
-            if len(inner) >= self.width:
+            if len(inner) > self.width:
                 value = ''.join((quote, inner[:self.width], self.char, quote))
             yield ttype, value
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,22 @@
+import sqlparse
+
+def test_truncate_strings_exact_length():
+    """
+    Reproduces the issue where string literals of exact length N 
+    receive the truncation suffix when truncate_strings=N.
+    """
+    sql = "SELECT 'abcdef', 'abcdefghij' FROM users;"
+    # Expected: 'abcdef' (len 6) stays same, 'abcdefghij' (len 10) gets truncated
+    expected = "SELECT 'abcdef', 'abcdef[...]' FROM users;"
+    formatted = sqlparse.format(sql, truncate_strings=6)
+    assert formatted == expected
+
+def test_truncate_strings_custom_char():
+    """
+    Verifies custom truncate_char with exact length strings.
+    """
+    sql = "SELECT 'abcdefg'"
+    # 'abcdefg' is len 7. truncate_strings=6 should truncate it.
+    expected = "SELECT 'abcdef...'"
+    formatted = sqlparse.format(sql, truncate_strings=6, truncate_char="...")
+    assert formatted == expected

````

### Chạy test ẩn riêng trên đúng diff UI

[hidden-grade.json](hidden-grade.json). Grader nhận fixture riêng + patch agent; không gửi test ẩn cho model, không gọi model lần hai.

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-c",
    "import importlib.util, pathlib, sys; root = pathlib.Path(sys.argv[1]).resolve(); sys.path.insert(0, str(root)); spec = importlib.util.find_spec('sqlparse'); origin = pathlib.Path(spec.origin).resolve() if (spec and spec.origin) else None; print(str(origin) if origin else ''); sys.exit(0 if (origin and origin.is_relative_to(root / 'sqlparse')) else 2)",
    "/tmp/grade_bug-001_oqg560ny/candidate"
  ],
  "cwd": "/tmp/grade_bug-001_oqg560ny/candidate",
  "timeout": 15,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-001_oqg560ny/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 0.021
}
````

````json
{
  "command": [
    "/workspace/uit/nhom-20/backend/.venv/bin/python",
    "-m",
    "pytest",
    "--rootdir=/tmp/grade_bug-001_oqg560ny/candidate",
    "-c",
    "/tmp/grade_bug-001_oqg560ny/candidate/pyproject.toml",
    "--import-mode=importlib",
    "tests",
    "hidden_tests",
    "--junitxml=/tmp/grade_bug-001_oqg560ny/junit.xml",
    "--basetemp=/tmp/grade_bug-001_oqg560ny/pytest_tmp",
    "-o",
    "cache_dir=/tmp/grade_bug-001_oqg560ny/pytest_cache",
    "-q"
  ],
  "cwd": "/tmp/grade_bug-001_oqg560ny/candidate",
  "timeout": 180,
  "environment": {
    "PYTHONPATH": "/tmp/grade_bug-001_oqg560ny/candidate",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONNOUSERSITE": "1"
  },
  "exit_code": 0,
  "timed_out": false,
  "elapsed": 2.873
}
````

[01-chat.png](01-chat.png)

[02-result.png](02-result.png)

Nguồn lịch sử (không tính vào lượt mới): [testcase_bug-001](../../archive/20261216-before-rerun/usecase_03/testcase_bug-001).
