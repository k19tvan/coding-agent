# Kết quả mới · bug-009

**Chưa chấm test ẩn**. Sandbox failed; patch_retry_limit. Hidden grading pending.

Run ID HTTP: `0af50e4494c94a87ab8546838cffeae7`, `216aa3ad89434a56927939e51caafbe7`.

## Nguyên văn phản hồi hiển thị

### Lần 1

````text
ISSUE ANALYSIS
Loại: bug
Đề xuất: fix
17 steps (9 tools) · 10,049 tokens · $0.0000
skill:gather_context
list_files
search_code
read_file
Xem trong Session →
14s

Đã phân tích xong và phân loại issue là bug (P1), định tuyến sang nhánh fix (chế độ hiện tại chỉ phân tích, chưa tự động sửa mã nguồn). Chi tiết báo cáo bên dưới:

PHIẾU ISSUE — UC-01
Trạng thái	Loại (type)	Ưu tiên (priority)	Nhánh xử lý (route)
Completed	bug	P1	fix
1. Tóm tắt phân tích

The sqlparse.format function with reindent_aligned=True enters an infinite loop when processing queries containing UNION or EXCEPT operators. This is caused by _split_kwds in AlignedIndentFilter repeatedly matching the same keyword without advancing the search index after inserting a newline.

Lý do ưu tiên (priority_reason): The issue describes an infinite loop that consumes 100% CPU and grows memory, which is a denial-of-service (DoS) condition for the formatting feature.

2. Tệp ảnh hưởng (affected_files)
sqlparse/filters/aligned_indent.py
sqlparse/formatter.py
3. Bước tái hiện (reproduction_steps)
import sqlparse
sql = "SELECT id, name FROM users UNION SELECT id, name FROM archived_users"
formatted = sqlparse.format(sql, reindent_aligned=True)
4. Tiêu chí chấp nhận (acceptance_criteria)
sqlparse.format("SELECT a FROM t1 UNION SELECT a FROM t2", reindent_aligned=True) completes in under 1 second and aligns UNION properly.
sqlparse.format("SELECT a FROM t1 EXCEPT SELECT a FROM t2", reindent_aligned=True) completes in under 1 second and aligns EXCEPT properly.
All existing reindent_aligned tests continue to pass without regression.
5. Thông tin còn thiếu (missing_info)

Không có thông tin cần bổ sung.

SOURCES
sqlparse/filters/aligned_indent.py:L1
sqlparse/formatter.py:L1
06:45 PM
````

### Lần 2

````text
BUGFIX_AGENT
Kết quả: patch_retry_limit
Sửa 2 file
252 steps (192 tools) · 8,567 tokens · $0.0000
git_diff
run_tests
skill:bug-fix
list_files
Xem trong Session →
13 errors
4m 3s

Could not produce a verified fix (failed).

Root cause: The _split_kwds method in AlignedIndentFilter enters an infinite loop when encountering 'UNION', 'EXCEPT', or 'INTERSECT' keywords. It inserts a newline before the token but fails to advance the token index tidx because of the conditional check if token.normalized not in ('UNION', 'EXCEPT', 'INTERSECT'): tidx += 1. This causes the loop to repeatedly match the same keyword token without progressing. The index tidx must always advance past the current token to avoid re-processing it after the insertion.

Stopped because: patch_retry_limit

Files changed: sqlparse/filters/aligned_indent.py, tests/test_repro.py

diff
Copy
--- a/sqlparse/filters/aligned_indent.py
+++ b/sqlparse/filters/aligned_indent.py
@@ -113,7 +113,8 @@
             else:
                 token_indent = str(token)
             tlist.insert_before(token, self.nl(token_indent))
-            if token.normalized not in ('UNION', 'EXCEPT'):
+            if token.normalized not in ('UNION', 'EXCEPT', 'INTERSECT'):
+                tidx += 1
                 tidx += 1
             tidx, token = self._next_token(tlist, tidx)
 
--- /dev/null
+++ b/tests/test_repro.py
@@ -0,0 +1,63 @@
+import sqlparse
+import pytest
+import subprocess
+import sys
+
+def test_reindent_aligned_union_hang():
+    """
+    Reproduce the infinite loop when using reindent_aligned=True with UNION.
+    The test uses a subprocess with a timeout to detect the hang.
+    """
+    sql = "SELECT id, name FROM users UNION SELECT id, name FROM archived_users"
+    
+    # We use a subprocess to run the actual code to ensure the hang doesn't 
+    # block the test runner itself and to allow for a clean timeout.
+    code = f"""
+import sqlparse
+sql = {repr(sql)}
+formatted = sqlparse.format(sql, reindent_aligned=True)
+print(formatted)
+"""
+    
+    try:
+        # Run the code with a 2-second timeout. The acceptance criteria 
+        # says it should complete in under 1 second.
+        result = subprocess.run(
+            [sys.executable, "-c", code],
+            capture_output=True,
+            text=True,
+            timeout=2
+        )
+        
+        assert result.returncode == 0, f"Command failed with error: {result.stderr}"
+        assert len(result.stdout.strip()) > 0, "Formatted output should not be empty"
+        
+    except subprocess.TimeoutExpired:
+        pytest.fail("sqlparse.format(..., reindent_aligned=True) hung indefinitely on UNION query.")
+
+def test_reindent_aligned_except_hang():
+    """
+    Reproduce the infinite loop when using reindent_aligned=True with EXCEPT.
+    """
+    sql = "SELECT id, name FROM users EXCEPT SELECT id, name FROM archived_users"
+    
+    code = f"""
+import sqlparse
+sql = {repr(sql)}
+formatted = sqlparse.format(sql, reindent_aligned=True)
+print(formatted)
+"""
+    
+    try:
+        result = subprocess.run(
+            [sys.executable, "-c", code],
+            capture_output=True,
+            text=True,
+            timeout=2
+        )
+        
+        assert result.returncode == 0, f"Command failed with error: {result.stderr}"
+        assert len(result.stdout.strip()) > 0, "Formatted output should not be empty"
+        
+    except subprocess.TimeoutExpired:
+        pytest.fail("sqlparse.format(..., reindent_aligned=True) hung indefinitely on EXCEPT query.")
Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.
Patch would cause 
sqlparse/filters/aligned_indent.py:L119
: unexpected indent. Check indentation and preserve adjacent statements.
Inspect the recorded attempts and test failures; review/discard workspace changes.
BÁO CÁO PHÂN TÍCH CHI TIẾT
Trạng thái
Failed
Bản vá đề xuất (Sandbox)

Reviewer đã duyệt sau 1 lượt. Chưa ghi vào kho mã gốc.

Patch would cause sqlparse/filters/aligned_indent.py:L119: unexpected indent. Check indentation and preserve adjacent statements.

Inspect the recorded attempts and test failures; review/discard workspace changes.

Trước / Sau
Unified Diff
sqlparse/filters/aligned_indent.py
@@ -113,7 +113,8 @@
113
113
            else:
114
114
                token_indent = str(token)
115
115
            tlist.insert_before(token, self.nl(token_indent))
116
-
            if token.normalized not in ('UNION', 'EXCEPT'):
116
+
            if token.normalized not in ('UNION', 'EXCEPT', 'INTERSECT'):
117
+
                tidx += 1
117
118
                tidx += 1
118
119
            tidx, token = self._next_token(tlist, tidx)
119
120
 
tests/test_repro.py (tệp mới)
@@ -0,0 +1,63 @@
1
+
import sqlparse
2
+
import pytest
3
+
import subprocess
4
+
import sys
5
+
 
6
+
def test_reindent_aligned_union_hang():
7
+
    """
8
+
    Reproduce the infinite loop when using reindent_aligned=True with UNION.
9
+
    The test uses a subprocess with a timeout to detect the hang.
10
+
    """
11
+
    sql = "SELECT id, name FROM users UNION SELECT id, name FROM archived_users"
12
+
    
13
+
    # We use a subprocess to run the actual code to ensure the hang doesn't 
14
+
    # block the test runner itself and to allow for a clean timeout.
15
+
    code = f"""
16
+
import sqlparse
17
+
sql = {repr(sql)}
18
+
formatted = sqlparse.format(sql, reindent_aligned=True)
19
+
print(formatted)
20
+
"""
21
+
    
22
+
    try:
23
+
        # Run the code with a 2-second timeout. The acceptance criteria 
24
+
        # says it should complete in under 1 second.
25
+
        result = subprocess.run(
26
+
            [sys.executable, "-c", code],
27
+
            capture_output=True,
28
+
            text=True,
29
+
            timeout=2
30
+
        )
31
+
        
32
+
        assert result.returncode == 0, f"Command failed with error: {result.stderr}"
33
+
        assert len(result.stdout.strip()) > 0, "Formatted output should not be empty"
34
+
        
35
+
    except subprocess.TimeoutExpired:
36
+
        pytest.fail("sqlparse.format(..., reindent_aligned=True) hung indefinitely on UNION query.")
37
+
 
38
+
def test_reindent_aligned_except_hang():
39
+
    """
40
+
    Reproduce the infinite loop when using reindent_aligned=True with EXCEPT.
41
+
    """
42
+
    sql = "SELECT id, name FROM users EXCEPT SELECT id, name FROM archived_users"
43
+
    
44
+
    code = f"""
45
+
import sqlparse
46
+
sql = {repr(sql)}
47
+
formatted = sqlparse.format(sql, reindent_aligned=True)
48
+
print(formatted)
49
+
"""
50
+
    
51
+
    try:
52
+
        result = subprocess.run(
53
+
            [sys.executable, "-c", code],
54
+
            capture_output=True,
55
+
            text=True,
56
+
            timeout=2
57
+
        )
58
+
        
59
+
        assert result.returncode == 0, f"Command failed with error: {result.stderr}"
60
+
        assert len(result.stdout.strip()) > 0, "Formatted output should not be empty"
61
+
        
62
+
    except subprocess.TimeoutExpired:
63
+
        pytest.fail("sqlparse.format(..., reindent_aligned=True) hung indefinitely on EXCEPT query.")
Review patch
Xem Trước / Sau trong Code Workspace →
SOURCES
sqlparse/filters/aligned_indent.py:L119
sqlparse/filters/aligned_indent.py:L1
tests/test_repro.py:L1
06:49 PM
````

## Các bước / file / test / trace

Ghi nguyên trạng trong [fresh-result.json](fresh-result.json), [trace 1](chat-trace.json) · [trace 2](sandbox-trace.json).
Không suy ra test pass hoặc file đã sửa từ lời tự nhận của model. Diff chỉ là sandbox, chưa apply vào repo gốc.

[Đầu vào](01-chat.png) · [Kết quả](02-result.png)

Đối chiếu [lượt trước khi sửa](../../../../usecase_03/testcase_09/readme.md); không tính là lượt này.
